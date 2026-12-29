"""Local-only synchronized subtitle review and optional cleanup planning."""
from __future__ import annotations

import contextlib
import json
import mimetypes
import re
import secrets
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from video_cleanup_session import CleanupNotFound, CleanupSession


class VideoReview:
    def __init__(self, video, session, project_lock, selected=0, cover=16, duration=None, font_size=32,
                 *, cleanup: CleanupSession | None = None):
        self.video = Path(video).resolve(strict=True)
        self.session = session
        self.project_lock = project_lock
        self.selected = selected
        self.cover = min(40, max(0, int(cover)))
        self.duration = duration
        self.font_size = min(64, max(18, int(font_size)))
        self.finished = threading.Event()
        self._mutex = threading.Lock()
        self._stopped = False
        self._dub_stop = None
        self._dub_done = threading.Event()
        self._dub_done.set()
        self._dub_audio = None
        self.cleanup = cleanup
        self._project_io = cleanup.io_lock if cleanup else contextlib.nullcontext()
        self.page = Path(__file__).with_name('video_review.html').read_bytes()
        self.cleanup_script = Path(__file__).with_name('video_cleanup_review.js').read_bytes() if cleanup else None
        if cleanup:
            self.page = self.page.replace(b'<!-- cleanup-script -->', b'<script src="cleanup.js"></script>')
        self.prefix = '/' + secrets.token_urlsafe(32) + '/'
        review = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 15

            def log_message(self, *args):
                pass  # Do not log private video or session details.

            def send_review_headers(self, code, mime, length, extra=()):
                self.send_response(code)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(length))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline' 'self'; style-src 'unsafe-inline'; img-src 'self'; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
                for name, value in extra:
                    self.send_header(name, value)
                self.end_headers()

            def reply(self, code, payload, mime='application/json; charset=utf-8'):
                data = json.dumps(payload, ensure_ascii=False).encode('utf-8') if mime.startswith('application/json') else payload
                self.send_review_headers(code, mime, len(data))
                if self.command != 'HEAD':
                    self.wfile.write(data)

            def handle(self):
                try:
                    super().handle()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                    pass  # A client may close after seeking or leaving the page.

            def route(self):
                if self.headers_host_invalid():
                    self.reply(403, {'error': 'Phiên cục bộ không hợp lệ.'})
                    return None
                if not self.path.startswith(review.prefix):
                    self.reply(404, {'error': 'Không tìm thấy phiên.'})
                    return None
                return self.path[len(review.prefix):]

            def headers_host_invalid(self):
                return self.headers.get_all('Host') != [review.host]

            def do_GET(self):
                route = self.route()
                if route == '':
                    self.reply(200, review.page, 'text/html; charset=utf-8')
                elif route == 'state':
                    self.reply(200, review.state())
                elif route == 'video':
                    self.serve_video()
                elif route is not None and route.startswith('dub/audio/'):
                    audio = review.dub_audio(route)
                    if audio is None:
                        self.reply(404, {'error': 'Bản nghe thử đã hết hiệu lực.'})
                    else:
                        self.reply(200, audio, 'audio/wav')
                elif route == 'cleanup.js' and review.cleanup:
                    self.reply(200, review.cleanup_script, 'text/javascript; charset=utf-8')
                elif route is not None and route.startswith('cleanup/') and review.cleanup:
                    self.get_cleanup(route)
                elif route is not None:
                    self.reply(404, {'error': 'Không tìm thấy.'})

            @staticmethod
            def cleanup_page(params):
                if params and not re.fullmatch(r'page=\d{1,9}', params):
                    raise ValueError('Trang làm sạch không hợp lệ.')
                return int(params[5:]) if params else 0

            def get_cleanup(self, route):
                cleanup = review.cleanup
                path, _, params = route.partition('?')
                try:
                    if path == 'cleanup/state':
                        payload = cleanup.state(self.cleanup_page(params))
                        mime = 'application/json; charset=utf-8'
                    elif path == 'cleanup/evidence' and re.fullmatch(r'ms=\d{1,12}', params):
                        payload = cleanup.evidence(int(params[3:]))
                        mime = 'image/png'
                    elif path.startswith('cleanup/asset/') and not params:
                        payload = cleanup.image(path[len('cleanup/asset/'):])
                        mime = 'image/png'
                    else:
                        raise CleanupNotFound('Không tìm thấy mục làm sạch.')
                except CleanupNotFound as exc:
                    self.reply(404, {'error': str(exc)})
                except ValueError as exc:
                    self.reply(400, {'error': self.cleanup_error(exc)})
                except (OSError, RuntimeError) as exc:
                    self.reply(409, {'error': self.cleanup_error(exc)})
                else:
                    self.reply(200, payload, mime)

            do_HEAD = do_GET

            @staticmethod
            def cleanup_error(exc):
                # Do not disclose exception details that can include paths.
                if isinstance(exc, (KeyError, TypeError, OSError, json.JSONDecodeError)):
                    return 'Không đọc được dữ liệu làm sạch. Hãy kiểm tra mục đã chọn và thử lại.'
                return str(exc) or 'Không thể thực hiện thao tác làm sạch.'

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
                if self.headers.get_all('Origin') != [review.origin]:
                    self.reply(403, {'error': 'Yêu cầu không thuộc phiên cục bộ.'})
                    return
                path, _, params = route.partition('?')
                is_cleanup = route.startswith('cleanup/')
                upload = path in ('cleanup/upload/logo', 'cleanup/upload/map_sample', 'cleanup/upload/image')
                if is_cleanup and (not review.cleanup or not (upload or route == 'cleanup/command')):
                    self.reply(404, {'error': 'Không tìm thấy.'})
                    return
                mime = self.headers.get('Content-Type', '').partition(';')[0].strip().lower()
                accepted = ('image/png', 'image/jpeg', 'application/octet-stream') if upload else ('application/json',)
                if mime not in accepted:
                    self.reply(403, {'error': 'Kiểu dữ liệu không thuộc phiên cục bộ.'})
                    return
                try:
                    lengths = self.headers.get_all('Content-Length', [])
                    if (len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,18}', lengths[0])
                            or self.headers.get('Transfer-Encoding') is not None):
                        raise ValueError('Kích thước yêu cầu không hợp lệ.')
                    size = int(lengths[0])
                    if size > (4 * 1024 * 1024 if upload else 65536):
                        self.reply(413, {'error': 'Dữ liệu vượt quá kích thước cho phép.'})
                        return
                    if size <= 0:
                        raise ValueError('Dữ liệu yêu cầu không hợp lệ.')
                    if is_cleanup and review.finished.is_set():
                        raise ValueError('Phiên đã đóng.')
                    if upload:
                        revisions = self.headers.get_all('X-Cleanup-Revision', [])
                        if len(revisions) != 1 or not re.fullmatch(r'[0-9]{1,18}', revisions[0]):
                            raise ValueError('Thiếu phiên bản kế hoạch hợp lệ. Hãy tải lại.')
                        page = self.cleanup_page(params)
                        data = self.rfile.read(size)
                        if len(data) != size:
                            raise ValueError('Ảnh tải lên không đầy đủ.')
                        kind = path.rsplit('/', 1)[-1]
                        label = None
                        if kind == 'image':
                            names = self.headers.get_all('X-Cleanup-Image-Name', [])
                            if names:
                                if (len(names) != 1 or not 0 < len(names[0]) <= 1440
                                        or not names[0].isascii() or re.search(r'%(?![0-9a-fA-F]{2})', names[0])):
                                    raise ValueError('Tên ảnh tải lên không hợp lệ.')
                                try:
                                    label = unquote(names[0], errors='strict')
                                except UnicodeDecodeError:
                                    raise ValueError('Tên ảnh tải lên không hợp lệ.') from None
                        result = review.cleanup.upload(kind, data, int(revisions[0]), page, label=label)
                        self.reply(200, result)
                        return
                    body = json.loads(self.rfile.read(size))
                    if not isinstance(body, dict):
                        raise ValueError('Dữ liệu yêu cầu không hợp lệ.')
                    if route == 'save':
                        result = review.save(body['index'], body['text'], body['expected'], body['revision'])
                    elif route == 'timeline':
                        result = review.timeline(body)
                    elif route == 'style':
                        result = review.style(body['font_size'])
                    elif route == 'dub/preview':
                        result = review.preview_dub(body['index'], body['revision'])
                    elif route == 'dub/stop':
                        with review._mutex:
                            review._cancel_dub()
                        result = {'ok': True}
                    elif route == 'finish':
                        with review._mutex:
                            review.finished.set()
                            review._cancel_dub()
                        if review.cleanup:
                            review.cleanup.close()
                        result = {'ok': True}
                    elif route == 'cleanup/command':
                        result = review.cleanup.command(body)
                    else:
                        self.reply(404, {'error': 'Không tìm thấy.'})
                        return
                except (KeyError, TypeError, ValueError, OSError, RuntimeError, RecursionError) as exc:
                    self.reply(409, {'error': self.cleanup_error(exc) if is_cleanup else str(exc) or 'Không thể lưu.'})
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
            return self._state()

    def _state(self):
        issues = set(self.session.rows(True))
        deleted = self.session.last_deleted
        return {'name': self.video.name, 'selected': self.selected, 'cover': self.cover,
                'deleted': {'start': deleted[1].start, 'end': deleted[1].end} if deleted else None,
                'duration': self.duration, 'font_size': self.font_size,
                'saved': self.session.saved, 'cues': [
                    {'start': c.start, 'end': c.end, 'text': c.text, 'zh': self.session.chinese(i), 'issue': i in issues}
                    for i, c in enumerate(self.session.cues)]}

    def _require_revision(self, revision):
        if self.finished.is_set():
            raise ValueError('Phiên đã đóng.')
        if type(revision) is not int or revision != self.session.saved:
            raise ValueError('Phụ đề đã thay đổi ở cửa sổ khác. Hãy tải lại trang.')

    def _cancel_dub(self):
        if self._dub_stop is not None:
            self._dub_stop.set()
        self._dub_audio = None

    def preview_dub(self, index, revision):
        from engine import Cancelled, Job, is_deferred
        from video_dub_export import installed_config
        from video_dubbing import synthesize

        with self._mutex:
            self._require_revision(revision)
            if type(index) is not int or not 0 <= index < len(self.session.cues):
                raise ValueError('Số câu không hợp lệ.')
            text = self.session.cues[index].text
            if is_deferred(text):
                raise ValueError('Hãy sửa câu [CHƯA DỊCH] trước khi tạo giọng thử.')
            if self._dub_stop is not None:
                raise ValueError('Đang tạo giọng thử. Hãy đợi hoặc bấm Dừng.')
            self._dub_audio = None
            stop = self._dub_stop = threading.Event()
            self._dub_done.clear()
        try:
            job = Job(log=lambda _: None, stop=stop)
            with tempfile.TemporaryDirectory(prefix='vietsub-dub-') as work:
                (audio,) = synthesize(installed_config(), [text], Path(work) / 'audio', job)
                data = audio.read_bytes()
            with self._mutex:
                self._require_revision(revision)
                job.check()
                url = 'dub/audio/' + secrets.token_urlsafe(24)
                self._dub_audio = (url, data)
                return {'audio': url}
        except Cancelled:
            raise ValueError('Đã dừng tạo giọng thử.') from None
        except OSError:
            raise ValueError('Không đọc được âm thanh thử. Kiểm tra thư mục tạm và cài đặt OmniVoice.') from None
        finally:
            with self._mutex:
                self._dub_stop = None
                self._dub_done.set()

    def dub_audio(self, route):
        with self._mutex:
            if not self.finished.is_set() and self._dub_audio and self._dub_audio[0] == route:
                return self._dub_audio[1]
            return None

    def timeline(self, data):
        with self._mutex:
            self._require_revision(data['revision'])
            with self._project_io, self.project_lock():
                selected = self.session.edit_timeline(data['operation'], data, self.duration)
            self._cancel_dub()
            self.selected = selected
            return self._state()

    def style(self, font_size):
        with self._mutex:
            if self.finished.is_set():
                raise ValueError('Phiên đã đóng.')
            if type(font_size) is not int or not 18 <= font_size <= 64:
                raise ValueError('Cỡ chữ phải từ 18 đến 64.')
            self.font_size = font_size
            return {'font_size': self.font_size}

    def save(self, index, text, expected, revision):
        with self._mutex:
            self._require_revision(revision)
            if type(index) is not int or not 0 <= index < len(self.session.cues):
                raise ValueError('Số câu không hợp lệ.')
            if self.session.cues[index].text != expected:
                raise ValueError('Câu đã thay đổi ở cửa sổ khác. Hãy tải lại trang.')
            with self._project_io, self.project_lock():
                self.session.save(index, text)
            if revision != self.session.saved:
                self._cancel_dub()
            self.selected = index
            return {'text': self.session.cues[index].text, 'saved': self.session.saved,
                    'issue': index in self.session.rows(True)}

    def close(self):
        with self._mutex:
            if self._stopped:
                return
            self._stopped = True
            self.finished.set()
            self._cancel_dub()
        self._dub_done.wait(timeout=6)
        if self.cleanup:
            self.cleanup.close()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
