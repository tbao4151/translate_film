"""Orchestrate optional dubbing without changing the regular export path."""
from __future__ import annotations

from contextlib import nullcontext
import hashlib
import os
import tempfile
from pathlib import Path
from typing import Callable, ContextManager, Sequence, TYPE_CHECKING

import engine

if TYPE_CHECKING:
    from video_dubbing import OmniVoiceConfig


def installed_config() -> OmniVoiceConfig:
    from video_dubbing import OmniVoiceConfig

    root = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'VietsubStudio'
    runtime = root / 'omnivoice-0.2.1-cpu'
    python = runtime / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    return OmniVoiceConfig(python, root / 'omnivoice-model-3fc979d')


def _build_track(wav, cues, duration_ms, config, job, *, cut_starts_ms=()):
    from omnivoice_worker import MAX_CUES
    from video_dub_timeline import assemble_track
    from video_dubbing import synthesize

    speech = []
    for start in range(0, len(cues), MAX_CUES):
        end = min(start + MAX_CUES, len(cues))
        job.progress(65 + 28 * start / len(cues), f'OmniVoice: câu {start + 1}–{end}/{len(cues)}')
        try:
            speech.extend(synthesize(config, [cue.text for cue in cues[start:end]],
                                     wav.parent / f'speech-{start}', job))
        except (OSError, ValueError, RuntimeError) as exc:
            job.check()
            raise ValueError(f'Nhóm câu {start + 1}–{end} sau khi làm sạch: {exc}') from exc
    return assemble_track(cues, speech, duration_ms, wav, job, fit_overlong=True, cut_starts_ms=cut_starts_ms)


def subtitle_digest(srt: Path) -> str:
    with srt.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _publish(staged: Path, dest: Path) -> None:
    if os.name == 'nt':
        os.rename(staged, dest)  # Exclusive on Windows.
    else:
        os.link(staged, dest)


def export_dub(video: Path, srt: Path, dest: Path, duration_ms: int, job: engine.Job, *,
               config: OmniVoiceConfig, render: Callable[[Path], object],
               kept: Sequence[tuple[int, int, int]] | None = None,
               expected_srt: str | None = None, srt_dest: Path | None = None,
               output_duration_ms: int | None = None,
               verify: Callable[[], None] = lambda: None,
               publish_guard: Callable[[], ContextManager] = nullcontext) -> Path:
    from video_dub_timeline import mux_dub, prepare_dub

    video, srt = Path(video).resolve(), Path(srt).resolve()
    dest = Path(dest).parent.resolve() / Path(dest).name
    if dest.suffix.lower() != '.mp4' or dest in (video, srt):
        raise ValueError('Chọn một file MP4 mới để xuất lồng tiếng.')
    if os.path.lexists(dest):
        raise FileExistsError('File MP4 đích đã tồn tại; hãy chọn tên khác.')
    if srt_dest is not None:
        srt_dest = Path(srt_dest).parent.resolve() / Path(srt_dest).name
        if srt_dest != dest.with_suffix('.srt') or srt_dest.resolve() in (video, srt):
            raise ValueError('Chọn SRT đầu ra cùng tên MP4, khác với phụ đề dự án.')
        if os.path.lexists(srt_dest):
            raise FileExistsError('File SRT đích đã tồn tại; hãy chọn tên khác.')
    video_identity = engine.file_id(video)
    signature = subtitle_digest(srt)
    if expected_srt is not None and signature != expected_srt:
        raise RuntimeError('Phụ đề đã đổi; hãy xác nhận lại trước khi xuất.')
    ranges = tuple(kept) if kept is not None else ((0, duration_ms, 0),)
    cues = prepare_dub(engine.read_srt(srt), ranges)
    if not cues:
        raise ValueError('Không có lời thoại tiếng Việt để lồng tiếng.')
    if any(engine.is_deferred(c.text) for c in cues):
        raise ValueError('Còn câu [CHƯA DỊCH]; sửa các câu đó hoặc chọn Chỉ Vietsub nếu đoạn đã bị cắt.')
    def check_inputs():
        job.check()
        if engine.file_id(video) != video_identity:
            raise RuntimeError('Video nguồn đã đổi trong lúc lồng tiếng; hãy xác nhận lại trước khi xuất.')
        if subtitle_digest(srt) != signature:
            raise RuntimeError('Phụ đề đã đổi trong lúc lồng tiếng; hãy xác nhận lại trước khi xuất.')
        verify()
        job.check()

    check_inputs()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.vietsub-dub-', dir=dest.parent) as tmp:
        directory = Path(tmp)
        staged, wav, result = (directory / name for name in ('video.mp4', 'dub.wav', 'result.mp4'))
        render(staged)
        job.check()
        job.progress(65, 'Đang tạo lời thoại tiếng Việt bằng OmniVoice')
        start, end, offset = ranges[-1]
        length = output_duration_ms if output_duration_ms is not None else offset + end - start
        _build_track(wav, cues, length, config, job,
                     cut_starts_ms=tuple(offset for _, _, offset in ranges[1:]))
        check_inputs()
        job.progress(95, 'Đang ghép track lồng tiếng')
        mux_dub(staged, wav, result, job)
        check_inputs()
        with publish_guard():
            job.check()
            published = None
            try:
                if srt_dest is not None:
                    staged_srt = staged.with_suffix('.srt')
                    identity = staged_srt.stat()
                    _publish(staged_srt, srt_dest)
                    published = identity
                _publish(result, dest)
            except OSError as exc:
                if published is not None and srt_dest.exists() and os.path.samestat(published, srt_dest.stat()):
                    srt_dest.unlink()
                if isinstance(exc, FileExistsError):
                    raise FileExistsError('File MP4 hoặc SRT đích đã xuất hiện; hãy chọn tên khác.') from exc
                raise RuntimeError('Không lưu được MP4 hoặc SRT an toàn tại thư mục này.') from exc
    job.log('Video có track lồng tiếng Việt: ' + str(dest))
    return dest
