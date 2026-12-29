"""Timeline video và hiệu ứng, chỉ lưu tham chiếu tới video nguồn."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from itertools import groupby
import json
import math
import os
import stat
import subprocess
import tempfile
from uuid import uuid4

import engine
from video_edit_captions import Caption, map_captions, ordered_captions
from video_edit_effects import filters
from video_edit_keyframes import Keyframe, pose_at
from video_edit_speed import Speed
from video_edit_voice import AudioLevel, Voice, load_voice, ordered_voices, voice_folder


_VERSION = 10
_MAX_EFFECT_END_MS = 2**31 - 1
# Single-file containers only: do not let demuxers open playlist or sidecar URLs.
VIDEO_FORMATS = 'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts,mpeg,flv,asf,ogg,mpegvideo'


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Tệp timeline có khóa trùng.')
        result[key] = value
    return result


@dataclass(frozen=True)
class Media:
    path: Path
    duration_ms: int
    has_audio: bool | None = None
    image: bool = False


@dataclass(frozen=True)
class Clip:
    id: str
    media_id: str
    in_ms: int
    out_ms: int
    effect: str = 'none'
    effect_strength: int = 100
    track_index: int = 0
    start_ms: int = 0
    x: int = 50
    y: int = 50
    scale: int = 100
    opacity: int = 100
    keyframes: tuple[Keyframe, ...] = ()
    audio: AudioLevel = AudioLevel()
    transition: str = 'none'
    overlap_ms: int = 0
    speed: Speed | None = None

    def elapsed_at(self, source):
        if not self.speed:
            return source - self.in_ms
        # Round the two boundaries independently so splitting never adds time.
        return round(self.speed.clock(source)) - round(self.speed.clock(self.in_ms))

    def source_at(self, elapsed):
        if not self.speed:
            return self.in_ms + elapsed
        if elapsed == self.duration_ms:
            return self.out_ms
        source = round(self.speed.source(self.speed.clock(self.in_ms) + elapsed))
        if 0 <= elapsed < self.duration_ms:
            return max(self.in_ms, min(self.out_ms - 1, source))
        return source

    def key_source(self, elapsed):
        # A fast clip can map multiple source milliseconds to the same marker.
        return next((k.time for k in self.keyframes if self.in_ms <= k.time <= self.out_ms
                     and self.elapsed_at(k.time) == elapsed), self.source_at(elapsed))

    @property
    def rates(self):
        if not self.speed:
            return 100, 100
        return round(100 * self.speed.rate(self.in_ms)), round(100 * self.speed.rate(self.out_ms))

    def pose(self, source_ms):
        return pose_at(self.keyframes, source_ms) if self.keyframes else (self.x, self.y, self.opacity)

    @property
    def advanced(self):
        return bool(self.track_index or self.overlap_ms or self.keyframes or (self.x, self.y, self.scale, self.opacity) != (50, 50, 100, 100))

    @property
    def duration_ms(self):
        return self.elapsed_at(self.out_ms)


MAX_TRACKS = 8
DEFAULT_MIXER = (AudioLevel(),) * MAX_TRACKS


def needs_mix(clips, mixer):
    return mixer != DEFAULT_MIXER or any(c.speed or c.track_index or c.overlap_ms or c.audio != AudioLevel() for c in clips)


def placements(clips):
    """V1 ripples; overlays keep their absolute times. Yield back to front."""
    cursor = 0
    for clip in clips:
        if clip.track_index:
            yield clip.start_ms, clip
        else:
            cursor -= clip.overlap_ms
            yield cursor, clip
            cursor += clip.duration_ms


def render_windows(media, clips, position=0):
    """Bound open inputs, not just simultaneous layers. Interior boundaries
    at 100 ms are exact on both the 30 fps and 48 kHz clocks.
    """
    timeline = tuple(placements(clips))
    end = max((t + c.duration_ms for t, c in timeline), default=0)
    if type(position) is not int or not 0 <= position < end:
        raise ValueError('Mốc phát ngoài timeline.')
    # Budget for input options, quotes and UTF-16 paths independently of the
    # filter graph. Count sources crossing a boundary again in the next job.
    costs = {k: 256 + len(str(m.path).encode('utf-16-le')) // 2 for k, m in media.items()}
    pending = sorted(((t, c) for t, c in timeline if t+c.duration_ms > position), key=lambda item: item[0])
    left, active = position, []
    budget = 0
    for bucket, group in groupby(pending, key=lambda row: row[0] // 100):
        rows = list(group)
        cost = sum(costs[c.media_id] for _, c in rows)
        boundary = bucket * 100
        if left < boundary < end - 16 and (len(active) + len(rows) > 24 or budget + cost > 26000):
            yield left, boundary, tuple(sorted(active, key=lambda row: row[1].track_index))
            left = boundary
            active = [(t, c) for t, c in active if t + c.duration_ms > left]
            budget = sum(costs[c.media_id] for _, c in active)
        active.extend(rows)
        budget += cost
        if len(active) > 40 or budget > 30000:
            raise ValueError('Quá nhiều đoạn rất ngắn hoặc đường dẫn quá dài. Hãy ghép bớt đoạn hoặc rút ngắn tên tệp.')
    yield left, end, tuple(sorted(active, key=lambda row: row[1].track_index))


def ordered_clips(clips):
    for c in clips:
        if c.duration_ms <= 0:
            raise ValueError('Clip sau đổi tốc độ phải dài ít nhất 1 ms.')
        if len(c.keyframes) > 64 or any(a.time >= b.time for a, b in zip(c.keyframes, c.keyframes[1:])):
            raise ValueError('Tối đa 64 keyframe mỗi clip, theo mốc tăng dần.')
        if (any(type(v) is not int or not 0 <= v <= 100 for v in (c.x, c.y, c.opacity)) or
                type(c.scale) is not int or not 1 <= c.scale <= 200):
            raise ValueError('X, Y, độ hiện: 0–100%; kích thước: 1–200%.')
        if (type(c.track_index) is not int or not 0 <= c.track_index < MAX_TRACKS or
                type(c.start_ms) is not int or not 0 <= c.start_ms <= _MAX_EFFECT_END_MS - c.duration_ms or
                (not c.track_index and c.start_ms)):
            raise ValueError('Làn hoặc mốc đặt clip không hợp lệ.')
    ordered = tuple(sorted(clips, key=lambda c: (c.track_index, c.start_ms)))
    for i, c in enumerate(ordered):
        if (type(c.overlap_ms) is not int or c.transition not in ('none', 'fade', 'wipeleft') or
                (c.overlap_ms != 0 if c.transition == 'none' else not 100 <= c.overlap_ms <= 10000)):
            raise ValueError('Chọn chuyển cảnh từ 100 đến 10000 ms hoặc bỏ chuyển cảnh.')
        if c.overlap_ms and (c.track_index or not i or c.overlap_ms >= c.duration_ms or
                             c.overlap_ms + ordered[i-1].overlap_ms >= ordered[i-1].duration_ms):
            raise ValueError('Cần hai clip V1 đủ dài. Giảm hoặc bỏ chuyển cảnh trước khi sửa.')
    for left, right in zip(ordered, ordered[1:]):
        if left.track_index == right.track_index != 0 and left.start_ms + left.duration_ms > right.start_ms:
            raise ValueError('Hai clip trùng mốc trên cùng làn. Chọn làn khác hoặc dời clip.')
    return ordered


@dataclass(frozen=True)
class EffectBlock:
    """Hiệu ứng trong khoảng [start_ms, end_ms) trên timeline tuyệt đối."""

    id: str
    start_ms: int
    end_ms: int
    effect: str
    strength: int = 100


class Project:
    """Các clip nối tiếp theo mốc nguồn, với một làn hiệu ứng theo mốc tuyệt đối."""

    def __init__(self, path: str | Path):
        try:
            self._path = Path(path).absolute()
            if '\x00' in os.fspath(self._path):
                raise ValueError('Đường dẫn có ký tự rỗng.')
        except (TypeError, ValueError) as exc:
            raise ValueError('Đường dẫn tệp timeline không hợp lệ. Hãy mở lại bản dịch.') from exc
        self._media: dict[str, Media] = {}
        self._clips: tuple[Clip, ...] = ()
        self._effects: tuple[EffectBlock, ...] = ()
        self._mixer = DEFAULT_MIXER
        self._captions: tuple[Caption, ...] = ()
        self._voices: tuple[Voice, ...] = ()
        self._history = []
        self._saved = self._read_manifest()
        if self._saved is not None:
            self._load(self._saved)

    @property
    def media(self) -> dict[str, Media]:
        return self._media.copy()

    @property
    def clips(self) -> tuple[Clip, ...]:
        return self._clips

    @property
    def effects(self) -> tuple[EffectBlock, ...]:
        return self._effects

    @property
    def duration_ms(self) -> int:
        return max((start + c.duration_ms for start, c in self.placements()), default=0)

    @property
    def captions(self) -> tuple[Caption, ...]:
        return self._captions

    def import_captions(self, source, srt):
        rows = map_captions(source, srt, self._media, self.placements())
        self._set_captions(rows)

    def add_caption(self, start_ms, end_ms, text):
        row = Caption(self._new_id(), start_ms, end_ms, text)
        self._set_captions((*self._captions, row))
        return row.id

    def update_caption(self, identifier, start_ms, end_ms, text):
        row = self._require_caption(identifier)
        updated = Caption(row.id, start_ms, end_ms, text)
        if row.partial and row.text == updated.text:
            updated = replace(updated, partial=True)
        self._set_captions(tuple(updated if c == row else c for c in self._captions))

    def remove_caption(self, identifier):
        row = self._require_caption(identifier)
        self._set_captions(tuple(c for c in self._captions if c != row))

    def _require_caption(self, identifier):
        for row in self._captions:
            if row.id == identifier:
                return row
        raise ValueError('Hãy chọn một câu phụ đề trên timeline.')

    def _set_captions(self, rows):
        ordered = ordered_captions(rows)
        if ordered != self._captions:
            self._remember()
            self._captions = ordered
            retained = {c.id for c in ordered}
            self._voices = tuple(v for v in self._voices if v.id in retained)

    @property
    def voices(self) -> tuple[Voice, ...]:
        return self._voices

    def set_voices(self, takes):
        """Swap a finished batch in one undo step, without moving other takes."""
        captions = {c.id: c for c in self._captions}
        folder = voice_folder(self._path)
        length = self.duration_ms
        replaced = set()
        for v in takes:
            if v.path.parent != folder or v.problem(captions.get(v.id), length):
                raise ValueError('Lời hoặc mốc đã đổi. Hãy tạo lại giọng.')
            replaced.add(v.id)
        self._set_voices([v for v in self._voices if v.id not in replaced] + list(takes))

    def update_voice(self, identifier, start_ms, gain, muted):
        voice = self._require_voice(identifier)
        updated = replace(voice, start_ms=start_ms, audio=AudioLevel(gain, muted))
        if updated.start_ms != voice.start_ms and updated.end_ms > self.duration_ms:
            raise ValueError('Giọng vượt cuối video.')
        self._set_voices(updated if v == voice else v for v in self._voices)

    def remove_voice(self, identifier):
        voice = self._require_voice(identifier)
        self._set_voices(v for v in self._voices if v != voice)

    def _require_voice(self, identifier):
        for voice in self._voices:
            if voice.id == identifier:
                return voice
        raise ValueError('Chọn đoạn giọng trên timeline.')

    def _set_voices(self, rows):
        ordered = ordered_voices(rows, self._captions)
        if ordered != self._voices:
            self._remember()
            self._voices = ordered

    def placements(self):
        return placements(self._clips)

    def _set_clips(self, clips):
        ordered = ordered_clips(clips)
        if self._clips != ordered:
            self._remember()
            self._clips = ordered

    def add_track(self, media_id: str, start_ms: int = 0) -> str:
        media = self._require_media(media_id)
        lane = max((c.track_index for c in self._clips), default=0) + 1
        if lane >= MAX_TRACKS:
            raise ValueError(f'Đã dùng đến làn V{MAX_TRACKS}.')
        clip = Clip(self._new_id(), media_id, 0, media.duration_ms, track_index=lane, start_ms=start_ms, scale=50)
        self._set_clips(self._clips + (clip,))
        return clip.id

    def move_clip(self, clip_id: str, track_index: int, start_ms: int | None = None) -> None:
        index, clip = self._require_clip(clip_id)
        if start_ms is None:
            if not track_index and not clip.track_index and type(track_index) is int:
                return
            start_ms = next(s for s, c in self.placements() if c.id == clip_id) if track_index else 0
        updated = replace(clip, track_index=track_index, start_ms=start_ms)
        self._set_clips(self._clips[:index] + self._clips[index + 1:] + (updated,))

    @property
    def mixer(self) -> tuple[AudioLevel, ...]:
        return self._mixer

    def set_audio(self, clip_id, gain, muted, track_gain, track_muted):
        index, clip = self._require_clip(clip_id)
        updated = replace(clip, audio=AudioLevel(gain, muted))
        level = AudioLevel(track_gain, track_muted)
        lane = clip.track_index
        if clip != updated or self._mixer[lane] != level:
            self._remember()
            self._clips = self._clips[:index] + (updated,) + self._clips[index + 1:]
            self._mixer = self._mixer[:lane] + (level,) + self._mixer[lane + 1:]

    def set_speed(self, clip_id, start, end):
        index, clip = self._require_clip(clip_id)
        speed = Speed(start, end, clip.in_ms, clip.out_ms)
        updated = replace(clip, speed=None if start == end == 100 else speed)
        self._set_clips(self._clips[:index] + (updated,) + self._clips[index + 1:])

    def set_transition(self, clip_id, kind, duration_ms):
        index, clip = self._require_clip(clip_id)
        updated = replace(clip, transition=kind, overlap_ms=duration_ms)
        self._set_clips(self._clips[:index] + (updated,) + self._clips[index + 1:])

    def set_transform(self, clip_id, x, y, scale, opacity):
        index, clip = self._require_clip(clip_id)
        updated = replace(clip, x=x, y=y, scale=scale, opacity=opacity)
        self._set_clips(self._clips[:index] + (updated,) + self._clips[index + 1:])

    def set_keyframe(self, clip_id, source_ms, x, y, opacity):
        index, clip = self._require_clip(clip_id)
        key = Keyframe(source_ms, x, y, opacity)
        if not clip.in_ms <= source_ms <= clip.out_ms:
            raise ValueError('Đặt vạch trong clip để thêm keyframe.')
        keys = [k for k in clip.keyframes if k.time != source_ms] + [key]
        if len(keys) > 64:
            # On a split/trim only the nearest hidden key on either side can
            # affect the visible curve. Keep those anchors, not the entire tail.
            left = [k for k in keys if k.time < clip.in_ms]
            right = [k for k in keys if k.time > clip.out_ms]
            keys = left[-1:] + [k for k in keys if clip.in_ms <= k.time <= clip.out_ms] + right[:1]
        updated = replace(clip, keyframes=tuple(sorted(keys, key=lambda k: k.time)))
        self._set_clips(self._clips[:index] + (updated,) + self._clips[index + 1:])

    def remove_keyframe(self, clip_id, source_ms):
        index, clip = self._require_clip(clip_id)
        updated = replace(clip, keyframes=tuple(k for k in clip.keyframes if k.time != source_ms))
        self._set_clips(self._clips[:index] + (updated,) + self._clips[index + 1:])

    def remove_clip(self, clip_id: str) -> None:
        index, _ = self._require_clip(clip_id)
        self._set_clips(self._clips[:index] + self._clips[index + 1:])

    @staticmethod
    def probe_video(path: str | Path) -> Media:
        """Đọc thông tin tệp cục bộ, không sao chép hay sửa tệp nguồn."""
        try:
            source = Path(path)
            if str(source).startswith(('\\', '//')) or not stat.S_ISREG(source.stat().st_mode):
                raise ValueError('Hãy chọn một tệp video cục bộ, không chọn thư mục.')
            source = source.resolve(strict=True)
            if str(source).startswith(('\\', '//')):
                raise ValueError('Không dùng đường dẫn mạng.')
            if source.suffix.lower() in ('.png', '.jpg', '.jpeg'):
                from PIL import Image
                with Image.open(source, formats=('PNG', 'JPEG')) as image:
                    if image.width * image.height > 32_000_000 or getattr(image, 'is_animated', False):
                        raise ValueError('Cần ảnh tĩnh tối đa 32 triệu điểm ảnh.')
                    image.verify()
                return Media(source, 5000, False, True)
            # Some FFmpeg demuxers follow playlist references, even with a .mp4 suffix.
            with source.open('rb') as file:
                prefix = file.read(256).lstrip(b'\xef\xbb\xbf \t\r\n')
            if prefix.startswith((b'ffconcat version ', b'#EXTM3U', b'<?xml', b'<MPD', b'<smil')):
                raise ValueError('Danh sách phát không phải tệp video cục bộ.')
        except (TypeError, ValueError, RuntimeError) as exc:
            raise ValueError('Đường dẫn không hợp lệ. Hãy chọn một tệp video cục bộ.') from exc
        except OSError as exc:
            raise OSError(f'Không mở được video: {path}. Hãy kiểm tra đường dẫn và quyền đọc.') from exc
        try:
            info = engine.probe_info(source, input_options=(
                '-protocol_whitelist', 'file', '-format_whitelist', VIDEO_FORMATS,
            ))
            milliseconds = info['duration'] * 1000
        except FileNotFoundError as exc:
            raise OSError('Không tìm thấy FFprobe hoặc video. Hãy kiểm tra tệp và cài FFmpeg.') from exc
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise OSError(f'Không đọc được video {source.name}. Hãy kiểm tra tệp và FFprobe.') from exc
        except (KeyError, TypeError, ValueError, RuntimeError) as exc:
            raise ValueError(f'Không đọc được hình ảnh hoặc thời lượng của {source.name}. Hãy chọn video khác.') from exc
        if not math.isfinite(milliseconds) or round(milliseconds) <= 0:
            raise ValueError('Video không có thời lượng hợp lệ. Hãy chọn video khác.')
        return Media(source, round(milliseconds), bool(info['audio_tracks']))

    def import_video(self, path: str | Path) -> str:
        return self.add_video(self.probe_video(path))

    def add_video(self, media: Media) -> str:
        """Add a source already validated by probe_video."""
        media_id = self._new_id()
        self._remember()
        self._media = {**self._media, media_id: media}
        return media_id

    def append(self, media_id: str) -> str:
        media = self._require_media(media_id)
        clip_id = self._new_id()
        self._set_clips(self._clips + (Clip(clip_id, media_id, 0, media.duration_ms),))
        return clip_id

    def split(self, clip_id: str, source_ms: int) -> str:
        index, clip = self._require_clip(clip_id)
        if type(source_ms) is not int or not clip.in_ms < source_ms < clip.out_ms:
            raise ValueError('Hãy chọn mốc tách theo mili giây nằm bên trong clip.')
        parts = (replace(clip, out_ms=source_ms),
                 replace(clip, id=self._new_id(), in_ms=source_ms, transition='none', overlap_ms=0,
                         start_ms=clip.start_ms + clip.elapsed_at(source_ms) if clip.track_index else 0))
        self._set_clips(self._clips[:index] + parts + self._clips[index + 1:])
        return parts[1].id

    def trim(self, clip_id: str, in_ms: int, out_ms: int) -> None:
        index, clip = self._require_clip(clip_id)
        self._validate_range(in_ms, out_ms, self._media[clip.media_id].duration_ms)
        if (in_ms, out_ms) != (clip.in_ms, clip.out_ms):
            updated = replace(clip, in_ms=in_ms, out_ms=out_ms,
                              start_ms=clip.start_ms + clip.elapsed_at(in_ms) if clip.track_index else 0)
            self._set_clips(self._clips[:index] + (updated,) + self._clips[index + 1:])

    def set_effect(self, clip_id: str, effect: str, strength: int = 100) -> None:
        index, clip = self._require_clip(clip_id)
        filters(effect, strength)
        updated = replace(clip, effect=effect, effect_strength=strength if effect != 'none' else 100)
        if updated != clip:
            self._remember()
            self._clips = self._clips[:index] + (updated,) + self._clips[index + 1:]

    def add_effect(self, start_ms: int, end_ms: int, effect: str, strength: int = 100) -> str:
        block = self._make_effect(self._new_id(), start_ms, end_ms, effect, strength)
        self._set_effects(self._effects + (block,))
        return block.id

    def update_effect(self, effect_id: str, start_ms: int, end_ms: int,
                      effect: str, strength: int = 100) -> None:
        index = self._require_effect(effect_id)
        block = self._make_effect(effect_id, start_ms, end_ms, effect, strength)
        self._set_effects(self._effects[:index] + (block,) + self._effects[index + 1:])

    def remove_effect(self, effect_id: str) -> None:
        index = self._require_effect(effect_id)
        self._remember()
        self._effects = self._effects[:index] + self._effects[index + 1:]

    def move(self, clip_id: str, new_index: int) -> None:
        """Đưa clip đến chỉ số cuối cùng (từ 0), không để lại khoảng trống."""
        index, clip = self._require_clip(clip_id)
        if (clip.track_index or type(new_index) is not int or not 0 <= new_index < len(self._clips)
                or self._clips[new_index].track_index):
            raise ValueError('Vị trí clip không hợp lệ. Hãy chọn vị trí trong timeline.')
        if index != new_index:
            clips = list(self._clips)
            clips.pop(index)
            clips.insert(new_index, clip)
            self._set_clips(clips)

    def undo(self) -> bool:
        if not self._history:
            return False
        self._media, self._clips, self._effects, self._mixer, self._captions, self._voices = self._history.pop()
        return True

    def save(self) -> None:
        """Lưu JSON nguyên tử; từ chối nếu bản trên đĩa không còn khớp."""
        data = {
            'version': (_VERSION if self._voices else 9 if self._captions else
                        8 if any(c.speed for c in self._clips) else
                        7 if any(c.overlap_ms for c in self._clips) else
                        6 if needs_mix(self._clips, self._mixer) else
                        5 if any(c.advanced for c in self._clips) or any(m.image for m in self._media.values()) else 4),
            'mixer': [asdict(level) for level in self._mixer],
            'captions': [asdict(c) for c in self._captions],
            'voices': [dict(id=v.id, text=v.text, start_ms=v.start_ms, frames=v.frames,
                            path=v.path.name, digest=v.digest, audio=asdict(v.audio)) for v in self._voices],
            'media': {key: {'path': str(media.path), 'duration_ms': media.duration_ms,
                            'has_audio': media.has_audio, 'image': media.image} for key, media in self._media.items()},
            'clips': [asdict(c) for c in self._clips],
            'effects': [{'id': block.id, 'start_ms': block.start_ms, 'end_ms': block.end_ms,
                         'effect': block.effect, 'strength': block.strength} for block in self._effects],
        }
        payload = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        temp = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='wb', dir=self._path.parent,
                                             prefix='.' + self._path.name + '.', suffix='.tmp',
                                             delete=False) as handle:
                temp = Path(handle.name)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            # Check after preparing the full payload to minimize the race with other writers.
            if self._read_manifest() != self._saved:
                raise OSError('Tệp timeline đã thay đổi bên ngoài. Hãy mở lại bản mới trước khi lưu.')
            os.replace(temp, self._path)
        except OSError as exc:
            raise OSError(f'Không lưu được timeline: {exc} Kiểm tra tệp và quyền ghi.') from exc
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        self._saved = payload

    def _read_manifest(self) -> bytes | None:
        try:
            if not stat.S_ISREG(self._path.lstat().st_mode):
                raise OSError('Đường dẫn timeline không phải tệp thường.')
            return self._path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise OSError(f'Không đọc được tệp timeline {self._path}. Hãy kiểm tra tệp và quyền đọc.') from exc

    def _load(self, payload: bytes) -> None:
        try:
            data = json.loads(payload.decode('utf-8-sig'), object_pairs_hook=_unique_keys)
            if not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] not in range(1, _VERSION + 1):
                raise ValueError('Phiên bản timeline không được hỗ trợ.')
            if not isinstance(data.get('media'), dict) or not isinstance(data.get('clips'), list):
                raise ValueError('Thiếu danh sách video hoặc clip.')
            for media_id, row in data['media'].items():
                source = row['path']
                duration = row['duration_ms']
                has_audio = row.get('has_audio')
                if (not media_id.strip() or not isinstance(source, str) or '\x00' in source
                        or not Path(source).is_absolute() or source.startswith(('\\', '//')) or type(duration) is not int or duration <= 0
                        or (has_audio is not None and type(has_audio) is not bool)):
                    raise ValueError('Thông tin video không hợp lệ.')
                image = row.get('image', False)
                if type(image) is not bool or image and (data['version'] < 5 or has_audio is not False):
                    raise ValueError('Thông tin ảnh không hợp lệ.')
                self._media[media_id] = Media(Path(source), duration, has_audio, image)
            if data['version'] >= 6:
                if not isinstance(data['mixer'], list) or len(data['mixer']) != MAX_TRACKS:
                    raise ValueError('Sai số làn âm thanh.')
                self._mixer = tuple(AudioLevel(**level) for level in data['mixer'])
            ids = set(self._media)
            clips = []
            for row in data['clips']:
                if not isinstance(row, dict):
                    raise ValueError('Thông tin clip không hợp lệ.')
                effect = row.get('effect', 'none')
                strength = row.get('effect_strength', 100)
                filters(effect, strength)
                clip = Clip(row['id'], row['media_id'], row['in_ms'], row['out_ms'], effect,
                            strength if effect != 'none' else 100)
                if data['version'] >= 5:
                    clip = replace(clip, track_index=row['track_index'], start_ms=row['start_ms'],
                                   x=row.get('x', 50), y=row.get('y', 50), scale=row.get('scale', 100),
                                   opacity=row.get('opacity', 100),
                                   keyframes=tuple(Keyframe(**k) for k in row.get('keyframes', [])))
                    # v5 exported only V1 audio. Reopening must not add sound to old edits.
                    audio = AudioLevel(**row['audio']) if data['version'] >= 6 else AudioLevel(muted=bool(clip.track_index))
                    clip = replace(clip, audio=audio)
                    if data['version'] >= 7:
                        clip = replace(clip, transition=row['transition'], overlap_ms=row['overlap_ms'])
                    if data['version'] >= 8 and row['speed'] is not None:
                        speed = Speed(**row['speed'])
                        if speed.last > self._require_media(clip.media_id).duration_ms:
                            raise ValueError('Mốc tốc độ ngoài nguồn.')
                        clip = replace(clip, speed=speed)
                    if any(k.time > self._require_media(clip.media_id).duration_ms for k in clip.keyframes):
                        raise ValueError('Keyframe ngoài nguồn.')
                elif row.get('track_index') or row.get('start_ms'):
                    raise ValueError('Phiên bản cũ không hỗ trợ nhiều làn.')
                if not isinstance(clip.id, str) or not clip.id.strip() or clip.id in ids:
                    raise ValueError('Mã clip bị thiếu hoặc trùng.')
                self._validate_range(clip.in_ms, clip.out_ms, self._require_media(clip.media_id).duration_ms)
                ids.add(clip.id)
                clips.append(clip)
            self._clips = ordered_clips(clips)
            if data['version'] >= 4:
                if not isinstance(data.get('effects'), list):
                    raise ValueError('Thiếu danh sách hiệu ứng timeline.')
                blocks = []
                for row in data['effects']:
                    if not isinstance(row, dict):
                        raise ValueError('Thông tin hiệu ứng timeline không hợp lệ.')
                    identifier = row['id']
                    if not isinstance(identifier, str) or not identifier.strip() or identifier in ids:
                        raise ValueError('Mã hiệu ứng bị thiếu hoặc trùng.')
                    ids.add(identifier)
                    blocks.append(self._make_effect(identifier, row['start_ms'], row['end_ms'],
                                                    row['effect'], row.get('strength', 100)))
                self._effects = self._order_effects(blocks)
            if data['version'] >= 9:
                if not isinstance(data['captions'], list):
                    raise ValueError('Thiếu danh sách phụ đề.')
                self._captions = ordered_captions(Caption(**row) for row in data['captions'])
                for caption in self._captions:
                    if caption.id in ids:
                        raise ValueError('Mã câu phụ đề bị trùng.')
                    ids.add(caption.id)
            if data['version'] >= 10:
                if not isinstance(data['voices'], list) or not all(isinstance(r, dict) for r in data['voices']):
                    raise ValueError('Thiếu danh sách đoạn giọng.')
                folder = voice_folder(self._path)
                self._voices = ordered_voices((load_voice(folder, r) for r in data['voices']), self._captions)
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            raise ValueError(f'Tệp timeline không hợp lệ. Hãy mở bản sao đúng định dạng. ({exc})') from exc

    @staticmethod
    def _make_effect(effect_id: str, start_ms: int, end_ms: int,
                     effect: str, strength: int) -> EffectBlock:
        # Absolute ranges can extend beyond the current video after clip edits.
        if (type(start_ms) is not int or type(end_ms) is not int
                or not 0 <= start_ms < end_ms <= _MAX_EFFECT_END_MS):
            raise ValueError('Mốc hiệu ứng phải là số mili giây nguyên: '
                             f'0 ≤ đầu < cuối ≤ {_MAX_EFFECT_END_MS}.')
        if effect == 'none':
            raise ValueError('Hãy chọn một hiệu ứng cho khối trên timeline.')
        filters(effect, strength)
        return EffectBlock(effect_id, start_ms, end_ms, effect, strength)

    @staticmethod
    def _order_effects(blocks: Iterable[EffectBlock]) -> tuple[EffectBlock, ...]:
        ordered = tuple(sorted(blocks, key=lambda block: block.start_ms))
        for left, right in zip(ordered, ordered[1:]):
            if left.end_ms > right.start_ms:
                raise ValueError('Các khối hiệu ứng trên timeline không được chồng nhau.')
        return ordered

    def _set_effects(self, blocks: tuple[EffectBlock, ...]) -> None:
        ordered = self._order_effects(blocks)
        if ordered != self._effects:
            self._remember()
            self._effects = ordered

    def _require_effect(self, effect_id: str) -> int:
        for index, block in enumerate(self._effects):
            if block.id == effect_id:
                return index
        raise ValueError('Không tìm thấy khối hiệu ứng. Hãy chọn khối trên timeline.')

    def _remember(self) -> None:
        # Mutations replace these containers rather than modifying the saved state.
        self._history.append((self._media, self._clips, self._effects, self._mixer, self._captions, self._voices))

    def _require_clip(self, clip_id: str) -> tuple[int, Clip]:
        for index, clip in enumerate(self._clips):
            if clip.id == clip_id:
                return index, clip
        raise ValueError('Không tìm thấy clip. Hãy chọn clip trên timeline.')

    @staticmethod
    def _validate_range(in_ms: int, out_ms: int, duration_ms: int) -> None:
        if (type(in_ms) is not int or type(out_ms) is not int
                or not 0 <= in_ms < out_ms <= duration_ms):
            raise ValueError(f'Hãy nhập mốc đầu và cuối bằng mili giây nguyên: 0 ≤ đầu < cuối ≤ {duration_ms}.')

    def _require_media(self, media_id: str) -> Media:
        if not isinstance(media_id, str) or media_id not in self._media:
            raise ValueError('Không tìm thấy video nguồn. Hãy chọn video đã nhập.')
        return self._media[media_id]

    def _new_id(self) -> str:
        while True:
            identifier = uuid4().hex
            if (identifier not in self._media
                    and all(clip.id != identifier for clip in self._clips)
                    and all(block.id != identifier for block in self._effects)
                    and all(c.id != identifier for c in self._captions)):
                return identifier
