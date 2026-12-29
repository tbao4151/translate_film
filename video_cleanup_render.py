"""Render approved cleanup decisions to a new local MP4 and optional SRT."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from dataclasses import dataclass, field, replace
from fractions import Fraction
from hashlib import sha256
from heapq import heappop, heappush
import json
from math import ceil, floor
import os
from pathlib import Path
import struct
import subprocess
import tempfile

import engine
from video_cleanup_plan import Item, Plan, PlanStore, approved_cuts, kept_ranges, remap_cues


_CHANGED = 'Video, phụ đề hoặc kế hoạch làm sạch đã thay đổi. Hãy mở lại hộp thoại xuất để xác nhận lại.'
_TIMING = 'Không xác minh được timestamp ổn định của video/audio để xuất đồng bộ.'
_LOCAL_MOV = ('-protocol_whitelist', 'file', '-enable_drefs', '0', '-f', 'mov')
_MAX_ASSET_BYTES = 2048 ** 2 * 4 + 1024 ** 2
_AAC_RATES = (7350, 8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000, 64000, 88200, 96000)


@dataclass(frozen=True)
class ExportRequest:
    revision: int
    source_id: tuple[str, int, int]
    subtitle_digest: str
    kept: tuple[tuple[int, int, int], ...]
    cut_ms: int
    partial_cues: tuple[int, ...]
    remaining_cues: int
    has_visual_edits: bool
    source_duration_ms: int
    output_duration_ms: int
    cut_count: int
    # External tools could edit an asset or the plan itself without bumping the revision.
    _plan: Plan | None = field(default=None, repr=False)
    _assets: tuple[tuple[str, str], ...] = field(default=(), repr=False)


@dataclass(frozen=True)
class _Stream:
    index: int
    time_base: Fraction
    start: int
    duration: int
    rate: int = 0
    channels: int = 0
    language: str = 'und'
    label: str = ''
    default: bool = False


@dataclass(frozen=True)
class _Media:
    width: int
    height: int
    fps: Fraction
    frames: int
    stride: int
    video: _Stream
    audio: tuple[_Stream, ...]

    @property
    def duration(self) -> Fraction:
        return self.frames / self.fps


@dataclass(frozen=True)
class _Snapshot:
    plan: Plan
    srt: bytes
    subtitle_digest: str
    assets: tuple[tuple[str, str], ...]
    overlays: dict[str, bytes]

    def matches(self, request: ExportRequest) -> bool:
        return (self.plan == request._plan and self.plan.revision == request.revision
                and self.plan.source_id == request.source_id and self.assets == request._assets
                and self.subtitle_digest == request.subtitle_digest)


def _source_id(video: Path) -> tuple[str, int, int]:
    try:
        return tuple(engine.file_id(video))
    except OSError as exc:
        raise ValueError(_CHANGED) from exc


def _read_snapshot(video: Path, srt: Path, plan: Plan, assets: dict[str, Path], *, keep_images: bool) -> _Snapshot:
    if plan.source_id != _source_id(video):
        raise ValueError(_CHANGED)
    data = srt.read_bytes()
    fingerprints = []
    overlays = {}
    used = {item.image_id or plan.logo for item in _visual_items(plan) if item.action in ('logo', 'overlay')}
    for key, path in assets.items():
        if key not in used and key not in (plan.logo, plan.map_sample):
            continue
        with path.open('rb') as image:
            if keep_images and key in used:
                image_data = image.read(_MAX_ASSET_BYTES + 1)
                if len(image_data) > _MAX_ASSET_BYTES:
                    raise ValueError('Ảnh làm sạch đã thay đổi hoặc quá lớn.')
                overlays[key] = image_data
                digest = sha256(image_data)
            else:
                digest = sha256()
                length = 0
                while chunk := image.read(256 * 1024):
                    length += len(chunk)
                    if length > _MAX_ASSET_BYTES:
                        raise ValueError('Ảnh làm sạch đã thay đổi hoặc quá lớn.')
                    digest.update(chunk)
        fingerprints.append((key, digest.hexdigest()))
    return _Snapshot(plan, data, sha256(data).hexdigest(), tuple(fingerprints), overlays)


@contextmanager
def _locked_snapshot(video: Path, srt: Path, store: PlanStore, *, keep_images: bool = False):
    with store.snapshot() as (plan, assets):
        yield _read_snapshot(video, srt, plan, assets, keep_images=keep_images)


def _snapshot(video: Path, srt: Path, store: PlanStore, *, keep_images: bool = False) -> _Snapshot:
    with _locked_snapshot(video, srt, store, keep_images=keep_images) as snapshot:
        return snapshot


def _stream(row: dict) -> _Stream:
    tags = row.get('tags', {})
    return _Stream(int(row['index']), Fraction(row['time_base']), int(row['start_pts']),
                   int(row['duration_ts']), int(row.get('sample_rate', 0)), int(row.get('channels', 0)),
                   tags.get('language', 'und'), tags.get('handler_name', tags.get('title', '')),
                   bool(row.get('disposition', {}).get('default', 0)))


def probe_cleanup_media(path: Path, job: engine.Job) -> _Media:
    """Read the declared CFR grid without a full pass over source packets."""
    job.check()
    try:
        process = subprocess.run(['ffprobe', '-v', 'error', *_LOCAL_MOV, '-i', str(path),
                                  '-show_streams', '-show_format', '-of', 'json'],
                                 capture_output=True, timeout=30, check=True, creationflags=engine.NO_WINDOW)
        info = json.loads(process.stdout)
    except FileNotFoundError as exc:
        raise RuntimeError('Cần cài FFprobe để kiểm tra timeline.') from exc
    except (ValueError, subprocess.SubprocessError) as exc:
        raise ValueError('Chỉ hỗ trợ nguồn MP4/MOV cục bộ có timeline đọc được.') from exc
    videos = [s for s in info.get('streams', []) if s.get('codec_type') == 'video']
    audios = [s for s in info.get('streams', []) if s.get('codec_type') == 'audio']
    if (len(videos) != 1 or videos[0].get('codec_name') != 'h264'
            or videos[0].get('disposition', {}).get('attached_pic')):
        raise ValueError('Xuất làm sạch cần đúng một luồng hình H.264 trong MP4/MOV.')
    if any(a.get('codec_name') != 'aac' or a.get('profile') != 'LC' for a in audios):
        raise ValueError('Xuất làm sạch chỉ hỗ trợ các luồng âm thanh AAC-LC hoặc video không tiếng.')
    row = videos[0]
    try:
        v = _stream(row)
        fps = Fraction(row['r_frame_rate'])
        width, height = int(row['width']), int(row['height'])
        frames = int(row['nb_frames'])
        audio = tuple(map(_stream, audios))
        stride = 1 / (fps * v.time_base)
        if (not 1 <= fps <= 120 or fps != Fraction(row['avg_frame_rate']) or v.start != 0
                or Fraction(info['format']['start_time']) != 0 or stride.denominator != 1
                or frames < 1 or v.duration != frames * stride
                or not all(2 <= n and n % 2 == 0 for n in (width, height))
                or any(a.rate not in _AAC_RATES or a.time_base != Fraction(1, a.rate)
                       or not 1 <= a.channels <= 8 or a.start < 0 or a.duration < 1 for a in audio)):
            raise ValueError
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise ValueError(_TIMING + ' Cần CFR bắt đầu từ 0, hình kích thước chẵn và AAC-LC.') from exc
    return _Media(width, height, fps, frames, int(stride), v, audio)


def _media(path: Path, job: engine.Job) -> _Media:
    media = probe_cleanup_media(path, job)
    _verify_packets(path, media, job)
    return media


def _verify_packets(path: Path, media: _Media, job: engine.Job) -> None:
    """Check the whole presentation grid (including joins), without retaining all packets."""
    streams = {s.index: s for s in (media.video, *media.audio)}
    next_frame = 0
    waiting: set[int] = set()
    video_dts = None
    audio_end: dict[int, int] = {}

    def line(text: str) -> None:
        nonlocal next_frame, video_dts
        if not text.startswith('packet|'):
            return
        values = dict(part.split('=', 1) for part in text.split('|')[1:] if '=' in part)
        idx = int(values['stream_index'])
        if idx not in streams:
            return
        pts, dts, duration = (int(values[key]) for key in ('pts', 'dts', 'duration'))
        if idx == media.video.index:
            frame, remainder = divmod(pts, media.stride)
            if (duration != media.stride or remainder or not next_frame <= frame < media.frames
                    or frame in waiting or frame - next_frame > 32
                    or (video_dts is not None and dts - video_dts != media.stride)):
                raise ValueError(_TIMING)
            video_dts = dts
            waiting.add(frame)
            while next_frame in waiting:
                waiting.remove(next_frame)
                next_frame += 1
        else:
            track = streams[idx]
            if idx not in audio_end:
                # The AAC priming packet can precede the playable stream start.
                skip = int(values.get('side_datum/skip_samples:skip_samples', values.get('skip_samples', 0)))
                if skip < 0 or skip > 2048 or pts + skip != track.start:
                    raise ValueError(_TIMING)
            elif pts != audio_end[idx]:
                raise ValueError(_TIMING)
            if dts != pts or not 0 < duration <= 2048:
                raise ValueError(_TIMING)
            audio_end[idx] = pts + duration

    try:
        job.run(['ffprobe', '-v', 'error', *_LOCAL_MOV, '-i', path, '-show_packets',
                 '-show_entries', 'packet=stream_index,pts,dts,duration:packet_side_data=skip_samples',
                 '-of', 'compact'], quiet=True, line_callback=line)
    except (KeyError, ValueError, RuntimeError) as exc:
        raise ValueError(_TIMING) from exc
    if next_frame != media.frames or any(
        abs(audio_end.get(a.index, a.start) - (a.start + a.duration)) > 2048
        or a.index not in audio_end for a in media.audio
    ):
        raise ValueError(_TIMING)


def _cut_frame(ms: int, duration_ms: int, media: _Media) -> int:
    if ms == duration_ms:
        return media.frames
    return min(media.frames, ceil(ms * media.fps / 1000))


def _frame_ranges(plan: Plan, media: _Media) -> tuple[tuple[int, int, int], ...]:
    if abs(plan.duration_ms - round(media.duration * 1000)) > max(50, ceil(1000 / media.fps)):
        raise ValueError('Thời lượng video không khớp kế hoạch làm sạch.')
    cuts = [(_cut_frame(a, plan.duration_ms, media), _cut_frame(b, plan.duration_ms, media))
            for a, b in approved_cuts(plan)]
    kept = kept_ranges(media.frames, [(a, b) for a, b in cuts if a < b])
    if not kept:
        raise ValueError('Không thể cắt toàn bộ video sau khi căn theo khung hình.')
    return kept


def validate_direct_cut(plan: Plan, media: _Media, item: Item) -> None:
    if _cut_frame(item.start_ms, plan.duration_ms, media) == _cut_frame(item.end_ms, plan.duration_ms, media):
        raise ValueError('Khoảng cắt không chứa khung hình nào. Hãy nới mốc đầu hoặc cuối.')
    _frame_ranges(plan, media)


def _prepare(snapshot: _Snapshot, media: _Media) -> tuple[ExportRequest, list[engine.Cue], tuple[tuple[int, int, int], ...]]:
    plan = snapshot.plan
    ranges = _frame_ranges(plan, media)
    kept = tuple(tuple(round(point * 1000 / media.fps) for point in r) for r in ranges)
    with tempfile.TemporaryDirectory(prefix='avs_cleanup_subs_') as temp:
        path = Path(temp) / 'input.srt'
        path.write_bytes(snapshot.srt)
        cues = engine.read_srt(path)
    if max(cue.end for cue in cues) > float(media.duration) + .05:
        raise ValueError('Phụ đề vượt quá thời lượng video.')
    mapped, partial = remap_cues(cues, kept)
    if any(engine.is_deferred(cue.text) for cue in mapped):
        raise ValueError('Còn câu [CHƯA DỊCH] trong phần giữ lại. Hãy sửa trước khi xuất.')
    output_frames = sum(end - start for start, end, _ in ranges)
    removed = media.frames - output_frames
    cut_count = len(ranges) - 1 + (ranges[0][0] > 0) + (ranges[-1][1] < media.frames)
    request = ExportRequest(plan.revision, plan.source_id, snapshot.subtitle_digest, kept,
                            round(removed * 1000 / media.fps), tuple(partial), len(mapped),
                            bool(_visual_items(plan)), round(media.duration * 1000),
                            round(output_frames * 1000 / media.fps), cut_count,
                            _plan=plan, _assets=snapshot.assets)
    return request, mapped, ranges


def _check_geometry(video: Path) -> None:
    if video.suffix.lower() not in ('.mp4', '.mov', '.m4v'):
        raise ValueError('Xuất làm sạch hiện cần nguồn MP4/MOV H.264.')
    from video_cleanup_scan import check_cleanup_geometry
    check_cleanup_geometry(video)


def prepare_export(video: Path, srt: Path, store: PlanStore) -> ExportRequest:
    """Calculate and freeze the export preview. Does not create output files."""
    video, srt = Path(video).resolve(), Path(srt).resolve()
    initial = _snapshot(video, srt, store)
    _check_geometry(video)
    request, _, _ = _prepare(initial, _media(video, engine.Job(log=lambda _: None)))
    verify_export(video, srt, store, request)
    return request


@contextmanager
def guard_export(video: Path, srt: Path, store: PlanStore, expected: ExportRequest):
    """Verify the snapshot and hold the project lock through final publication."""
    with _locked_snapshot(Path(video), Path(srt), store) as current:
        if not current.matches(expected):
            raise ValueError(_CHANGED)
        yield


def verify_export(video: Path, srt: Path, store: PlanStore, expected: ExportRequest) -> None:
    """Reject a stale request without rescanning the media packets."""
    with guard_export(video, srt, store, expected):
        pass


def _visual_items(plan: Plan) -> list[Item]:
    # Base covers/blur precede every overlay, even where approved regions overlap.
    return [item for item in plan.items if item.status == 'approved' and item.action != 'cut']


def _rect(item: Item, media: _Media) -> tuple[int, int, int, int]:
    r = item.rect
    x, y = floor(r.x * media.width), floor(r.y * media.height)
    end_x = min(media.width, ceil((r.x + r.w) * media.width))
    end_y = min(media.height, ceil((r.y + r.h) * media.height))
    return x, y, max(1, end_x - x), max(1, end_y - y)


def _moving_blur(graph, source, items, media):
    # Reuse drawbox slots for non-overlapping items; blur the image once and
    # merge only the union of the sampled rectangles on the source timeline.
    active, free, slots = [], [], []
    for item in sorted(items, key=lambda item: item.start_ms):
        while active and active[0][0] <= item.start_ms:
            _, slot = heappop(active)
            heappush(free, slot)
        slot = heappop(free) if free else len(slots)
        if slot == len(slots):
            slots.append({})
        heappush(active, (item.end_ms, slot))
        commands = slots[slot]
        commands[item.start_ms] = _rect(item, media)
        for position in item.positions:
            commands[position.at_ms] = _rect(replace(item, rect=position.rect), media)
        commands[item.end_ms] = None

    chain = []
    for i, commands in enumerate(slots):
        target = f'drawbox@text{i}'
        events = []
        for at, box in commands.items():
            changes = [('t', '0')] if box is None else [*zip('xywh', box), ('t', 'fill')]
            # OCR PTS is stored in rounded milliseconds; include the sampled frame
            # even when rounding moved its timestamp up by a fraction of a ms.
            start = max(0., (at - .5) / 1000)
            events.append(f'{start:.4f} ' + ','.join(f'{target} {key} {value}' for key, value in changes))
        chain.append(f"sendcmd=c='{';'.join(events)}',{target}=x=0:y=0:w=1:h=1:c=white:t=0")
    radius = min(12, min(media.width, media.height) // 2 - 1)
    if radius < 1:
        raise ValueError('Khung hình quá nhỏ để làm mờ vùng chữ.')
    graph.extend((f'[{source}]split=3[unmasked][soften][matte]',
                  f'[soften]boxblur={radius}:2[softened]',
                  '[matte]lut=y=0,' + ','.join(chain) +
                  ",extractplanes=y,lut=y='if(gte(val,128),255,0)',mergeplanes=0x000000:yuv444p[textmask]",
                  '[unmasked][softened][textmask]maskedmerge[maskedtext]'))
    return 'maskedtext'


def _enable(item: Item) -> str:
    # Filter timestamps are still on the source timeline. Overlay's n counter
    # is not guaranteed to use the same zero origin as drawbox's counter.
    return f"enable='gte(t,{item.start_ms / 1000:.3f})*lt(t,{item.end_ms / 1000:.3f})'"


def _split(graph: list[str], source: str, prefix: str, count: int, audio: bool = False) -> list[str]:
    if count == 1:
        return [source]
    labels = [f'{prefix}{i}' for i in range(count)]
    graph.append(f'[{source}]{"a" if audio else ""}split={count}' + ''.join(f'[{label}]' for label in labels))
    return labels


def _joined(graph: list[str], labels: list[str], output: str, audio: bool = False) -> None:
    chain = ''.join(f'[{l}]' for l in labels)
    if len(labels) == 1:
        graph.append(chain + f'{"a" if audio else ""}null[{output}]')
    else:
        graph.append(chain + f'concat=n={len(labels)}:v={int(not audio)}:a={int(audio)}[{output}]')


def _logo_size(logo: bytes) -> tuple[int, int]:
    if len(logo) < 33 or not logo.startswith(b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR'):
        raise ValueError('Ảnh logo đã thay đổi hoặc không phải PNG chuẩn hóa.')
    w, h = struct.unpack_from('>II', logo, 16)
    if not 1 <= w <= 2048 or not 1 <= h <= 2048:
        raise ValueError('Kích thước ảnh logo không hợp lệ.')
    return w, h


def _graph(media: _Media, ranges: tuple[tuple[int, int, int], ...], plan: Plan,
           images: dict[str, bytes], burn_ass: bool, settings: engine.Settings,
           pixel_format: str = 'yuv420p') -> str:
    graph = []
    visual = _visual_items(plan)
    overlays = [item for item in visual if item.action in ('logo', 'overlay')]
    if visual:
        graph.append(f'[0:{media.video.index}]format=yuv444p[base]')
        current = 'base'
    else:
        current = f'0:{media.video.index}'
    moving = [item for item in visual if item.action == 'blur' and item.positions]
    if moving:
        current = _moving_blur(graph, current, moving, media)
    for i, item in enumerate(visual):
        if item.action == 'blur' and item.positions:
            continue
        x, y, w, h = _rect(item, media)
        out = f'mask{i}'
        if item.action == 'cover':
            graph.append(f'[{current}]drawbox=x={x}:y={y}:w={w}:h={h}:color=black:t=fill:{_enable(item)}[{out}]')
        elif item.action in ('logo', 'blur'):
            radius = min(12, min(w, h) // 2 - 1)
            if radius < 1:
                raise ValueError('Vùng làm mờ nhỏ hơn 4 pixel; hãy tăng kích thước vùng.')
            graph.extend((f'[{current}]split=2[bg{i}][tile{i}]',
                          f'[tile{i}]crop={w}:{h}:{x}:{y}:exact=1,boxblur={radius}:2:{_enable(item)}[blur{i}]',
                          f'[bg{i}][blur{i}]overlay=x={x}:y={y}:format=yuv444:{_enable(item)}[{out}]'))
        else:
            continue
        current = out
    # Split each distinct input only among clips using it; layer in plan order.
    inputs: dict[str, list[int]] = {}
    for i, item in enumerate(overlays):
        inputs.setdefault(item.image_id or plan.logo, []).append(i)
    sources = {}
    sizes = {}
    for index, (key, data) in enumerate(images.items(), 1):
        sizes[key] = _logo_size(data)
        sources.update(zip(inputs[key], _split(graph, f'{index}:v:0', f'img{index}_', len(inputs[key]))))
    for i, item in enumerate(overlays):
        width, height = sizes[item.image_id or plan.logo]
        x, y, w, h = _rect(item, media)
        proportion = min(Fraction(w, width), Fraction(h, height))
        ow, oh = max(1, floor(width * proportion)), max(1, floor(height * proportion))
        x, y = x + (w - ow) // 2, y + (h - oh) // 2
        graph.extend((f'[{sources[i]}]scale={ow}:{oh},format=yuva444p[image{i}]',
                      f'[{current}][image{i}]overlay=x={x}:y={y}:format=yuv444:{_enable(item)}[overlay{i}]'))
        current = f'overlay{i}'
    if settings.cover_bottom:
        height = max(1, round(media.height * settings.cover_bottom / 100))
        graph.append(f'[{current}]drawbox=x=0:y={media.height-height}:w=iw:h={height}:color=black:t=fill[band]')
        current = 'band'
    segments = []
    for i, (inp, (start, end, _)) in enumerate(zip(_split(graph, current, 'vsrc', len(ranges)), ranges)):
        graph.append(f'[{inp}]trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS[vseg{i}]')
        segments.append(f'vseg{i}')
    _joined(graph, segments, 'vj')
    subtitle = ',subtitles=caption.ass' if burn_ass else ''
    graph.append(f'[vj]settb=1/{media.fps.numerator},setpts=N*{media.fps.denominator}{subtitle},format={pixel_format}[vout]')

    for i, track in enumerate(media.audio):
        # Preserve the first playable PTS, then pad the tail to the video grid.
        # Packet preflight rejects internal gaps; no resampling/stretching is needed.
        graph.append(f'[0:{track.index}]aresample={track.rate}:first_pts=0,apad[apad{i}]')
        segments = []
        for j, (inp, (start, end, offset)) in enumerate(zip(_split(graph, f'apad{i}', f'aps{i}_', len(ranges), True), ranges)):
            sample_start = round(start * track.rate / media.fps)
            length = round((offset + end - start) * track.rate / media.fps) - round(offset * track.rate / media.fps)
            sample_end = sample_start + length
            label = f'aseg{i}_{j}'
            graph.append(f'[{inp}]atrim=start_sample={sample_start}:end_sample={sample_end},asetpts=N/SR/TB[{label}]')
            segments.append(label)
        _joined(graph, segments, f'aj{i}', True)
        graph.append(f'[aj{i}]asetpts=N/SR/TB[aout{i}]')
    return ';\n'.join(graph)


def _dest_path(path: Path, suffix: str) -> Path:
    path = Path(path)
    if path.suffix.lower() != suffix:
        raise ValueError(f'Đường dẫn xuất phải có đuôi {suffix.upper()}.')
    # Resolve the parent, not the leaf: an existing/dangling symlink is a collision.
    dest = path.parent.resolve() / path.name
    if os.path.lexists(dest):
        raise FileExistsError(f'Tệp đích đã tồn tại: {dest}')
    return dest


def _publish(source: Path, dest: Path) -> None:
    try:
        os.link(source, dest)
    except FileExistsError as exc:
        raise FileExistsError(f'Tệp đích đã tồn tại: {dest}') from exc
    except OSError as exc:
        raise RuntimeError('Không thể xuất an toàn không ghi đè. Chọn thư mục trên ổ NTFS hoặc hệ thống tệp hỗ trợ hard link.') from exc


def _undo_publish(source: Path, dest: Path) -> None:
    try:
        if source.samefile(dest):
            dest.unlink()
    except FileNotFoundError:
        pass  # Another process removed this name; do not try to restore it.


def _verify_output(dest: Path, original: _Media, frames: int, job: engine.Job) -> None:
    output = _media(dest, job)
    tolerance = max(Fraction(1, 20), 1 / original.fps)
    if ((output.width, output.height, output.fps, output.frames) !=
            (original.width, original.height, original.fps, frames)
            or len(output.audio) != len(original.audio)
            or any((a.language, a.label, a.rate, a.channels) != (b.language, b.label, b.rate, b.channels)
                   or a.start != 0 or abs(a.duration * a.time_base - output.duration) > tolerance
                   for a, b in zip(output.audio, original.audio))):
        raise ValueError('Kiểm tra MP4 sau xuất không đạt: sai timeline hoặc mất thông tin luồng âm thanh.')


def _encode(video: Path, work: Path, media: _Media, ranges: tuple[tuple[int, int, int], ...],
            snapshot: _Snapshot, mapped: list[engine.Cue], settings: engine.Settings, job: engine.Job,
            progress_span: float) -> Path:
    if mapped:
        engine.write_ass(work / 'caption.ass', mapped, settings, (media.width, media.height))
    selected = engine.choose_encoder(settings.encoder, job, settings.crf)
    graph = _graph(media, ranges, snapshot.plan, snapshot.overlays, bool(mapped), settings,
                   engine.video_pixel_format(selected))
    (work / 'graph.txt').write_text(graph, encoding='ascii')
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-xerror', '-nostats',
           '-progress', 'pipe:1', '-n', '-copyts', '-noautorotate', *_LOCAL_MOV, '-i', video]
    for i, data in enumerate(snapshot.overlays.values(), 1):
        name = f'overlay-{i}.png'
        (work / name).write_bytes(data)
        cmd += ['-protocol_whitelist', 'file', '-f', 'png_pipe', '-c:v', 'png',
                '-threads', '1', '-max_pixels', str(2048 ** 2), '-i', name]
    # Leave headroom for decode/encode and avoid extra slice work on large frames.
    cpu_count = getattr(os, 'process_cpu_count', os.cpu_count)() or 1
    filter_threads = 2 if cpu_count >= 4 and media.width * media.height <= 1920 * 1080 else 1
    cmd += ['-filter_complex_threads', str(filter_threads), '-/filter_complex', 'graph.txt', '-map', '[vout]']
    for i in range(len(media.audio)):
        cmd += ['-map', f'[aout{i}]']
    cmd += ['-map_metadata', '-1', '-map_chapters', '-1']
    for i, track in enumerate(media.audio):
        cmd += [f'-metadata:s:a:{i}', f'language={track.language}',
                f'-metadata:s:a:{i}', f'handler_name={track.label}',
                f'-disposition:a:{i}', 'default' if track.default else '0']
    cmd += engine.video_encoder_args(selected, settings.crf)
    cmd += ['-fps_mode', 'passthrough', '-enc_time_base:v', f'1/{media.fps.numerator}',
            '-video_track_timescale', str(media.fps.numerator), '-c:a', 'aac', '-b:a', '160k',
            '-movflags', '+faststart', 'output.mp4']
    frames = sum(b - a for a, b, _ in ranges)
    duration = float(frames / media.fps)

    def progress(line: str) -> None:
        if line.startswith('out_time_us='):
            try:
                percent = min(100, max(0, int(line.split('=', 1)[1]) / 10000 / duration))
            except ValueError:
                return
            job.progress(progress_span * percent * .0093, f'Xuất video {percent:.0f}%')

    try:
        job.run(cmd, cwd=work, line_callback=progress)
    except RuntimeError as exc:
        # Older FFmpeg releases have the script option but not file indirection.
        if "Unrecognized option '/filter_complex'." not in str(exc).splitlines():
            raise
        cmd[cmd.index('-/filter_complex')] = '-filter_complex_script'
        job.run(cmd, cwd=work, line_callback=progress)
    job.check()
    path = work / 'output.mp4'
    job.progress(progress_span * .95, 'Kiểm tra đồng bộ hình và tiếng…')
    _verify_output(path, media, frames, job)
    return path


def render_cleanup(video: Path, srt: Path, dest: Path, settings: engine.Settings, job: engine.Job, *,
                   store: PlanStore, expected: ExportRequest, srt_dest: Path | None = None,
                   progress_span: float = 100) -> Path:
    """Render exactly the confirmed request; publish only after verification."""
    job.check()
    settings = replace(settings)
    settings.validate()
    if settings.mode != 'hard':
        raise ValueError('Kế hoạch làm sạch chỉ được xuất dưới dạng MP4, không dùng MKV.')
    video, srt = Path(video).resolve(), Path(srt).resolve()
    dest = _dest_path(dest, '.mp4')
    sidecar = _dest_path(srt_dest, '.srt') if srt_dest is not None and expected.remaining_cues else None
    snap = _snapshot(video, srt, store, keep_images=True)
    if not snap.matches(expected):
        raise ValueError(_CHANGED)
    _check_geometry(video)
    media = _media(video, job)
    request, mapped, ranges = _prepare(snap, media)
    if request != expected:
        raise ValueError(_CHANGED)

    with ExitStack() as stack:
        dest.parent.mkdir(parents=True, exist_ok=True)
        work = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='.avs-cleanup-', dir=dest.parent)))
        output = _encode(video, work, media, ranges, snap, mapped, settings, job, progress_span)
        output_srt = None
        if sidecar is not None:
            sidecar.parent.mkdir(parents=True, exist_ok=True)
            side_work = work if dest.parent == sidecar.parent else Path(stack.enter_context(
                tempfile.TemporaryDirectory(prefix='.avs-cleanup-', dir=sidecar.parent)))
            output_srt = side_work / 'output.srt'
            engine.write_srt(output_srt, mapped)
        with guard_export(video, srt, store, expected):
            job.check()
            if output_srt is not None:
                _publish(output_srt, sidecar)
            try:
                job.check()
                _publish(output, dest)
            except BaseException:
                if output_srt is not None:
                    _undo_publish(output_srt, sidecar)
                raise
    job.progress(progress_span, 'Xuất video hoàn tất')
    job.log('Video: ' + str(dest))
    return dest
