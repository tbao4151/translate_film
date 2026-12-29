"""Run optional Vietnamese speech synthesis outside the app environment."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import wave
from collections.abc import Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from engine import NO_WINDOW, Job
from omnivoice_worker import (MAX_FRAMES, MODEL_FILES, OFFLINE_ENV, OMNIVOICE_VERSION, RATE, VoiceDesign,
                              check_model_files, checked_steps, checked_texts, checked_voice_options)

WORKER_PATH = Path(__file__).resolve().with_name('omnivoice_worker.py')
VOICE_SAMPLE_TEXT = 'Xin chào, đây là mẫu giọng tiếng Việt. Chúc bạn một ngày tốt lành!'


@dataclass(frozen=True)
class OmniVoiceConfig:
    python: Path
    model_dir: Path
    num_step: int = 16
    voice: str = 'auto'
    speed: float = 1.0
    design: VoiceDesign | None = None


def validate_config(config: OmniVoiceConfig) -> None:
    """Check the local installation without launching Python or loading weights."""
    python = Path(config.python)
    if not python.is_file() or not os.access(python, os.X_OK) or (os.name == 'nt' and python.suffix.lower() != '.exe'):
        raise ValueError('OmniVoice: hãy chọn tệp Python của môi trường OmniVoice riêng.')
    checked_steps(config.num_step)
    checked_voice_options(config.voice, config.speed, config.design)
    check_model_files(Path(config.model_dir))


def _stop_worker(process):
    if process.poll() is not None:
        return
    if os.name == 'nt':
        # A Windows venv python.exe launches the base interpreter as its child.
        taskkill = Path(os.environ['SystemRoot']) / 'System32' / 'taskkill.exe'
        try:
            subprocess.run([str(taskkill), '/PID', str(process.pid), '/T', '/F'], timeout=5,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            pass
    if process.poll() is None:
        process.kill()
    process.wait()


def _run_worker(config, job_dir, manifest, audio_dir, count, job):
    command = [os.path.abspath(config.python), '-I', str(WORKER_PATH), str(Path(config.model_dir).resolve()),
               str(manifest), str(audio_dir), str(config.num_step), config.voice, str(float(config.speed))]
    if config.design is not None:
        command.extend(config.design.tokens())
    job.check()
    with tempfile.TemporaryFile(dir=job_dir) as log:
        with subprocess.Popen(command, cwd=job_dir, env={**os.environ, **OFFLINE_ENV},
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log,
                              creationflags=NO_WINDOW) as process:
            try:
                while True:
                    job.check()
                    try:
                        status = process.wait(timeout=.1)
                    except subprocess.TimeoutExpired:
                        continue
                    break
            finally:
                _stop_worker(process)
        job.check()
        if status:
            log.seek(max(0, log.seek(0, os.SEEK_END) - 4096))
            for line in reversed(log.read().splitlines()):
                prefix = b'OMNIVOICE_ERROR CUE '
                if line.startswith(prefix):
                    number = line[len(prefix):]
                    if number.isdigit() and len(number) <= 2 and 1 <= int(number) <= count:
                        raise RuntimeError(f'OmniVoice: không tạo được âm thanh cho câu {int(number)}.')
                elif line == b'OMNIVOICE_ERROR ENVIRONMENT':
                    raise RuntimeError('OmniVoice: không nạp được thư viện trong môi trường riêng (cần bản 0.2.1).')
                elif line == b'OMNIVOICE_ERROR MODEL':
                    raise RuntimeError('OmniVoice: không nạp được model cục bộ trên CPU.')
                elif line == b'OMNIVOICE_ERROR INPUT':
                    raise RuntimeError('OmniVoice: dữ liệu tác vụ hoặc tệp model cục bộ không hợp lệ.')
            raise RuntimeError(f'OmniVoice: tiến trình tạo giọng bị lỗi ({status}).')


def _validate_wav(path, number, job):
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError('Missing regular WAV file')
        with wave.open(str(path), 'rb') as wav:
            frames = wav.getnframes()
            if wav.getparams()[:3] != (1, 2, RATE) or not 0 < frames <= MAX_FRAMES:
                raise ValueError('Invalid WAV format or length')
            signal = False
            while frames:
                job.check()
                count = min(frames, RATE)
                data = wav.readframes(count)
                if len(data) != 2 * count:
                    raise ValueError('Truncated WAV data')
                signal = signal or any(data)
                frames -= count
            if not signal:
                raise ValueError('Silent WAV data')
    except (EOFError, OSError, ValueError, wave.Error) as exc:
        raise RuntimeError(f'OmniVoice: WAV câu {number} bị thiếu, im lặng hoặc không đúng định dạng.') from exc


def synthesize(config: OmniVoiceConfig, texts: Sequence[str], out: Path, job: Job) -> list[Path]:
    """Synthesize a bounded batch into unused WAV filenames in the caller's directory."""
    job.check()
    if not isinstance(texts, Sequence):
        raise ValueError('OmniVoice: cần danh sách lời thoại.')
    texts = checked_texts(texts)
    if not texts:
        return []
    validate_config(config)
    out = Path(out)
    paths = [out / f'{number:06}.wav' for number in range(1, len(texts) + 1)]
    target = out.resolve()
    if target.exists() and not target.is_dir():
        raise NotADirectoryError(target)
    for path in paths:
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    published = []
    created_target = False
    try:
        with tempfile.TemporaryDirectory(prefix='.omnivoice-', dir=target.parent) as temp:
            work = Path(temp)
            manifest = work / 'texts.json'
            manifest.write_text(json.dumps(texts, ensure_ascii=False), encoding='utf-8')
            audio = work / 'audio'
            audio.mkdir()
            _run_worker(config, work, manifest, audio, len(paths), job)
            for number, path in enumerate(paths, 1):
                _validate_wav(audio / path.name, number, job)
            job.check()
            try:
                target.mkdir()
                created_target = True
            except FileExistsError:
                if not target.is_dir():
                    raise
            for path in paths:
                job.check()
                dest = target / path.name
                # Same volume: link a complete file atomically without replacing an existing name.
                os.link(audio / path.name, dest)
                published.append(dest)
        job.check()
    except BaseException:
        for path in published:
            path.unlink(missing_ok=True)
        if created_target:
            try:
                target.rmdir()
            except OSError:
                pass  # Keep any unrelated files that appeared during the job.
        raise
    return paths


