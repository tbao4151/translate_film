"""Revision-local cleanup decisions and source-to-output timeline mapping."""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
from typing import ContextManager
from uuid import uuid4
import zlib

import engine

_VERSION = 2
_KINDS = ('logo', 'text', 'ad', 'map', 'content')
_STATUSES = ('pending', 'approved', 'skipped')
_ACTIONS = ('blur', 'cover', 'cut', 'logo', 'overlay')
_LOGO_ACTIONS = ('logo', 'overlay')
_SHARED_ASSETS = ('logo', 'map_sample')
MAX_IMAGES = 24
_ASSET_ID = re.compile(r'[0-9a-f]{32}')
_MAX_UPLOAD = 4 * 1024 * 1024
_MAX_EDGE = 2048
_MAX_NORMALIZED = _MAX_EDGE ** 2 * 4 + 1024 * 1024
_PNG = b'\x89PNG\r\n\x1a\n'
_DUPLICATE_IOU = .7
MAX_TEXT_POSITIONS = 240


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float


@dataclass(frozen=True)
class TimedRect:
    at_ms: int
    rect: Rect


@dataclass(frozen=True)
class Item:
    id: str
    kind: str
    start_ms: int
    end_ms: int
    reason: str
    evidence_ms: int
    rect: Rect | None
    status: str = 'pending'
    action: str | None = None
    positions: tuple[TimedRect, ...] = ()
    image_id: str | None = None


@dataclass(frozen=True)
class ImageAsset:
    id: str
    label: str


@dataclass(frozen=True)
class Plan:
    source_id: tuple[str, int, int]
    duration_ms: int
    revision: int
    items: tuple[Item, ...]
    logo: str | None
    map_sample: str | None
    images: tuple[ImageAsset, ...] = ()

    def asset_ids(self) -> tuple[str, ...]:
        return tuple(key for key in (self.logo, self.map_sample) if key is not None) + tuple(
            image.id for image in self.images)


