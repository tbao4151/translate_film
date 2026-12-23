"""Local OCR-to-SRT worker for hard-subbed Mandarin films; resumable long scans."""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import asdict, dataclass
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import unicodedata


HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


@dataclass(frozen=True)
class Hit:
    text: str
    score: float


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def read_hit(result, min_score=0.75):
    """RapidOCR 3.x result: keep confident lines containing Chinese characters."""
    texts = getattr(result, 'txts', None)
    scores = getattr(result, 'scores', None)
    if texts is None or scores is None:
        return None
    if isinstance(texts, str):
        texts = (texts,)
    try:
        iter(scores)
    except TypeError:
        scores = (scores,)
    parts = []
    for text, score in zip(texts, scores):
        text = ' '.join(unicodedata.normalize('NFKC', str(text)).split())
        score = float(score)
        if math.isfinite(score) and score >= min_score and HAN.search(text):
            parts.append((text, score))
    if not parts:
        return None
    return Hit(' '.join(text for text, _ in parts), min(score for _, score in parts))


def key(hit):
    if hit is None:
        return ''
    return ''.join(c for c in hit.text if not c.isspace() and not unicodedata.category(c).startswith('P'))


def group_hits(hits, fps, duration, min_hits=2):
    """Merge equal adjacent samples; bridge one blank only if the text returns."""
    if fps <= 0 or duration <= 0 or min_hits < 1:
        raise ValueError('Invalid timing settings')
    cues = []
    i = 0
    while i < len(hits) and i / fps < duration:
        k = key(hits[i])
        if not k:
            i += 1
            continue
        j = i + 1
        seen = [hits[i]]
        while j < len(hits) and j / fps < duration:
            if key(hits[j]) == k:
                seen.append(hits[j])
                j += 1
            elif not key(hits[j]) and j + 1 < len(hits) and (j + 1) / fps < duration and key(hits[j + 1]) == k:
                j += 1  # next iteration consumes the actual hit, not the blank
            else:
                break
        if len(seen) >= min_hits:
            start = i / fps
            end = min(j / fps, duration)
            if end - start >= 0.001:
                best = max(seen, key=lambda h: h.score)
                cues.append(Cue(start, end, best.text))
        i = j
    return cues


def timestamp(seconds):
    ms = max(0, round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'


def srt_text(cues):
    return ''.join(f'{i}\n{timestamp(c.start)} --> {timestamp(c.end)}\n{c.text}\n\n' for i, c in enumerate(cues, 1))


def video_info(video):
    args = ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
            'stream=width,height,duration:stream_side_data=rotation:format=duration', '-of', 'json', str(video)]
    data = json.loads(subprocess.check_output(args, creationflags=NO_WINDOW))
    if not data.get('streams'):
        raise RuntimeError('No video stream')
    stream = data['streams'][0]
    for side in stream.get('side_data_list', []):
        if float(side.get('rotation', 0)) % 360:
            raise RuntimeError('Pilot does not support rotated video metadata; use an upright test clip')
    duration = None
    for candidate in (stream.get('duration'), data.get('format', {}).get('duration')):
        try:
            d = float(candidate)
            if math.isfinite(d) and d > 0:
                duration = d
                break
        except (ValueError, TypeError):
            pass
    if duration is None:
        raise RuntimeError('Cannot determine video duration')
    return int(stream['width']), int(stream['height']), duration


def crop_geometry(width, height, bottom, center_width=100, bottom_offset=0):
    """Even pixel geometry: bottom is band height, offset is space below it."""
    if not (10 <= bottom <= 60 and 40 <= center_width <= 100 and
            0 <= bottom_offset <= 25 and bottom + bottom_offset <= 100):
        raise ValueError('Invalid subtitle crop')
    w = int(width * center_width / 100) // 2 * 2
    h = int(height * bottom / 100) // 2 * 2
    x = (width - w) // 4 * 2
    y = int(height * (100 - bottom - bottom_offset) / 100) // 2 * 2
    if w < 2 or h < 2 or y < 0 or y + h > height:
        raise ValueError('Video dimensions too small')
    return x, y, w, h