def _preview_player():
    player = shutil.which('ffplay')
    if player is None:
        raise ValueError('Không tìm thấy ffplay. Hãy cài bản FFmpeg có ffplay để nghe thử.')
    return player


def _play_preview(player, wav, job, on_playing):
    job.check()
    on_playing()
    # The only input FFplay can access is the generated local PCM WAV.
    try:
        job.run([player, '-hide_banner', '-v', 'error', '-nodisp', '-autoexit',
                 '-protocol_whitelist', 'file', '-f', 'wav', wav], quiet=True)
    except (OSError, RuntimeError) as exc:
        job.check()
        raise RuntimeError('Không phát được âm thanh nghe thử bằng ffplay. Kiểm tra thiết bị âm thanh.') from exc


def listen_to_line(config: OmniVoiceConfig, text: str, job: Job, *, on_playing) -> None:
    """Play one generated PCM clip locally, cancellably, without keeping it."""
    job.check()
    player = _preview_player()
    with tempfile.TemporaryDirectory(prefix='vietsub-voice-test-') as temp:
        wav, = synthesize(config, [text], Path(temp) / 'speech', job)
        _play_preview(player, wav, job, on_playing)


def _voice_sample_key(config):
    steps = checked_steps(config.num_step)
    options = checked_voice_options(config.voice, config.speed, config.design)
    model = Path(config.model_dir).resolve()
    check_model_files(model)
    files = []
    for name in MODEL_FILES:
        stat = (model / name).stat()
        files.append((name, stat.st_size, stat.st_mtime_ns))
    # Use the same effective synthesis options as the worker, not UI labels.
    signature = ('voice-sample-v1', OMNIVOICE_VERSION, 'vi', VOICE_SAMPLE_TEXT, steps, options,
                 os.path.abspath(config.python), str(model), files)
    return hashlib.sha256(json.dumps(signature, sort_keys=True).encode('utf-8')).hexdigest()


def _save_voice_sample(source, dest, job):
    staged = None
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dest.parent, suffix='.tmp', delete=False) as tmp:
            staged = Path(tmp.name)
            with source.open('rb') as stream:
                shutil.copyfileobj(stream, tmp)
        job.check()
        os.replace(staged, dest)
    finally:
        if staged is not None:
            with suppress(OSError):
                staged.unlink(missing_ok=True)


@contextmanager
def voice_sample(config: OmniVoiceConfig, job: Job, *, cache_dir: Path | None = None):
    """Yield a validated local WAV for the fixed demo, never for project dialogue."""
    job.check()
    if cache_dir is None:
        local_data = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / '.local/share')))
        root = Path(os.environ.get('VIETSUB_DATA', str(local_data / 'VietsubStudio')))
        cache_dir = root / 'voice-sample-cache'
    key = _voice_sample_key(config)
    cached = Path(cache_dir) / (key + '.wav')
    try:
        _validate_wav(cached, 1, job)
    except RuntimeError:
        pass  # Missing or corrupted: regenerate before replacing the cache entry.
    else:
        job.check()
        yield cached
        return

    with tempfile.TemporaryDirectory(prefix='vietsub-voice-sample-') as temp:
        wav, = synthesize(config, [VOICE_SAMPLE_TEXT], Path(temp) / 'speech', job)
        job.check()
        # Cache only if the model can still be identified and has not changed.
        try:
            current_key = _voice_sample_key(config)
        except (OSError, ValueError):
            current_key = None
        if current_key == key:
            with suppress(OSError):
                _save_voice_sample(wav, cached, job)
        job.check()
        yield wav


def listen_to_voice_sample(config: OmniVoiceConfig, job: Job, *, on_playing,
                           cache_dir: Path | None = None) -> None:
    """Play the fixed Vietnamese demo for these voice settings, generating it only on a cache miss."""
    job.check()
    player = _preview_player()
    with voice_sample(config, job, cache_dir=cache_dir) as wav:
        _play_preview(player, wav, job, on_playing)
