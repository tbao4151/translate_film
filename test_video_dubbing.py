import contextlib
import io
import json
import types
import os
import sys
import time
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

import omnivoice_worker
import video_dubbing
from engine import Cancelled, Job
from video_dubbing import OmniVoiceConfig, synthesize, validate_config


FAKE_AUDIO = '''
import sys
import wave
from pathlib import Path

model_dir, manifest, output = map(Path, sys.argv[1:4])

def write_wav(number, *, rate=24000, silence=False):
    with wave.open(str(output / f'{number:06}.wav'), 'wb') as wav:
        wav.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        wav.writeframes((b'\\x00\\x00' if silence else b'\\x01\\x02') * 120)
'''


class Synthesis(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='dub test tiếng Việt ')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / 'out'
        self.model = self.root / 'model'
        self.python = Path(sys.executable)
        self.config = OmniVoiceConfig(self.python, self.model)
        for name in (
            'config.json', 'model.safetensors', 'tokenizer.json', 'tokenizer_config.json',
            'audio_tokenizer/config.json', 'audio_tokenizer/model.safetensors',
            'audio_tokenizer/preprocessor_config.json',
        ):
            path = self.model / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'fixture')
        self.job = Job(log=lambda _: None)

    def fake_worker(self, script):
        path = self.root / 'fake worker.py'
        path.write_text(FAKE_AUDIO + script, encoding='utf-8')
        return patch.object(video_dubbing, 'WORKER_PATH', path)

    def assert_no_temporary_job(self):
        self.assertEqual({file.name for file in self.root.iterdir()}, {'model', 'fake worker.py'})

    def test_missing_files_do_not_start_worker(self):
        validate_config(self.config)
        (self.model / 'audio_tokenizer/model.safetensors').unlink()
        with patch.object(video_dubbing.subprocess, 'Popen', side_effect=AssertionError('worker launched')):
            with self.assertRaisesRegex(ValueError, 'audio_tokenizer/model.safetensors'):
                synthesize(self.config, ['Xin chào.'], self.out, self.job)
        self.assertFalse(self.out.exists())

    def test_worker_manifest_contains_only_text(self):
        seen = self.root / 'manifest received.json'
        texts = ['Xin chào Việt Nam.\nHẹn gặp lại!', 'Đừng đổi lời thoại.']
        with self.fake_worker(f'''
assert sys.flags.isolated and model_dir.is_absolute()
assert sys.argv[4:] == ['16', 'auto', '1.0']
Path({str(seen)!r}).write_bytes(manifest.read_bytes())
write_wav(1)
write_wav(2)
'''):
            result = synthesize(self.config, texts, self.out, self.job)

        manifest = seen.read_bytes()
        self.assertIn('Việt Nam'.encode('utf-8'), manifest)
        self.assertEqual(json.loads(manifest), texts)
        self.assertEqual(result, [self.out / '000001.wav', self.out / '000002.wav'])
        self.assertEqual(list(sorted(self.out.iterdir())), result)
        for path in result:
            with wave.open(str(path), 'rb') as wav:
                self.assertEqual(wav.getparams()[:4], (1, 2, 24000, 120))

    def test_designed_voice_and_rate_reach_the_worker_without_changing_text(self):
        with self.fake_worker('''
import json
assert sys.argv[4:] == ['16', 'female-bright', '1.25']
assert json.loads(manifest.read_text(encoding='utf-8')) == ['Xin chào.']
write_wav(1)
'''):
            config = OmniVoiceConfig(self.python, self.model, voice='female-bright', speed=1.25)
            self.assertEqual(synthesize(config, ['Xin chào.'], self.out, self.job), [self.out / '000001.wav'])

    def test_custom_voice_reaches_worker_as_separate_validated_traits(self):
        from omnivoice_worker import VoiceDesign

        with self.fake_worker('''
import json
assert sys.argv[4:] == ['16', 'custom', '1.15', 'male', '', 'very high pitch', 'whisper']
assert json.loads(manifest.read_text(encoding='utf-8')) == ['Xin chào.']
write_wav(1)
'''):
            config = OmniVoiceConfig(self.python, self.model, voice='custom', speed=1.15,
                                     design=VoiceDesign(gender='male', pitch='very high pitch', style='whisper'))
            self.assertEqual(synthesize(config, ['Xin chào.'], self.out, self.job), [self.out / '000001.wav'])

    def test_worker_applies_voice_design_and_rate_to_vietnamese_speech(self):
        calls = []
        def generate(**kwargs):
            calls.append(kwargs)
            return [np.ones(120)]

        model = types.SimpleNamespace(sampling_rate=24000, generate=generate)
        libraries = {
            'torch': types.SimpleNamespace(float32=object(), set_num_threads=lambda _: None,
                                           inference_mode=contextlib.nullcontext),
            'soundfile': types.SimpleNamespace(write=lambda stream, *_a, **_k: stream.write(b'audio')),
            'omnivoice': types.SimpleNamespace(OmniVoice=types.SimpleNamespace(from_pretrained=lambda *_a, **_k: model)),
        }
        manifest = self.root / 'manifest.json'
        manifest.write_text('["Xin chào."]', encoding='utf-8')
        self.out.mkdir()
        for options, expected in (
            (['auto', '1.0'], {}),
            (['female-bright', '1.25'], {'instruct': 'female, young adult, high pitch', 'speed': 1.25}),
            (['male-deep', '0.8'], {'instruct': 'male, middle-aged, low pitch', 'speed': 0.8}),
            (['female-elder', '1'], {'instruct': 'female, elderly, low pitch'}),
            (['female-young-whisper', '1'], {'instruct': 'female, young adult, moderate pitch, whisper'}),
            (['male-elder-mid', '1'], {'instruct': 'male, elderly, moderate pitch'}),
            (['custom', '1.15', 'male', 'teenager', 'very high pitch', 'whisper'],
             {'instruct': 'male, teenager, very high pitch, whisper', 'speed': 1.15}),
            (['custom', '1', '', 'elderly', '', ''], {'instruct': 'elderly'}),
            (['custom', '1', '', '', '', ''], {}),
            (['auto', '0.70'], {'speed': 0.7}),
            (['auto', '5'], {'speed': 5.0}),
        ):
            with self.subTest(options=options), patch.dict(sys.modules, libraries), patch.dict(os.environ), patch.object(omnivoice_worker, 'version', return_value='0.2.1'):
                args = [str(self.model), str(manifest), str(self.out), '16', *options]
                self.assertEqual(omnivoice_worker.main(args), 0)
                self.assertEqual(calls.pop(), dict(text='Xin chào.', language='vi', num_step=16, **expected))
                (self.out / '000001.wav').unlink()

    def test_worker_rejects_invalid_voice_and_speed_before_loading_model(self):
        manifest = self.root / 'manifest.json'
        manifest.write_text('["Xin chào."]', encoding='utf-8')
        self.out.mkdir()
        for options in (['not allowed', '1'], ['auto', 'nan'], ['auto', '5.01'], ['auto', '0.1'],
                        ['custom', '1', 'male', '', 'high pitch'],
                        ['custom', '1', 'male, female', '', '', ''],
                        ['custom', '1', '', '', 'british accent', ''],
                        ['custom', '1', '', '', '', 'angry'],
                        ['female-elder', '1', 'male', '', '', '']):
            with self.subTest(options=options), patch.dict(os.environ), contextlib.redirect_stderr(io.StringIO()) as log:
                args = [str(self.model), str(manifest), str(self.out), '16', *options]
                self.assertEqual(omnivoice_worker.main(args), 1)
                self.assertEqual(log.getvalue().strip(), 'OMNIVOICE_ERROR INPUT')
                self.assertFalse(list(self.out.iterdir()))

    def test_invalid_speech_options_are_rejected_before_launch(self):
        for options in ({'voice': 'unknown'}, {'speed': True}, {'speed': float('inf')},
                        {'speed': 0.69}, {'speed': 5.01}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                with patch.object(video_dubbing.subprocess, 'Popen', side_effect=AssertionError('worker launched')):
                    synthesize(OmniVoiceConfig(self.python, self.model, **options), ['Xin chào.'], self.out, self.job)

    def test_invalid_voice_design_is_rejected_before_spawn(self):
        from omnivoice_worker import VoiceDesign

        for voice, design in (
            ('custom', VoiceDesign(gender='female, male')),
            ('custom', VoiceDesign(age='british accent')),
            ('custom', VoiceDesign(pitch='low')),
            ('custom', VoiceDesign(style='angry')),
            ('custom', VoiceDesign(gender=[])),
            ('custom', None),
            ('male-deep', VoiceDesign(gender='female')),
        ):
            with self.subTest(voice=voice, design=design):
                config = OmniVoiceConfig(self.python, self.model, voice=voice, design=design)
                with patch.object(video_dubbing.subprocess, 'Popen', side_effect=AssertionError('worker launched')):
                    with self.assertRaises(ValueError):
                        synthesize(config, ['Xin chào.'], self.out, self.job)

    def test_listen_plays_only_temp_pcm_then_cleans_it(self):
        from video_dubbing import listen_to_line

        work = []
        def play(argv, *, quiet):
            wav = Path(argv[-1])
            self.assertEqual(argv[argv.index('-protocol_whitelist') + 1], 'file')
            self.assertEqual(argv[argv.index('-f') + 1], 'wav')
            self.assertIn('-autoexit', argv)
            with wave.open(str(wav), 'rb') as audio:
                self.assertEqual(audio.getnframes(), 120)
            work.append(wav.parent.parent)

        with self.fake_worker('write_wav(1)'), patch('video_dubbing.shutil.which', return_value='ffplay'), patch.object(self.job, 'run', side_effect=play):
            listen_to_line(self.config, 'Xin chào.', self.job, on_playing=lambda: self.assertFalse(work))
        self.assertEqual(len(work), 1)
        self.assertFalse(work[0].exists())

    def test_voice_sample_reuses_persistent_pcm_without_starting_worker_again(self):
        cache_dir = self.root / 'voice samples'
        played = []

        def play(argv, *, quiet):
            with wave.open(str(argv[-1]), 'rb') as audio:
                played.append(audio.readframes(audio.getnframes()))

        with self.fake_worker('write_wav(1)'), patch('video_dubbing.shutil.which', return_value='ffplay'):
            first = Job(log=lambda _: None)
            with patch.object(first, 'run', side_effect=play):
                video_dubbing.listen_to_voice_sample(self.config, first, on_playing=lambda: None,
                                                     cache_dir=cache_dir)
            self.assertEqual(len(list(cache_dir.glob('*.wav'))), 1)
            second = Job(log=lambda _: None)
            with patch.object(second, 'run', side_effect=play), patch.object(
                video_dubbing.subprocess, 'Popen', side_effect=AssertionError('repeated synthesis')
            ):
                video_dubbing.listen_to_voice_sample(self.config, second, on_playing=lambda: None,
                                                     cache_dir=cache_dir)
        self.assertEqual(played, [b'\x01\x02' * 120] * 2)

    def test_voice_sample_defaults_to_app_data_and_synthesizes_only_fixed_demo(self):
        local = self.root / 'local'
        configured = self.root / 'app data'
        with self.fake_worker('''
import json
assert json.loads(manifest.read_text(encoding='utf-8')) == [
    'Xin chào, đây là mẫu giọng tiếng Việt. Chúc bạn một ngày tốt lành!'
]
write_wav(1)
'''), patch.dict(os.environ, VIETSUB_DATA=str(configured), LOCALAPPDATA=str(local)):
            with video_dubbing.voice_sample(self.config, self.job) as wav:
                self.assertGreater(wav.stat().st_size, 44)
        self.assertEqual(len(list((configured / 'voice-sample-cache').glob('*.wav'))), 1)
        self.assertFalse(local.exists())

    def test_voice_sample_separates_speed_traits_steps_and_model_changes(self):
        from dataclasses import replace
        from omnivoice_worker import VoiceDesign

        cache_dir = self.root / 'voice samples'
        custom = replace(self.config, voice='custom', design=VoiceDesign(gender='male'))
        with self.fake_worker('write_wav(1)'):
            for config in (self.config, replace(self.config, speed=1.25),
                           replace(self.config, num_step=8), custom,
                           replace(custom, design=VoiceDesign(gender='male', style='whisper'))):
                with video_dubbing.voice_sample(config, self.job, cache_dir=cache_dir):
                    pass
            (self.model / 'config.json').write_bytes(b'model file changed')
            with video_dubbing.voice_sample(self.config, self.job, cache_dir=cache_dir):
                pass
        self.assertEqual(len(list(cache_dir.glob('*.wav'))), 6)

    def test_voice_sample_regenerates_truncated_cache(self):
        cache_dir = self.root / 'voice samples'
        with self.fake_worker('write_wav(1)'):
            with video_dubbing.voice_sample(self.config, self.job, cache_dir=cache_dir):
                pass
            cached, = cache_dir.glob('*.wav')
            original = cached.read_bytes()
            cached.write_bytes(original[:50])
            with video_dubbing.voice_sample(self.config, self.job, cache_dir=cache_dir) as wav:
                self.assertEqual(wav.read_bytes(), original)
        self.assertEqual(cached.read_bytes(), original)
        self.assertEqual(list(cache_dir.iterdir()), [cached])

    def test_cancelled_voice_sample_does_not_publish_pcm(self):
        cache_dir = self.root / 'voice samples'
        started = self.root / 'sample started'
        deadline = time.monotonic() + 10

        def cancel_worker():
            while not started.exists() and time.monotonic() < deadline:
                time.sleep(.02)
            self.job.stop.set()

        with self.fake_worker(f'''
import time
write_wav(1)
Path({str(started)!r}).touch()
time.sleep(20)
'''):
            monitor = threading.Thread(target=cancel_worker, daemon=True)
            monitor.start()
            try:
                with self.assertRaises(Cancelled):
                    with video_dubbing.voice_sample(self.config, self.job, cache_dir=cache_dir):
                        self.fail('Cancelled sample was available for playback')
            finally:
                monitor.join(timeout=10)
        self.assertTrue(started.exists())
        self.assertFalse(cache_dir.exists())

    def test_voice_sample_plays_fresh_wav_when_model_file_disappears_after_synthesis(self):
        cache_dir = self.root / 'voice samples'
        played = []

        def play(argv, *, quiet):
            wav = argv[-1]
            with wave.open(str(wav), 'rb') as audio:
                self.assertEqual(audio.readframes(120), b'\x01\x02' * 120)
            played.append(wav)

        with self.fake_worker("write_wav(1)\n(model_dir / 'config.json').unlink()"), \
             patch('video_dubbing.shutil.which', return_value='ffplay'), \
             patch.object(self.job, 'run', side_effect=play):
            video_dubbing.listen_to_voice_sample(self.config, self.job, on_playing=lambda: None,
                                                 cache_dir=cache_dir)
        wav, = played
        self.assertFalse(wav.exists())
        self.assertFalse(cache_dir.exists())

    def test_voice_sample_still_plays_a_fresh_wav_if_cache_cannot_be_saved(self):
        cache_dir = self.root / 'not a directory'
        cache_dir.write_bytes(b'untouched')
        with self.fake_worker('write_wav(1)'):
            with video_dubbing.voice_sample(self.config, self.job, cache_dir=cache_dir) as wav:
                with wave.open(str(wav), 'rb') as audio:
                    self.assertEqual(audio.readframes(120), b'\x01\x02' * 120)
        self.assertEqual(cache_dir.read_bytes(), b'untouched')
        self.assertFalse(wav.exists())

    def test_cancel_leaves_no_dub_or_video(self):
        stop = threading.Event()
        started = self.root / 'worker started'
        survived = self.root / 'worker survived'
        deadline = time.monotonic() + 10

        def cancel_after_first_cue():
            while not started.is_file() and time.monotonic() < deadline:
                time.sleep(.02)
            stop.set()

        with self.fake_worker(f'''
import time
write_wav(1)
Path({str(started)!r}).touch()
time.sleep(1.5)
Path({str(survived)!r}).touch()
write_wav(2)
'''):
            monitor = threading.Thread(target=cancel_after_first_cue, daemon=True)
            monitor.start()
            try:
                with self.assertRaises(Cancelled):
                    synthesize(self.config, ['Chào bạn.', 'Tạm biệt.'], self.out, Job(log=lambda _: None, stop=stop))
            finally:
                monitor.join(timeout=10)
        self.assertTrue(started.is_file())
        time.sleep(1.6)  # Catch a surviving Windows venv interpreter after its launcher exits.
        self.assertFalse(survived.exists())
        started.unlink()
        self.assert_no_temporary_job()

    def test_invalid_config_is_rejected(self):
        for config in (
            OmniVoiceConfig(self.root / 'missing.exe', self.model),
            OmniVoiceConfig(self.python, self.model, num_step=True),
            OmniVoiceConfig(self.python, self.model, num_step=0),
            OmniVoiceConfig(self.python, self.model, num_step=65),
        ):
            with self.subTest(config=config), self.assertRaises(ValueError):
                validate_config(config)

    def test_invalid_batch_is_rejected_before_launch(self):
        for texts in ('not a batch', [' '], ['a' * 501], ['lời'] * 65, ['lời\x00'], ['\ud800'], [42]):
            with self.subTest(texts=texts), self.assertRaises(ValueError):
                with patch.object(video_dubbing.subprocess, 'Popen', side_effect=AssertionError('worker launched')):
                    synthesize(self.config, texts, self.out, self.job)
        self.assertFalse(self.out.exists())

    def test_unexpected_wav_format_does_not_publish_earlier_cue(self):
        with self.fake_worker('write_wav(1)\nwrite_wav(2, rate=16000)\n'):
            with self.assertRaisesRegex(RuntimeError, r'\b2\b'):
                synthesize(self.config, ['Chào bạn.', 'Tạm biệt.'], self.out, self.job)
        self.assert_no_temporary_job()

    def test_silent_wav_is_rejected(self):
        with self.fake_worker('write_wav(1, silence=True)\n'):
            with self.assertRaisesRegex(RuntimeError, r'\b1\b'):
                synthesize(self.config, ['Chào bạn.'], self.out, self.job)
        self.assert_no_temporary_job()

    def test_truncated_wav_is_rejected(self):
        with self.fake_worker('''
write_wav(1)
with (output / '000001.wav').open('r+b') as stream:
    stream.truncate(90)
'''):
            with self.assertRaisesRegex(RuntimeError, r'\b1\b'):
                synthesize(self.config, ['Chào bạn.'], self.out, self.job)
        self.assert_no_temporary_job()

    def test_existing_output_is_not_overwritten(self):
        self.out.mkdir()
        existing = self.out / '000002.wav'
        existing.write_bytes(b'old audio')
        with patch.object(video_dubbing.subprocess, 'Popen', side_effect=AssertionError('worker launched')):
            with self.assertRaises(FileExistsError):
                synthesize(self.config, ['Chào bạn.', 'Tạm biệt.'], self.out, self.job)
        self.assertEqual(list(self.out.iterdir()), [existing])
        self.assertEqual(existing.read_bytes(), b'old audio')

    def test_collision_during_publish_never_replaces_existing_file(self):
        self.out.mkdir()
        existing = self.out / '000002.wav'
        with self.fake_worker(f'''
write_wav(1)
write_wav(2)
Path({str(existing)!r}).write_bytes(b'other job audio')
'''):
            with self.assertRaises(FileExistsError):
                synthesize(self.config, ['Chào bạn.', 'Tạm biệt.'], self.out, self.job)
        self.assertEqual(list(self.out.iterdir()), [existing])
        self.assertEqual(existing.read_bytes(), b'other job audio')

    def test_worker_receives_offline_environment_before_python_starts(self):
        with self.fake_worker('''
import os
assert os.environ['HF_HUB_OFFLINE'] == '1'
assert os.environ['TRANSFORMERS_OFFLINE'] == '1'
assert os.environ['HF_HUB_DISABLE_TELEMETRY'] == '1'
write_wav(1)
'''):
            with patch.dict(os.environ, HF_HUB_OFFLINE='0', TRANSFORMERS_OFFLINE='0', HF_HUB_DISABLE_TELEMETRY='0'):
                self.assertEqual(synthesize(self.config, ['Chào bạn.'], self.out, self.job), [self.out / '000001.wav'])
                self.assertEqual(os.environ['HF_HUB_OFFLINE'], '0')

    def test_worker_failure_does_not_publish_earlier_cue(self):
        with self.fake_worker('''
write_wav(1)
print('Tạm biệt.', file=sys.stderr)
print('OMNIVOICE_ERROR CUE 2', file=sys.stderr)
raise SystemExit(1)
'''):
            with self.assertRaisesRegex(RuntimeError, 'câu 2') as result:
                synthesize(self.config, ['Chào bạn.', 'Tạm biệt.'], self.out, self.job)
            self.assertNotIn('Tạm biệt.', str(result.exception))
        self.assert_no_temporary_job()


if __name__ == '__main__':
    unittest.main()
