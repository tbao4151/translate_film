"""Immutable, local OmniVoice takes and a streaming mono lane for both mixers."""
from dataclasses import dataclass, replace
import hashlib
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import uuid4

import engine
from omnivoice_worker import MAX_CUES, MAX_FRAMES, RATE, checked_texts
from video_dub_timeline import _fit_audio, _read_pcm


@dataclass(frozen=True)
class AudioLevel:
    gain: int = 100
    muted: bool = False

    def __post_init__(self):
        if type(self.gain) is not int or not 0 <= self.gain <= 200 or type(self.muted) is not bool:
            raise ValueError('Âm lượng phải là số nguyên 0–200%, trạng thái tắt tiếng phải là bật/tắt.')

    @property
    def factor(self):
        return 0 if self.muted else self.gain / 100


@dataclass(frozen=True)
class Voice:
    id: str  # One take per caption occurrence, not per distinct sentence.
    text: str
    start_ms: int
    frames: int
    path: Path
    digest: str
    audio: AudioLevel = AudioLevel()
    unavailable: bool = False

    def __post_init__(self):
        checked_texts([self.text])
        if (not isinstance(self.id, str) or not self.id.strip() or not isinstance(self.audio, AudioLevel)
                or type(self.frames) is not int or not 0 < self.frames <= MAX_FRAMES
                or type(self.start_ms) is not int or self.start_ms < 0 or self.end_ms > 2**31 - 1
                or not re.fullmatch('[0-9a-f]{64}', self.digest)):
            raise ValueError('Thông tin đoạn giọng không hợp lệ.')
        if (not self.path.is_absolute() or str(self.path).startswith(('\\', '//'))
                or not re.fullmatch(r'[0-9a-f]{32}\.wav', self.path.name)):
            raise ValueError('Cần WAV cục bộ do bàn dựng tạo.')

    @property
    def end_ms(self):
        return self.start_ms + (self.frames * 1000 + RATE - 1) // RATE

    def problem(self, caption, duration_ms):
        if self.unavailable:
            return 'Thiếu hoặc sai WAV, hãy tạo lại giọng.'
        if not caption or caption.partial or caption.text != self.text:
            return 'Lời đã đổi, hãy tạo lại giọng.'
        if self.end_ms > duration_ms:
            return 'Giọng vượt cuối video, hãy dời lại.'
        return ''


def ordered_voices(rows, captions):
    rows = tuple(sorted(rows, key=lambda v: v.start_ms))
    keys = {v.id for v in rows}
    if len(keys) != len(rows) or not keys.issubset({c.id for c in captions}):
        raise ValueError('Giọng bị trùng hoặc thiếu câu phụ đề.')
    if any(a.end_ms > b.start_ms for a, b in zip(rows, rows[1:])):
        raise ValueError('Hai đoạn giọng chồng nhau. Hãy dời đoạn hoặc rút ngắn lời.')
    return rows


def voice_folder(manifest):
    parent = Path(manifest).absolute().parent
    if str(parent).startswith(('\\', '//')):
        raise ValueError('Chỉ tạo giọng trong dự án trên máy.')
    root = parent.resolve() / 'voices'
    if str(root).startswith(('\\', '//')) or root.is_symlink() or root.resolve() != root:
        raise ValueError('Thư mục giọng phải nằm trong dự án trên máy.')
    return root


def _pcm(path, frames):
    if path.is_symlink() or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError('Không tìm thấy WAV cục bộ.')
    with _read_pcm(path, 'giọng Việt') as pcm:
        if pcm.getnframes() != frames:
            raise ValueError('Độ dài WAV đã đổi.')
        data = pcm.readframes(frames)
        if len(data) != frames * 2:
            raise ValueError('WAV không đầy đủ.')
        return data


def _verified_pcm(voice):
    data = _pcm(voice.path, voice.frames)
    if hashlib.sha256(data).hexdigest() != voice.digest:
        raise ValueError('Nội dung WAV đã đổi.')
    return data


def load_voice(folder, row):
    # Reject even absolute paths into this directory: JSON only owns a basename.
    name = row['path']
    if not isinstance(name, str) or not re.fullmatch(r'[0-9a-f]{32}\.wav', name):
        raise ValueError('Tên WAV không hợp lệ.')
    voice = Voice(row['id'], row['text'], row['start_ms'], row['frames'], folder / name,
                  row['digest'], AudioLevel(**row['audio']))
    try:
        _verified_pcm(voice)
    except (OSError, ValueError, RuntimeError):
        # Keep the project editable even if the user has lost a take.
        return replace(voice, unavailable=True)
    return voice


