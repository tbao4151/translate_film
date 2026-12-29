"""Shared local FFmpeg mixer for the editor's PCM monitor and AAC export."""
from pathlib import Path
import shutil
import stat
import subprocess

from engine import NO_WINDOW
from video_edit_project import VIDEO_FORMATS, ordered_clips, placements


def mix_graph(sounds, samples):
    """Each source is already sought to the first sample needed for this window."""
    graph = [f'anullsrc=r=48000:cl=stereo,atrim=end_sample={samples}[bed]']
    labels = ['[bed]']
    for stream, delay, duration, gain in sounds:
        if not gain:
            continue
        label = f'[sound{len(labels)}]'
        graph.append(f'[{stream}]aresample=48000:async=1:first_pts=0,'
                     'aformat=sample_fmts=fltp:channel_layouts=stereo,'
                     f'atrim=end_sample={duration * 48},asetpts=N/SR/TB,'
                     f'volume={gain},adelay={delay}:all=1{label}')
        labels.append(label)
    # Keep solo levels constant as other clips start/end. Limit peaks without adding latency.
    graph.append(''.join(labels) + f'amix=inputs={len(labels)}:duration=first:normalize=0,'
                 f'alimiter=limit=0.95:level=0:latency=1,apad=whole_len={samples},atrim=end_sample={samples}[a]')
    return graph


def mix_command(media, clips, mixer, position):
    timeline = tuple(placements(ordered_clips(clips)))
    end = max((start + c.duration_ms for start, c in timeline), default=0)
    if type(position) is not int or not 0 <= position < end:
        raise ValueError('Mốc phát ngoài timeline.')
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
                    '-ss', f'{(clip.in_ms + skip) / 1000:.3f}', '-i', str(path)])
        sounds.append((f'{len(sounds)}:a:0', max(0, start - position), clip.duration_ms - skip, gain))
    graph = ';'.join(mix_graph(sounds, (end - position) * 48))
    return [*cmd, '-filter_complex', graph, '-map', '[a]', '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1']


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

    def play(self, source, start_ms, duration_ms):
        self._start(audio_command(source, start_ms, duration_ms))

    def play_mix(self, media, clips, mixer, position):
        self._start(mix_command(media, clips, mixer, position))

    def _start(self, command):
        self.stop()
        ffplay = shutil.which('ffplay')
        if not ffplay:
            raise OSError('Không tìm thấy FFplay. Chỉ xem được hình.')
        options = {'stderr': subprocess.DEVNULL, 'creationflags': NO_WINDOW}
        self.decoder = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, **options)
        try:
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
        if self.player is not None and self.player.poll() not in (None, 0):
            self.stop()
            return 'Không mở được thiết bị phát hoặc giải mã luồng tiếng. Kiểm tra thiết bị và FFplay.'
        if self.decoder is not None and self.decoder.poll() not in (None, 0):
            self.stop()
            return 'Không đọc được luồng tiếng đầu tiên. Kiểm tra tệp video và FFmpeg.'
        return None

    def stop(self):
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
                    pass
