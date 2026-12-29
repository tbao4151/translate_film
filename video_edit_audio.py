"""Stream the first local audio track to FFplay without a rendered preview file."""
from pathlib import Path
import shutil
import stat
import subprocess

from engine import NO_WINDOW
from video_edit_project import VIDEO_FORMATS


def audio_command(source, start_ms, duration_ms):
    path = Path(source)
    if not path.is_absolute() or str(path).startswith(('\\\\', '//')):
        raise ValueError('Chỉ phát tiếng từ tệp video cục bộ.')
    path = path.resolve(strict=True)
    if str(path).startswith(('\\\\', '//')) or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('Chỉ phát tiếng từ tệp video cục bộ.')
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
        self.stop()
        ffplay = shutil.which('ffplay')
        if not ffplay:
            raise OSError('Không tìm thấy FFplay. Chỉ xem được hình.')
        command = audio_command(source, start_ms, duration_ms)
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
