"""Align local speech PCM to the reviewed edit and append it as a separate track."""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
import wave

import engine
from video_cleanup_plan import remap_cues

_RATE = 24000
_WIDTH = 2
_SAMPLES_PER_MS = _RATE // 1000
_CHUNK = _RATE
_SILENCE = bytes(_CHUNK * _WIDTH)
_MAX_LEAD = 100 * _SAMPLES_PER_MS
_MAX_TEMPO = 1.6


def _cue_ms(cue: engine.Cue, number: int) -> tuple[int, int]:
    if engine.valid_cue(cue):
        start, end = round(cue.start * 1000), round(cue.end * 1000)
        if start < end:
            return start, end
    raise ValueError(f'Mốc thời gian hoặc nội dung câu {number} không hợp lệ.')


def _check_overlap(timings: Sequence[tuple[int, int, int]]) -> None:
    for (_, previous_end, previous), (start, _, number) in zip(timings, timings[1:]):
        if start < previous_end:
            raise ValueError(f'Chồng thời gian ở câu {previous} và {number}; hãy sửa trước khi lồng tiếng.')


def prepare_dub(cues: Sequence[engine.Cue], kept: Sequence[tuple[int, int, int]]) -> list[engine.Cue]:
    """Skip fully removed cues; never synthesize a cue that crosses a cut."""
    last_end = output = 0
    for index, (start, end, offset) in enumerate(kept):
        # The renderer rounds source and output frame timestamps independently.
        if not last_end <= start < end or offset < 0 or abs(offset - output) > (1 if index else 0):
            raise ValueError('Khoảng giữ không hợp lệ cho lồng tiếng.')
        last_end = end
        output = offset + end - start
    timings = [_cue_ms(cue, number) for number, cue in enumerate(cues, 1)]
    mapped, partial = remap_cues(cues, kept)
    if partial:
        numbers = ', '.join(map(str, partial))
        raise ValueError(f'Đoạn cắt đi qua câu {numbers}; hãy sửa lời và mốc trước khi lồng tiếng.')

    # remap_cues omits fully removed cues. Carry their original numbers separately
    # so overlap messages refer to the subtitle editor, not the shorter output list.
    ends = [end for _, end, _ in kept]
    retained = []
    for number, (start, end) in enumerate(timings, 1):
        index = bisect_right(ends, start)
        if index < len(kept) and kept[index][0] < end:
            retained.append(number)
    ordered = sorted(((*_cue_ms(cue, number), number), cue)
                     for cue, number in zip(mapped, retained, strict=True))
    _check_overlap([timing for timing, _ in ordered])
    return [cue for _, cue in ordered]


@contextmanager
def _stage(dest: Path, extension: str):
    if dest.suffix.lower() != extension:
        raise ValueError(f'Chọn tên tệp đầu ra có đuôi {extension}.')
    if os.path.lexists(dest):
        raise FileExistsError(f'Tệp đã tồn tại, hãy chọn tên khác: {dest}')
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.vietsub-dub-', dir=dest.parent) as directory:
        yield Path(directory) / ('output' + extension)


def _publish(staged: Path, dest: Path, job: engine.Job) -> Path:
    job.check()
    # On Windows rename is exclusive; on POSIX use an exclusive hard link
    # instead, since POSIX rename would replace an existing file.
    if os.name == 'nt':
        os.rename(staged, dest)
    else:
        os.link(staged, dest)
    return dest


@contextmanager
def _read_pcm(path: Path, label: str):
    try:
        pcm = wave.open(str(path), 'rb')
    except (OSError, EOFError, wave.Error) as exc:
        raise ValueError(f'Không đọc được WAV {label}.') from exc
    with pcm:
        if (pcm.getnchannels(), pcm.getsampwidth(), pcm.getframerate(), pcm.getcomptype()) != (1, _WIDTH, _RATE, 'NONE'):
            raise ValueError(f'WAV {label} phải là PCM 16-bit mono 24 kHz.')
        frames = pcm.getnframes()
        if frames <= 0:
            raise ValueError(f'WAV {label} không có mẫu âm thanh.')
        # A WAV header can declare more samples than the file actually contains.
        pcm.setpos(frames - 1)
        if len(pcm.readframes(1)) != _WIDTH:
            raise ValueError(f'WAV {label} bị thiếu dữ liệu âm thanh.')
        pcm.rewind()
        yield pcm