def _merged_ranges(ranges: Iterable[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def approved_cuts(plan: Plan) -> tuple[tuple[int, int], ...]:
    return _merged_ranges((i.start_ms, i.end_ms) for i in plan.items
                          if i.status == 'approved' and i.action == 'cut')


def kept_ranges(duration_ms: int, cuts: Sequence[tuple[int, int]]) -> tuple[tuple[int, int, int], ...]:
    if type(duration_ms) is not int or duration_ms <= 0:
        raise ValueError('Thời lượng video không hợp lệ.')
    for start, end in cuts:
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= duration_ms:
            raise ValueError('Khoảng cắt nằm ngoài video hoặc không hợp lệ.')
    kept = []
    cursor = output = 0
    for start, end in _merged_ranges(cuts):
        if cursor < start:
            kept.append((cursor, start, output))
            output += start - cursor
        cursor = end
    if cursor < duration_ms:
        kept.append((cursor, duration_ms, output))
    return tuple(kept)


def remap_cues(cues: Sequence[engine.Cue], kept: Sequence[tuple[int, int, int]]) -> tuple[list[engine.Cue], list[int]]:
    mapped, partial = [], []
    ends = [end for _, end, _ in kept]
    for number, cue in enumerate(cues, 1):
        start, end = round(cue.start * 1000), round(cue.end * 1000)
        first = bisect_right(ends, start)
        out_start = out_end = None
        retained = 0
        for index in range(first, len(kept)):
            left, right, offset = kept[index]
            if left >= end:
                break
            clip_start, clip_end = max(left, start), min(right, end)
            if clip_start < clip_end:
                if out_start is None:
                    out_start = offset + clip_start - left
                out_end = offset + clip_end - left
                retained += clip_end - clip_start
        if retained:
            # Removed portions create no gap in the output timeline.
            mapped.append(engine.Cue(out_start / 1000, out_end / 1000, cue.text))
            if retained < end - start:
                partial.append(number)
    return mapped, partial


def _validate_rect(rect: Rect) -> None:
    if (not isinstance(rect, Rect)
            or any(type(n) not in (int, float) or not 0 <= n <= 1 for n in (rect.x, rect.y, rect.w, rect.h))
            or rect.w <= 0 or rect.h <= 0 or rect.x + rect.w > 1 or rect.y + rect.h > 1):
        raise ValueError('Vùng làm sạch phải nằm trong khung hình và có diện tích dương.')


def _validate_item(item: Item, duration: int) -> None:
    if (not isinstance(item, Item) or not isinstance(item.id, str) or not item.id.strip()
            or item.kind not in _KINDS or item.status not in _STATUSES or not isinstance(item.reason, str)):
        raise ValueError('Mục làm sạch không hợp lệ.')
    if (any(type(t) is not int for t in (item.start_ms, item.end_ms, item.evidence_ms))
            or not 0 <= item.start_ms < item.end_ms <= duration or not 0 <= item.evidence_ms < duration):
        raise ValueError('Mốc thời gian của mục làm sạch không hợp lệ.')
    if not isinstance(item.positions, tuple) or len(item.positions) > MAX_TEXT_POSITIONS:
        raise ValueError('Danh sách mốc vùng làm mờ không hợp lệ.')
    previous = item.start_ms
    for position in item.positions:
        if (item.kind != 'text' or item.rect is None or not isinstance(position, TimedRect)
                or type(position.at_ms) is not int or not previous < position.at_ms < item.end_ms
                or position.rect is None):
            raise ValueError('Mốc vùng làm mờ không hợp lệ.')
        _validate_rect(position.rect)
        previous = position.at_ms
    if item.rect is not None:
        _validate_rect(item.rect)
    if item.status == 'approved':
        if item.action not in _ACTIONS or (item.action != 'cut' and item.rect is None):
            raise ValueError('Mục đã duyệt cần hành động và vùng hợp lệ.')
    elif item.action is not None:
        raise ValueError('Chỉ mục đã duyệt mới có hành động.')


def _image_label(label: str) -> str:
    if (not isinstance(label, str) or not 1 <= len(label) <= 120 or not label.isprintable()
            or not label.strip() or '/' in label or '\\' in label):
        raise ValueError('Tên ảnh phải có 1–120 ký tự hiển thị và không chứa đường dẫn.')
    return label.strip()


def _validate_plan(plan: Plan) -> None:
    if (type(plan.revision) is not int or plan.revision < 0 or not isinstance(plan.items, tuple)
            or type(plan.duration_ms) is not int or plan.duration_ms <= 0):
        raise ValueError('Định dạng kế hoạch làm sạch không hợp lệ.')
    for asset_id in (plan.logo, plan.map_sample):
        if asset_id is not None and (not isinstance(asset_id, str) or not _ASSET_ID.fullmatch(asset_id)):
            raise ValueError('ID ảnh làm sạch không hợp lệ.')
    if not isinstance(plan.images, tuple) or len(plan.images) > MAX_IMAGES:
        raise ValueError(f'Thư viện hỗ trợ tối đa {MAX_IMAGES} ảnh mỗi bản dịch.')
    image_ids = set()
    for image in plan.images:
        if not isinstance(image, ImageAsset) or not isinstance(image.id, str) or not _ASSET_ID.fullmatch(image.id):
            raise ValueError('ID ảnh trong thư viện không hợp lệ.')
        _image_label(image.label)
        image_ids.add(image.id)
    asset_ids = plan.asset_ids()
    if len(set(asset_ids)) != len(asset_ids):
        raise ValueError('Mỗi ảnh trong dự án phải có ID riêng.')
    seen = set()
    for item in plan.items:
        _validate_item(item, plan.duration_ms)
        if item.id in seen:
            raise ValueError('Trùng ID mục làm sạch.')
        seen.add(item.id)
        if item.image_id is not None:
            if (not isinstance(item.image_id, str) or item.image_id not in image_ids
                    or item.action != 'overlay'):
                raise ValueError('Ảnh chèn phải thuộc thư viện của bản dịch.')
        elif item.action in _LOGO_ACTIONS and plan.logo is None:
            raise ValueError('Hành động logo cần ảnh logo của dự án.')
    if approved_cuts(plan) == ((0, plan.duration_ms),):
        raise ValueError('Không thể cắt toàn bộ video.')


def _same_candidate(a: Item, b: Item) -> bool:
    # A newly tracked suggestion must not be hidden by an older fixed box.
    if a.positions and not b.positions:
        return False
    intersection = min(a.end_ms, b.end_ms) - max(a.start_ms, b.start_ms)
    if intersection < _DUPLICATE_IOU * (max(a.end_ms, b.end_ms) - min(a.start_ms, b.start_ms)):
        return False
    if a.rect is None or b.rect is None:
        return a.rect is b.rect
    x, y = a.rect, b.rect
    width = max(0, min(x.x + x.w, y.x + y.w) - max(x.x, y.x))
    height = max(0, min(x.y + x.h, y.y + y.h) - max(x.y, y.y))
    area = width * height
    return area >= _DUPLICATE_IOU * (x.w * x.h + y.w * y.h - area)


def _png_size(data: bytes) -> tuple[int, int]:
    if len(data) < 33 or not data.startswith(_PNG + b'\x00\x00\x00\rIHDR'):
        raise ValueError('Ảnh PNG không có tiêu đề hợp lệ.')
    return struct.unpack_from('>II', data, 16)


def _validate_normalized_png(data: bytes) -> None:
    """Verify the complete, non-interlaced RGBA PNG emitted by normalization."""
    error = 'Ảnh nguồn nhập không hợp lệ.'
    width, height = _png_size(data)
    if (len(data) > _MAX_NORMALIZED or not (0 < width <= _MAX_EDGE and 0 < height <= _MAX_EDGE)
            or data[24:29] != b'\x08\x06\x00\x00\x00'):
        raise ValueError(error)

    view = memoryview(data)
    offset = 8
    compressed = bytearray()
    data_ended = False
    while offset + 12 <= len(data):
        size, name = struct.unpack_from('>I4s', data, offset)
        end = offset + 8 + size
        if end + 4 > len(data) or zlib.crc32(view[offset + 4:end]) != struct.unpack_from('>I', data, end)[0]:
            raise ValueError(error)
        if name == b'IEND':
            if size or end + 4 != len(data) or not compressed:
                raise ValueError(error)
            break
        if name == b'IDAT':
            if data_ended:
                raise ValueError(error)
            compressed.extend(view[offset + 8:end])
        elif offset != 8:
            # Only ancillary chunks may accompany the normalized RGBA image.
            if not name[0] & 0x20:
                raise ValueError(error)
            data_ended = data_ended or bool(compressed)
        offset = end + 4
    else:
        raise ValueError(error)

    stride = 1 + width * 4
    expected = stride * height
    try:
        decoder = zlib.decompressobj()
        pixels = decoder.decompress(compressed, expected + 1)
    except zlib.error as exc:
        raise ValueError(error) from exc
    if (len(pixels) != expected or not decoder.eof or decoder.unused_data
            or any(filter_type > 4 for filter_type in pixels[::stride])):
        raise ValueError(error)


def _jpeg_size(data: bytes) -> tuple[int, int]:
    # Walk length-prefixed markers, not arbitrary byte patterns inside metadata.
    sof = {0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf}
    pos = 2
    while pos < len(data) and data[pos] == 0xff:
        while pos < len(data) and data[pos] == 0xff:
            pos += 1
        if pos + 2 >= len(data):
            break
        marker = data[pos]
        if marker in (0, 0xd8, 0xd9, 0xda):  # Invalid marker here, end, or scan before frame header.
            break
        pos += 1
        size = int.from_bytes(data[pos:pos + 2], 'big')
        if size < 2 or pos + size > len(data):
            break
        if marker in sof:
            if size < 8:
                break
            height, width = struct.unpack_from('>HH', data, pos + 3)
            return width, height
        pos += size
    raise ValueError('Ảnh JPEG không có tiêu đề hợp lệ.')


def _normalize(data: bytes) -> bytes:
    if not isinstance(data, bytes) or not 0 < len(data) <= _MAX_UPLOAD:
        raise ValueError('Ảnh phải có dung lượng tối đa 4 MiB.')
    if data.startswith(_PNG):
        image_format, decoder, dimensions = 'png_pipe', 'png', _png_size(data)
    elif data.startswith(b'\xff\xd8'):
        image_format, decoder, dimensions = 'jpeg_pipe', 'mjpeg', _jpeg_size(data)
    else:
        raise ValueError('Chỉ hỗ trợ ảnh PNG hoặc JPEG.')
    if not all(0 < edge <= _MAX_EDGE for edge in dimensions):
        raise ValueError('Mỗi cạnh ảnh phải từ 1 đến 2048 pixel.')
    try:
        result = subprocess.run([
            'ffmpeg', '-hide_banner', '-loglevel', 'error', '-xerror', '-nostdin',
            '-max_alloc', str(64 * 1024 * 1024), '-filter_threads', '1',
            '-protocol_whitelist', 'pipe', '-f', image_format, '-c:v', decoder,
            '-threads', '1', '-max_pixels', str(_MAX_EDGE ** 2), '-noautorotate', '-i', 'pipe:0',
            '-map', '0:v:0', '-map_metadata', '-1', '-frames:v', '1', '-c:v', 'png',
            '-threads', '1', '-pix_fmt', 'rgba', '-f', 'image2pipe', 'pipe:1',
        ], input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
            timeout=15, creationflags=engine.NO_WINDOW)
    except FileNotFoundError as exc:
        raise RuntimeError('Cần FFmpeg để chuẩn hóa ảnh làm sạch.') from exc
    except (subprocess.SubprocessError, OSError) as exc:
        raise ValueError('Không thể giải mã ảnh PNG/JPEG.') from exc
    if len(result.stdout) > _MAX_NORMALIZED or _png_size(result.stdout) != dimensions:
        raise ValueError('Ảnh sau chuẩn hóa không hợp lệ.')
    return result.stdout


class PlanStore:
    """One cleanup plan per translation revision, with the shared project lock."""

    def __init__(self, root: Path, video: Path, duration_ms: int, lock: Callable[[Path], ContextManager]):
        if type(duration_ms) is not int or duration_ms <= 0:
            raise ValueError('Thời lượng video không hợp lệ.')
        self.root = Path(root).resolve()
        self._lock_root = self.root.parent.parent if self.root.parent.name == 'revisions' else self.root
        self._lock = lock
        self._video = Path(video).absolute()
        self._duration = duration_ms
        self._source = self._file_id()
        self._path = self.root / 'video-cleanup.json'
        self._assets = self.root / 'video-cleanup-assets'

    def _file_id(self) -> tuple[str, int, int]:
        try:
            path, size, modified = engine.file_id(self._video)
        except (OSError, RuntimeError) as exc:
            raise ValueError('Không đọc được thông tin video nguồn.') from exc
        return path, size, modified

    def _check_source(self) -> None:
        if self._file_id() != self._source:
            raise ValueError('Video nguồn đã thay đổi.')

    def _read(self, *, verify_assets: bool = True) -> tuple[Plan, bool]:
        self._check_source()
        if self._path.is_symlink():
            raise ValueError('Không chấp nhận liên kết thay cho kế hoạch làm sạch.')
        try:
            data = engine.load_json(self._path)
        except FileNotFoundError:
            return Plan(self._source, self._duration, 0, (), None, None), False
        try:
            if type(data['version']) is not int or data['version'] not in (1, _VERSION):
                raise ValueError('Phiên bản kế hoạch làm sạch không được hỗ trợ.')
            if (not isinstance(data['source_id'], list) or len(data['source_id']) != 3
                    or not isinstance(data['source_id'][0], str)
                    or any(type(n) is not int for n in data['source_id'][1:])
                    or tuple(data['source_id']) != self._source):
                raise ValueError('Kế hoạch làm sạch không khớp video nguồn.')
            if type(data['duration_ms']) is not int or data['duration_ms'] != self._duration:
                raise ValueError('Thời lượng không khớp kế hoạch làm sạch.')
            if not isinstance(data['items'], list):
                raise ValueError('Danh sách mục làm sạch không hợp lệ.')
            items = tuple(Item(**{**row, 'rect': Rect(**row['rect']) if row['rect'] is not None else None,
                                  'positions': tuple(TimedRect(p['at_ms'], Rect(**p['rect']))
                                                     for p in row.get('positions', ()))})
                          for row in data['items'])
            images = data.get('images', [])
            if not isinstance(images, list) or len(images) > MAX_IMAGES:
                raise ValueError('Danh sách ảnh của bản dịch không hợp lệ.')
            plan = Plan(self._source, self._duration, data['revision'], items, data['logo'], data['map_sample'],
                        tuple(ImageAsset(**image) for image in images))
        except (KeyError, TypeError) as exc:
            raise ValueError('Định dạng kế hoạch làm sạch không hợp lệ.') from exc
        if verify_assets:
            self._validate(plan)
        else:
            _validate_plan(plan)
        return plan, True

    def _asset_path(self, asset_id: str) -> Path:
        if not isinstance(asset_id, str) or not _ASSET_ID.fullmatch(asset_id):
            raise ValueError('ID ảnh làm sạch không hợp lệ.')
        path = self._assets / f'{asset_id}.png'
        try:
            directory = self._assets.resolve()
            resolved = path.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ValueError('Không tìm thấy ảnh làm sạch.') from exc
        if directory != self._assets or resolved != path or not resolved.is_file():
            raise ValueError('Đường dẫn ảnh nằm ngoài thư mục ảnh hoặc không hợp lệ.')
        return resolved

    def _validate(self, plan: Plan) -> None:
        _validate_plan(plan)
        for asset_id in plan.asset_ids():
            self._asset_path(asset_id)

    def _commit(self, plan: Plan, current: Plan) -> Plan:
        self._check_source()
        plan = replace(plan, revision=current.revision + 1)
        self._validate(plan)
        engine.save_json(self._path, {'version': _VERSION, **asdict(plan)})
        return plan

    @staticmethod
    def _check_revision(plan: Plan, expected: int) -> None:
        if type(expected) is not int or expected != plan.revision:
            raise RuntimeError('Kế hoạch làm sạch đã thay đổi. Hãy tải lại trước khi lưu.')

    def load(self, *, verify_assets: bool = True) -> Plan:
        with self._lock(self._lock_root):
            return self._read(verify_assets=verify_assets)[0]

    @contextmanager
    def snapshot(self) -> Iterator[tuple[Plan, dict[str, Path]]]:
        """Hold the shared project lock while using a plan and its approved asset paths.

        Do not call other store methods inside this context; the lock is not reentrant.
        """
        with self._lock(self._lock_root):
            plan, _ = self._read()
            assets = {asset_id: self._asset_path(asset_id) for asset_id in plan.asset_ids()}
            yield plan, assets

    def update(self, expected: int, change: Callable[[Plan], Plan]) -> Plan:
        with self._lock(self._lock_root):
            current, _ = self._read()
            self._check_revision(current, expected)
            plan = change(current)
            if (not isinstance(plan, Plan) or plan.source_id != current.source_id
                    or plan.duration_ms != current.duration_ms or plan.revision != current.revision
                    or (plan.logo, plan.map_sample, plan.images) != (current.logo, current.map_sample, current.images)):
                raise ValueError('Chỉ được sửa danh sách mục trong kế hoạch làm sạch.')
            return self._commit(plan, current)

    def merge_pending(self, items: Iterable[Item]) -> Plan:
        candidates = tuple(items)
        with self._lock(self._lock_root):
            current, _ = self._read()
            ids = {i.id for i in current.items}
            by_kind: dict[str, list[Item]] = {}
            for item in current.items:
                by_kind.setdefault(item.kind, []).append(item)
            added = []
            for item in candidates:
                _validate_item(item, self._duration)
                if item.status != 'pending':
                    raise ValueError('Lượt quét chỉ được thêm mục chờ duyệt.')
                same_kind = by_kind.setdefault(item.kind, [])
                if item.id in ids or any(_same_candidate(item, old) for old in same_kind):
                    continue
                same_kind.append(item)
                ids.add(item.id)
                added.append(item)
            if not added:
                return current
            return self._commit(replace(current, items=current.items + tuple(added)), current)

    def _write_asset(self, data: bytes) -> tuple[str, Path]:
        self._assets.mkdir(parents=True, exist_ok=True)
        if self._assets.resolve() != self._assets:
            raise ValueError('Không chấp nhận liên kết thay cho thư mục ảnh.')
        asset_id = uuid4().hex
        path = self._assets / f'{asset_id}.png'
        fd, temp = tempfile.mkstemp(dir=self._assets, suffix='.tmp')
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, path)
        finally:
            Path(temp).unlink(missing_ok=True)
        return asset_id, path

    def save_asset(self, kind: str, data: bytes, expected: int, *, label: str | None = None) -> Plan:
        if kind not in (*_SHARED_ASSETS, 'image'):
            raise ValueError('Loại ảnh làm sạch không hợp lệ.')
        if label is not None:
            label = _image_label(label)
        # Do not hold the project lock while decoding; recheck the revision before writing.
        with self._lock(self._lock_root):
            current, _ = self._read()
            self._check_revision(current, expected)
            if kind == 'image' and len(current.images) >= MAX_IMAGES:
                raise ValueError(f'Thư viện hỗ trợ tối đa {MAX_IMAGES} ảnh mỗi bản dịch.')
        normalized = _normalize(data)
        with self._lock(self._lock_root):
            current, _ = self._read()
            self._check_revision(current, expected)
            asset_id, path = self._write_asset(normalized)
            try:
                if kind == 'image':
                    image = ImageAsset(asset_id, label or f'Ảnh {len(current.images) + 1}')
                    return self._commit(replace(current, images=current.images + (image,)), current)
                items = current.items
                if kind == 'logo':
                    items = tuple(replace(i, status='pending', action=None)
                                  if i.action in _LOGO_ACTIONS and i.image_id is None else i for i in items)
                return self._commit(replace(current, items=items, **{kind: asset_id}), current)
            except Exception:
                path.unlink(missing_ok=True)
                raise

    def import_approved(self, previous: PlanStore, expected: int, previous_expected: int) -> Plan:
        """Copy approvals only if both plans still match the confirmed revisions."""
        if previous._lock_root != self._lock_root or previous.root == self.root:
            raise ValueError('Chỉ nhập từ một bản dịch khác trong cùng dự án.')
        with self._lock(self._lock_root):
            current, exists = self._read()
            self._check_revision(current, expected)
            if exists:
                raise ValueError('Bản dịch đích đã có kế hoạch làm sạch.')
            prior, prior_exists = previous._read(verify_assets=False)
            if not prior_exists or prior.source_id != current.source_id or prior.duration_ms != current.duration_ms:
                raise ValueError('Không có kế hoạch làm sạch khớp với video nguồn.')
            self._check_revision(prior, previous_expected)
            items = tuple(i for i in prior.items if i.status == 'approved')
            used = {item.image_id for item in items if item.image_id is not None}
            library = [image for image in prior.images if image.id in used]
            shared = {kind: getattr(prior, kind) for kind in _SHARED_ASSETS if getattr(prior, kind) is not None}
            originals = (*shared.values(), *(image.id for image in library))

            def read_verified(asset_id: str) -> bytes:
                with previous._asset_path(asset_id).open('rb') as image:
                    data = image.read(_MAX_NORMALIZED + 1)
                _validate_normalized_png(data)
                return data

            # Reject corrupt sources before creating the destination. Keep only
            # one decoded asset in memory instead of accumulating the library.
            for original in originals:
                read_verified(original)
            remapped = {}
            copied = []
            try:
                for original in originals:
                    remapped[original], path = self._write_asset(read_verified(original))
                    copied.append(path)
                return self._commit(replace(current,
                    items=tuple(replace(item, image_id=remapped.get(item.image_id)) for item in items),
                    images=tuple(replace(image, id=remapped[image.id]) for image in library),
                    **{kind: remapped[value] for kind, value in shared.items()}), current)
            except Exception:
                for path in copied:
                    path.unlink(missing_ok=True)
                raise

    def asset(self, asset_id: str) -> Path:
        with self._lock(self._lock_root):
            current, _ = self._read()
            if asset_id not in current.asset_ids():
                raise ValueError('Ảnh không thuộc kế hoạch làm sạch hiện tại.')
            return self._asset_path(asset_id)
