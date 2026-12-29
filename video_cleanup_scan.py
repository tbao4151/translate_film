"""Local sparse video proposals. No proposal is an editorial decision."""
from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from fractions import Fraction
import importlib.util
import json
import math
from pathlib import Path
from queue import Empty, Full, Queue
import re
import subprocess
from threading import Event, Thread
import unicodedata
from uuid import uuid4

import numpy as np

import engine
from video_cleanup_plan import MAX_TEXT_POSITIONS, Item, Rect, TimedRect, _jpeg_size, _png_size


@dataclass(frozen=True)
class ScanOptions:
    start_ms: int
    end_ms: int
    step_ms: int = 1000

    def __post_init__(self):
        if (any(type(value) is not int for value in (self.start_ms, self.end_ms, self.step_ms))
                or not 0 <= self.start_ms < self.end_ms or self.step_ms < 1):
            raise ValueError('Khoảng thời gian hoặc bước quét không hợp lệ.')


@dataclass(frozen=True)
class Frame:
    at_ms: int
    rgb: np.ndarray


@dataclass(frozen=True)
class TextBox:
    rect: Rect
    text: str
    score: float


@dataclass(frozen=True)
class ScanCapabilities:
    ocr: bool
    qr: bool
    map_sample: bool


def _local_file(path: Path) -> Path:
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError('Cần tệp cục bộ để quét video.')
    return path


def _geometry(video: Path) -> tuple[int, int]:
    video = _local_file(video)
    try:
        result = subprocess.run([
            'ffprobe', '-v', 'error', '-protocol_whitelist', 'file', '-select_streams', 'v:0',
            '-show_streams', '-of', 'json', str(video),
        ], capture_output=True, check=True, timeout=15, creationflags=engine.NO_WINDOW)
        stream = json.loads(result.stdout)['streams'][0]
        width, height = int(stream['width']), int(stream['height'])
        if min(width, height) < 1:
            raise ValueError
        rotation = [s.get('rotation', 0) for s in stream.get('side_data_list', ())]
        rotation.extend(v for k, v in stream.get('tags', {}).items() if k.casefold() == 'rotate')
        rotated = any(float(value) % 360 != 0 for value in rotation)
        sar = stream.get('sample_aspect_ratio')
        nonsquare = sar not in (None, 'N/A', '0:1') and Fraction(sar.replace(':', '/')) != 1
    except FileNotFoundError as exc:
        raise RuntimeError('Không tìm thấy FFprobe để kiểm tra video nguồn.') from exc
    except (subprocess.SubprocessError, IndexError, KeyError, ValueError, ZeroDivisionError) as exc:
        raise ValueError('Không đọc được kích thước/hình học video.') from exc
    if rotated:
        raise ValueError('Chưa hỗ trợ metadata xoay video; hãy chuẩn hóa hướng ảnh trước.')
    if nonsquare:
        raise ValueError('Chưa hỗ trợ pixel không vuông (SAR khác 1:1).')
    return width, height


def check_cleanup_geometry(video: Path) -> None:
    _geometry(video)


