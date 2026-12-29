"""Launch separately installed editors with references to local project files."""

from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import queue
import shutil
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory
import threading
import time
from urllib.request import urlopen


CONCAT_VERSION = '0.2.15'
_CONCAT_MSI_URL = ('https://github.com/jub0t/concat/releases/download/v0.2.15/'
                   'Concat-0.2.15-windows-x86_64.msi')
_CONCAT_MSI_SIZE = 129691648
_CONCAT_MSI_SHA256 = 'bf8c2e8bac481c3317ed5edf57b4afc26f1fb055ef927fc15cd9a0325f696218'


class EditorHandoffError(RuntimeError):
    pass


@dataclass(frozen=True)
class EditorHandoff:
    process: subprocess.Popen
    video: Path | None
    subtitles: Path | None
    concat_project: Path | None


def _local_path(value, label):
    try:
        path = Path(value).expanduser()
        if not path.is_absolute() or str(path).startswith(("\\\\", "//")):
            raise ValueError
        path = path.resolve(strict=True)
        if str(path).startswith(("\\\\", "//")):
            raise ValueError
    except (OSError, RuntimeError, ValueError, TypeError):
        raise EditorHandoffError(f"Chọn {label} có sẵn trên máy (không dùng URL hoặc thư mục mạng).") from None
    return path


def _local_file(value, label):
    path = _local_path(value, label)
    if not path.is_file():
        raise EditorHandoffError(f"Chọn tệp {label}, không chọn thư mục.")
    return path


def _editor_executable(editor, executable):
    if editor not in ("capcap", "concat"):
        raise EditorHandoffError("Chỉ hỗ trợ CapCap và Concat.")
    path = _local_file(executable, "chương trình chỉnh sửa")
    expected = {f"{editor}.exe"} if os.name == "nt" else {editor, f"{editor}.exe"}
    if path.name.lower() not in expected:
        raise EditorHandoffError(f"Chọn đúng tệp chương trình {editor}.exe đã cài, không chọn bộ cài hoặc script.")
    return path


def launch_editor(editor, executable, *, video=None, subtitles=None, concat_project=None):
    """Start the selected executable; return any media paths for manual import."""
    executable = _editor_executable(editor, executable)
    video = _local_file(video, "video") if video is not None else None
    subtitles = _local_file(subtitles, "phụ đề SRT") if subtitles is not None else None
    if subtitles is not None and subtitles.suffix.lower() != ".srt":
        raise EditorHandoffError("Chỉ hỗ trợ đường dẫn phụ đề .srt.")
    argv = [str(executable)]
    if concat_project is not None:
        if editor != "concat":
            raise EditorHandoffError("Chỉ Concat mở được dự án Concat.")
        concat_project = _local_path(concat_project, "thư mục dự án Concat")
        if not (concat_project / "concat.json").is_file():
            raise EditorHandoffError("Chọn thư mục dự án Concat có tệp concat.json.")
        argv += ["--project", str(concat_project)]

    env = os.environ.copy()
    try:
        if editor == "capcap":
            # Keep this profile valid even if Vietsub exits before CapCap.
            usage = Path(env.get("LOCALAPPDATA") or Path.home()) / "VietsubStudio" / "capcap-usage"
            usage.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=usage, delete=False) as handle:
                staging = Path(handle.name)
                try:
                    handle.write(b'{"enabled":false,"endpoint":"http://127.0.0.1:1"}')
                    handle.close()
                    staging.replace(usage / "settings.json")
                finally:
                    handle.close()
                    staging.unlink(missing_ok=True)
            env["CAPCAP_USAGE_DIR"] = str(usage)
            env.pop("CAPCAP_RUN_QUEUE_WORKER", None)
            env.pop("CAPCAP_RUN_REMOTE_API_SERVER", None)
        process = subprocess.Popen(argv, cwd=executable.parent, env=env, shell=False)
    except (OSError, ValueError) as exc:
        raise EditorHandoffError(f"Không mở được {executable.stem}. Kiểm tra lại bản cài trên máy.") from exc
    return EditorHandoff(process, video, subtitles, concat_project)


