"""Local manual subtitle correction, with exact source alignment and safe writes."""
from __future__ import annotations
from dataclasses import replace
from pathlib import Path
import time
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
        if self.source_path and self.source_path.read_bytes() != self.source_bytes:
            raise ValueError('Tệp nguồn đã thay đổi. Hãy mở lại dự án.')
        if (self.dest.read_bytes() if self.dest.exists() else None) != self.last:
            raise ValueError('Bản biên tập đã thay đổi. Hãy mở lại dự án.')
        if self.active_path != self.dest and self.active_path.read_bytes() != self.original:
            raise ValueError('Bản tự động đã thay đổi. Hãy mở lại dự án.')
        if value == self.cues[i].text:
            return False
        updated = list(self.cues)
        updated[i] = replace(updated[i], text=value)
        if self.backup is None:
            backup = self.active_path.parent / f'manual-backup-{time.time_ns()}.srt'
            self.write_backup(backup, self.original.decode('utf-8-sig'))
            self.backup = backup
        self.write_srt(self.dest, updated)
        self.last = self.dest.read_bytes()
        self.cues = updated
        self.saved += 1
        return True
