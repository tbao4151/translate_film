"""Experimental local OCR-to-SRT pilot for a short, hard-subbed Mandarin video."""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import unicodedata


HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


@dataclass(frozen=True)
class Hit:
    text: str
    score: float


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def read_hit(result, min_score=0.75):
    """RapidOCR 3.x result: keep confident lines containing Chinese characters."""
    texts = getattr(result, 'txts', None)
    scores = getattr(result, 'scores', None)
    if texts is None or scores is None:
        return None
    parts = []
    for text, score in zip(texts, scores):
        text = ' '.join(unicodedata.normalize('NFKC', str(text)).split())
        score = float(score)
        if math.isfinite(score) and score >= min_score and HAN.search(text):
            parts.append((text, score))
    if not parts:
        return None
    return Hit(' '.join(text for text, _ in parts), min(score for _, score in parts))


def key(hit):
    if hit is None:
        return ''
    return ''.join(c for c in hit.text if not c.isspace() and not unicodedata.category(c).startswith('P'))


def group_hits(hits, fps, duration, min_hits=2):
    """Merge equal adjacent samples; bridge one blank only if the text returns."""
    if fps <= 0 or duration <= 0 or min_hits < 1:
        raise ValueError('Invalid timing settings')
    cues = []
    i = 0
    while i < len(hits) and i / fps < duration:
        k = key(hits[i])
        if not k:
            i += 1
            continue
        j = i + 1
        seen = [hits[i]]
        while j < len(hits) and j / fps < duration:
            if key(hits[j]) == k:
                seen.append(hits[j])
                j += 1
            elif not key(hits[j]) and j + 1 < len(hits) and (j + 1) / fps < duration and key(hits[j + 1]) == k:
                j += 1  # next iteration consumes the actual hit, not the blank
            else:
                break
        if len(seen) >= min_hits:
            start = i / fps
            end = min(j / fps, duration)
            if end - start >= 0.001:
                best = max(seen, key=lambda h: h.score)
                cues.append(Cue(start, end, best.text))
        i = j
    return cues


def timestamp(seconds):
    ms = max(0, round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'


def srt_text(cues):
    return ''.join(f'{i}\n{timestamp(c.start)} --> {timestamp(c.end)}\n{c.text}\n\n' for i, c in enumerate(cues, 1))


def video_info(video):
    args = ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
            'stream=width,height,duration:stream_side_data=rotation:format=duration', '-of', 'json', str(video)]
    data = json.loads(subprocess.check_output(args, creationflags=NO_WINDOW))
    if not data.get('streams'):
        raise RuntimeError('No video stream')
    stream = data['streams'][0]
    for side in stream.get('side_data_list', []):
        if float(side.get('rotation', 0)) % 360:
            raise RuntimeError('Pilot does not support rotated video metadata; use an upright test clip')
    duration = None
    for candidate in (stream.get('duration'), data.get('format', {}).get('duration')):
        try:
            d = float(candidate)
            if math.isfinite(d) and d > 0:
                duration = d
                break
        except (ValueError, TypeError):
            pass
    if duration is None:
        raise RuntimeError('Cannot determine video duration')
    return int(stream['width']), int(stream['height']), duration


def sampled_frames(video, width, height, duration, fps, bottom):
    """Use FFmpeg's constant-rate sampling; yield raw BGR crops without saving frames."""
    import numpy as np
    # Even dimensions work with common chroma-subsampled inputs.
    w = width - width % 2
    h = max(2, int(height * bottom / 100) // 2 * 2)
    y = (height - h) // 2 * 2
    if w < 2 or y < 0:
        raise ValueError('Video dimensions too small')
    filt = f'fps=fps={fps}:start_time=0,crop={w}:{h}:0:{y},format=bgr24'
    cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-noautorotate',
           '-i', str(video), '-map', '0:v:0', '-an', '-sn', '-dn', '-t', str(duration),
           '-vf', filt, '-threads:v', '1', '-pix_fmt', 'bgr24', '-f', 'rawvideo', 'pipe:1']
    size = w * h * 3
    with tempfile.TemporaryFile() as errors:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors, creationflags=NO_WINDOW)
        try:
            while True:
                raw = proc.stdout.read(size)
                if not raw:
                    break
                if len(raw) != size:
                    raise RuntimeError('Incomplete FFmpeg frame')
                yield np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3).copy()
            if proc.wait() != 0:
                errors.seek(0)
                raise RuntimeError('FFmpeg: ' + errors.read().decode('utf-8', errors='replace')[-2000:])
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.' + path.name, suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('video', type=Path, help='Local video; first seconds only')
    p.add_argument('--output', type=Path, required=True, help='Output Chinese SRT (UTF-8)')
    p.add_argument('--seconds', type=int, default=90, help='Pilot length, 1-300 seconds')
    p.add_argument('--fps', type=int, choices=(2, 3, 4, 5, 6), default=4)
    p.add_argument('--bottom', type=int, default=25, help='Percent of image height from bottom (10-60)')
    p.add_argument('--min-score', type=float, default=0.75)
    p.add_argument('--min-hits', type=int, choices=(1, 2, 3), default=2)
    p.add_argument('--overwrite', action='store_true', help='Allow replacing the specified SRT')
    a = p.parse_args()
    video, output = a.video.resolve(), a.output.resolve()
    if not video.is_file():
        p.error('Video does not exist')
    if output == video or output.suffix.lower() != '.srt':
        p.error('Choose a separate .srt output')
    if output.exists() and not a.overwrite:
        p.error('SRT already exists; choose a new filename or use --overwrite')
    if not (1 <= a.seconds <= 300 and 10 <= a.bottom <= 60 and 0 <= a.min_score <= 1):
        p.error('Invalid pilot length, crop or confidence')
    width, height, duration = video_info(video)
    duration = min(duration, a.seconds)
    print(f'OCR pilot: {duration:.2f}s, {a.fps} fps, bottom {a.bottom}%', flush=True)
    print('Loading RapidOCR models...', flush=True)
    try:
        from rapidocr import RapidOCR
    except ImportError as exc:
        raise RuntimeError('Install optional OCR packages: pip install -r requirements-ocr.txt') from exc
    ocr = RapidOCR()
    hits = []
    start = last = time.monotonic()
    print('Scanning frames...', flush=True)
    with closing(sampled_frames(video, width, height, duration, a.fps, a.bottom)) as frames:
        for frame in frames:
            hits.append(read_hit(ocr(frame), a.min_score))
            now = time.monotonic()
            if len(hits) == 1 or now - last >= 5:
                t = min(len(hits) / a.fps, duration)
                print(f'{t / duration:.0%} | {t:.2f}/{duration:.2f}s | {len(hits)} samples | {now - start:.0f}s elapsed', flush=True)
                last = now
    cues = group_hits(hits, a.fps, duration, a.min_hits)
    if not cues:
        raise RuntimeError('No stable Chinese subtitles found; check the crop or try --min-hits 1')
    atomic_write(output, srt_text(cues))
    print(f'100% | {len(hits)} samples, {len(cues)} cues | {time.monotonic() - start:.1f}s elapsed', flush=True)
    print('SRT:', output, flush=True)
    print('Review subtitles and timing before using as a translation source.', flush=True)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit('Cancelled; no new SRT written before completion.')
    except Exception as exc:
        raise SystemExit(f'OCR pilot FAILED: {exc}')