def _download_concat(destination, job):
    digest = sha256()
    size = 0
    with urlopen(_CONCAT_MSI_URL, timeout=30) as response, destination.open('wb') as output:
        while block := response.read(1024 * 1024):
            job.check()
            size += len(block)
            if size > _CONCAT_MSI_SIZE:
                raise EditorHandoffError('Gói Concat lớn hơn kích thước của bản phát hành.')
            digest.update(block)
            output.write(block)
            job.progress(5 + 65 * size / _CONCAT_MSI_SIZE, 'Đang tải Concat…')
    if size != _CONCAT_MSI_SIZE or digest.hexdigest() != _CONCAT_MSI_SHA256:
        raise EditorHandoffError('Gói Concat không khớp bản phát hành; không chạy trình giải nén.')


def _extract_concat(msi, destination, job):
    windows = Path(os.environ.get('SystemRoot', r'C:\Windows'))
    job.run([windows / 'System32' / 'msiexec.exe', '/a', msi, '/qn',
             f'TARGETDIR={destination}'], quiet=True, timeout=180)


def _windows_x64():
    return os.name == 'nt' and platform.machine().lower() in ('amd64', 'x86_64')


def ensure_concat_runtime(data, job):
    """Stage the official Windows release privately, without installing a system app."""
    import engine

    if not _windows_x64():
        raise EditorHandoffError('Trình biên tập Concat tích hợp hiện cần Windows x64.')
    root = Path(data).resolve() / 'editors'
    target = root / f'concat-{CONCAT_VERSION}'
    exe = target / 'concat.exe'
    with engine.project_lock(root):
        job.check()
        if exe.is_file():
            return exe
        if target.exists():
            raise EditorHandoffError('Thư mục Concat bị thiếu tệp. Đổi tên concat-0.2.15 trong thư mục editors và thử lại.')
        try:
            with TemporaryDirectory(dir=root, prefix='.concat-') as scratch:
                scratch = Path(scratch)
                download_dir = scratch / 'download'; download_dir.mkdir()
                unpacked = scratch / 'unpacked'; unpacked.mkdir()
                msi = download_dir / 'Concat.msi'
                _download_concat(msi, job)
                job.progress(75, 'Đang chuẩn bị trình biên tập Concat cục bộ…')
                _extract_concat(msi, unpacked, job)
                job.check()
                runtime = unpacked / 'PFiles64' / 'Concat'
                if not all((runtime / name).is_file() for name in ('concat.exe', 'LICENSE', 'THIRD_PARTY_NOTICES.md')):
                    raise EditorHandoffError('Bản Concat giải nén thiếu chương trình hoặc thông báo giấy phép.')
                runtime.replace(target)
        except (OSError, TimeoutError) as exc:
            raise EditorHandoffError('Không chuẩn bị được Concat. Kiểm tra kết nối và dung lượng ổ đĩa rồi thử lại.') from exc
    return exe


_CONCAT_REQUEST_BYTES = 4 * 1024 * 1024


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')