def _write_silence(track: wave.Wave_write, frames: int, job: engine.Job) -> None:
    while frames:
        job.check()
        count = min(frames, _CHUNK)
        track.writeframesraw(_SILENCE[:count * _WIDTH])
        frames -= count


def _copy_cue(track: wave.Wave_write, pcm: wave.Wave_read, label: str, window: int, job: engine.Job) -> int:
    frames = pcm.getnframes()
    if frames > window:
        raise ValueError(f'Audio {label} dài hơn mốc phụ đề ({frames / _RATE:.3f} giây; '
                         f'cho phép {window / _RATE:.3f} giây). Hãy sửa lời hoặc mốc, không tự cắt âm.')
    for offset in range(0, frames, _CHUNK):
        job.check()
        count = min(_CHUNK, frames - offset)
        data = pcm.readframes(count)
        if len(data) != count * _WIDTH:
            raise ValueError(f'WAV {label} bị thiếu dữ liệu âm thanh.')
        track.writeframesraw(data)
    return frames


def _fit_audio(source: Path, fitted: Path, frames: int, window: int, label: str, job: engine.Job) -> bool:
    if frames / window <= _MAX_TEMPO:
        # atempo is pitch-preserving but its final sample count is approximate.
        # Leave a small tail allowance, then verify instead of trimming speech.
        tempo = min(_MAX_TEMPO, frames / max(1, window - 720))
        for rate in dict.fromkeys((tempo, _MAX_TEMPO)):
            job.run(['ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'error', '-y',
                     '-protocol_whitelist', 'file', '-f', 'wav', '-i', source,
                     '-af', f'atempo={rate:.8f}', '-c:a', 'pcm_s16le', fitted])
            with _read_pcm(fitted, label) as pcm:
                if pcm.getnframes() <= window:
                    job.log(f'Lồng tiếng: tự tăng tốc {label} ×{rate:.2f} để vừa mốc, không cắt âm.')
                    return True
    return False


