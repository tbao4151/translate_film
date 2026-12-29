"""Render a local timeline snapshot, with a fast path for simple cuts."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory

from engine import Job, check_tools, is_deferred
from video_edit_effects import filters
from video_edit_audio import Sound, add_voice_input, mix_graph, outgoing_fades
from video_edit_voice import voice_pcm
from video_edit_project import (Clip, EffectBlock, Media, VIDEO_FORMATS, DEFAULT_MIXER,
                                needs_mix, ordered_clips, render_windows)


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


def _cut_video(clip, skip=0):
    # -noaccurate_seek retains the active frame before the in-point with
    # negative PTS. At t=0 fps picks the last such frame, not a future one.
    cut = clip.source_at(skip)
    pts = clip.speed.pts_expression(cut) if clip.speed else 'PTS'
    # AVTB (microseconds) cannot represent 1/30 s exactly. Upward sampling
    # would delay every third frame by a full frame at native 30 fps.
    return ['settb=1/9000000', f'trim=end={(clip.out_ms-cut)/1000:.3f}',
            f"setpts='max(0,{pts})'", 'tpad=stop_mode=clone:stop=2',
            f'fps=fps={_FPS}:start_time=0:round=up']


def _render_clip(source, video_index, audio_index, clip, chain, timed, frames, output, job, progress):
    samples = frames * _SAMPLES_PER_FRAME
    source_samples = (clip.out_ms - clip.in_ms) * (_SAMPLE_RATE // 1000)

    # Convert display aspect ratio (including non-square source pixels) to a
    # square-pixel picture, apply the clip effect, then add any black bars.
    video = [*_cut_video(clip), 'tpad=stop_mode=clone:stop=-1',
             f'trim=end_frame={frames}', 'setpts=PTS-STARTPTS',
             "scale=w='max(2,trunc(min(1280,720*dar)/2)*2)':h='max(2,trunc(min(720,1280/dar)/2)*2)'",
             'setsar=1', 'format=yuv420p',
             *(f'{name}={args}' if args else name for name, args in chain), *timed,
             'pad=1280:720:(ow-iw)/2:(oh-ih)/2:black', 'format=yuv420p']
    if audio_index is None:
        audio = f'anullsrc=r={_SAMPLE_RATE}:cl=stereo,atrim=end_sample={samples}'
    else:
        audio = (f'[0:{audio_index}]aresample={_SAMPLE_RATE}:async=1:first_pts=0,'
                 f'aformat=sample_rates={_SAMPLE_RATE}:channel_layouts=stereo,'
                 f'atrim=end_sample={source_samples},'
                 f'apad=whole_len={samples},atrim=end_sample={samples},asetpts=N/SR/TB')
    graph = f'[0:{video_index}]{",".join(video)}[v];{audio}[a]'
    # NUT retains exact PCM timing between clips. AAC is encoded only once,
    # avoiding encoder delay or silence at each join.
    cmd = [*_FFMPEG, '-filter_complex_threads', '2', *_LOCAL_VIDEO,
           '-noaccurate_seek', '-ss', f'{clip.in_ms / 1000:.3f}', '-i', str(source), '-filter_complex', graph,
           '-map', '[v]', '-map', '[a]', '-map_metadata', '-1', '-map_chapters', '-1',
           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-c:a', 'pcm_s16le',
           '-f', 'nut', str(output)]
    _run_graph(cmd, graph, output, job, progress)


def _run_graph(cmd, graph, output, job, progress):
    # CreateProcess limits the serialized command to 32767 UTF-16 units (including NUL).
    if len(subprocess.list2cmdline(cmd).encode('utf-16-le')) // 2 < 32767:
        job.run(cmd, line_callback=progress)
        return
    graph_path = output.with_suffix('.ffgraph')
    graph_path.write_text(graph, encoding='ascii')
    i = cmd.index('-filter_complex')
    cmd[i:i + 2] = ['-/filter_complex', str(graph_path)]
    if len(subprocess.list2cmdline(cmd).encode('utf-16-le')) // 2 >= 32767:
        raise ValueError('Đường dẫn quá dài để xuất. Hãy rút ngắn tên thư mục nguồn hoặc đích.')
    try:
        job.run(cmd, line_callback=progress)
    except RuntimeError as exc:
        if "Unrecognized option '/filter_complex'." not in str(exc).splitlines():
            raise
        # Older FFmpeg releases use this option instead of file indirection.
        cmd[i] = '-filter_complex_script'
        job.run(cmd, line_callback=progress)


def _join_parts(output, playlist, total, job):
    listing = output.parent / 'timeline.ffconcat'
    listing.write_text('\n'.join(playlist) + '\n', encoding='ascii')
    job.run([*_FFMPEG, '-protocol_whitelist', 'file', '-format_whitelist', 'concat,nut',
             '-f', 'concat', '-safe', '1', '-i', str(listing), '-map', '0:v:0', '-map', '0:a:0',
             '-map_metadata', '-1', '-map_chapters', '-1', '-c:v', 'copy', '-c:a', 'aac',
             '-aac_coder', 'twoloop', '-b:a', '192k', '-movflags', '+faststart', str(output)],
            line_callback=_progress(job, 93, 6, total, 'Đang ghép hình và tiếng…'))


def _render_scene(media, clips, effects, inputs, output, job, mixer, captions, voices):
    windows = tuple(render_windows(media, clips))
    length = windows[-1][1]
    total = max(1, (length * _FPS + 500) // 1000)
    # Nearest-frame rounding must not discard the last 1–16 ms of a take.
    for voice in voices:
        if voice.audio.factor:
            if voice.end_ms > length:
                raise ValueError('Giọng vượt cuối video, hãy dời lại.')
            total = max(total, (voice.end_ms * _FPS + 999) // 1000)
    fades = outgoing_fades(clips)
    playlist = ['ffconcat version 1.0']
    for index, (left, right, rows) in enumerate(windows):
        job.check()
        offset = left * _FPS // 1000
        end = total if right == length else right * _FPS // 1000
        part = output if len(windows) == 1 else output.parent / f'part-{index}.nut'
        progress = _progress(job, 5 + 88 * offset / total, 88 * (end-offset) / total,
                             end-offset, f'Đang ghép các lớp {index+1}/{len(windows)}…')
        _render_window(media, rows, effects, inputs, part, job, mixer, captions, voices,
                       left, right, length, end-offset, fades, progress)
        playlist.extend((f'file {part.name}', f'duration {round((end-offset)*1_000_000/_FPS)}us'))
    if len(windows) > 1:
        _join_parts(output, playlist, total, job)
    return total


def _render_window(media, rows, effects, inputs, output, job, mixer, captions, voices,
                   left, right, length, total, fades, progress):
    samples = total * _SAMPLES_PER_FRAME
    offset = left * _FPS // 1000
    cmd = [*_FFMPEG, '-filter_complex_threads', '2']
    graph = [f'color=black:s=1280x720:r=30,trim=end_frame={total}[base]']
    picture, sounds = 'base', []
    stills = {}
    for i, (absolute, clip) in enumerate(rows):
        job.check()
        start = absolute - left
        skip = max(0, -start)
        # If a join crosses the window, start xfade at its original offset
        # on a short pre-roll, then trim both pictures together.
        first = max(0, (start * _FPS + 999) // 1000)
        joining = clip.overlap_ms > skip and first < total
        path, video, audio = inputs[clip.media_id]
        if media[clip.media_id].image:
            # A single still, never an image sequence or a pattern from a manifest.
            from PIL import Image
            if path not in stills:
                with Image.open(path, formats=('PNG', 'JPEG')) as image:
                    if image.width * image.height > 32_000_000:
                        raise ValueError('Ảnh quá lớn.')
                    stills[path] = output.parent / f'still-{i}.png'
                    image.convert('RGBA').save(stills[path])
            cmd.extend(['-protocol_whitelist', 'file', '-f', 'png_pipe', '-i', str(stills[path])])
        else:
            cmd.extend([*_LOCAL_VIDEO, '-threads', '2', '-noaccurate_seek', '-ss', f'{clip.source_at(skip) / 1000:.3f}', '-i', str(path)])
        stop = ((start + clip.duration_ms) * _FPS + 999) // 1000
        # xfade's second input starts at local time zero; normal layers use timeline PTS.
        origin = 0 if joining else first
        w, h = 1280 * clip.scale / 100, 720 * clip.scale / 100
        still = media[clip.media_id].image
        timing = ['tpad=stop_mode=clone:stop=-1', f'trim=end_frame={max(1, stop-first)}',
                  f'setpts=PTS-STARTPTS+{origin}']
        chain = ['fps=30:start_time=0'] if still else _cut_video(clip, skip)
        if not still:
            chain.extend(timing)
        chain.extend([f"scale=w='max(2,trunc(min({w},{h}*dar)/2)*2)':h='max(2,trunc(min({h},{w}/dar)/2)*2)'",
                      'setsar=1', 'format=rgba'])
        chain.extend(f'{name}={args}' for name, args in filters(clip.effect, clip.effect_strength))
        # Scale and filter one still, then repeat it before any animated opacity.
        if still and clip.keyframes:
            chain.extend(timing)
        x, y, opacity = clip.x, clip.y, clip.opacity
        if clip.keyframes:
            from video_edit_keyframes import expression
            def source_clock(symbol):
                elapsed = f'{symbol}*1000+{skip if joining else -start}'
                if clip.speed:
                    return clip.speed.source_expression(clip.in_ms, elapsed)
                return f'{elapsed}+{clip.in_ms}'

            x = expression(clip.keyframes, 'x', source_clock('t'))
            y = expression(clip.keyframes, 'y', source_clock('t'))
            opacity = expression(clip.keyframes, 'opacity', source_clock('T'))
            chain.append("format=gbrap,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
                         f"a='alpha(X,Y)*({opacity})/100',format=rgba")
        else:
            chain.extend(['format=rgba', f'colorchannelmixer=aa={opacity / 100}'])
            if still:
                chain.extend(timing)
        graph.append(f'[{i}:{video}]' + ','.join(chain) + f'[layer{i}]')
        background = picture
        if joining:
            background = f'back{i}'
            graph.append(f'color=black:s=1280x720:r=30,trim=end_frame={total-first}[{background}]')
        graph.append(f"[{background}][layer{i}]overlay=x='W*({x})/100-w/2':y='H*({y})/100-h/2':"
                     f"eof_action=pass:enable='gte(t,{origin}/30)*lt(t,{origin+stop-first}/30)'[stack{i}]")
        if joining:
            outgoing, incoming = picture, f'stack{i}'
            pad = skip * _FPS // 1000
            if pad:
                for name in (outgoing, incoming):
                    graph.append(f'[{name}]tpad=start={pad}:start_mode=clone[pre{name}]')
                outgoing, incoming = f'pre{outgoing}', f'pre{incoming}'
            tail = f',trim=start_frame={pad},setpts=PTS-STARTPTS' if pad else ''
            graph.append(f'[{outgoing}][{incoming}]xfade=transition={clip.transition}:'
                         f'duration={clip.overlap_ms / 1000:.3f}:offset={first/_FPS:.9f}{tail}[join{i}]')
            picture = f'join{i}'
        else:
            picture = f'stack{i}'
        if audio is not None:
            gain = clip.audio.factor * mixer[clip.track_index].factor
            sounds.append(Sound(f'{i}:{audio}', clip, max(0, start), gain, skip, fades.get(clip.id, 0)))
    for first, stop, chain in _timed_ranges(effects, length):
        first, stop = max(0, first-offset), min(total, stop-offset)
        if first >= stop:
            continue
        for name, args in chain:
            graph.append(f"[{picture}]{name}={args}:enable='gte(n,{first})*lt(n,{stop})'[fx{len(graph)}]")
            picture = f'fx{len(graph)-1}'
    if captions:
        from video_edit_captions import write_subtitles
        track = output.parent / 'captions.nut'
        write_subtitles(track, captions, total, _FPS, job, offset=offset)
        cmd.extend(['-protocol_whitelist', 'file', '-f', 'nut', '-i', str(track)])
        graph.append(f'[{picture}][{len(rows)}:v]overlay=y=H-h[subtitled]')
        picture = 'subtitled'
    graph.append(f'[{picture}]format=yuv420p[v]')
    voice_index = None
    if voices:
        lane = output.parent / 'voice.f32le'
        with lane.open('wb') as dest:
            for chunk in voice_pcm(voices, captions, left, length, job=job, stop_ms=right):
                dest.write(chunk)
        voice_index = len(rows) + int(bool(captions))
        add_voice_input(cmd, lane)
    graph.extend(mix_graph(sounds, samples, voice_index))
    filters_text = ';'.join(graph)
    cmd.extend(['-filter_complex', filters_text, '-map', '[v]', '-map', '[a]', '-map_metadata', '-1',
                '-map_chapters', '-1', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20'])
    if output.suffix == '.nut':
        cmd.extend(['-c:a', 'pcm_s16le', '-f', 'nut'])
    else:
        cmd.extend(['-c:a', 'aac', '-aac_coder', 'twoloop', '-b:a', '192k', '-movflags', '+faststart'])
    cmd.append(str(output))
    _run_graph(cmd, filters_text, output, job, progress)


def export_timeline(media: dict[str, Media], clips: tuple[Clip, ...], dest: Path, job: Job,
                    effects: tuple[EffectBlock, ...] = (), *, mixer=DEFAULT_MIXER, captions=(), voices=()) -> Path:
    """Export a timeline snapshot; leave sources and existing outputs untouched."""
    job.check()
    if not clips:
        raise ValueError('Timeline chưa có clip để xuất.')
    for caption in captions:
        if is_deferred(caption.text):
            raise ValueError(f'Câu ở {caption.start_ms/1000:.3f} s còn [CHƯA DỊCH]. Hãy sửa trước khi xuất.')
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
            if item.image:
                inputs[clip.media_id] = (path, 0, None)
                continue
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

    with TemporaryDirectory(prefix='.vietsub-edit-', dir=target.parent) as folder:
        staged = Path(folder)
        output = staged / 'timeline.mp4'
        if voices or captions or needs_mix(clips, mixer) or any(c.advanced or media[c.media_id].image for c in clips):
            total = _render_scene(media, ordered_clips(clips), effects, inputs, output, job, mixer, captions, voices)
        else:
            count = len(segments)
            # Round cumulative cuts, reserving at least one frame per clip.
            total = max(count, segments[-1][2])
            timed_ranges = _timed_ranges(effects, duration_ms)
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

            _join_parts(output, playlist, total, job)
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