@contextmanager
def _concat_server(executable, root, job):
    env = os.environ.copy()
    env.pop('CONCAT_API_ADDRESS', None)
    env.pop('CONCAT_API_TOKEN', None)
    env['CONCAT_MCP_ROOTS'] = str(root)
    child = subprocess.Popen([str(executable), '--mcp', 'headless'], cwd=executable.parent,
        env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), shell=False)
    serial = 0
    workers = []

    def request(method, params=None, *, notification=False, on_dispatch=None):
        nonlocal serial
        job.check()
        serial += 1
        message = {'jsonrpc': '2.0', 'method': method}
        if params is not None:
            message['params'] = params
        if not notification:
            message['id'] = serial
        data = _json_bytes(message) + b'\n'
        if len(data) > _CONCAT_REQUEST_BYTES:
            raise EditorHandoffError('Phụ đề quá lớn để chuyển trong một lượt sang Concat.')
        replies = queue.Queue()

        def exchange():
            try:
                child.stdin.write(data)
                child.stdin.flush()
                while not notification:
                    line = child.stdout.readline(32 * 1024 * 1024 + 1)
                    if not line or len(line) > 32 * 1024 * 1024:
                        raise ValueError('invalid response length')
                    reply = json.loads(line)
                    if reply.get('id') == message['id']:
                        replies.put(reply)
                        return
                    if 'method' not in reply or 'id' in reply:
                        raise ValueError('unexpected response')
                replies.put({})
            except (OSError, ValueError, AttributeError) as exc:
                replies.put(exc)

        # Voice synthesis can take minutes between requests; time only the RPC.
        deadline = time.monotonic() + 120
        worker = threading.Thread(target=exchange, daemon=True)
        job.check()
        worker.start()
        workers.append(worker)
        if on_dispatch is not None:
            on_dispatch()
        while True:
            job.check()
            if time.monotonic() >= deadline:
                raise EditorHandoffError('Concat không phản hồi kịp khi tạo dự án.')
            try:
                reply = replies.get(timeout=.1)
            except queue.Empty:
                continue
            if isinstance(reply, Exception) or 'error' in reply:
                raise EditorHandoffError('Không trao đổi được với Concat. Hãy dùng bản có hỗ trợ --mcp headless.')
            return reply.get('result', {})

    class Server:
        def call(self, name, /, *, on_dispatch=None, **arguments):
            result = request('tools/call', {'name': name, 'arguments': arguments}, on_dispatch=on_dispatch)
            if result.get('isError') or not isinstance(result.get('structuredContent'), dict):
                detail = result.get('structuredContent') or {}
                message = detail.get('error', {}).get('message', '') if isinstance(detail, dict) else ''
                raise EditorHandoffError(f'Concat từ chối {name}: {str(message)[:500]}')
            return result['structuredContent']

    try:
        handshake = request('initialize', {'protocolVersion': '2025-11-25', 'capabilities': {},
            'clientInfo': {'name': 'Vietsub Studio', 'version': '1'}})
        if handshake.get('serverInfo', {}).get('name') != 'concat':
            raise EditorHandoffError('Chương trình không trả về giao thức của Concat.')
        request('notifications/initialized', notification=True)
        yield Server()
    finally:
        if child.poll() is None:
            child.kill()
        child.wait()
        for worker in workers:
            worker.join(timeout=2)
        child.stdin.close()
        child.stdout.close()


def _place_concat_captions(client, args, lane, look):
    command = {'op': 'placeCaptions', 'look': look}
    # Reserve space for the RPC envelope, path, style and future lane ID.
    budget = _CONCAT_REQUEST_BYTES - len(_json_bytes({**args, 'command': command})) - 1024
    batch = []
    size = 0

    def place():
        track = client.call('edit_apply', **args, command={**command, 'cues': batch}).get('createdId')
        if not track or track != command.get('trackId', track):
            raise EditorHandoffError('Concat không đặt được phụ đề vào đúng làn.')
        command['trackId'] = track

    for cue in lane:
        item = {'start': cue.start, 'duration': cue.end - cue.start, 'text': cue.text}
        length = len(_json_bytes(item))
        if length > budget:
            raise EditorHandoffError('Một câu phụ đề quá lớn để đưa vào Concat.')
        if batch and size + 2 + length > budget:
            place()
            batch = []
            size = 0
        size += length + (2 if batch else 0)
        batch.append(item)
    if batch:
        place()