def _frames(video: Path, options: ScanOptions, size: tuple[int, int], job: engine.Job) -> Iterator[Frame]:
    """Read timestamp metadata and bounded RGB packets from independent FFmpeg pipes."""
    job.check()
    video = _local_file(video)
    scale = min(1, 640 / max(size))
    width, height = (max(1, round(edge * scale)) for edge in size)
    start, end, step = (value / 1000 for value in (options.start_ms, options.end_ms, options.step_ms))
    bucket = f'floor((t-{start}+1e-9)/{step})'
    previous = f'floor((prev_selected_t-{start}+1e-9)/{step})'
    filters = (f"select='gte(t,{start})*lt(t,{end})*(isnan(prev_selected_t)+gt({bucket},{previous}))',"
               f'scale={width}:{height}:flags=bilinear,format=rgb24,showinfo')
    command = [
        'ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'info', '-xerror',
        '-copyts', '-start_at_zero', '-ss', str(start), '-threads', '2', '-noautorotate',
        '-protocol_whitelist', 'file', '-i', str(video), '-map', '0:v:0', '-an', '-sn', '-dn',
        '-filter_threads', '1', '-vf', filters, '-fps_mode', 'passthrough', '-c:v', 'rawvideo',
        '-threads', '1', '-f', 'rawvideo', 'pipe:1',
    ]
    try:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, creationflags=engine.NO_WINDOW)
    except FileNotFoundError as exc:
        raise RuntimeError('Không tìm thấy FFmpeg để giải mã video.') from exc
    pixels: Queue[bytes] = Queue(maxsize=2)
    timestamps: Queue[int] = Queue()
    tail: deque[str] = deque(maxlen=8)
    stop_reading, pixels_done, log_done = Event(), Event(), Event()

    def read_pixels():
        try:
            while not stop_reading.is_set():
                data = process.stdout.read(width * height * 3)
                if not data:
                    break
                while not stop_reading.is_set():
                    try:
                        pixels.put(data, timeout=.1)
                        break
                    except Full:
                        continue
        finally:
            pixels_done.set()

    def read_log():
        unit = None
        try:
            for data in process.stderr:
                line = data.decode('utf-8', errors='replace').strip()
                if 'showinfo' not in line:
                    tail.append(line)
                elif match := re.search(r'config in time_base: (\d+/\d+)', line):
                    unit = Fraction(match[1])
                elif unit is not None and (match := re.search(r'\bn:\s*\d+\s+pts:\s*(-?\d+)', line)):
                    timestamps.put(round(int(match[1]) * unit * 1000))
        finally:
            log_done.set()

    def receive(queue, done):
        while True:
            job.check()
            try:
                return queue.get(timeout=.1)
            except Empty:
                if done.is_set() and queue.empty():
                    return None

    threads = (Thread(target=read_pixels, daemon=True), Thread(target=read_log, daemon=True))
    for thread in threads:
        thread.start()
    try:
        while (data := receive(pixels, pixels_done)) is not None:
            at_ms = receive(timestamps, log_done)
            if at_ms is None or len(data) != width * height * 3:
                raise RuntimeError('FFmpeg không cung cấp đầy đủ ảnh và timestamp.')
            if options.start_ms <= at_ms < options.end_ms:
                yield Frame(at_ms, np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3))
        while process.poll() is None:
            job.check()
            try:
                process.wait(.1)
            except subprocess.TimeoutExpired:
                pass
        if process.returncode:
            raise RuntimeError('Lỗi giải mã FFmpeg:\n' + '\n'.join(tail))
        job.check()
    finally:
        stop_reading.set()
        if process.poll() is None:
            process.kill()
        process.wait()
        for thread in threads:
            thread.join()
        process.stdout.close()
        process.stderr.close()


def _qr_detector():
    import cv2
    return cv2.QRCodeDetector()


def _ocr_models() -> dict[str, str]:
    """Require explicit bundled model paths; never trigger RapidOCR downloads."""
    if any(importlib.util.find_spec(name) is None for name in ('rapidocr', 'onnxruntime', 'cv2')):
        return {}
    spec = importlib.util.find_spec('rapidocr')
    models = Path(spec.origin).parent / 'models' if spec and spec.origin else None
    if models is None:
        return {}
    files = sorted(models.glob('*.onnx'))
    paths = {}
    for stage in ('Det', 'Cls', 'Rec'):
        candidates = [path for path in files if re.search(r'[_-]' + stage.lower() + r'(?:[_-]|\.)', path.name)]
        chinese = [path for path in candidates if path.name.startswith(('ch_', 'chinese_'))]
        if not candidates:
            return {}
        paths[f'{stage}.model_path'] = str((chinese or candidates)[-1])
    return paths


def capabilities(map_sample: Path | None) -> ScanCapabilities:
    try:
        ocr = bool(_ocr_models())
    except (OSError, ValueError, ImportError):
        ocr = False
    try:
        _qr_detector()
        qr = True
    except (ImportError, OSError, AttributeError, RuntimeError):
        qr = False
    return ScanCapabilities(ocr, qr, map_sample is not None and Path(map_sample).is_file())


def _box(points, frame: Frame) -> Rect | None:
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    if not len(points) or not np.all(np.isfinite(points)):
        return None
    height, width = frame.rgb.shape[:2]
    x, y = np.clip(points.min(axis=0) / (width, height), 0, 1)
    right, bottom = np.clip(points.max(axis=0) / (width, height), 0, 1)
    if x >= right or y >= bottom:
        return None
    return Rect(float(x), float(y), float(right - x), float(bottom - y))


