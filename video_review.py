"""Local-only synchronized video/subtitle review; no upload or media conversion."""
from __future__ import annotations

import json
import mimetypes
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class VideoReview:
    def __init__(self, video, session, project_lock, selected=0, cover=16):
        self.video = Path(video).resolve(strict=True)
        self.session = session
        self.project_lock = project_lock
        self.selected = selected
        self.cover = min(40, max(0, int(cover)))
        self.finished = threading.Event()
        self._mutex = threading.Lock()
        self._stopped = False
        self.page = Path(__file__).with_name('video_review.html').read_bytes()
        self.prefix = '/' + secrets.token_urlsafe(32) + '/'
        review = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass  # Do not log private video or session details.

            def send_review_headers(self, code, mime, length, extra=()):
                self.send_response(code)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(length))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
                for name, value in extra:
                    self.send_header(name, value)
                self.end_headers()

            def reply(self, code, payload, mime='application/json; charset=utf-8'):
                data = json.dumps(payload, ensure_ascii=False).encode('utf-8') if mime.startswith('application/json') else payload
                self.send_review_headers(code, mime, len(data))
                if self.command != 'HEAD':
                    self.wfile.write(data)

            def route(self):
                if self.headers_host_invalid():
                    self.reply(403, {'error': 'Phiên cục bộ không hợp lệ.'})
                    return None
                if not self.path.startswith(review.prefix):
                    self.reply(404, {'error': 'Không tìm thấy phiên.'})
                    return None
                return self.path[len(review.prefix):]

            def headers_host_invalid(self):
                return self.headers.get('Host') != review.host

            def do_GET(self):
                route = self.route()
                if route == '':
                    self.reply(200, review.page, 'text/html; charset=utf-8')
                elif route == 'state':
                    self.reply(200, review.state())
                elif route == 'video':
                    self.serve_video()
                elif route is not None:
                    self.reply(404, {'error': 'Không tìm thấy.'})

            do_HEAD = do_GET

            def serve_video(self):
                try:
                    with review.video.open('rb') as stream:
                        size = stream.seek(0, 2)
                        start, end, status = 0, size - 1, 200
                        extra = [('Accept-Ranges', 'bytes')]
                        requested = self.headers.get('Range')
                        if requested is not None:
                            match = re.fullmatch(r'bytes=(\d*)-(\d*)', requested)
                            try:
                                if not match or not size or not any(match.groups()):
                                    raise ValueError()
                                a, b = match.groups()
                                if a:
                                    start, end = int(a), min(size - 1, int(b)) if b else size - 1
                                else:
                                    start = max(0, size - int(b))
                                if not 0 <= start <= end < size:
                                    raise ValueError()
                            except ValueError:
                                self.send_review_headers(416, 'text/plain', 0, extra + [('Content-Range', f'bytes */{size}')])
                                return
                            status = 206
                            extra.append(('Content-Range', f'bytes {start}-{end}/{size}'))
                        mime = mimetypes.guess_type(review.video.name)[0] or 'application/octet-stream'
                        if review.video.suffix.lower() == '.mkv':
                            mime = 'video/x-matroska'
                        left = max(0, end - start + 1)
                        self.send_review_headers(status, mime, left, extra)
                        if self.command == 'HEAD':
                            return
                        stream.seek(start)
                        while left and not review.finished.is_set():
                            chunk = stream.read(min(left, 256 * 1024))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            left -= len(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass  # Normal when seeking or closing the video.
                except OSError:
                    self.close_connection = True

            def do_POST(self):
                route = self.route()
                if route is None:
                    return
                if self.headers.get('Origin') != review.origin or self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                    self.reply(403, {'error': 'Yêu cầu không thuộc phiên cục bộ.'})
                    return
                try:
                    size = int(self.headers.get('Content-Length', '0'))
                    if not 0 < size <= 65536:
                        raise ValueError('Dữ liệu yêu cầu không hợp lệ.')
                    body = json.loads(self.rfile.read(size))
                    if not isinstance(body, dict):
                        raise ValueError('Dữ liệu yêu cầu không hợp lệ.')
                    if route == 'save':
                        result = review.save(body['index'], body['text'], body['expected'])
                    elif route == 'finish':
                        with review._mutex:
                            review.finished.set()
                        result = {'ok': True}
                    else:
                        self.reply(404, {'error': 'Không tìm thấy.'})
                        return
                except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
                    self.reply(409, {'error': str(exc) or 'Không thể lưu.'})
                    return
                self.reply(200, result)

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.host = f'127.0.0.1:{self.server.server_port}'
        self.origin = 'http://' + self.host
        self.url = self.origin + self.prefix
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=.1), daemon=True)
        self.thread.start()

    def state(self):
        with self._mutex:
            issues = set(self.session.rows(True))
            return {'name': self.video.name, 'selected': self.selected, 'cover': self.cover,
                    'saved': self.session.saved, 'cues': [
                        {'start': c.start, 'end': c.end, 'text': c.text, 'zh': self.session.chinese(i), 'issue': i in issues}
                        for i, c in enumerate(self.session.cues)]}

    def save(self, index, text, expected):
        with self._mutex:
            if self.finished.is_set():
                raise ValueError('Phiên đã đóng.')
            if type(index) is not int or not 0 <= index < len(self.session.cues):
                raise ValueError('Số câu không hợp lệ.')
            if self.session.cues[index].text != expected:
                raise ValueError('Câu đã thay đổi ở cửa sổ khác. Hãy tải lại trang.')
            with self.project_lock():
                self.session.save(index, text)
            self.selected = index
            return {'text': self.session.cues[index].text, 'saved': self.session.saved,
                    'issue': index in self.session.rows(True)}

    def close(self):
        with self._mutex:
            if self._stopped:
                return
            self._stopped = True
            self.finished.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
