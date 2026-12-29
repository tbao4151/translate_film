"""Review-only cleanup commands and a cancellable scan for one local video."""
from __future__ import annotations

import re
import subprocess
import threading
import time
from collections.abc import Mapping
from dataclasses import asdict, replace
from pathlib import Path
from uuid import uuid4

import engine
from video_cleanup_plan import Item, Plan, PlanStore, Rect, approved_cuts


PAGE_SIZE = 50
SAMPLE_MS = 1000
PNG = b'\x89PNG\r\n\x1a\n'
KINDS = ('logo', 'text', 'ad', 'map', 'content')
ACTIONS = ('blur', 'cover', 'cut', 'logo', 'overlay')
_PROJECT_BUSY = 'Dự án đang được xử lý ở cửa sổ khác.'
_UNSAVED_BATCH = 'Có lô đề xuất chưa lưu vì không thể ghi kế hoạch. Các lô đã lưu vẫn còn; hãy thử quét lại.'


class CleanupNotFound(LookupError):
    pass


def evidence_times(item: Item, duration_ms: int) -> tuple[int, int, int]:
    return (max(0, item.evidence_ms - SAMPLE_MS), item.evidence_ms,
            min(duration_ms - 1, item.evidence_ms + SAMPLE_MS))


class CleanupSession:
    def __init__(self, store: PlanStore, video: Path, previous: Mapping[str, PlanStore] | None = None):
        self.store = store
        self.video = Path(video).resolve(strict=True)
        self.previous = dict(previous or {})
        # PlanStore takes a nonblocking OS lock. Serialize this review's short
        # I/O with its subtitle writes while keeping the video stream independent.
        self.io_lock = threading.RLock()
        self._scan_lock = threading.Lock()
        self._geometry_lock = threading.Lock()
        self._geometry_ok = False
        self._stop = threading.Event()
        self._worker = None
        self._closed = False
        self._progress = 0
        self._scan_status = 'idle'
        self._warnings = []
        self._evidence_slot = threading.Lock()

    def _check_open(self):
        if self._closed:
            raise ValueError('Phiên làm sạch đã đóng.')

    def _check_geometry(self):
        from video_cleanup_scan import check_cleanup_geometry
        with self._geometry_lock:
            if not self._geometry_ok:
                check_cleanup_geometry(self.video)
                self._geometry_ok = True

    @staticmethod
    def _page(page):
        if type(page) is not int or page < 0:
            raise ValueError('Trang làm sạch không hợp lệ.')
        return page

    def _snapshot(self, plan: Plan, page: int) -> dict:
        counts = dict(pending=0, approved=0, skipped=0)
        for item in plan.items:
            counts[item.status] += 1
        start = page * PAGE_SIZE
        rows = [{**asdict(item), 'samples': evidence_times(item, plan.duration_ms)}
                for item in plan.items[start:start + PAGE_SIZE]]
        with self._scan_lock:
            scan = dict(running=self._scan_status in ('running', 'stopping'), status=self._scan_status,
                        progress=self._progress, warnings=list(self._warnings))
        return dict(page=page, revision=plan.revision, items=rows, total=len(plan.items),
                    duration_ms=plan.duration_ms, logo=plan.logo, map_sample=plan.map_sample,
                    images=[asdict(image) for image in plan.images],
                    previous=self._previous_plans(plan) if plan.revision == 0 else [], scan=scan,
                    summary={**counts, 'cut_ms': sum(b - a for a, b in approved_cuts(plan))})

    def _previous_plans(self, current):
        choices = []
        for label, store in self.previous.items():
            try:
                prior = store.load(verify_assets=False)
            except (OSError, ValueError, RuntimeError):
                continue
            if prior.source_id != current.source_id or prior.duration_ms != current.duration_ms:
                continue
            count = sum(item.status == 'approved' for item in prior.items)
            if count:
                choices.append(dict(label=label, revision=prior.revision, approved=count,
                                    cut_ms=sum(b - a for a, b in approved_cuts(prior))))
        return choices

    def state(self, page: int = 0) -> dict:
        self._page(page)
        with self.io_lock:
            return self._snapshot(self.store.load(), page)

    @staticmethod
    def _item(plan, body, old=None):
        kind = body.get('kind', old.kind if old else 'content')
        start, end = body['start_ms'], body['end_ms']
        if kind not in KINDS or type(start) is not int or type(end) is not int or not 0 <= start < end <= plan.duration_ms:
            raise ValueError('Chọn loại mục và mốc đầu/cuối trong phạm vi video.')
        at = body.get('evidence_ms', old.evidence_ms if old else start)
        if type(at) is not int:
            raise ValueError('Mốc bằng chứng phải tính theo mili giây.')
        at = min(max(at, start), end - 1)
        box = body.get('rect', asdict(old.rect) if old and old.rect else None)
        if box is not None and (not isinstance(box, dict) or set(box) != {'x', 'y', 'w', 'h'}):
            raise ValueError('Vùng phải có đủ tọa độ x, y, rộng và cao.')
        rect = Rect(**box) if box else None
        positions = ()
        if old and kind == old.kind and rect == old.rect:
            for position in old.positions:
                if position.at_ms <= start:
                    rect = position.rect
                elif position.at_ms < end:
                    positions += (position,)
        return Item(old.id if old else uuid4().hex, kind, start, end,
                    old.reason if old else 'Đánh dấu thủ công', at, rect,
                    positions=positions, image_id=old.image_id if old else None)

    @staticmethod
    def _revise(plan: Plan, op: str, body: dict, media=None) -> Plan:
        if op in ('add', 'add_image', 'add_cut'):
            if op == 'add_cut':
                item = CleanupSession._item(plan, {**body, 'kind': 'content', 'rect': None})
                item = replace(item, reason='Cắt khoảng thủ công', status='approved', action='cut')
                updated = replace(plan, items=plan.items + (item,))
                from video_cleanup_render import validate_direct_cut
                validate_direct_cut(updated, media, item)
                return updated
            item = CleanupSession._item(plan, body)
            if op == 'add_image':
                image_id = body['image_id']
                if not isinstance(image_id, str) or not any(image.id == image_id for image in plan.images):
                    raise ValueError('Hãy chọn một ảnh trong thư viện của bản dịch.')
                item = replace(item, kind='content', reason='Chèn ảnh riêng', status='approved',
                               action='overlay', image_id=image_id)
            return replace(plan, items=plan.items + (item,))
        editing = op in ('edit', 'edit_visual')
        ids = [body['id']] if editing else body['ids']
        if (not isinstance(ids, list) or not 0 < len(ids) <= PAGE_SIZE
                or any(not isinstance(i, str) for i in ids) or len(set(ids)) != len(ids)):
            raise ValueError('Hãy chọn các mục khác nhau trên một trang.')
        selected = set(ids)
        matched = [i for i in plan.items if i.id in selected]
        if len(matched) != len(selected):
            raise ValueError('Không tìm thấy tất cả mục đã chọn. Hãy tải lại.')
        if op == 'edit_visual':
            if any(i.status != 'approved' or i.action not in ('blur', 'cover', 'logo', 'overlay') for i in matched):
                raise ValueError('Chỉ chỉnh trực tiếp hiệu ứng hình đã duyệt, không chỉnh đoạn cắt.')
        else:
            required = ('approved', 'skipped') if op == 'reopen' else ('pending',)
            if any(i.status not in required for i in matched):
                raise ValueError('Đưa mục về chờ duyệt trước khi chỉnh hoặc duyệt lại.')
        action = body.get('action') if op == 'approve' else None
        if op == 'approve':
            if action not in ACTIONS:
                raise ValueError('Hành động làm sạch không hợp lệ.')
            if action != 'cut' and any(i.rect is None for i in matched):
                raise ValueError('Hãy vẽ vùng trên khung hình trước khi duyệt.')
            if action in ('logo', 'overlay') and not plan.logo:
                raise ValueError('Hãy tải lên ảnh logo trước khi duyệt.')
        updates = {}
        for item in matched:
            if editing:
                if op == 'edit_visual':
                    edited = CleanupSession._item(plan, {**body, 'kind': item.kind}, item)
                    if edited.rect is None:
                        raise ValueError('Hiệu ứng hình đã duyệt cần một vùng trên khung hình.')
                    updates[item.id] = replace(edited, status=item.status, action=item.action)
                else:
                    updates[item.id] = CleanupSession._item(plan, body, item)
            else:
                status = {'approve': 'approved', 'skip': 'skipped', 'reopen': 'pending'}[op]
                updates[item.id] = replace(item, status=status, action=action, image_id=None)
        return replace(plan, items=tuple(updates.get(item.id, item) for item in plan.items))

    def command(self, body: dict) -> dict:
        op, revision = body['op'], body['revision']
        page = self._page(body.get('page', 0))
        if op not in ('scan_start', 'scan_stop', 'add', 'add_image', 'add_cut', 'edit', 'edit_visual', 'approve', 'skip', 'reopen', 'import'):
            raise ValueError('Lệnh làm sạch không hợp lệ.')
        self._check_open()
        if op in ('add', 'add_image', 'add_cut', 'edit', 'edit_visual', 'approve', 'import'):
            self._check_geometry()
        media = None
        if op == 'add_cut':
            from video_cleanup_render import probe_cleanup_media
            media = probe_cleanup_media(self.video, engine.Job(log=lambda _: None))
        with self.io_lock:
            self._check_open()
            if op in ('scan_start', 'scan_stop'):
                plan = self.store.load()
                if type(revision) is not int or revision != plan.revision:
                    raise RuntimeError('Kế hoạch làm sạch đã thay đổi. Hãy tải lại trước khi lưu.')
                if op == 'scan_start':
                    self._start_scan(plan, body)
                else:
                    self._stop_scan()
            elif op == 'import':
                prior = body['previous']
                if not isinstance(prior, str) or prior not in self.previous:
                    raise ValueError('Hãy chọn một bản dịch có trong danh sách dự án.')
                plan = self.store.import_approved(self.previous[prior], revision, body['previous_revision'])
            else:
                plan = self.store.update(revision, lambda p: self._revise(p, op, body, media))
                if op in ('add', 'add_image', 'add_cut'):
                    page = (len(plan.items) - 1) // PAGE_SIZE
            return self._snapshot(plan, page)

    def upload(self, kind: str, data: bytes, expected: int, page: int = 0, *, label: str | None = None) -> dict:
        self._page(page)
        with self.io_lock:
            self._check_open()
            return self._snapshot(self.store.save_asset(kind, data, expected, label=label), page)

    def image(self, asset_id: str) -> bytes:
        if not re.fullmatch(r'[0-9a-f]{32}', asset_id):
            raise CleanupNotFound('Không tìm thấy ảnh dự án.')
        try:
            with self.io_lock, self.store.asset(asset_id).open('rb') as image:
                data = image.read(18 * 1024 * 1024 + 1)
        except (OSError, ValueError):
            raise CleanupNotFound('Không tìm thấy ảnh dự án.') from None
        if len(data) > 18 * 1024 * 1024 or not data.startswith(PNG):
            raise CleanupNotFound('Không tìm thấy ảnh dự án.')
        return data

    def evidence(self, at_ms: int) -> bytes:
        with self.io_lock:
            self._check_open()
            plan = self.store.load()
        if type(at_ms) is not int or not any(at_ms in evidence_times(i, plan.duration_ms) for i in plan.items):
            raise CleanupNotFound('Chỉ xem khung bằng chứng của mục làm sạch hiện có.')
        if not self._evidence_slot.acquire(blocking=False):
            raise RuntimeError('Đang lấy khung bằng chứng. Vui lòng thử lại.')
        try:
            self._check_geometry()
            # Near EOF an accurate seek can fall after the final frame's PTS.
            # Only in that case, retry within one scanner sample of the target.
            for at in dict.fromkeys((at_ms, max(0, at_ms - SAMPLE_MS))):
                result = subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                    '-protocol_whitelist', 'file,pipe', '-ss', f'{at / 1000:.3f}', '-i', str(self.video),
                    '-map', '0:v:0', '-an', '-sn', '-frames:v', '1',
                    '-vf', 'scale=640:640:force_original_aspect_ratio=decrease', '-threads', '1',
                    '-c:v', 'png', '-f', 'image2pipe', 'pipe:1'], stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, timeout=6, creationflags=engine.NO_WINDOW, check=True)
                if result.stdout.startswith(PNG):
                    return result.stdout
            raise ValueError('Không có khung hình gần mốc này. Hãy thử mẫu trước đó.')
        except (OSError, subprocess.SubprocessError):
            raise RuntimeError('Không lấy được khung bằng chứng. Hãy kiểm tra FFmpeg và video nguồn.') from None
        finally:
            self._evidence_slot.release()

    def _start_scan(self, plan: Plan, body: dict):
        start, end = body.get('start_ms', 0), body.get('end_ms', plan.duration_ms)
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= plan.duration_ms:
            raise ValueError('Khoảng quét phải nằm trong video.')
        reference = self.store.asset(plan.map_sample) if plan.map_sample else None
        with self._scan_lock:
            self._check_open()
            if self._worker is not None and self._worker.is_alive():
                raise RuntimeError('Đang có lượt quét, hãy dừng hoặc chờ lượt hiện tại.')
            self._stop.clear()
            self._progress = 0
            self._warnings.clear()
            self._scan_status = 'running'
            self._worker = threading.Thread(target=self._scan, args=(start, end, reference),
                                            name='video-cleanup-scan', daemon=True)
            self._worker.start()

    def _stop_scan(self):
        with self._scan_lock:
            self._stop.set()
            if self._scan_status == 'running':
                self._scan_status = 'stopping'

    def _scan(self, start, end, reference):
        def warn(message):
            with self._scan_lock:
                if message not in self._warnings and len(self._warnings) < 8:
                    self._warnings.append(message)

        def progress(value, _):
            with self._scan_lock:
                self._progress = max(0, min(100, round(value)))

        def merge(items):
            deadline = time.monotonic() + 2
            while True:
                try:
                    with self.io_lock:
                        self.store.merge_pending(items)
                    return
                except RuntimeError as exc:
                    # PlanStore shares the nonblocking desktop project lock.
                    remaining = deadline - time.monotonic()
                    if (type(exc) is RuntimeError and str(exc) == _PROJECT_BUSY and isinstance(exc.__cause__, OSError)
                            and remaining > 0 and not self._stop.wait(min(.05, remaining))):
                        continue
                    warn(_UNSAVED_BATCH)
                    raise
                except Exception:
                    warn(_UNSAVED_BATCH)
                    raise

        def detector_warning(message):
            # Detector failures can contain absolute model/cache paths.
            if 'chữ OCR' in message:
                warn('Không thể quét đầy đủ chữ OCR. Hãy kiểm tra RapidOCR CPU và mô hình cục bộ.')
            elif 'mã QR' in message:
                warn('Không thể quét đầy đủ mã QR. Hãy kiểm tra bộ đọc QR OpenCV.')
            else:
                warn('Một bước dò không hoàn tất. Hãy xem và bổ sung mục thủ công.')

        status = 'done'
        try:
            from video_cleanup_scan import ScanOptions, capabilities, scan
            features = capabilities(reference)
            if not features.ocr:
                warn('Không có RapidOCR: lượt này không dò chữ hoặc tín hiệu quảng cáo từ chữ.')
            if not features.qr:
                warn('Không có bộ đọc QR: lượt này không dò dấu hiệu QR.')
            if not features.map_sample:
                warn('Chưa có ảnh mẫu toàn khung: lượt này không dò khung bản đồ gần trùng.')
            scan(self.video, ScanOptions(start, end, SAMPLE_MS), map_sample=reference,
                 job=engine.Job(detector_warning, progress, self._stop), on_batch=merge)
        except engine.Cancelled:
            status = 'stopped'
        except Exception:
            status = 'error'
            warn('Không hoàn tất quét. Kiểm tra FFmpeg và video pixel vuông, không xoay metadata. Các mục đã lưu vẫn được giữ.')
        finally:
            with self._scan_lock:
                if status == 'done':
                    self._progress = 100
                self._scan_status = status

    def close(self) -> None:
        with self._scan_lock:
            if self._closed:
                return
            self._closed = True
            self._stop.set()
            worker = self._worker
        if worker is not None:
            worker.join(timeout=3)