def generate_voices(manifest, captions, existing, duration_ms, config, job):
    """Return just the new assets. Never overwrite the active or an undoable take."""
    from video_dubbing import synthesize

    job.check()
    old = {v.id: v for v in existing}
    for i, c in enumerate(captions, 1):
        if engine.is_deferred(c.text):
            raise ValueError(f'Câu ở {c.start_ms/1000:.3f} s còn [CHƯA DỊCH]. Hãy sửa trước khi tạo giọng.')
        if c.partial:
            raise ValueError(f'Câu {i} bị cắt. Hãy sửa lại phần lời còn giữ trước khi tạo giọng.')
        if c.end_ms > duration_ms:
            raise ValueError(f'Câu {i} vượt cuối video. Hãy sửa mốc trước khi tạo giọng.')
        checked_texts([c.text])
    folder = voice_folder(manifest)
    folder.mkdir(parents=True, exist_ok=True)
    result = []
    try:
        with TemporaryDirectory(dir=folder, prefix='.creating-') as work:
            for offset in range(0, len(captions), MAX_CUES):
                batch = captions[offset:offset + MAX_CUES]
                job.progress(100 * offset / len(captions),
                             f'OmniVoice · câu {offset + 1}–{offset + len(batch)}/{len(captions)}')
                job.check()
                files = synthesize(config, [c.text for c in batch], Path(work) / str(offset), job)
                for i, (c, path) in enumerate(zip(batch, files, strict=True), offset + 1):
                    job.check()
                    prev = old.get(c.id)
                    start = prev.start_ms if prev else c.start_ms
                    window = min(c.end_ms - c.start_ms, duration_ms - start) * (RATE // 1000)
                    label = f'câu {i} ({c.start_ms / 1000:.3f} s)'
                    with _read_pcm(path, label) as pcm:
                        frames = pcm.getnframes()
                    if frames > window:
                        fitted = Path(work) / f'fit-{i}.wav'
                        if window <= 0 or not _fit_audio(path, fitted, frames, window, label, job):
                            raise ValueError(f'Giọng {label} quá dài. Tăng tốc độ giọng, rút ngắn lời hoặc nới mốc.')
                        path = fitted
                        with _read_pcm(path, label) as pcm:
                            frames = pcm.getnframes()
                    data = _pcm(path, frames)
                    if not any(data):
                        raise ValueError(f'WAV {label} im lặng.')
                    dest = folder / f'{uuid4().hex}.wav'
                    voice = Voice(c.id, c.text, start, frames, dest, hashlib.sha256(data).hexdigest(),
                                  prev.audio if prev else AudioLevel())
                    os.link(path, dest)
                    result.append(voice)
            job.check()
        return tuple(result)
    except BaseException:
        discard_takes(result)
        raise


def discard_takes(voices):
    """Only for the newly generated, never accepted result of a job."""
    for voice in voices:
        voice.path.unlink(missing_ok=True)


def voice_pcm(voices, captions, position, duration_ms, *, job=None, stop_ms=None):
    """Yield 24 kHz float mono in timeline order; retain at most one decoded take.

    Preview can play the other tracks while a line needs repair. Export refuses
    to silently publish a mismatched dub. The mixer supplies trailing silence.
    """
    import numpy as np

    rows = {c.id: c for c in captions}
    cursor = position * (RATE // 1000)
    silence = bytes(4 * RATE)
    has_audio = False
    for v in voices:
        if job is not None:
            job.check()
        if not v.audio.factor or v.end_ms <= position:
            continue
        if stop_ms is not None and v.start_ms >= stop_ms:
            break
        issue = v.problem(rows.get(v.id), duration_ms)
        try:
            if issue:
                raise ValueError(issue)
            data = _verified_pcm(v)
        except (OSError, RuntimeError, ValueError) as exc:
            if job is not None:
                raise ValueError(f'Giọng tại {v.start_ms / 1000:.3f} s: {issue or "WAV sai, hãy tạo lại giọng."}') from exc
            continue
        start = v.start_ms * (RATE // 1000)
        while cursor < start:
            if job is not None:
                job.check()
            count = min(RATE, start - cursor)
            yield silence[:4*count]
            cursor += count
        if stop_ms is not None:
            data = data[:2 * (stop_ms - v.start_ms) * (RATE // 1000)]
        samples = np.frombuffer(data, dtype='<i2', offset=2*(cursor-start)).astype('<f4')
        samples *= v.audio.factor / 32768
        yield samples.tobytes()
        has_audio = True
        cursor = start + v.frames
    if not has_audio:
        yield silence[:4096]