def _text_detector():
    models = _ocr_models()
    if not models:
        raise RuntimeError('Thiếu RapidOCR CPU hoặc mô hình ONNX được đóng gói cục bộ.')
    from rapidocr import RapidOCR
    model = RapidOCR(params={**models, 'Global.use_cls': False,
                             'EngineConfig.onnxruntime.use_cuda': False,
                             'EngineConfig.onnxruntime.intra_op_num_threads': 4,
                             'EngineConfig.onnxruntime.inter_op_num_threads': 1})

    def boxes(frame):
        result = model(np.ascontiguousarray(frame.rgb[..., ::-1]), use_cls=False)
        if result.boxes is None or result.txts is None or result.scores is None:
            return []
        return [TextBox(rect, str(text), float(score))
                for points, text, score in zip(result.boxes, result.txts, result.scores)
                if (rect := _box(points, frame)) is not None]
    return boxes


def _qr_boxes(detector, frame: Frame) -> list[Rect]:
    bgr = np.ascontiguousarray(frame.rgb[..., ::-1])
    if hasattr(detector, 'detectMulti'):
        found, points = detector.detectMulti(bgr)
        if found:
            return [rect for quad in points if (rect := _box(quad, frame)) is not None]
    found, points = detector.detect(bgr)
    return [rect] if found and (rect := _box(points, frame)) is not None else []


def _safe_optional(make_detector, label: str, job: engine.Job):
    try:
        detector = make_detector()
    except engine.Cancelled:
        raise
    except Exception:
        job.log(f'Không thể khởi tạo bộ quét {label}. Kiểm tra cài đặt tùy chọn; vẫn có thể đánh dấu tay.')
        return None

    def boxes(frame):
        nonlocal detector
        if detector is not None:
            try:
                return detector(frame)
            except engine.Cancelled:
                raise
            except Exception:
                detector = None
                job.log(f'Bộ quét {label} gặp lỗi và bị tắt trong lượt này. Vẫn có thể đánh dấu tay.')
        return []
    return boxes


