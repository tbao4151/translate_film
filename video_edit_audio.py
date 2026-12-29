"""Shared local FFmpeg mixer for the editor's PCM monitor and AAC export."""
from dataclasses import dataclass
import errno
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import threading

from engine import NO_WINDOW
from video_edit_voice import voice_pcm
from video_edit_project import Clip, VIDEO_FORMATS, ordered_clips, render_windows


@dataclass(frozen=True)
class Sound:
    stream: str
    clip: Clip
    delay: int
    gain: float
    skip: int = 0
    fade_out: int = 0


def outgoing_fades(clips):
    return {a.id: b.overlap_ms for a, b in zip(clips, clips[1:]) if b.overlap_ms}


def _tempo(rate):
    # Avoid dropping samples at rates > 2, and atempo's lower bound of 0.5.
    if 0.5 <= rate <= 2:
        return [f'atempo={rate:.10f}']
    return [f'atempo={rate**0.5:.10f}'] * 2


def _retime(graph, stream, clip, skip, name):
    """Use consecutive windows of the same source clock as the video.

    Lock each window to its target sample count so atempo rounding never
    accumulates across a ramp. The extra input covers its analysis window.
    """
    origin = clip.source_at(skip)
    length = clip.duration_ms - skip
    speed = clip.speed
    count = 1 if speed.start == speed.end else max(1, min(48, length // 250, (clip.out_ms-origin) // 120))
    cuts = [skip + round(i * length / count) for i in range(count + 1)]
    inputs = [f'[{name}in{i}]' for i in range(count)]
    graph.append(f'[{stream}]aresample=48000:async=1:first_pts=0,aformat=sample_fmts=fltp:channel_layouts=stereo,'
                 f'atrim=end_sample={(clip.out_ms-origin)*48},asplit={count}' + ''.join(inputs))
    outputs = []
    for i, (left, right) in enumerate(zip(cuts, cuts[1:])):
        a, b = clip.source_at(left), clip.source_at(right)
        rate = min(4, max(.25, (b-a) / (right-left)))
        samples = (right-left)*48
        chain = [f'atrim=start_sample={(a-origin)*48}:end_sample={(b-origin+50)*48}', 'asetpts=N/SR/TB',
                 *_tempo(rate), f'apad=whole_len={samples}', f'atrim=end_sample={samples}', 'asetpts=N/SR/TB']
        outputs.append(f'[{name}part{i}]')
        graph.append(inputs[i] + ','.join(chain) + outputs[-1])
    graph.append(''.join(outputs) + f'concat=n={count}:v=0:a=1[{name}]')
    return name


def add_voice_input(cmd, source):
    protocol = 'pipe' if source == 'pipe:0' else 'file'
    cmd.extend(['-protocol_whitelist', protocol, '-f', 'f32le', '-ar', '24000', '-ac', '1',
                '-probesize', '32', '-analyzeduration', '1', '-i', str(source)])


def mix_graph(sounds, samples, voice_index=None):
    """Apply the fades on clip time even when preview starts inside a join."""
    graph = [f'anullsrc=r=48000:cl=stereo,atrim=end_sample={samples}[bed]']
    labels = ['[bed]']
    for sound in sounds:
        if not sound.gain:
            continue
        c = sound.clip
        label = f'[sound{len(labels)}]'
        stream = sound.stream
        if c.speed:
            stream = _retime(graph, stream, c, sound.skip, f'rate{len(labels)}')
            chain = []
        else:
            chain = ['aresample=48000:async=1:first_pts=0', 'aformat=sample_fmts=fltp:channel_layouts=stereo',
                     f'atrim=end_sample={(c.duration_ms - sound.skip) * 48}']
        chain.append(f'asetpts=(N+{sound.skip*48})/SR/TB')
        if c.overlap_ms:
            chain.append(f'afade=t=in:ns={c.overlap_ms * 48}')
        if sound.fade_out:
            chain.append(f'afade=t=out:ss={(c.duration_ms - sound.fade_out)*48}:ns={sound.fade_out*48}')
        chain.extend(['asetpts=N/SR/TB', f'volume={sound.gain}', f'adelay={sound.delay}:all=1'])
        graph.append(f'[{stream}]' + ','.join(chain) + label)
        labels.append(label)
    if voice_index is not None:
        graph.append(f'[{voice_index}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,'
                     f'atrim=end_sample={samples},asetpts=N/SR/TB[voice]')
        labels.append('[voice]')
    # Keep solo levels constant as other clips start/end. Limit peaks without adding latency.
    graph.append(''.join(labels) + f'amix=inputs={len(labels)}:duration=first:normalize=0,'
                 f'alimiter=limit=0.95:level=0:latency=1,apad=whole_len={samples},atrim=end_sample={samples}[a]')
    return graph


def mix_command(media, clips, mixer, position):
    command, chunks = preview_mix(media, clips, mixer, position)
    if chunks is not None:
        raise ValueError('Cần phát theo từng phần bằng preview_mix.')
    return command


def preview_mix(media, clips, mixer, position, voices=(), captions=()):
    clips = ordered_clips(clips)
    fades = outgoing_fades(clips)
    windows = tuple(render_windows(media, clips, position))
    length = windows[-1][1]

    def commands():
        for start, end, timeline in windows:
            yield _mix_window(media, timeline, mixer, start, end, fades, voices, captions, length)

    if len(windows) == 1:
        return next(commands())
    # One player for the entire stream. Feed it successive sample-counted
    # windows, without opening the sources of the next window until needed.
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-protocol_whitelist', 'pipe',
           '-f', 's16le', '-ar', '48000', '-ac', '2', '-probesize', '32', '-analyzeduration', '1',
           '-i', 'pipe:0', '-c:a', 'copy', '-f', 's16le', 'pipe:1']
    return cmd, _window_pcm(commands())


def _mix_window(media, timeline, mixer, position, end, fades, voices, captions, length):
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-filter_complex_threads', '2']
    sounds = []
    for start, clip in timeline:
        item = media[clip.media_id]
        gain = clip.audio.factor * mixer[clip.track_index].factor
        skip = max(0, position - start)
        if item.image or item.has_audio is False or not gain or skip >= clip.duration_ms:
            continue
        path = _local_source(item.path)
        if item.has_audio is None:  # Early manifests did not record stream presence.
            import av
            with av.open(str(path), options={'protocol_whitelist': 'file', 'format_whitelist': VIDEO_FORMATS}) as source:
                if not source.streams.audio:
                    continue
        cmd.extend(['-protocol_whitelist', 'file', '-format_whitelist', VIDEO_FORMATS,
                    '-ss', f'{clip.source_at(skip) / 1000:.3f}', '-i', str(path)])
        sounds.append(Sound(f'{len(sounds)}:a:0', clip, max(0, start - position), gain, skip, fades.get(clip.id, 0)))
    chunks = None
    if voices:
        add_voice_input(cmd, 'pipe:0')
        chunks = voice_pcm(voices, captions, position, length, stop_ms=end)
    graph = ';'.join(mix_graph(sounds, (end - position) * 48, len(sounds) if voices else None))
    cmd.extend(['-filter_complex', graph, '-map', '[a]', '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1'])
    return cmd, chunks


def _short_command(command, folder):
    if len(subprocess.list2cmdline(command).encode('utf-16-le')) < 65534:
        return command
    index = command.index('-filter_complex')
    graph = Path(folder) / 'mix.ffgraph'
    graph.write_text(command[index+1], encoding='ascii')
    command[index:index+2] = ['-/filter_complex', str(graph)]
    if len(subprocess.list2cmdline(command).encode('utf-16-le')) >= 65534:
        raise ValueError('Đường dẫn quá dài để phát. Hãy rút ngắn tên thư mục nguồn.')
    return command


def _window_pcm(commands):
    with tempfile.TemporaryDirectory(prefix='vietsub-audio-') as folder:
        for cmd, chunks in commands:
            source = subprocess.PIPE if chunks is not None else subprocess.DEVNULL
            with subprocess.Popen(_short_command(cmd, folder), stdin=source, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, creationflags=NO_WINDOW) as decoder:
                feeder = None
                try:
                    if chunks is not None:
                        feeder = threading.Thread(target=_feed_voice, args=(decoder.stdin, chunks), daemon=True)
                        feeder.start()
                    while data := decoder.stdout.read(16384):
                        yield data
                    if decoder.wait():
                        raise ValueError('Không giải mã được một đoạn trong bản trộn.')
                finally:
                    if decoder.poll() is None:
                        decoder.kill()
                    if feeder:
                        feeder.join()


def _feed_voice(pipe, chunks, failure=None):
    try:
        with pipe:
            for chunk in chunks:
                pipe.write(chunk)
    except (OSError, ValueError, RuntimeError) as exc:
        # When a seek kills the reader, Windows can report EINVAL on flush
        # rather than EPIPE (same behavior as subprocess.communicate).
        if isinstance(exc, OSError) and exc.errno in (errno.EPIPE, errno.EINVAL):
            return
        if failure is None:
            raise
        failure.set()
    finally:
        if hasattr(chunks, 'close'):
            chunks.close()


def _local_source(source):
    path = Path(source)
    if not path.is_absolute() or str(path).startswith(('\\\\', '//')):
        raise ValueError('Chỉ phát tiếng từ tệp video cục bộ.')
    path = path.resolve(strict=True)
    if str(path).startswith(('\\\\', '//')) or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('Chỉ phát tiếng từ tệp video cục bộ.')
    return path


def audio_command(source, start_ms, duration_ms):
    path = _local_source(source)
    if type(start_ms) is not int or type(duration_ms) is not int or start_ms < 0 or duration_ms <= 0:
        raise ValueError('Mốc phát âm thanh không hợp lệ.')
    return ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
            '-protocol_whitelist', 'file', '-format_whitelist', VIDEO_FORMATS,
            '-ss', f'{start_ms / 1000:.3f}', '-i', str(path), '-map', '0:a:0',
            '-vn', '-sn', '-dn', '-af', 'aresample=48000:async=1:first_pts=0,apad',
            '-t', f'{duration_ms / 1000:.3f}', '-ac', '2', '-ar', '48000',
            '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1']


