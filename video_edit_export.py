"""Render the experimental editor's single video lane to a new local MP4."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory

from engine import Job, check_tools
from video_edit_effects import filters
from video_edit_project import Clip, EffectBlock, Media, VIDEO_FORMATS


_FPS = 30
_SAMPLE_RATE = 48000
_SAMPLES_PER_FRAME = _SAMPLE_RATE // _FPS
_LOCAL_VIDEO = ('-protocol_whitelist', 'file', '-format_whitelist', VIDEO_FORMATS)
_FFMPEG = ('ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-nostats',
           '-xerror', '-n', '-progress', 'pipe:1')


def _check_local(path: Path) -> None:
    if str(path).startswith(('\\\\', '//')):
        raise ValueError('Chỉ hỗ trợ đường dẫn trên máy, không dùng đường dẫn mạng.')


def _probe(path: Path, job: Job) -> list[dict]:
    lines = []
    job.run(['ffprobe', '-v', 'error', *_LOCAL_VIDEO, '-show_entries',
             'stream=index,codec_type,nb_frames:stream_disposition=attached_pic',
             '-of', 'json', str(path)], line_callback=lines.append, timeout=60)
    return json.loads('\n'.join(lines)).get('streams', [])


def _progress(job: Job, start: float, span: float, frames: int, label: str):
    def update(line):
        if line.startswith('out_time_us='):
            timestamp = line.partition('=')[2]
            if timestamp.lstrip('-').isdigit():
                fraction = min(1, max(0, int(timestamp) * _FPS / (1_000_000 * frames)))
                job.progress(start + span * fraction, label)
    return update


def _timed_ranges(effects, duration_ms):
    """Turn millisecond intervals into half-open 30 fps frame ranges."""
    ranges = []
    timeline_stop = (duration_ms * _FPS + 999) // 1000
    for block in effects:
        start, end = block.start_ms, block.end_ms
        if type(start) is not int or type(end) is not int or not 0 <= start < end:
            raise ValueError('Mốc hiệu ứng trên timeline không hợp lệ.')
        chain = filters(block.effect, block.strength)
        first = (start * _FPS + 999) // 1000
        stop = min((end * _FPS + 999) // 1000, timeline_stop)
        if chain and first < stop:
            ranges.append((first, stop, chain))
    return sorted(ranges, key=lambda interval: interval[0])


def _render_clip(source, video_index, audio_index, clip, chain, timed, frames, output, job, progress):
    # Seek near the cut, but keep up to a second of source before it so fps can
    # sample the frame visible at the cut, not just the next decoded frame.
    seek_frame = max(0, clip.in_ms * _FPS // 1000 - _FPS)
    offset_ms = clip.in_ms - seek_frame * 1000 / _FPS
    video_start = round(offset_ms * _FPS / 1000)
    audio_start = round(offset_ms * _SAMPLE_RATE / 1000)
    samples = frames * _SAMPLES_PER_FRAME

    # Convert display aspect ratio (including non-square source pixels) to a
    # square-pixel picture, apply the clip effect, then add any black bars.
    video = [f'fps=fps={_FPS}:start_time=0', 'tpad=stop_mode=clone:stop_duration=1',
             f'trim=start_frame={video_start}:end_frame={video_start + frames}', 'setpts=PTS-STARTPTS',
             "scale=w='max(2,trunc(min(1280,720*dar)/2)*2)':h='max(2,trunc(min(720,1280/dar)/2)*2)'",
             'setsar=1', 'format=yuv420p',
             *(f'{name}={args}' if args else name for name, args in chain), *timed,
             'pad=1280:720:(ow-iw)/2:(oh-ih)/2:black', 'format=yuv420p']
    if audio_index is None:
        audio = f'anullsrc=r={_SAMPLE_RATE}:cl=stereo,atrim=end_sample={samples}'
    else:
        audio = (f'[0:{audio_index}]aresample={_SAMPLE_RATE}:async=1:first_pts=0,'
                 f'aformat=sample_rates={_SAMPLE_RATE}:channel_layouts=stereo,'
                 f'atrim=start_sample={audio_start}:end_sample={audio_start + samples},'
                 f'apad=whole_len={samples},atrim=end_sample={samples},asetpts=N/SR/TB')
    graph = f'[0:{video_index}]{",".join(video)}[v];{audio}[a]'
    # NUT retains exact PCM timing between clips. AAC is encoded only once,
    # avoiding encoder delay or silence at each join.
    cmd = [*_FFMPEG, '-filter_complex_threads', '2', *_LOCAL_VIDEO,
           '-ss', f'{seek_frame / _FPS:.9f}', '-i', str(source), '-filter_complex', graph,
           '-map', '[v]', '-map', '[a]', '-map_metadata', '-1', '-map_chapters', '-1',
           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-c:a', 'pcm_s16le',
           '-f', 'nut', str(output)]
    # CreateProcess limits the serialized command to 32767 UTF-16 units (including NUL).
    if len(subprocess.list2cmdline(cmd).encode('utf-16-le')) // 2 < 32767:
        job.run(cmd, line_callback=progress)
        return
    graph_path = output.with_suffix('.ffgraph')
    graph_path.write_text(graph, encoding='ascii')
    i = cmd.index('-filter_complex')
    cmd[i:i + 2] = ['-/filter_complex', str(graph_path)]
    try:
        job.run(cmd, line_callback=progress)
    except RuntimeError as exc:
        if "Unrecognized option '/filter_complex'." not in str(exc).splitlines():
            raise
        # Older FFmpeg releases use this option instead of file indirection.
        cmd[i] = '-filter_complex_script'
        job.run(cmd, line_callback=progress)


def export_timeline(media: dict[str, Media], clips: tuple[Clip, ...], dest: Path, job: Job,
                    effects: tuple[EffectBlock, ...] = ()) -> Path:
    """Export a timeline snapshot; leave sources and existing outputs untouched."""
    job.check()
    if not clips:
        raise ValueError('Timeline chưa có clip để xuất.')
    dest = Path(dest)
    if dest.suffix.lower() != '.mp4':
        raise ValueError('Hãy chọn đường dẫn xuất có đuôi .mp4.')
    _check_local(dest)
    target = dest.parent.resolve(strict=True) / dest.name
    _check_local(target)
    if os.path.lexists(target):
        raise FileExistsError('Đích xuất đã tồn tại. Hãy chọn tên tệp MP4 khác.')
    check_tools()
    job.progress(0, 'Đang kiểm tra video nguồn…')

    inputs = {}
    segments = []
    duration_ms = 0
    for clip in clips:
        job.check()
        item = media.get(clip.media_id)
        if item is None:
            raise ValueError('Không tìm thấy video nguồn của clip.')
        if (type(clip.in_ms) is not int or type(clip.out_ms) is not int or
                not 0 <= clip.in_ms < clip.out_ms <= item.duration_ms):
            raise ValueError('Mốc cắt nằm ngoài thời lượng video nguồn.')
        chain = filters(clip.effect, clip.effect_strength)
        if clip.media_id not in inputs:
            path = Path(item.path)
            _check_local(path)
            path = path.resolve(strict=True)
            _check_local(path)
            if not stat.S_ISREG(path.stat().st_mode):
                raise ValueError('Hãy chọn một tệp video cục bộ, không chọn thư mục.')
            streams = _probe(path, job)
            picture = next((s['index'] for s in streams if s['codec_type'] == 'video'
                            and not s.get('disposition', {}).get('attached_pic')), None)
            if picture is None:
                raise ValueError(f'Không tìm thấy luồng hình ảnh trong {path.name}.')
            sound = next((s['index'] for s in streams if s['codec_type'] == 'audio'), None)
            inputs[clip.media_id] = (path, picture, sound)
        duration_ms += clip.out_ms - clip.in_ms
        boundary = (duration_ms * _FPS + 500) // 1000
        segments.append((clip, chain, boundary))

    count = len(segments)
    # Round cumulative cuts instead of individual lengths, reserving enough frames
    # that even sub-frame clips remain visible. The minimum can extend the output.
    total = max(count, segments[-1][2])
    timed_ranges = _timed_ranges(effects, duration_ms)
    with TemporaryDirectory(prefix='.vietsub-edit-', dir=target.parent) as folder:
        staged = Path(folder)
        playlist = ['ffconcat version 1.0']
        elapsed = next_range = 0
        for index, (clip, chain, boundary) in enumerate(segments, 1):
            end = min(max(boundary, elapsed + 1), total - (count - index))
            frames = end - elapsed
            timed = []
            while next_range < len(timed_ranges):
                first, stop, effect_chain = timed_ranges[next_range]
                if first >= end:
                    break
                # n counts frames after the seek/trim, so use clip-local frame indices.
                lo, hi = max(first, elapsed) - elapsed, min(stop, end) - elapsed
                timed.extend(f"{name}={args + ':' if args else ''}enable='gte(n,{lo})*lt(n,{hi})'"
                             for name, args in effect_chain)
                if stop > end:
                    break
                next_range += 1
            name = f'clip-{index}.nut'
            status = f'Đang dựng clip {index}/{len(segments)}…'
            start, span = 5 + 88 * elapsed / total, 88 * frames / total
            job.progress(start, status)
            _render_clip(*inputs[clip.media_id], clip, chain, timed, frames, staged / name, job,
                         _progress(job, start, span, frames, status))
            # Use cumulative rounded microseconds to avoid drift at many joins.
            us = round(end * 1_000_000 / _FPS) - round(elapsed * 1_000_000 / _FPS)
            playlist.extend((f'file {name}', f'duration {us}us'))
            elapsed = end

        listing = staged / 'timeline.ffconcat'
        listing.write_text('\n'.join(playlist) + '\n', encoding='ascii')
        output = staged / 'timeline.mp4'
        job.run([*_FFMPEG, '-protocol_whitelist', 'file', '-format_whitelist', 'concat,nut',
                 '-f', 'concat', '-safe', '1', '-i', str(listing), '-map', '0:v:0', '-map', '0:a:0',
                 '-map_metadata', '-1', '-map_chapters', '-1', '-c:v', 'copy', '-c:a', 'aac',
                 '-aac_coder', 'twoloop', '-b:a', '192k', '-movflags', '+faststart', str(output)],
                line_callback=_progress(job, 93, 6, total, 'Đang ghép hình và tiếng…'))
        job.progress(99, 'Đang kiểm tra MP4…')
        streams = _probe(output, job)
        video = next((s for s in streams if s['codec_type'] == 'video'), {})
        if video.get('nb_frames') != str(total) or not any(s['codec_type'] == 'audio' for s in streams):
            raise RuntimeError('Bản xuất thiếu hình hoặc tiếng. Hãy kiểm tra lại video và mốc cắt.')
        job.check()
        try:
            if os.name == 'nt':
                os.rename(output, target)  # Windows rename is exclusive.
            else:
                os.link(output, target)  # Never replace an existing entry.
        except FileExistsError as exc:
            raise FileExistsError('Đích xuất đã tồn tại. Hãy chọn tên tệp MP4 khác.') from exc
    return dest