def _reference(path: Path) -> np.ndarray:
    with _local_file(path).open('rb') as source:
        data = source.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise ValueError('Ảnh mẫu bản đồ quá lớn.')
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        decoder, (width, height) = 'png', _png_size(data)
    elif data.startswith(b'\xff\xd8'):
        decoder, (width, height) = 'mjpeg', _jpeg_size(data)
    else:
        raise ValueError('Ảnh mẫu bản đồ cần là PNG hoặc JPEG.')
    if not all(0 < edge <= 2048 for edge in (width, height)):
        raise ValueError('Mỗi cạnh ảnh mẫu bản đồ không được vượt quá 2048 pixel.')
    try:
        result = subprocess.run([
            'ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-xerror', '-protocol_whitelist', 'pipe',
            '-threads', '1', '-max_pixels', str(2048 ** 2), '-noautorotate', '-f', 'image2pipe', '-c:v', decoder,
            '-i', 'pipe:0', '-frames:v', '1', '-filter_threads', '1', '-pix_fmt', 'rgb24', '-c:v', 'rawvideo',
            '-threads', '1', '-f', 'rawvideo', 'pipe:1',
        ], input=data, capture_output=True, check=True, timeout=15, creationflags=engine.NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError('Không thể giải mã ảnh mẫu bản đồ.') from exc
    if len(result.stdout) != width * height * 3:
        raise ValueError('Ảnh mẫu bản đồ không hợp lệ.')
    return np.frombuffer(result.stdout, dtype=np.uint8).reshape(height, width, 3)


def _small_rgb(rgb: np.ndarray, width: int, height: int) -> np.ndarray:
    # Average sub-pixel-offset samples, retaining colors without depending on OpenCV.
    y = (np.arange(height * 2) + .5) * rgb.shape[0] / (height * 2)
    x = (np.arange(width * 2) + .5) * rgb.shape[1] / (width * 2)
    return rgb[y.astype(int)[:, None], x.astype(int)].reshape(height, 2, width, 2, 3).mean(axis=(1, 3))


def _area(rect):
    return rect.w * rect.h


def _overlap(a, b):
    width = max(0., min(a.x + a.w, b.x + b.w) - max(a.x, b.x))
    height = max(0., min(a.y + a.h, b.y + b.h) - max(a.y, b.y))
    return width * height / (_area(a) + _area(b) - width * height)


def _unite(a, b):
    x, y = min(a.x, b.x), min(a.y, b.y)
    return Rect(x, y, max(a.x + a.w, b.x + b.w) - x, max(a.y + a.h, b.y + b.h) - y)


class _Logos:
    """Contrast-rich stable tiles within a changing neighborhood, across the entire image."""
    def __init__(self):
        self.previous = None
        self.stable = self.motion = None

    @staticmethod
    def _means(field, xs, ys, xe, ye):
        integral = np.pad(field, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        return (integral[ye, xe] - integral[ys, xe] - integral[ye, xs] + integral[ys, xs])

    def boxes(self, rgb):
        shrink = min(1, 320 / max(rgb.shape[:2]))
        height, width = (max(1, round(edge * shrink)) for edge in rgb.shape[:2])
        if min(height, width) < 24:
            return []
        gray = (_small_rgb(rgb, width, height) @ (.299, .587, .114)).astype(np.int16)
        if self.previous is None or self.previous.shape != gray.shape:
            self.previous, self.stable, self.motion = gray, None, None
            return []
        # Tiles overlap by half their width. Wider rings measure nearby motion without
        # confusing the stable tile's own pixels with the surrounding background.
        side = max(8, round(min(height, width) / 9))
        stride = side // 2
        def offsets(length):
            return np.r_[np.arange(0, length - side, stride), length - side]

        ys, xs = np.meshgrid(offsets(height), offsets(width), indexing='ij')
        ye, xe = ys + side, xs + side
        sy, sx = np.maximum(0, ys - side), np.maximum(0, xs - side)
        ey, ex = np.minimum(height, ye + side), np.minimum(width, xe + side)
        change = abs(gray - self.previous)
        total = self._means(change, xs, ys, xe, ye)
        stable = total <= side * side * 4
        ring = self._means(change, sx, sy, ex, ey) - total
        motion = ring >= ((ex - sx) * (ey - sy) - side * side) * 3
        gray_edges = ((abs(np.diff(gray, axis=0, append=gray[-1:])) >= 22) |
                      (abs(np.diff(gray, axis=1, append=gray[:, -1:])) >= 22))
        detail = self._means(gray_edges, xs, ys, xe, ye) >= side * side * .10
        good = detail & stable & self.stable & (motion | self.motion) if self.stable is not None else None
        self.previous, self.stable, self.motion = gray, stable, motion
        if good is None:
            return []

        # Join neighboring tiles, then rank plausible small regions; edge location is
        # only a preference, so stable marks in the middle remain eligible.
        undecided = {tuple(point) for point in np.argwhere(good)}
        candidates = []
        while undecided:
            todo = [min(undecided)]
            undecided.remove(todo[0])
            region = []
            for row, col in todo:
                region.append((row, col))
                for point in ((row - 1, col), (row + 1, col), (row, col - 1), (row, col + 1)):
                    if point in undecided:
                        undecided.remove(point)
                        todo.append(point)
            rows, cols = zip(*region)
            x, y = int(xs[min(rows), min(cols)]), int(ys[min(rows), min(cols)])
            right, bottom = int(xe[max(rows), max(cols)]), int(ye[max(rows), max(cols)])
            rect = Rect(x / width, y / height, (right - x) / width, (bottom - y) / height)
            if _area(rect) <= .08:
                candidates.append(rect)
        return sorted(candidates, key=lambda r: (min(r.x, r.y, 1-r.x-r.w, 1-r.y-r.h), -_area(r)))[:8]


_DIRECT_AD = re.compile(r'\b(?:quet ma|mua ngay)\b|扫码|掃碼|扫二维码|掃二維碼|立即[购买購買]|马上购买|點擊購買|点击购买')
_ORDER = re.compile(r'\b(?:dat hang|chot don|goi mua)\b|订购|訂購|下单|下單')
_CONTACT = re.compile(r'\b(?:zalo|hotline|wechat)\b.{0,20}\w|(?:\d[ .+()-]*){7,}|微信[：:]?\s*[a-z0-9_-]{3,}')


def _plain(text):
    text = unicodedata.normalize('NFKD', text.casefold()).replace('đ', 'd')
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).split())