def sampled_frames(video, width, height, duration, fps, bottom, center_width=100, bottom_offset=0, max_width=0):
    """Use FFmpeg's constant-rate sampling; yield raw BGR crops without saving frames."""
    import numpy as np
    x, y, w, h = crop_geometry(width, height, bottom, center_width, bottom_offset)
    filt = f'fps=fps={fps}:start_time=0,crop={w}:{h}:{x}:{y}'
    if max_width and w > max_width:
        scaled_w = max_width // 2 * 2
        scaled_h = max(2, round(h * scaled_w / w / 2) * 2)
        filt += f',scale={scaled_w}:{scaled_h}:flags=area'
        w, h = scaled_w, scaled_h
    filt += ',format=bgr24'
    cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-noautorotate',
           '-i', str(video), '-map', '0:v:0', '-an', '-sn', '-dn', '-t', str(duration),
           '-vf', filt, '-threads:v', '1', '-pix_fmt', 'bgr24', '-f', 'rawvideo', 'pipe:1']
    size = w * h * 3
    with tempfile.TemporaryFile() as errors:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors, creationflags=NO_WINDOW)
        try:
            while True:
                raw = proc.stdout.read(size)
                if not raw:
                    break
                if len(raw) != size:
                    raise RuntimeError('Incomplete FFmpeg frame')
                yield np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3).copy()
            if proc.wait() != 0:
                errors.seek(0)
                raise RuntimeError('FFmpeg: ' + errors.read().decode('utf-8', errors='replace')[-2000:])
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.' + path.name, suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


@dataclass
class LineCandidate:
    box: tuple
    mask: object
    image: object


def binary_box(mask, rx, ry, dilate):
    """Rectangular binary morphology with explicit neutral borders.

    Use NumPy boolean slices rather than OpenCV scalar conversion or default
    morphology parameters, which can vary across installed OpenCV releases.
    """
    import numpy as np
    h, w = mask.shape
    neutral = not dilate
    combine = np.logical_or if dilate else np.logical_and
    horizontal = np.full_like(mask, neutral, dtype=bool)
    padded = np.pad(mask, ((0, 0), (rx, rx)), constant_values=neutral)
    for j in range(2 * rx + 1):
        combine(horizontal, padded[:, j:j+w], out=horizontal)
    result = np.full_like(mask, neutral, dtype=bool)
    padded = np.pad(horizontal, ((ry, ry), (0, 0)), constant_values=neutral)
    for j in range(2 * ry + 1):
        combine(result, padded[j:j+h, :], out=result)
    return result


def component_boxes(mask):
    """Eight-connected component bounds/areas using row runs (right exclusive).

    Runs avoid per-pixel Python work and do not depend on OpenCV CCL behavior.
    """
    import numpy as np
    edges = np.diff(np.pad(mask.astype('int8'), ((0, 0), (1, 1))), axis=1)
    starts = np.argwhere(edges == 1)
    ends = np.argwhere(edges == -1)
    parents = []
    runs = []
    prev = []
    current = []
    last_y = -1
    cursor = 0

    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    for (y, x0), (_, x1) in zip(starts, ends):
        y, x0, x1 = int(y), int(x0), int(x1)
        if y != last_y:
            prev = current if y == last_y + 1 else []
            current = []
            cursor = 0
            last_y = y
        i = len(runs)
        parents.append(i)
        runs.append((x0, x1, y))
        while cursor < len(prev) and runs[prev[cursor]][1] < x0:
            cursor += 1
        k = cursor
        while k < len(prev) and runs[prev[k]][0] <= x1:
            parents[root(prev[k])] = root(i)
            k += 1
        current.append(i)

    boxes = {}
    for i, (x0, x1, y) in enumerate(runs):
        r = root(i)
        if r not in boxes:
            boxes[r] = [x0, y, x1, y+1, x1-x0]
        else:
            b = boxes[r]
            b[0] = min(b[0], x0)
            b[1] = min(b[1], y)
            b[2] = max(b[2], x1)
            b[3] = max(b[3], y+1)
            b[4] += x1-x0
    return [(x, y, right-x, bottom-y, area)
            for x, y, right, bottom, area in boxes.values()]