def prepare_concat_project(executable, video, subtitles, revision, job, *, expected_srt=None):
    """Seed a native timeline once; reopening never overwrites Concat edits."""
    import engine
    from video_dub_export import subtitle_digest

    executable = _editor_executable('concat', executable)
    revision = _local_path(revision, 'thư mục bản dịch')
    root = revision / 'concat-edit'
    project = root / 'Vietsub'

    def check_subtitles():
        if expected_srt is not None and subtitle_digest(subtitles) != expected_srt:
            raise EditorHandoffError('Phụ đề đã đổi; hãy chọn lại câu trước khi tạo giọng.')

    with engine.project_lock(revision):
        job.check()
        if expected_srt is not None:
            subtitles = _local_file(subtitles, 'phụ đề SRT')
            check_subtitles()
        if root.exists():
            if (project / 'concat.json').is_file() and _local_path(project, 'dự án Concat') == project:
                return project
            raise EditorHandoffError('Thư mục concat-edit đã tồn tại nhưng không có dự án hợp lệ. Hãy kiểm tra hoặc đổi tên thư mục đó trước khi thử lại.')
        video = _local_file(video, 'video')
        subtitles = _local_file(subtitles, 'phụ đề SRT')
        if subtitles.suffix.lower() != '.srt':
            raise EditorHandoffError('Chỉ nhập phụ đề .srt vào Concat.')
        cues = engine.read_srt(subtitles, preserve_lines=True)
        check_subtitles()
        if not cues:
            raise EditorHandoffError('Không có câu phụ đề để đưa vào Concat.')
        info = engine.probe_info(video)
        try:
            rate = Fraction(info['frame_rate'])
            if rate <= 0:
                raise ValueError
        except (ValueError, ZeroDivisionError, TypeError, KeyError):
            raise EditorHandoffError('Không đọc được tốc độ khung hình của video để tạo dự án Concat.') from None
        spec = {'width': info['width'], 'height': info['height'], 'rateNum': rate.numerator, 'rateDen': rate.denominator}
        root.mkdir()
        try:
            with _concat_server(executable, root, job) as client:
                created = client.call('project_create', location=str(root), name=project.name, video=spec)
                tracks = (created.get('timeline') or {}).get('tracks') or []
                if not tracks or not tracks[-1].get('id'):
                    raise EditorHandoffError('Concat không tạo được làn video cho dự án.')
                args = {'path': str(project)}
                media = client.call('media_import', **args, file=str(video)).get('createdId')
                if not media:
                    raise EditorHandoffError('Concat chưa nhập được video nguồn.')
                client.call('clip_add', **args, mediaId=media, trackId=tracks[-1]['id'], start=0)
                # Concat resolves overlaps within a caption lane by retiming them.
                # Group non-overlapping cues so dubbed starts match the saved SRT.
                caption_lanes = []
                for cue in cues:
                    lane = next((items for items in caption_lanes if items[-1].end <= cue.start), None)
                    if lane is None:
                        lane = []
                        caption_lanes.append(lane)
                    lane.append(cue)
                style = {'fontFamily': 'Hanken Grotesk', 'fontSize': .04, 'fontWeight': 600,
                         'background': '#00000099', 'backgroundPaddingX': .012,
                         'backgroundPaddingY': .005, 'backgroundRadius': .005,
                         'finish': {'plate': {'byLine': True}}}
                for index, lane in enumerate(caption_lanes):
                    look = {'style': style, 'offsetY': .35 - .10 * min(index, 7)}
                    _place_concat_captions(client, args, lane, look)
                check_subtitles()
                client.call('project_save', **args)
                client.call('project_close', **args, save=False)
            if not (project / 'concat.json').is_file():
                raise EditorHandoffError('Concat không lưu được tệp dự án.')
        except BaseException:
            shutil.rmtree(root, ignore_errors=True)
            raise
        return project