def _text_observations(boxes: Sequence[TextBox]):
    reliable = [(box.rect, _plain(box.text)) for box in boxes if math.isfinite(box.score) and
                box.score >= .75 and box.text.strip() and _area(box.rect) > 0]
    for rect, text in reliable:
        if _DIRECT_AD.search(text) or (_ORDER.search(text) and _CONTACT.search(text)):
            yield 'ad', 'ocr', rect, 2, 'Nghi quảng cáo: chữ kêu gọi mua/quét mã hoặc đặt hàng kèm liên hệ.'
            continue
        if _ORDER.search(text):
            nearby = next((r for r, t in reliable if _CONTACT.search(t) and
                           abs(r.y + r.h/2 - rect.y - rect.h/2) <= .15 and
                           abs(r.x + r.w/2 - rect.x - rect.w/2) <= .3), None)
            if nearby is not None:
                yield 'ad', 'ocr', _unite(rect, nearby), 2, 'Nghi quảng cáo: chữ đặt hàng kèm liên hệ.'
                continue
        if rect.y >= .68 and rect.w >= .15 and rect.h <= .15 and rect.w >= 2 * rect.h:
            yield 'text', 'line', rect, 1, 'Dòng chữ rộng, thấp ở đáy khung hình.'
        else:
            yield 'text', 'line', rect, 2, 'Chữ giữ vị trí qua các mẫu liên tiếp.'


@dataclass
class _Track:
    kind: str
    signal: str
    rect: Rect
    start: int
    last: int
    evidence: int
    hits: int
    required: int
    reason: str
    committed: bool = False
    positions: list[TimedRect] = field(default_factory=list)

    def match(self, rect):
        latest = self.positions[-1].rect if self.positions else self.rect
        score = _overlap(latest, rect)
        if self.kind == 'text':
            # A line can get wider without moving away from its previous position.
            horizontal = max(0., min(latest.x + latest.w, rect.x + rect.w) - max(latest.x, rect.x))
            vertical = max(0., min(latest.y + latest.h, rect.y + rect.h) - max(latest.y, rect.y))
            if vertical >= .6 * max(latest.h, rect.h):
                score = max(score, .9 * horizontal / min(latest.w, rect.w))
        return score

    def item(self, step, limit):
        if not self.committed and self.hits >= self.required:
            end = min(self.last + step, limit)
            if self.evidence < end:
                return Item(uuid4().hex, self.kind, self.start, end, self.reason, self.evidence, self.rect,
                            positions=tuple(position for position in self.positions if position.at_ms < end))
        return None