def line_candidate(frame):
    """Conservative white-text/dark-outline heuristic for centered single-line subtitles.

    The mask is for change detection, not the OCR input. Ambiguous geometry falls
    back to the full detector. Never infer text from the mask alone.
    """
    import numpy as np
    if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8:
        return None
    h, w = frame.shape[:2]
    if h < 10 or w < 10:
        return None
    b, g, r = (frame[:, :, i].astype(np.uint16) for i in range(3))
    gray = (29*b + 150*g + 77*r + 128) >> 8
    bright = (b >= 200) & (g >= 200) & (r >= 200)
    radius = max(1, round(h * .03))
    dark = binary_box(gray < 80, radius, radius, True)
    mask = bright & dark
    rx, ry = max(1, round(h * .09)), max(1, round(h * .02))
    merged = binary_box(binary_box(mask, rx, ry, True), rx, ry, False)
    choices = []
    for x, y, bw, bh, area in component_boxes(merged):
        if not (max(10, h * .13) <= bh <= h * .76 and bw >= 1.3 * bh and
                area >= bw * bh * .12 and abs(x + bw / 2 - w / 2) <= w * .13 and
                h * .10 <= y + bh / 2 <= h * .90):
            continue
        choices.append((x, y, bw, bh))
    if len(choices) != 1:
        return None
    x, y, bw, bh = choices[0]
    # Reject a text line touching the crop edges; padding would be incomplete.
    if x < 2 or y < 2 or x + bw > w - 2 or y + bh > h - 2:
        return None
    px, py = max(3, round(bh * .18)), max(3, round(bh * .14))
    x0, y0, x1, y1 = max(0, x - px), max(0, y - py), min(w, x + bw + px), min(h, y + bh + py)
    signature = np.zeros_like(mask)
    signature[y:y+bh, x:x+bw] = mask[y:y+bh, x:x+bw]
    return LineCandidate((x, y, bw, bh), signature, frame[y0:y1, x0:x1].copy())