class PreviewAudio:
    def __init__(self):
        self.decoder = self.player = None
        self._graph_dir = None
        self._feed_failed = threading.Event()

    def play(self, source, start_ms, duration_ms):
        self._start(audio_command(source, start_ms, duration_ms))

    def play_mix(self, media, clips, mixer, position, voices=(), captions=()):
        self._start(*preview_mix(media, clips, mixer, position, voices, captions))

    def _start(self, command, chunks=None):
        self.stop()
        ffplay = shutil.which('ffplay')
        if not ffplay:
            raise OSError('Không tìm thấy FFplay. Chỉ xem được hình.')
        options = {'stderr': subprocess.DEVNULL, 'creationflags': NO_WINDOW}
        try:
            if '-filter_complex' in command and len(subprocess.list2cmdline(command).encode('utf-16-le')) >= 65534:
                # Keep stdin free for speech; only the filter graph goes on disk.
                self._graph_dir = tempfile.TemporaryDirectory(prefix='vietsub-mix-', ignore_cleanup_errors=True)
                _short_command(command, self._graph_dir.name)
            source = subprocess.PIPE if chunks is not None else subprocess.DEVNULL
            self.decoder = subprocess.Popen(command, stdin=source, stdout=subprocess.PIPE, **options)
            if chunks is not None:
                threading.Thread(target=_feed_voice, args=(self.decoder.stdin, chunks, self._feed_failed),
                                 daemon=True).start()
            self.player = subprocess.Popen(
                [ffplay, '-hide_banner', '-loglevel', 'error', '-nodisp', '-autoexit',
                 '-protocol_whitelist', 'pipe', '-f', 's16le', '-ar', '48000',
                 '-ch_layout', 'stereo', '-probesize', '32', '-analyzeduration', '1', '-i', 'pipe:0'],
                stdin=self.decoder.stdout, stdout=subprocess.DEVNULL, **options)
        except OSError:
            self.stop()
            raise
        finally:
            if self.decoder is not None:
                self.decoder.stdout.close()

    def poll_error(self):
        if self._feed_failed.is_set():
            self.stop()
            return 'Không đọc được bản trộn. Kiểm tra các tệp nguồn và FFmpeg.'
        if self.player is not None and self.player.poll() not in (None, 0):
            self.stop()
            return 'Không mở được thiết bị phát hoặc giải mã luồng tiếng. Kiểm tra thiết bị và FFplay.'
        if self.decoder is not None and self.decoder.poll() not in (None, 0):
            self.stop()
            return 'Không đọc được luồng tiếng đầu tiên. Kiểm tra tệp video và FFmpeg.'
        return None

    def stop(self):
        self._feed_failed = threading.Event()  # Ignore late failures from a previous seek.
        player, decoder = self.player, self.decoder
        self.player = self.decoder = None
        for process in (player, decoder):
            if process is not None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
        # Reap both children; the small bound also keeps stop safe on the Tk thread.
        for process in (player, decoder):
            if process is not None:
                if process.stdout is not None:
                    process.stdout.close()
                try:
                    process.wait(timeout=.02)
                except subprocess.TimeoutExpired:
                    threading.Thread(target=process.wait, daemon=True).start()
        if self._graph_dir is not None:
            self._graph_dir.cleanup()
            self._graph_dir = None