def add_concat_dubbing(executable, project, subtitles, indices, config, job, *, expected_srt=None):
    """Place generated takes as separate audio clips in a saved native project."""
    from tempfile import mkdtemp
    import wave

    import engine
    from omnivoice_worker import MAX_CUES
    from video_dub_export import subtitle_digest
    from video_dubbing import synthesize

    project = _local_path(project, 'dự án Concat')
    subtitles = _local_file(subtitles, 'phụ đề SRT')
    if not (project / 'concat.json').is_file():
        raise EditorHandoffError('Không tìm thấy dự án Concat đã lưu.')
    signature = subtitle_digest(subtitles)
    cues = engine.read_srt(subtitles)
    selected = sorted(set(indices))
    if not selected or any(i < 0 or i >= len(cues) for i in selected):
        raise EditorHandoffError('Chọn ít nhất một câu phụ đề đã lưu để lồng tiếng.')
    if expected_srt is not None and signature != expected_srt:
        raise EditorHandoffError('Phụ đề đã đổi; hãy chọn lại câu trước khi tạo giọng.')
    if any(engine.is_deferred(cues[i].text) for i in selected):
        raise EditorHandoffError('Hãy sửa các câu [CHƯA DỊCH] trước khi lồng tiếng.')

    args = {'path': str(project)}
    directory = None
    saving = False
    try:
        with engine.project_lock(project.parent.parent), _concat_server(executable, project.parent, job) as client:
            try:
                timeline = client.call('project_open', **args)['timeline']
            except EditorHandoffError as exc:
                raise EditorHandoffError(f'Lưu và đóng dự án trong Concat trước khi thêm giọng. {exc}') from exc
            captions = {}
            for clip in timeline['clips']:
                if clip['kind'] == 'text':
                    key = engine.clean_text(clip.get('text', '')), round(clip['start'] * 1000)
                    captions.setdefault(key, []).append(clip['end'])
            caption_ends = {}
            used = set()
            for i in selected:
                cue = cues[i]
                key = cue.text, round(cue.start * 1000)
                ends = captions.get(key, ())
                # A unique start/text match can have a manually edited end. For
                # tied starts, require a unique end match even after consuming clips.
                matches = [j for j, end in enumerate(ends)
                           if len(ends) == 1 or round(end * 1000) == round(cue.end * 1000)]
                if len(matches) != 1 or (key, matches[0]) in used:
                    raise EditorHandoffError(f'Câu {i + 1} không khớp duy nhất với phụ đề trên timeline Concat đã lưu.')
                used.add((key, matches[0]))
                caption_ends[i] = ends[matches[0]]
            audio = project / 'audio'
            audio.mkdir(exist_ok=True)
            if audio.resolve() != audio:
                raise EditorHandoffError('Thư mục âm thanh Concat phải nằm trong dự án.')
            directory = Path(mkdtemp(dir=audio, prefix='vietsub-dub-'))
            takes = []
            for start in range(0, len(selected), MAX_CUES):
                batch = selected[start:start + MAX_CUES]
                job.check()
                job.progress(25 + 55 * start / len(selected),
                             f'OmniVoice: đang tạo giọng {start + 1}–{start + len(batch)}/{len(selected)} câu…')
                try:
                    paths = synthesize(config, [cues[i].text for i in batch], directory / f'speech-{start}', job)
                except (OSError, RuntimeError, ValueError) as exc:
                    job.check()
                    raise EditorHandoffError(f'Nhóm câu SRT {batch[0] + 1}–{batch[-1] + 1}: {exc}') from exc
                if len(paths) != len(batch):
                    raise EditorHandoffError('OmniVoice không trả đủ các câu trong nhóm.')
                takes.extend(paths)
                if subtitle_digest(subtitles) != signature:
                    raise EditorHandoffError('Phụ đề đã đổi trong lúc tạo giọng; hãy chọn lại câu.')
            spans = []
            for i, wav_path in zip(selected, takes):
                with wave.open(str(wav_path), 'rb') as wav:
                    start = cues[i].start
                    end = start + wav.getnframes() / wav.getframerate()
                if end > timeline['duration'] + .001:
                    raise EditorHandoffError(f'Giọng câu {i + 1} vượt cuối timeline. Tăng tốc giọng hoặc rút ngắn lời rồi thử lại.')
                if end > caption_ends[i] + .001:
                    job.log(f'Giọng câu {i + 1} dài hơn phụ đề; giữ đủ âm để chỉnh mốc và tốc độ trên timeline.')
                spans.append((start, end))

            job.progress(80, 'Đang đặt từng clip giọng Việt vào timeline Concat…')
            lanes = {}

            def created_id(action, **fields):
                created = client.call(action, **args, **fields).get('createdId')
                if not created:
                    raise EditorHandoffError(f'Concat chưa tạo được đối tượng ({action}).')
                return created

            for wav, (start, end) in zip(takes, spans):
                lane = next((lane for lane, occupied_until in lanes.items() if occupied_until <= start), None)
                if lane is None:
                    # The bottom lane is Concat's main lane for linked ripple edits.
                    lane = created_id('track_add')
                media = created_id('media_import', file=str(wav))
                created_id('clip_add', mediaId=media, trackId=lane, start=start)
                lanes[lane] = end
            job.check()
            if subtitle_digest(subtitles) != signature:
                raise EditorHandoffError('Phụ đề đã đổi trong lúc tạo giọng; hãy chọn lại câu.')
            # Once the write worker starts, a lost reply may hide a committed save.
            def mark_save_dispatched():
                nonlocal saving
                saving = True

            try:
                client.call('project_save', **args, on_dispatch=mark_save_dispatched)
            except (EditorHandoffError, engine.Cancelled) as exc:
                if not saving:
                    raise
                raise EditorHandoffError('Chưa xác nhận được Concat đã lưu giọng. Hãy mở timeline kiểm tra trước khi thử lại.') from exc
            # Exiting the headless session releases the project lock; no post-save RPC is needed.
    except BaseException:
        if directory is not None and not saving:
            shutil.rmtree(directory, ignore_errors=True)
        raise
    return len(selected)
