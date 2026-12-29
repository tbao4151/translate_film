import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import editor_handoff


class EditorHandoffTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.capcap = self.fixture("CapCap.exe", b"local executable fixture")
        self.concat = self.fixture("concat.exe", b"local executable fixture")
        self.video = self.fixture("Tập 1 & mở đầu.mp4", b"video fixture")
        self.subtitles = self.fixture("Bản dịch Việt.srt", "Xin chào\n".encode())

    def fixture(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return path

    def test_capcap_launch_disables_analytics_before_start_and_returns_paths(self):
        def start(argv, **kwargs):
            self.assertEqual(argv, [str(self.capcap)])
            self.assertFalse(kwargs["shell"])
            usage = Path(kwargs["env"]["CAPCAP_USAGE_DIR"])
            self.assertNotEqual(usage, original_usage)
            settings = json.loads((usage / "settings.json").read_text())
            self.assertIs(settings["enabled"], False)
            self.assertTrue(settings["endpoint"].startswith("http://127.0.0.1:"))
            return process

        process = object()
        original_usage = self.root / "unrelated CapCap profile"
        original_usage.mkdir()
        (original_usage / "settings.json").write_text('{"enabled": true}')
        with (patch.dict("os.environ", {"LOCALAPPDATA": str(self.root), "CAPCAP_USAGE_DIR": str(original_usage)}),
              patch("editor_handoff.subprocess.Popen", side_effect=start)):
            result = editor_handoff.launch_editor("capcap", self.capcap, video=self.video, subtitles=self.subtitles)
        self.assertIs(result.process, process)
        self.assertEqual((result.video, result.subtitles), (self.video, self.subtitles))
        self.assertIsNone(result.concat_project)
        self.assertTrue(json.loads((original_usage / "settings.json").read_text())["enabled"])
        self.assertEqual(self.video.read_bytes(), b"video fixture")
        self.assertEqual(self.subtitles.read_text(encoding="utf-8"), "Xin chào\n")

    def test_capcap_launch_ignores_inherited_background_worker_modes(self):
        modes = {"CAPCAP_RUN_QUEUE_WORKER": "1", "CAPCAP_RUN_REMOTE_API_SERVER": "1"}
        with (patch.dict("os.environ", {"LOCALAPPDATA": str(self.root), **modes}),
              patch("editor_handoff.subprocess.Popen") as start):
            editor_handoff.launch_editor("capcap", self.capcap)
        for mode in modes:
            self.assertNotEqual(start.call_args.kwargs["env"].get(mode), "1")

    def test_concat_uses_native_project_directory_as_one_literal_argument(self):
        project = self.root / "Dựng thử & xem"
        project.mkdir()
        (project / "concat.json").write_text("{}")
        with patch("editor_handoff.subprocess.Popen") as start:
            result = editor_handoff.launch_editor("concat", self.concat, concat_project=project)
        self.assertEqual(start.call_args.args[0], [str(self.concat), "--project", str(project)])
        self.assertFalse(start.call_args.kwargs["shell"])
        self.assertEqual(result.concat_project, project)
        self.assertIsNone(result.video)

    def test_concat_can_open_its_own_launcher_without_a_project(self):
        with patch("editor_handoff.subprocess.Popen") as start:
            result = editor_handoff.launch_editor("concat", self.concat, video=self.video)
        self.assertEqual(start.call_args.args[0], [str(self.concat)])
        self.assertIsNone(result.concat_project)
        self.assertEqual(result.video, self.video)

    def test_managed_concat_runtime_is_reused_without_downloading_again(self):
        import engine

        def extract(msi, destination, job):
            self.assertEqual(msi.read_bytes(),b'verified installer')
            runtime=destination/'PFiles64'/'Concat'
            runtime.mkdir(parents=True)
            (runtime/'concat.exe').write_bytes(b'native editor')
            (runtime/'LICENSE').write_text('license')
            (runtime/'THIRD_PARTY_NOTICES.md').write_text('notices')

        def download(path, job): path.write_bytes(b'verified installer')
        with patch('editor_handoff._windows_x64',return_value=True), \
             patch.object(editor_handoff,'_download_concat',side_effect=download) as fetch, \
             patch.object(editor_handoff,'_extract_concat',side_effect=extract):
            ensure=getattr(editor_handoff,'ensure_concat_runtime',lambda *args:None)
            exe=ensure(self.root,engine.Job())
            self.assertEqual(exe,self.root/'editors'/'concat-0.2.15'/'concat.exe')
            self.assertEqual(exe.read_bytes(),b'native editor')
            self.assertTrue((exe.parent/'LICENSE').is_file())
            self.assertEqual(ensure(self.root,engine.Job()),exe)
        self.assertEqual(fetch.call_count,1)

    def test_concat_prepares_saved_local_subtitles_in_native_project(self):
        import engine

        self.subtitles.write_text('1\n00:00:00,250 --> 00:00:01,500\nLời Việt\n',encoding='utf-8')
        calls=[]
        class Server:
            def __init__(self, executable, root, job):
                self.root=root
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def call(self, name, /, **args):
                calls.append((name,args))
                if name=='project_create':
                    (self.root/'Vietsub').mkdir()
                    return {'timeline':{'tracks':[{'id':'t5'},{'id':'t2'}]}}
                if name=='media_import': return {'createdId':'m6'}
                if name=='edit_apply': return {'createdId':'t3'}
                if name=='project_save': (self.root/'Vietsub'/'concat.json').write_text('{}')
                return {}

        with patch.object(editor_handoff,'_concat_server',Server,create=True), \
             patch('engine.probe_info',return_value={'width':320,'height':180,'frame_rate':'24000/1001'}):
            native=getattr(editor_handoff,'prepare_concat_project',lambda *a:None)(
                self.concat,self.video,self.subtitles,self.root,engine.Job())
        self.assertEqual(native,self.root/'concat-edit'/'Vietsub')
        path=str(native)
        self.assertEqual(calls,[
            ('project_create',{'location':str(native.parent),'name':'Vietsub','video':{
                'width':320,'height':180,'rateNum':24000,'rateDen':1001}}),
            ('media_import',{'path':path,'file':str(self.video)}),
            ('clip_add',{'path':path,'mediaId':'m6','trackId':'t2','start':0}),
            ('edit_apply',{'path':path,'command':{'op':'placeCaptions',
                'cues':[{'start':.25,'duration':1.25,'text':'Lời Việt'}],
                'look':{'offsetY':.35,'style':{'fontFamily':'Hanken Grotesk','fontSize':.04,'fontWeight':600,
                         'background':'#00000099','backgroundPaddingX':.012,
                         'backgroundPaddingY':.005,'backgroundRadius':.005,
                         'finish':{'plate':{'byLine':True}}}}}}),
            ('project_save',{'path':path}),('project_close',{'path':path,'save':False}),
        ])
        self.assertEqual(self.video.read_bytes(),b'video fixture')
        self.assertIn('Lời Việt',self.subtitles.read_text(encoding='utf-8'))
        with patch.object(editor_handoff,'_concat_server',side_effect=AssertionError('reopen must not recreate')):
            reopened=editor_handoff.prepare_concat_project(self.concat,self.video,self.subtitles,self.root,engine.Job())
        self.assertEqual(reopened,native)

    def test_concat_does_not_seed_changed_subtitles_or_touch_an_existing_project(self):
        import engine
        from video_dub_export import subtitle_digest

        self.subtitles.write_text('1\n00:00:00,250 --> 00:00:01,500\nLời đã duyệt\n',encoding='utf-8')
        expected = subtitle_digest(self.subtitles)
        self.subtitles.write_text('1\n00:00:00,250 --> 00:00:01,500\nLời bị thay\n',encoding='utf-8')
        root = self.root/'concat-edit'
        with patch('editor_handoff._concat_server', side_effect=AssertionError('Must not open Concat')):
            with self.assertRaisesRegex(editor_handoff.EditorHandoffError, 'Phụ đề đã đổi'):
                editor_handoff.prepare_concat_project(self.concat,self.video,self.subtitles,
                    self.root,engine.Job(),expected_srt=expected)
            self.assertFalse(root.exists())
            native = root/'Vietsub'
            native.mkdir(parents=True)
            document = native/'concat.json'
            document.write_text('{"edited": true}')
            with self.assertRaisesRegex(editor_handoff.EditorHandoffError, 'Phụ đề đã đổi'):
                editor_handoff.prepare_concat_project(self.concat,self.video,self.subtitles,
                    self.root,engine.Job(),expected_srt=expected)
            self.assertEqual(document.read_text(),'{"edited": true}')

    def test_missing_or_non_native_paths_never_start_a_child(self):
        invalid = (
            ("other", self.capcap, {}),
            ("capcap", self.root / "missing" / "CapCap.exe", {}),
            ("capcap", self.fixture("CapCap.bat", b"fixture"), {}),
            ("capcap", self.concat, {}),
            ("concat", self.concat, {"concat_project": self.video}),
            ("concat", self.concat, {"concat_project": self.root / "missing-dir"}),
            ("concat", self.concat, {"video": "https://example.invalid/movie.mp4"}),
            ("concat", self.concat, {"video": "//server/share/movie.mp4"}),
            ("concat", self.concat, {"subtitles": self.video}),
            ("capcap", self.capcap, {"concat_project": self.root}),
        )
        with patch("editor_handoff.subprocess.Popen") as start:
            for editor, executable, options in invalid:
                with self.subTest(editor=editor, executable=executable, options=options):
                    with self.assertRaises(editor_handoff.EditorHandoffError):
                        editor_handoff.launch_editor(editor, executable, **options)
            start.assert_not_called()

    def test_os_launch_error_surfaces_as_a_handoff_error(self):
        with patch("editor_handoff.subprocess.Popen", side_effect=PermissionError("denied")):
            with self.assertRaises(editor_handoff.EditorHandoffError):
                editor_handoff.launch_editor("concat", self.concat)


if __name__ == "__main__":
    unittest.main()