def same_line(old, new):
    """Compare to the last OCR anchor, not a chain of slightly different frames.

    Require strong overlap globally AND locally to avoid hiding a changed word
    inside an otherwise identical long subtitle.
    """
    import numpy as np
    if old is None or new is None or old.mask.shape != new.mask.shape:
        return False
    if any(abs(a - b) > 2 for a, b in zip(old.box, new.box)):
        return False
    a, b = old.mask.astype(bool), new.mask.astype(bool)
    union = a | b
    diff = a ^ b
    n = int(union.sum())
    if n == 0 or int(diff.sum()) / n > .06:
        return False
    x, y, w, h = old.box
    step = max(8, h // 2)
    for start in range(max(0, x - 2), min(a.shape[1], x + w + 2), step):
        region = (slice(None), slice(start, start + step))
        total = int(union[region].sum())
        changes = int(diff[region].sum())
        if changes > max(3, total * .15):
            return False
    return True


class FastScanner:
    def __init__(self, ocr, fps, min_score, refresh_seconds=2, fast=True):
        self.ocr = ocr
        self.min_score = min_score
        self.refresh_frames = max(1, round(fps * refresh_seconds))
        self.fast = fast
        self.anchor = None
        self.anchor_frame = None
        self.anchor_hit = None
        self.anchor_index = -1
        self.stats = {'calls': 0, 'rec_only': 0, 'full_ocr': 0, 'reused': 0}

    def scan(self, frame, index):
        import numpy as np
        candidate = line_candidate(frame) if self.fast else None
        if self.fast and self.anchor_index >= 0 and index - self.anchor_index < self.refresh_frames:
            identical = np.array_equal(frame, self.anchor_frame)
            stable_text = self.anchor_hit is not None and same_line(self.anchor, candidate)
            if identical or stable_text:
                self.stats['reused'] += 1
                return self.anchor_hit
        hit = None
        accepted_line = None
        if candidate is not None:
            self.stats['calls'] += 1
            self.stats['rec_only'] += 1
            result = self.ocr(candidate.image, use_det=False, use_cls=False, use_rec=True)
            # Prefer a single high-confidence line. Full detection handles other cases.
            texts = getattr(result, 'txts', None)
            if texts is not None and (isinstance(texts,str) or len(texts) == 1):
                hit = read_hit(result, max(.90, self.min_score))
                if hit is not None:
                    accepted_line = candidate
        if hit is None:
            self.stats['calls'] += 1
            self.stats['full_ocr'] += 1
            hit = read_hit(self.ocr(frame, use_det=True, use_cls=False, use_rec=True), self.min_score)
        self.anchor, self.anchor_frame, self.anchor_hit, self.anchor_index = accepted_line, frame.copy(), hit, index
        return hit


def checkpoint_path(output):
    return output.with_name(output.name + '.ocr-checkpoint.json')


def save_checkpoint(path, identity, hits, stats):
    atomic_write(path, json.dumps({'version': 1, 'identity': identity,
                                  'hits': [asdict(h) if h is not None else None for h in hits],
                                  'stats': stats}, ensure_ascii=False))


def load_checkpoint(path, identity, max_samples):
    empty = {'calls': 0, 'rec_only': 0, 'full_ocr': 0, 'reused': 0}
    if not path.exists():
        return [], empty
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if data['version'] != 1 or data['identity'] != identity:
            raise ValueError('Video or OCR settings changed')
        raw = data['hits']
        if not isinstance(raw, list) or len(raw) > max_samples:
            raise ValueError('Invalid sample count')
        hits = []
        for h in raw:
            if h is None:
                hits.append(None)
            elif (isinstance(h['text'], str) and HAN.search(h['text']) and
                  math.isfinite(h['score']) and 0 <= h['score'] <= 1):
                hits.append(Hit(h['text'], h['score']))
            else:
                raise ValueError('Invalid OCR sample')
        stats = data['stats']
        if (not isinstance(stats, dict) or set(stats) != set(empty) or any(type(n) is not int or n < 0 for n in stats.values()) or
                stats['calls'] != stats['rec_only'] + stats['full_ocr']):
            raise ValueError('Invalid OCR statistics')
        return hits, stats
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise RuntimeError(f'Cannot resume checkpoint: {exc}. Use the original settings, a new output, or --restart.') from exc


def scan_frames(frames, scanner, hits, cp, identity, fps, duration, stop_file=None):
    """Replay cheap decoded frames on resume; only new samples call OCR."""
    saved = len(hits)
    started = last = last_save = time.monotonic()
    scanned = 0
    try:
        for index, frame in enumerate(frames):
            scanned = index + 1
            if stop_file is not None and stop_file.exists():
                raise KeyboardInterrupt()
            if index < saved:
                continue
            hits.append(scanner.scan(frame, index))
            now = time.monotonic()
            if len(hits) % 100 == 0 or now - last_save >= 10:
                save_checkpoint(cp, identity, hits, scanner.stats)
                last_save = now
            if len(hits) == saved + 1 or now - last >= 5:
                t = min(len(hits) / fps, duration)
                rate = (len(hits) - saved) / max(.001, now - started)
                remaining = max(0, math.ceil(duration * fps) - len(hits)) / max(.001, rate)
                print(f'{t / duration:.0%} | {t:.2f}/{duration:.2f}s | {len(hits)} samples | '
                      f'OCR calls {scanner.stats["calls"]} | reused {scanner.stats["reused"]} | '
                      f'{rate:.2f} samples/s | ETA {remaining / 60:.1f} min (estimate)', flush=True)
                last = now
        if scanned < saved:
            raise RuntimeError('Decoded video shorter than saved checkpoint')
    finally:
        # Preserve completed samples on cancellation or unexpected model error.
        if hits:
            save_checkpoint(cp, identity, hits, scanner.stats)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('video', type=Path, help='Local video')
    p.add_argument('--output', type=Path, required=True, help='Output Chinese SRT (UTF-8)')
    p.add_argument('--seconds', type=int, default=90, help='Seconds from start; 0 scans the entire video')
    p.add_argument('--fps', type=int, choices=(2, 3, 4, 5, 6), default=4)
    p.add_argument('--profile', choices=('fast', 'full'), default='fast', help='Fast centered white single-line subtitles or full detector')
    p.add_argument('--bottom', type=int, help='Crop height percent (fast 14, full 25)')
    p.add_argument('--bottom-offset', type=int, help='Space below crop in percent (fast 2, full 0)')
    p.add_argument('--center-width', type=int, help='Centered crop width percent (fast 80, full 100)')
    p.add_argument('--max-width', type=int, help='Resize crop width limit (fast 1024, full 0 = no resize)')
    p.add_argument('--threads', type=int, default=4, help='ONNX CPU intra-op threads')
    p.add_argument('--refresh-seconds', type=float, default=2, help='Force OCR again after this interval in fast mode')
    p.add_argument('--min-score', type=float, default=0.75)
    p.add_argument('--min-hits', type=int, choices=(1, 2, 3), default=2)
    p.add_argument('--device', choices=('cpu','cuda'), default='cpu')
    p.add_argument('--allow-empty', action='store_true', help='Write empty SRT when no text is detected (hybrid mode)')
    p.add_argument('--stop-file', type=Path, help=argparse.SUPPRESS)
    p.add_argument('--overwrite', action='store_true', help='Allow replacing the specified SRT')
    p.add_argument('--restart', action='store_true', help='Discard only this output checkpoint and start again')
    a = p.parse_args()
    video, output = a.video.resolve(), a.output.resolve()
    if not video.is_file():
        p.error('Video does not exist')
    if output == video or output.suffix.lower() != '.srt':
        p.error('Choose a separate .srt output')
    if output.exists() and not a.overwrite:
        p.error('SRT already exists; choose a new filename or use --overwrite')
    fast = a.profile == 'fast'
    bottom = a.bottom if a.bottom is not None else (14 if fast else 25)
    offset = a.bottom_offset if a.bottom_offset is not None else (2 if fast else 0)
    center = a.center_width if a.center_width is not None else (80 if fast else 100)
    max_width = a.max_width if a.max_width is not None else (1024 if fast else 0)
    if not (a.seconds >= 0 and 0 <= a.min_score <= 1 and 1 <= a.threads <= 16 and
            .5 <= a.refresh_seconds <= 5 and (max_width == 0 or 320 <= max_width <= 4096)):
        p.error('Invalid pilot length, confidence, threads, refresh or resize')
    width, height, duration = video_info(video)
    if a.seconds: duration = min(duration, a.seconds)
    crop = crop_geometry(width, height, bottom, center, offset)
    stat = video.stat()
    identity = {'algorithm': 'portable-mask-v2', 'video': str(video), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns,
                'duration': duration, 'fps': a.fps, 'profile': a.profile, 'crop': list(crop),
                'max_width': max_width, 'threads': a.threads, 'refresh': a.refresh_seconds,
                'min_score': a.min_score, 'min_hits': a.min_hits}
    if a.device=='cuda': identity['device']='cuda'
    cp = checkpoint_path(output)
    if a.restart:
        cp.unlink(missing_ok=True)
    hits, stats = load_checkpoint(cp, identity, math.ceil(duration * a.fps) + 1)
    print(f'OCR pilot: {duration:.2f}s, {a.fps} fps, profile={a.profile}, crop={crop}, threads={a.threads}', flush=True)
    if hits:
        print(f'Resuming {len(hits)} saved samples ({len(hits) / a.fps:.2f}s).', flush=True)
    print(f'Loading RapidOCR ({a.device})...', flush=True)
    try:
        from ocr_runtime import build_ocr
        ocr=build_ocr(a.threads,a.device)
    except ImportError as exc:
        raise RuntimeError('Install OCR packages: requirements-ocr.txt or setup_ocr_gpu.bat') from exc
    scanner = FastScanner(ocr, a.fps, a.min_score, a.refresh_seconds, fast)
    scanner.stats.update(stats)
    print('Scanning frames...', flush=True)
    start = time.monotonic()
    with closing(sampled_frames(video, width, height, duration, a.fps, bottom, center, offset, max_width)) as frames:
        scan_frames(frames, scanner, hits, cp, identity, a.fps, duration, a.stop_file)
    if len(hits)<max(1,math.floor(duration*a.fps)-1): raise RuntimeError("Decoded video ended early; checkpoint retained")
    cues = group_hits(hits, a.fps, duration, a.min_hits)
    if not cues and not a.allow_empty:
        raise RuntimeError('No stable Chinese subtitles found; try full profile or --min-hits 1 with a new output')
    atomic_write(output, srt_text(cues))
    cp.unlink(missing_ok=True)
    print(f'100% | {len(hits)} samples, {len(cues)} cues | {time.monotonic() - start:.1f}s in this run', flush=True)
    print(f'OCR calls: {scanner.stats["calls"]} (recognition-only {scanner.stats["rec_only"]}, '
          f'full {scanner.stats["full_ocr"]}); reused samples: {scanner.stats["reused"]}', flush=True)
    print('SRT:', output, flush=True)
    print('Review subtitles and timing; fast mode can miss text or short changes.', flush=True)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit('Cancelled; completed samples saved to checkpoint when available. No final SRT written.')
    except Exception as exc:
        raise SystemExit(f'OCR pilot FAILED: {exc}')