def assemble_track(cues: Sequence[engine.Cue], audio: Sequence[Path], duration_ms: int,
                   dest: Path, job: engine.Job, *, fit_overlong: bool = False,
                   cut_starts_ms: Sequence[int] = ()) -> Path:
    """Write the complete, sample-aligned WAV or leave the destination alone."""
    job.check()
    if len(cues) != len(audio):
        raise ValueError('Không đủ tệp âm thanh cho các câu cần lồng tiếng.')
    if type(duration_ms) is not int or duration_ms <= 0:
        raise ValueError('Thời lượng lồng tiếng không hợp lệ.')
    total = duration_ms * _SAMPLES_PER_MS
    if total * _WIDTH + 36 > 0xffffffff:
        raise ValueError('Thời lượng lồng tiếng vượt dung lượng WAV PCM.')
    timings = sorted((*_cue_ms(cue, number), number) for number, cue in enumerate(cues, 1))
    _check_overlap(timings)
    cuts = (0, *sorted(ms * _SAMPLES_PER_MS for ms in cut_starts_ms))
    dest = Path(dest)
    with _stage(dest, '.wav') as staged:
        with wave.open(str(staged), 'wb') as track:
            track.setparams((1, _WIDTH, _RATE, total, 'NONE', 'not compressed'))
            cursor = previous_end = 0

            def write_cue(pcm, start, end, label):
                nonlocal cursor
                _write_silence(track, start - cursor, job)
                cursor = start + _copy_cue(track, pcm, label, end - start, job)

            for start, end, number in timings:
                job.check()
                if end > duration_ms:
                    raise ValueError(f'Mốc câu {number} vượt quá thời lượng lồng tiếng.')
                start, end = start * _SAMPLES_PER_MS, end * _SAMPLES_PER_MS
                label = f'câu {number}'
                source = audio[number - 1]
                window = end - start
                # Borrow only unused time in the same retained segment, never
                # from the preceding subtitle even if its audio ended early.
                earliest = max(previous_end, cuts[bisect_right(cuts, start) - 1], start - _MAX_LEAD)
                lead = start - earliest
                previous_end = end
                with _read_pcm(source, label) as pcm:
                    frames = pcm.getnframes()
                    if not fit_overlong or frames <= window:
                        write_cue(pcm, start, end, label)
                        continue
                    if frames <= window + lead:
                        job.log(f'Lồng tiếng: phát {label} sớm {(frames - window) / _RATE:.3f} giây để vừa mốc.')
                        write_cue(pcm, end - frames, end, label)
                        continue
                fitted = staged.with_name('fitted.wav')
                for slot in dict.fromkeys((window, window + lead)):
                    if _fit_audio(source, fitted, frames, slot, label, job):
                        with _read_pcm(fitted, label) as pcm:
                            actual_start = min(start, end - pcm.getnframes())
                            if actual_start < start:
                                job.log(f'Lồng tiếng: phát {label} sớm {(start - actual_start) / _RATE:.3f} giây để vừa mốc.')
                            write_cue(pcm, actual_start, end, label)
                        break
                else:
                    raise ValueError(f'Audio {label} dài hơn mốc phụ đề ({frames / _RATE:.3f} giây; '
                                     f'mốc {window / _RATE:.3f} giây, có thể phát sớm {lead / _RATE:.3f} giây) '
                                     f'và không vừa khi tăng tối đa ×{_MAX_TEMPO:.1f}. '
                                     'Hãy tăng tốc độ giọng, rút ngắn lời hoặc nới mốc.')
            _write_silence(track, total - cursor, job)
        return _publish(staged, dest, job)


def _video_streams(mp4: Path, job: engine.Job) -> list[dict]:
    lines = []
    job.run(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file', '-f', 'mov',
             '-show_entries', 'stream=codec_type', '-of', 'json', mp4], line_callback=lines.append)
    streams = json.loads('\n'.join(lines)).get('streams', [])
    if not any(stream.get('codec_type') == 'video' for stream in streams):
        raise ValueError('Tệp MP4 không có luồng video.')
    return streams


def mux_dub(mp4: Path, wav: Path, dest: Path, job: engine.Job) -> Path:
    """Keep the rendered streams and append Vietnamese AAC as the default audio."""
    job.check()
    mp4, wav, dest = Path(mp4).absolute(), Path(wav).absolute(), Path(dest)
    with _stage(dest, '.mp4') as staged:
        with _read_pcm(wav, 'lồng tiếng'):
            pass
        streams = _video_streams(mp4, job)
        dub_index = sum(stream.get('codec_type') == 'audio' for stream in streams)
        tag = f's:a:{dub_index}'
        # Drop only the original streams' default flag, not their other dispositions.
        dispositions = [arg for i in range(dub_index) for arg in (f'-disposition:a:{i}', '-default')]
        # FFmpeg 9.1's default NMR coder can stall on 24 kHz speech after silence.
        job.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-n', '-xerror',
                 '-protocol_whitelist', 'file', '-f', 'mov', '-i', mp4,
                 '-protocol_whitelist', 'file', '-f', 'wav', '-i', wav,
                 '-map', '0', '-map', '1:a:0', '-c', 'copy',
                 f'-c:a:{dub_index}', 'aac', f'-b:a:{dub_index}', '96k',
                 f'-aac_coder:a:{dub_index}', 'twoloop',
                 f'-metadata:{tag}', 'language=vie', f'-metadata:{tag}', 'handler_name=Lồng tiếng Việt',
                 *dispositions, f'-disposition:a:{dub_index}', 'default',
                 '-movflags', '+faststart', staged.absolute()], quiet=True)
        return _publish(staged, dest, job)
