"""Local manual subtitle correction, with exact source alignment and safe writes."""
from __future__ import annotations
from dataclasses import replace
from pathlib import Path
import time
import math
import unicodedata
from repair_subtitles import align, needs_repair


def normalize(text):
    if not isinstance(text, str):
        raise ValueError('Nội dung phụ đề không hợp lệ.')
    text = ' '.join(unicodedata.normalize('NFC', text).split())
    if not text:
        raise ValueError('Phụ đề không được để trống.')
    return text


class ManualSession:
    """One editing session. The caller holds a project lock around each save."""
    def __init__(self, source_path, active_path, expected_source, expected_current, *,
                 read_srt, write_srt, write_backup):
        self.source_path = Path(source_path) if source_path else None
        self.active_path = Path(active_path)
        self.dest = self.active_path.parent / 'edited.vi.srt'
        self.write_srt = write_srt
        self.write_backup = write_backup
        self.source = read_srt(self.source_path) if self.source_path else []
        self.cues = read_srt(self.active_path)
        if self.source != list(expected_source) or self.cues != list(expected_current):
            raise ValueError('Tệp phụ đề đã thay đổi. Hãy mở lại dự án.')
        self.source_bytes = self.source_path.read_bytes() if self.source_path else None
        self.original = self.active_path.read_bytes()
        self.last = self.dest.read_bytes() if self.dest.exists() else None
        if self.active_path != self.dest and self.last is not None:
            raise ValueError('Đã có bản biên tập mới. Hãy mở lại dự án.')
        self.mapping = align(self.source, self.cues)
        self.backup = None
        self.saved = 0
        self.last_deleted = None  # (index, cue), valid until another successful edit

    def rows(self, errors_only=False):
        return [i for i, c in enumerate(self.cues) if not errors_only or needs_repair(c.text)]

    def _index(self, i):
        if type(i) is not int or not 0 <= i < len(self.cues):
            raise ValueError('Số câu không hợp lệ.')
        return i

    def chinese(self, i):
        self._index(i)
        j = self.mapping.get(i)
        return self.source[j].text if j is not None else ''

    def context(self, i, timestamp, radius=3):
        """Copy only aligned text. Never label a nearest-time guess as the source."""
        self._index(i)
        j = self.mapping.get(i)
        c = self.cues[i]
        if j is None:
            return f'Câu {i+1} | {timestamp(c.start)} - {timestamp(c.end)}\nKhông có câu Trung khớp thời gian.\nViệt: {c.text}'
        reverse = {v: k for k, v in self.mapping.items()}
        lines = [f'Câu cần sửa: {i+1} | {timestamp(c.start)} - {timestamp(c.end)}', 'Lời thoại gốc và bản dịch lân cận:']
        for k in range(max(0, j-radius), min(len(self.source), j+radius+1)):
            row = reverse.get(k)
            label = f'Câu {row+1}' if row is not None else f'Nguồn {k+1}'
            if k == j:
                label += ' (CẦN SỬA)'
            lines.append(f'{label} | {timestamp(self.source[k].start)}\nTrung: {self.source[k].text}')
            if row is not None:
                lines.append(f'Việt: {self.cues[row].text}')
        return '\n'.join(lines)

    def save(self, i, text):
        i = self._index(i)
        value = normalize(text)
        updated = list(self.cues)
        updated[i] = replace(updated[i], text=value)
        return self._commit(updated)

    def _commit(self, updated):
        """Check all snapshots and persist one atomic change before mutating the session."""
        if self.source_path and self.source_path.read_bytes() != self.source_bytes:
            raise ValueError('Tệp nguồn đã thay đổi. Hãy mở lại dự án.')
        if (self.dest.read_bytes() if self.dest.exists() else None) != self.last:
            raise ValueError('Bản biên tập đã thay đổi. Hãy mở lại dự án.')
        if self.active_path != self.dest and self.active_path.read_bytes() != self.original:
            raise ValueError('Bản tự động đã thay đổi. Hãy mở lại dự án.')
        if updated == self.cues:
            return False
        mapping = align(self.source, updated)
        if self.backup is None:
            backup = self.active_path.parent / f'manual-backup-{time.time_ns()}.srt'
            self.write_backup(backup, self.original.decode('utf-8-sig'))
            self.backup = backup
        self.write_srt(self.dest, updated)
        self.last = self.dest.read_bytes()
        self.cues = updated
        self.mapping = mapping
        self.last_deleted = None
        self.saved += 1
        return True

    def edit_timeline(self, operation, data, duration):
        """Insert, retime, split, delete or restore a Vietnamese cue."""
        if operation == 'delete':
            i = self._index(data['index'])
            if len(self.cues) == 1:
                raise ValueError('Không thể xóa câu cuối cùng. Hãy sửa nội dung hoặc thêm câu thay thế trước.')
            old = self.cues[i]
            updated = list(self.cues)
            del updated[i]
            self._commit(updated)
            self.last_deleted = (i, old)
            return min(i, len(updated) - 1)
        if operation == 'undo_delete':
            if self.last_deleted is None:
                raise ValueError('Không còn lượt xóa để hoàn tác trong phiên này.')
            i, old = self.last_deleted
            updated = list(self.cues)
            updated.insert(i, old)
            self._commit(updated)
            return i

        if not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
            raise ValueError('Không xác định được thời lượng video.')
        limit = round(duration * 1000)

        def ms(key):
            n = data[key]
            if type(n) is not int or not 0 <= n <= limit:
                raise ValueError('Mốc thời gian phải nằm trong video, chính xác đến mili giây.')
            return n

        def bounds():
            a, b = ms('start'), ms('end')
            if b <= a:
                raise ValueError('Mốc kết thúc phải sau mốc bắt đầu.')
            return a / 1000, b / 1000

        def check_overlap(a, b, ignore=None):
            for j, c in enumerate(self.cues):
                if j != ignore and round(c.start * 1000) < round(b * 1000) and round(a * 1000) < round(c.end * 1000):
                    raise ValueError(f'Trùng thời gian với câu {j+1}. Hãy chỉnh mốc hoặc tách câu đang có.')

        updated = list(self.cues)
        if operation == 'insert':
            a, b = bounds()
            check_overlap(a, b)
            new = replace(self.cues[0], start=a, end=b, text=normalize(data['text']))
            updated.append(new)
        elif operation == 'retime':
            i = self._index(data['index'])
            a, b = bounds()
            old = self.cues[i]
            if (round(a * 1000), round(b * 1000)) != (round(old.start * 1000), round(old.end * 1000)):
                check_overlap(a, b, i)
            new = replace(old, start=a, end=b, text=normalize(data['text']))
            updated[i] = new
        elif operation == 'split':
            i = self._index(data['index'])
            old = self.cues[i]
            at = ms('at')
            if not round(old.start * 1000) < at < round(old.end * 1000) <= limit:
                raise ValueError('Điểm tách phải nằm giữa câu đang chọn.')
            left = replace(old, end=at / 1000, text=normalize(data['left']))
            new = replace(old, start=at / 1000, text=normalize(data['right']))
            updated[i:i+1] = [left, new]
        else:
            raise ValueError('Thao tác timeline không hợp lệ.')
        updated.sort(key=lambda c: c.start)
        selected = next(i for i, c in enumerate(updated) if c is new)
        self._commit(updated)
        return selected
