"""Editable subtitle copies and a shared transparent strip for Tk and FFmpeg."""
from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
import stat
import textwrap
from uuid import uuid4

from PIL import Image, ImageDraw, ImageFont

import engine


@dataclass(frozen=True)
class Caption:
    id: str
    start_ms: int
    end_ms: int
    text: str
    partial: bool = False

    def __post_init__(self):
        if not isinstance(self.id, str) or not self.id.strip() or type(self.partial) is not bool:
            raise ValueError('Thông tin câu phụ đề không hợp lệ.')
        if (type(self.start_ms) is not int or type(self.end_ms) is not int or
                not 0 <= self.start_ms < self.end_ms <= 2**31 - 1):
            raise ValueError('Mốc phụ đề cần thỏa 0 ≤ đầu < cuối, tính bằng mili giây.')
        if not isinstance(self.text, str) or '\x00' in self.text or not engine.clean_text(self.text):
            raise ValueError('Hãy nhập nội dung phụ đề.')
        object.__setattr__(self, 'text', engine.clean_text(self.text))


def ordered_captions(rows):
    ordered = tuple(sorted(rows, key=lambda c: c.start_ms))
    if any(a.end_ms > b.start_ms for a, b in zip(ordered, ordered[1:])):
        raise ValueError('Hai câu phụ đề chồng nhau. Hãy sửa mốc trước khi nhập hoặc dời câu.')
    return ordered


def map_captions(source, srt, media, placements):
    """Intersect the translation with each V1 occurrence, on its own source clock."""
    source, srt = Path(source), Path(srt)
    if any(str(p).startswith(('\\', '//')) for p in (source, srt)):
        raise ValueError('Chỉ nhập phụ đề từ bản dịch trên máy.')
    source, srt = source.resolve(), srt.resolve(strict=True)
    if any(str(p).startswith(('\\', '//')) for p in (source, srt)) or not stat.S_ISREG(srt.stat().st_mode):
        raise ValueError('Cần tệp phụ đề cục bộ.')
    cues = [(round(c.start * 1000), round(c.end * 1000), c.text) for c in engine.read_srt(srt)]
    if any(a[1] > b[0] for a, b in zip(cues, cues[1:])):
        raise ValueError('Các câu SRT chồng nhau. Hãy sửa mốc ở bản dịch trước khi nhập.')
    ends = [end for _, end, _ in cues]
    main = [(t, c) for t, c in placements if not c.track_index]
    rows = []
    previous = None
    for i, (start, clip) in enumerate(main):
        item = media[clip.media_id]
        if item.image or item.path != source:
            previous = None
            continue
        # Switch at the same frame of the join on both sides, even for odd durations.
        lo = start + clip.overlap_ms // 2
        hi = start + clip.duration_ms
        if i + 1 < len(main):
            next_start, incoming = main[i + 1]
            hi = next_start + incoming.overlap_ms // 2
        for j in range(bisect_right(ends, clip.in_ms), len(cues)):
            a, b, text = cues[j]
            if a >= clip.out_ms:
                break
            left, right = max(a, clip.in_ms), min(b, clip.out_ms)
            first = start + clip.elapsed_at(left)
            last = start + clip.elapsed_at(right)
            if max(first, lo) >= min(last, hi):
                continue
            # A plain split in the middle of a sentence isn't a repeated utterance.
            cut_left = left != a or first < lo
            if previous and previous[:2] == (j, left) and rows[-1].end_ms == first and first >= lo:
                first = rows.pop().start_ms
                cut_left = previous[2]
            else:
                first = max(first, lo)
            rows.append(Caption(uuid4().hex, first, min(last, hi), text, cut_left or right != b or last > hi))
            previous = (j, right, cut_left)
    if not rows:
        raise ValueError('Không có câu nào thuộc phần video gốc còn lại trên V1.')
    return ordered_captions(rows)


@lru_cache(maxsize=1)
def _font():
    for name in ('arialbd.ttf', 'DejaVuSans-Bold.ttf', 'LiberationSans-Bold.ttf'):
        try:
            return ImageFont.truetype(name, 38)
        except OSError:
            pass
    raise ValueError('Cần phông Arial, DejaVu Sans hoặc Liberation Sans đậm để hiển thị tiếng Việt.')


def subtitle_strip(text):
    strip = Image.new('RGBA', (1280, 216))
    if not text:
        return strip
    font = _font()
    lines = '\n'.join(textwrap.wrap(text, 48, break_on_hyphens=False))
    draw = ImageDraw.Draw(strip)
    x, y, right, bottom = draw.multiline_textbbox((0, 0), lines, font=font, align='center', spacing=8)
    width, height = right - x + 32, bottom - y + 20
    if width > 4096 or height > 4096:
        raise ValueError('Câu phụ đề quá dài. Hãy chia thành nhiều câu ngắn.')
    box = Image.new('RGBA', (width, height), (0, 0, 0, 166))
    ImageDraw.Draw(box).multiline_text((16-x, 10-y), lines, font=font, fill='white',
                                       align='center', spacing=8, stroke_width=1, stroke_fill='black')
    box.thumbnail((1184, 180), Image.Resampling.LANCZOS)
    strip.paste(box, ((1280 - box.width) // 2, 188 - box.height))
    return strip


def write_subtitles(path, captions, total, fps, job, *, offset=0):
    """Encode only state changes, not one image/input per frame or dialogue."""
    import av
    changes = {0: ''}
    for c in captions:
        first = max(0, (c.start_ms * fps + 999) // 1000 - offset)
        stop = min(total, (c.end_ms * fps + 999) // 1000 - offset)
        if first < stop:
            changes[first] = c.text
            if stop < total:
                changes[stop] = ''
    with av.open(str(path), 'w', format='nut') as out:
        stream = out.add_stream('ffv1', rate=fps)
        stream.width, stream.height, stream.pix_fmt = 1280, 216, 'bgra'
        stream.codec_context.time_base = Fraction(1, fps)
        for pts, text in sorted(changes.items()):
            job.check()
            frame = av.VideoFrame.from_image(subtitle_strip(text))
            frame.pts, frame.time_base = pts, Fraction(1, fps)
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