class _Classifier:
    def __init__(self, step, text_boxes, qr_boxes, reference, origin=0):
        self.step = step
        self.origin = origin
        self.text_boxes = text_boxes
        self.qr_boxes = qr_boxes
        self.reference_ratio = reference.shape[1] / reference.shape[0] if reference is not None else None
        self.reference = _small_rgb(reference, 48, 48) if reference is not None else None
        self.logos = _Logos()
        self.tracks: list[_Track] = []
        self.times: deque[int] = deque(maxlen=3)

    def _observations(self, frame):
        for rect in self.logos.boxes(frame.rgb):
            yield 'logo', 'stable', rect, 1, 'Chi tiết vùng giữ nguyên qua ba mẫu, nền lân cận thay đổi.'
        if self.text_boxes:
            yield from _text_observations(self.text_boxes(frame))
        if self.qr_boxes:
            for rect in self.qr_boxes(frame):
                yield 'ad', 'qr', rect, 2, 'Nghi quảng cáo: vùng mã QR qua các mẫu liên tiếp.'
        if self.reference is not None:
            ratio = frame.rgb.shape[1] / frame.rgb.shape[0]
            if abs(ratio / self.reference_ratio - 1) <= .05:
                delta = abs(_small_rgb(frame.rgb, 48, 48) - self.reference)
                if delta.mean() <= 5 and (delta.max(axis=2) > 20).mean() <= .08:
                    yield 'map', 'reference', Rect(0, 0, 1, 1), 1, 'Toàn khung gần trùng ảnh mẫu bản đồ cục bộ.'

    def add(self, frame):
        t = frame.at_ms
        if self.times and t <= self.times[-1]:
            return []
        consecutive = (not self.times or (t - self.origin) // self.step <=
                       (self.times[-1] - self.origin) // self.step + 1)
        if not consecutive:
            self.times.clear()
            self.logos = _Logos()
        self.times.append(t)
        observations = list(self._observations(frame))
        old, self.tracks = self.tracks, []
        completed = []
        for kind, signal, rect, required, reason in observations:
            ranked = [(track.match(rect), n) for n, track in enumerate(old)
                      if consecutive and track.kind == kind and track.signal == signal]
            overlap, index = max(ranked, default=(0., -1))
            if overlap + 1e-9 >= .45:
                track = old.pop(index)
                if track.committed or len(track.positions) == MAX_TEXT_POSITIONS:
                    if not track.committed and (item := track.item(self.step, t)) is not None:
                        completed.append(item)
                    # Continue from the first real sample after the committed segment.
                    track.start = track.evidence = t
                    if kind == 'text':
                        track.rect = rect
                        track.positions.clear()
                    track.committed = False
                if kind == 'text' and rect != (track.positions[-1].rect if track.positions else track.rect):
                    track.positions.append(TimedRect(t, rect))
                track.last = t
                track.hits = min(track.hits + 1, track.required)
            else:
                start = self.times[0] if kind == 'logo' else t
                track = _Track(kind, signal, rect, start, t, t, 1, required, reason)
            self.tracks.append(track)
        completed.extend(item for track in old if (item := track.item(self.step, t)) is not None)
        return completed

    def finish(self, limit):
        return [item for track in self.tracks if (item := track.item(self.step, limit)) is not None]

    def boundary(self, limit):
        items = []
        for track in self.tracks:
            if (item := track.item(self.step, limit)) is not None:
                items.append(item)
                track.committed = True
        return items


def classify(frames: Iterable[Frame], *, step_ms: int, end_ms: int,
             text_boxes: Callable[[Frame], Sequence[TextBox]] | None,
             qr_boxes: Callable[[Frame], Sequence[Rect]] | None,
             reference: np.ndarray | None) -> Iterator[Item]:
    detector = _Classifier(step_ms, text_boxes, qr_boxes, reference)
    try:
        for frame in frames:
            if frame.at_ms >= end_ms:
                break
            yield from detector.add(frame)
    except engine.Cancelled:
        yield from detector.finish(end_ms)
        raise
    yield from detector.finish(end_ms)


def scan(video: Path, options: ScanOptions, *, map_sample: Path | None, job: engine.Job,
         on_batch: Callable[[tuple[Item, ...]], None]) -> None:
    job.check()
    size = _geometry(video)
    job.check()
    reference = _reference(map_sample) if map_sample is not None else None
    job.check()
    text = _safe_optional(_text_detector, 'chữ OCR', job)
    job.check()
    qr = _safe_optional(lambda: (lambda f, detector=_qr_detector(): _qr_boxes(detector, f)), 'mã QR', job)
    detector = _Classifier(options.step_ms, text, qr, reference, origin=options.start_ms)
    boundary = options.start_ms + 60_000
    pending = []

    def flush():
        if pending:
            on_batch(tuple(pending))
            pending.clear()

    try:
        with closing(_frames(video, options, size, job)) as frames:
            for frame in frames:
                if frame.at_ms >= boundary:
                    pending.extend(detector.boundary(boundary))
                    flush()
                    job.progress(min(100, (boundary - options.start_ms) * 100 / (options.end_ms - options.start_ms)),
                                 'Đang quét video…')
                    job.check()
                    boundary = options.start_ms + ((frame.at_ms - options.start_ms) // 60_000 + 1) * 60_000
                pending.extend(detector.add(frame))
                if len(pending) >= 128:
                    flush()
                job.check()
    except engine.Cancelled:
        pending.extend(detector.finish(min(boundary, options.end_ms)))
        flush()
        raise
    pending.extend(detector.finish(options.end_ms))
    flush()
    job.check()
    job.progress(100, 'Đã quét xong video.')
