"""Offline cloud review tests. Never use live provider credentials or requests."""
import dataclasses
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import time
import threading
import sys
from uuid import uuid4
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

import app
import cloud_ai
import engine


FAKE_KEY = 'fake-token-for-tests-only'
CONTRACTS = {
    # host, GET path, POST path, model, list field, authentication header
    'qwen': ('dashscope-intl.aliyuncs.com', None,
             '/compatible-mode/v1/chat/completions', 'qwen-plus', 'data', 'Authorization'),
    'deepseek': ('api.deepseek.com', '/models', '/chat/completions',
                 'deepseek-flash', 'data', 'Authorization'),
    'gemini': ('generativelanguage.googleapis.com', '/v1beta/models',
               '/v1beta/models/gemini-text-example:generateContent', 'gemini-text-example', 'models', 'x-goog-api-key'),
    'openai': ('api.openai.com', '/v1/models', '/v1/responses', 'gpt-4.1-mini', 'data', 'Authorization'),
    'anthropic': ('api.anthropic.com', '/v1/models', '/v1/messages',
                  'claude-haiku-5-5', 'data', 'Authorization'),
}


def payload():
    return {'model': 'unused-by-adapter', 'options': {'num_predict': 256, 'num_ctx': 4096},
            'messages': [{'role': 'system', 'content': 'Edit the subtitles.'},
                         {'role': 'user', 'content': '{"zh":"你好","vi":"Xin chào"}'}]}


def generation_result(provider, text):
    if provider == 'gemini':
        return {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': text}]}}]}
    if provider == 'anthropic':
        return {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': text}]}
    if provider == 'openai':
        return {'status': 'completed', 'output': [{'type': 'message', 'role': 'assistant',
                       'status': 'completed', 'content': [{'type': 'output_text', 'text': text}]}]}
    return {'choices': [{'finish_reason': 'stop', 'message': {'content': text}}]}


def fake_transport(callback):
    """Mock the connection boundary, keeping request construction/response handling real."""
    def connect(host, **options):
        class Connection:
            def request(self, method, path, body=None, headers=None):
                self.result = callback(host, method, path, body, headers, options)

            def getresponse(self):
                return self.result

            def close(self):
                pass
        return Connection()
    return patch('cloud_ai.http.client.HTTPSConnection', side_effect=connect)


class Response:
    def __init__(self, status, result=None):
        self.status = status
        self.body = json.dumps(result).encode('utf-8')
        self.reads = []

    def read(self, amount):
        self.reads.append(amount)
        return self.body[:amount]


class CloudHTTP(unittest.TestCase):
    def assertCredentials(self, provider, kind, headers):
        value = 'Bearer ' + FAKE_KEY if kind == 'Authorization' else FAKE_KEY
        self.assertEqual(headers[kind], value)
        if provider == 'anthropic':
            self.assertEqual(headers['anthropic-version'], '2026-10-21')

    def test_saved_key_check_sends_exactly_one_authenticated_get_without_a_body(self):
        for provider, (host, path, _, model, field, auth) in CONTRACTS.items():
            if path is None:
                continue
            with self.subTest(provider=provider):
                calls = []

                def respond(actual_host, method, actual_path, body, headers, options):
                    calls.append(method)
                    self.assertEqual((actual_host, actual_path, method, body), (host, path, 'GET', None))
                    self.assertCredentials(provider, auth, headers)
                    self.assertTrue(options['context'].check_hostname)
                    self.assertLessEqual(options['timeout'], 15)
                    return Response(200, {field: []})  # No assertion about quota or even model availability.

                with fake_transport(respond):
                    cloud_ai.CloudClient(provider, FAKE_KEY).check_key()
                self.assertEqual(calls, ['GET'])

    def test_catalog_preserves_official_order_and_follows_documented_cursors(self):
        cases = {
            'openai': ('/v1/models', '/v1/models?after=gpt-old',
                       {'data': [{'id': 'gpt-new'}, {'id': 'gpt-old'}], 'has_more': True, 'last_id': 'gpt-old'},
                       {'data': [{'id': 'gpt-older'}]}, ('gpt-new', 'gpt-old', 'gpt-older')),
            'anthropic': ('/v1/models', '/v1/models?after_id=claude-current',
                          {'data': [{'id': 'claude-current'}], 'has_more': True, 'last_id': 'claude-current'},
                          {'data': [{'id': 'claude-retired', 'lifecycle': 'retired'}, {'id': 'claude-live'}]},
                          ('claude-current', 'claude-live')),
            'gemini': ('/v1beta/models', '/v1beta/models?pageToken=next%2B%2F%3D',
                       {'models': [{'name': 'models/gemini-new', 'supportedGenerationMethods': ['generateContent']},
                                   {'name': 'models/embedding-new', 'supportedGenerationMethods': ['embedContent']}],
                        'nextPageToken': 'next+/='},
                       {'models': [{'name': 'models/gemini-previous', 'supportedGenerationMethods': ['generateContent']}]},
                       ('gemini-new', 'gemini-previous')),
        }
        for provider, (path, next_path, first, second, expected) in cases.items():
            with self.subTest(provider=provider):
                calls = []
                def respond(host, method, request_path, body, headers, options):
                    self.assertEqual((host, method, body), (CONTRACTS[provider][0], 'GET', None))
                    calls.append(request_path)
                    return Response(200, first if len(calls) == 1 else second)
                with fake_transport(respond):
                    self.assertEqual(cloud_ai.CloudClient(provider, FAKE_KEY).list_models(), expected)
                self.assertEqual(calls, [path, next_path])

    def test_catalog_filters_invalid_duplicate_and_non_text_entries_without_guessing_order(self):
        response = Response(200, {'data': [{'id': 'deepseek-z', 'output_modalities': ['text']},
            {'id': 'deepseek-other', 'output_modalities': ['image']}, {'id': 'deepseek-a'},
            {'id': 'deepseek-z'}, {'id': FAKE_KEY}, {'id': 'https://invalid.test/model'}]})
        with fake_transport(lambda *_: response):
            self.assertEqual(cloud_ai.CloudClient('deepseek', FAKE_KEY).list_models(), ('deepseek-z', 'deepseek-a'))

    def test_catalog_stops_at_repeated_cursor_and_never_sends_echoed_credential(self):
        for cursor, count in (('repeat', 2), (FAKE_KEY, 1)):
            with self.subTest(cursor=cursor):
                response = Response(200, {'models': [], 'nextPageToken': cursor})
                with fake_transport(lambda *_: response) as connects, self.assertRaises(cloud_ai.CloudError):
                    cloud_ai.CloudClient('gemini', FAKE_KEY).list_models()
                self.assertEqual(connects.call_count, count)

    def test_qwen_never_probes_an_unverified_model_list_or_generation(self):
        with fake_transport(lambda *_: self.fail('Qwen key check must not connect')):
            with self.assertRaises(cloud_ai.CloudError) as caught:
                cloud_ai.CloudClient('qwen', FAKE_KEY).check_key()
        self.assertEqual(caught.exception.category, 'check_unsupported')

    def test_generation_reuses_only_review_prompt_and_returns_the_existing_reply_shape(self):
        for provider, (host, _, path, model, _, auth) in CONTRACTS.items():
            with self.subTest(provider=provider):
                source = payload()
                system, user = (role['content'] for role in source['messages'])
                expected = {
                    'qwen': {'model': model, 'messages': source['messages'], 'max_tokens': 256, 'enable_thinking': False},
                    'deepseek': {'model': model, 'messages': source['messages'], 'max_tokens': 256,
                                 'thinking': {'type': 'disabled'}},
                    'gemini': {'systemInstruction': {'parts': [{'text': system}]},
                               'contents': [{'role': 'user', 'parts': [{'text': user}]}],
                               'generationConfig': {'maxOutputTokens': 256}},
                    'openai': {'model': model, 'instructions': system, 'input': user,
                               'max_output_tokens': 256, 'store': False},
                    'anthropic': {'model': model, 'system': system, 'max_tokens': 256,
                                  'messages': [{'role': 'user', 'content': user}]},
                }[provider]

                def respond(actual_host, method, actual_path, body, headers, options):
                    self.assertEqual((actual_host, actual_path, method), (host, path, 'POST'))
                    self.assertCredentials(provider, auth, headers)
                    self.assertEqual(json.loads(body), expected)
                    self.assertNotIn(FAKE_KEY.encode(), body)
                    return Response(200, generation_result(provider, 'Chào bạn.'))

                with fake_transport(respond):
                    result = cloud_ai.CloudClient(provider, FAKE_KEY).ask(model, source, 90)
                self.assertEqual(result['message']['content'], 'Chào bạn.')
                self.assertTrue(result['done'])

    def test_http_failures_are_classified_without_reading_bodies_or_following_redirects(self):
        for status, category in ((302, 'redirect'), (401, 'auth'), (403, 'permission'),
                                 (429, 'rate_limit'), (503, 'unavailable')):
            with self.subTest(status=status):
                response = Response(status, {'message': FAKE_KEY + ' provider-private-error'})
                with fake_transport(lambda *_: response) as dial:
                    with self.assertRaises(cloud_ai.CloudError) as caught:
                        cloud_ai.CloudClient('openai', FAKE_KEY).check_key()
                self.assertEqual(caught.exception.category, category)
                self.assertNotIn(FAKE_KEY, str(caught.exception))
                self.assertNotIn('provider-private-error', str(caught.exception))
                self.assertEqual(response.reads, [])
                self.assertEqual(dial.call_count, 1)

    def test_model_listing_rejects_unexpected_or_oversize_success(self):
        for response in (Response(200, {'error': FAKE_KEY}), Response(200, {'data': ['x' * 2_000_000]})):
            with self.subTest(size=len(response.body)), fake_transport(lambda *_: response):
                with self.assertRaises(cloud_ai.CloudError) as caught:
                    cloud_ai.CloudClient('openai', FAKE_KEY).check_key()
                self.assertNotIn(FAKE_KEY, str(caught.exception))
                self.assertLess(response.reads[0], 2_000_000)

    def test_generation_rejects_partial_blocked_or_reasoning_only_output(self):
        for provider, result in (
            ('openai', {'status': 'incomplete', 'output': generation_result('openai', 'Dở')['output']}),
            ('deepseek', {'choices': [{'finish_reason': 'length', 'message': {'content': FAKE_KEY}}]}),
            ('qwen', {'choices': [{'finish_reason': 'content_filter', 'message': {'content': FAKE_KEY}}]}),
            ('gemini', {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [
                {'text': FAKE_KEY, 'thought': True}]}}]}),
            ('gemini', {'candidates': [{'finishReason': 'MAX_TOKENS', 'content': {'parts': [{'text': 'Dở'}]}}]}),
            ('anthropic', {'stop_reason': 'max_tokens', 'content': [{'type': 'text', 'text': FAKE_KEY}]}),
        ):
            with self.subTest(provider=provider), fake_transport(lambda *_: Response(200, result)):
                with self.assertRaises(ValueError) as caught:
                    cloud_ai.CloudClient(provider, FAKE_KEY).ask(CONTRACTS[provider][3], payload(), 90)
                self.assertNotIn(FAKE_KEY, str(caught.exception))

    def test_generation_never_places_the_saved_key_in_a_prompt_or_model_response(self):
        source = payload()
        source['messages'][1]['content'] = 'sample text ' + FAKE_KEY
        with fake_transport(lambda *_: self.fail('A prompt containing the API key must not be sent')):
            with self.assertRaises(cloud_ai.CloudError) as caught:
                cloud_ai.CloudClient('openai', FAKE_KEY).ask('gpt-4.1-mini', source, 90)
        self.assertNotIn(FAKE_KEY, str(caught.exception))
        with fake_transport(lambda *_: Response(200, generation_result('openai', 'Xin chào '+FAKE_KEY))):
            with self.assertRaises(ValueError) as caught:
                cloud_ai.CloudClient('openai', FAKE_KEY).ask('gpt-4.1-mini', payload(), 90)
        self.assertNotIn(FAKE_KEY, str(caught.exception))

    def test_transport_exception_has_no_upstream_chain_or_details(self):
        def fail(*_):
            raise OSError(FAKE_KEY)
        with fake_transport(fail), self.assertRaises(cloud_ai.CloudError) as caught:
            cloud_ai.CloudClient('openai', FAKE_KEY).check_key()
        import traceback
        self.assertNotIn(FAKE_KEY, ''.join(traceback.format_exception(caught.exception)))
        self.assertEqual(caught.exception.category, 'unavailable')

    def test_model_id_allows_gemini_resource_prefix_but_cannot_change_route_or_store_known_key_shapes(self):
        self.assertEqual(cloud_ai.validate_model('gemini', 'models/gemini-2.5-flash'), 'gemini-2.5-flash')
        for invalid in ('https://elsewhere.test/model', '../gpt-4.1', 'gpt-4.1?key=abc',
                        'sk-ant-test-only', 'AIza' + 'A' * 35, 'A' * 64, 'gpt-4.1\nX: value'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError) as caught:
                cloud_ai.validate_model('openai', invalid)
            self.assertNotIn(invalid, str(caught.exception))

    def test_unsupported_credential_manager_does_not_fall_back_to_files(self):
        with patch('cloud_ai.sys.platform', 'linux'):
            store = cloud_ai.WindowsCredentialStore()
            self.assertFalse(store.supported)
            for op in (lambda: store.read('openai'), lambda: store.write('openai', FAKE_KEY),
                       lambda: store.delete('openai')):
                with self.assertRaises(cloud_ai.CloudError) as caught:
                    op()
                self.assertEqual(caught.exception.category, 'unsupported')

    @unittest.skipUnless(sys.platform == 'win32', 'Requires Windows Credential Manager')
    def test_native_credential_store_round_trip_uses_isolated_target_and_fake_token(self):
        with patch('cloud_ai._CREDENTIAL_PREFIX', 'VietsubStudio/Test/' + uuid4().hex + '/'):
            store = cloud_ai.WindowsCredentialStore()
            self.addCleanup(store.delete, 'openai')
            self.assertIsNone(store.read('openai'))
            store.write('openai', FAKE_KEY)
            self.assertEqual(store.read('openai'), FAKE_KEY)
            self.assertIsNone(store.read('gemini'))
            store.write('openai', FAKE_KEY+'-replacement')
            self.assertEqual(store.read('openai'), FAKE_KEY+'-replacement')
            store.delete('openai')
            self.assertIsNone(store.read('openai'))

    def test_provider_and_model_have_separate_checkpoints_and_ollama_path_is_unchanged(self):
        root = Path('test-revision')
        path = cloud_ai.review_state_path
        self.assertEqual(path(root, 'local', 'qwen2.5:7b'), root/'context-review-state.json')
        a = path(root, 'qwen', 'qwen-plus')
        self.assertEqual(a.parent, root)
        self.assertNotEqual(a, path(root, 'qwen', 'qwen-max'))
        self.assertNotEqual(a, path(root, 'deepseek', 'qwen-plus'))
        self.assertNotEqual(a, path(root, 'local', 'qwen-plus'))


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
class CloudTranslationFlow(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.video = self.root/'private-name.mp4'
        self.source = self.root/'private-source.zh.srt'
        self.logs = []
        self.job = engine.Job(self.logs.append)
        self.job.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=96x54:r=4:d=8',
                      '-pix_fmt', 'yuv420p', '-an', self.video], quiet=True)
        engine.write_srt(self.source, [engine.Cue(i, i+.5, text) for i, text in enumerate(
            ('陆总，你好', '我们走吧', '在这里等', '不是今天', '明天见', '再见'))])
        self.glossary = self.root/'private-terms.json'
        engine.save_json(self.glossary, {'names': {'陆总': 'Sếp Lục', '另外': 'Không liên quan'}, 'replace_vi': {}})
        self.args = {'output': str(self.root/'output'), 'source_srt': str(self.source), 'translator': 'cloud',
                     'cloud_provider': 'openai', 'cloud_model': 'gpt-selected', 'glossary': str(self.glossary),
                     'film_context': 'Bạn cũ gặp lại', 'dialogue_style': 'modern'}

    def test_cloud_requires_runtime_authorization_before_processing(self):
        s = engine.Settings(**self.args)
        with fake_transport(lambda *_: self.fail('No API request is authorized')), \
                patch('engine.urllib.request.urlopen', side_effect=AssertionError('No Ollama fallback')):
            with self.assertRaisesRegex(RuntimeError, 'xác nhận'):
                engine.process(str(self.video), s, self.job)
            with self.assertRaisesRegex(RuntimeError, 'xác nhận'):
                engine.process_video(self.video, s, self.job)
            with self.assertRaisesRegex(RuntimeError, '(?i)nhà cung cấp'):
                engine.process(str(self.video), s, self.job, cloud_client=cloud_ai.CloudClient('qwen', FAKE_KEY))
        self.assertFalse(Path(s.output).exists())

    def test_cloud_translates_text_only_and_resumes_from_provider_specific_checkpoint(self):
        s = engine.Settings(**self.args)
        calls, attempts = [], []
        expected = ['Xin chào, Sếp Lục', 'Đi thôi nào', 'Đợi ở đây', 'Không phải hôm nay', 'Mai gặp', 'Tạm biệt']
        client = cloud_ai.CloudClient('openai', FAKE_KEY)

        def respond(host, method, path, body, headers, opts):
            data = json.loads(body)
            prompt = json.loads(data['input'])
            ids = [line['id'] for line in prompt['lines']]
            attempts.append((data['model'], ids))
            calls.append(prompt)
            self.assertEqual((host, method, path), ('api.openai.com', 'POST', '/v1/responses'))
            self.assertEqual(headers['Authorization'], 'Bearer '+FAKE_KEY)
            self.assertEqual(set(data), {'model', 'instructions', 'input', 'max_output_tokens', 'store'})
            self.assertFalse(data['store'])
            self.assertEqual(prompt['film_context'], 'Bạn cũ gặp lại')
            self.assertNotIn('另外', prompt['glossary'])
            for forbidden in ('private-name.mp4', 'private-source.zh.srt', self.glossary.name, FAKE_KEY):
                self.assertNotIn(forbidden, body.decode('utf-8'))
            if len(attempts) == 2:
                return Response(429, {'error': {'message': FAKE_KEY}})
            texts = [{'id': i, 'vi': expected[i-1]} for i in reversed(ids)]
            return Response(200, generation_result('openai', json.dumps({'translations': texts}, ensure_ascii=False)))

        with fake_transport(respond):
            with self.assertRaisesRegex(cloud_ai.CloudError, '429'):
                engine.process(str(self.video), s, self.job, cloud_client=client)
            root = engine.process(str(self.video), s, self.job, cloud_client=client)[0]
            meta = engine.load_json(root/'project.json')
            self.assertEqual(attempts, [('gpt-selected', [1, 2, 3, 4]), ('gpt-selected', [5, 6]), ('gpt-selected', [5, 6])])
            self.assertEqual(calls[0]['glossary'], {'陆总': 'Sếp Lục'})
            self.assertEqual(calls[0]['next_context'], ['明天见', '再见'])
            self.assertEqual(calls[2]['previous_translations'][-1], {'id': 4, 'vi': 'Không phải hôm nay'})
            vi = engine.read_srt(meta['vi'])
            self.assertEqual([c.text for c in vi], expected)
            self.assertEqual([(c.start, c.end) for c in vi], [(i, i+.5) for i in range(6)])
            engine.process(str(self.video), dataclasses.replace(s, cloud_model='gpt-other'), self.job, cloud_client=client)
            self.assertEqual(attempts[-2:], [('gpt-other', [1, 2, 3, 4]), ('gpt-other', [5, 6])])
            other = engine.load_json(root/'project.json')
            self.assertNotEqual(meta['translation_id'], other['translation_id'])
            self.assertEqual(meta['recognition_id'], other['recognition_id'])
        self.assertNotIn(FAKE_KEY, '\n'.join(self.logs))
        for path in root.rglob('*.json'):
            self.assertNotIn(FAKE_KEY, path.read_text(encoding='utf-8'))

    def test_cloud_rejects_a_saved_key_in_film_note_before_writing_project_files(self):
        s = engine.Settings(**dict(self.args, film_context='Ghi chú: '+FAKE_KEY))
        with fake_transport(lambda *_: self.fail('Do not send the credential in a prompt')), \
                self.assertRaises(cloud_ai.CloudError) as caught:
            engine.process_video(self.video, s, self.job, cloud_client=cloud_ai.CloudClient('openai', FAKE_KEY))
        self.assertNotIn(FAKE_KEY, str(caught.exception))
        self.assertFalse(Path(s.output).exists())

    def test_cloud_rejects_duplicate_ids_and_keeps_failed_batch_uncommitted(self):
        s = engine.Settings(**self.args)
        client = cloud_ai.CloudClient('openai', FAKE_KEY)
        duplicate = json.dumps({'translations': [{'id': i, 'vi': 'Tạm biệt'} for i in (1, 1, 3, 4)]})
        with fake_transport(lambda *_: Response(200, generation_result('openai', duplicate))), \
                self.assertRaisesRegex(RuntimeError, '1–4'):
            engine.process_video(self.video, s, self.job, cloud_client=client)
        self.assertEqual(list(self.root.rglob('auto.vi.srt')), [])
        self.assertEqual(list((self.root/'output').glob('*/.cache/translation_*/*.json')), [])

    def test_cloud_rejects_truncated_response_as_translation_error(self):
        s = engine.Settings(**self.args)
        result = {'status': 'incomplete', 'incomplete_details': {'reason': 'max_output_tokens'}, 'output': []}
        with fake_transport(lambda *_: Response(200, result)), self.assertRaisesRegex(RuntimeError, 'Dịch cloud câu 1–4'):
            engine.process_video(self.video, s, self.job, cloud_client=cloud_ai.CloudClient('openai', FAKE_KEY))
        self.assertEqual(list(self.root.rglob('auto.vi.srt')), [])


class DesktopCloudReview(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        prefs = patch.object(app, 'DATA', self.root/'prefs')
        prefs.start()
        self.addCleanup(prefs.stop)
        try:
            self.app = app.App()
        except tk.TclError as exc:
            if 'display' in str(exc).lower():
                self.skipTest('Tk requires a display')
            raise
        self.addCleanup(self.app.destroy)
        self.app.update()

    @staticmethod
    def widgets(root):
        yield root
        for child in root.winfo_children():
            yield from DesktopCloudReview.widgets(child)

    def button(self, parent, title):
        return next(w for w in self.widgets(parent) if isinstance(w, ttk.Button) and w.cget('text') == title)

    def select_openai(self, model=None):
        self.assertIn('cloud', self.app.pages, 'Desktop cloud settings page is missing')
        self.app.show('cloud')
        panel = self.app.pages['cloud']
        combo = next(w for w in self.widgets(panel) if isinstance(w, ttk.Combobox))
        combo.set('OpenAI API')
        combo.event_generate('<<ComboboxSelected>>')
        self.app.update()
        if model is not None:
            picker = self.model_picker(panel)
            picker.delete(0, 'end')
            picker.insert(0, model)
            self.button(panel, 'Lưu nhà cung cấp và model').invoke()
        return panel

    def model_picker(self, panel):
        return [w for w in self.widgets(panel) if isinstance(w, ttk.Combobox)][1]

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_translation_checkbox_prompts_on_first_run_and_resume_with_pinned_provider(self):
        a = self.app
        video = self.root/'private-name.mp4'
        engine.Job().run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=96x54:r=2:d=3',
                          '-pix_fmt', 'yuv420p', '-an', video], quiet=True)
        source = self.root/'source.srt'
        engine.write_srt(source, [engine.Cue(0, 1, '你好')])
        a.source.set(str(video))
        a.v['source_srt'].set(str(source))
        a.v['output'].set(str(self.root/'output'))
        prompts, requests = [], []
        answers = iter([False, True, False, True])

        def ask(title, text, **kw):
            prompts.append(text)
            self.assertEqual(kw['default'], 'no')
            return next(answers)

        def respond(host, method, path, body, *_):
            requests.append((host, method, json.loads(body)['model']))
            if len(requests) == 1:
                return Response(429, {'error': {'message': FAKE_KEY}})
            return Response(200, generation_result('openai', '{"translations":[{"id":1,"vi":"Xin chào"}]}'))

        with patch('cloud_ai.WindowsCredentialStore.supported', True), \
                patch('cloud_ai.WindowsCredentialStore.read', return_value=FAKE_KEY), \
                patch('app.messagebox.askyesno', side_effect=ask), patch('app.messagebox.showerror') as errors, \
                fake_transport(respond):
            self.select_openai('gpt-selected')
            a.show('new')
            toggle = next((w for w in self.widgets(a.pages['new'])
                           if isinstance(w, ttk.Checkbutton) and w.cget('text') == 'Dịch lời thoại bằng AI cloud'), None)
            self.assertIsNotNone(toggle, '01 must have a dedicated opt-in for cloud translation')
            self.assertFalse(toggle.instate(['selected']))
            toggle.invoke()
            a.start.invoke()
            self.assertIsNone(a.worker)
            self.assertEqual(requests, [])
            a.start.invoke()
            self.wait_for_worker()
            self.assertIn('429', errors.call_args.args[1])
            project = engine.project_path(self.root/'output', video)
            a.cloud_provider, a.cloud_models = 'gemini', {'gemini': 'gemini-other'}
            a.load_project(project/'run.json', resume=True)
            self.assertTrue(toggle.instate(['selected']))
            a.start.invoke()
            self.assertIsNone(a.worker)
            self.assertEqual(len(requests), 1)
            a.start.invoke()
            self.wait_for_worker()
            self.assertEqual(requests, [('api.openai.com', 'POST', 'gpt-selected')]*2)
            self.assertEqual([c.text for c in a.cues], ['Xin chào'])
            self.assertFalse(toggle.instate(['selected']))
        self.assertEqual(len(prompts), 4)
        for text in prompts:
            self.assertIn('OpenAI API', text)
            self.assertIn('gpt-selected', text)
            self.assertNotIn(FAKE_KEY, text)
        prefs = engine.load_json(self.root/'prefs'/'preferences.json')['settings']
        self.assertEqual(prefs['translator'], 'nllb')

    def test_settings_list_provider_models_without_autosaving_or_filling_a_hardcoded_default(self):
        with patch('cloud_ai.WindowsCredentialStore.supported', True), \
                patch('cloud_ai.WindowsCredentialStore.read', return_value=FAKE_KEY), \
                fake_transport(lambda *_: Response(200, {'data': [{'id': 'gpt-from-api'}, {'id': 'gpt-existing'}]})):
            panel = self.select_openai()
            picker = self.model_picker(panel)
            self.assertEqual(picker.get(), '')
            self.button(panel, 'Tải danh sách model').invoke()
            self.wait_for_worker()
            self.assertEqual(tuple(picker['values']), ('gpt-from-api', 'gpt-existing'))
            self.assertEqual(picker.get(), '')
            self.assertEqual(self.app.cloud_provider, 'local')
            picker.current(1)
            self.button(panel, 'Lưu nhà cung cấp và model').invoke()
            self.assertEqual(self.app.cloud_models['openai'], 'gpt-existing')
            self.assertEqual(self.app.cloud_provider, 'openai')

    def test_cancel_inflight_catalog_clears_loading_status_without_using_result(self):
        started, release = threading.Event(), threading.Event()

        def respond(*_):
            started.set()
            if not release.wait(5):
                raise AssertionError('Test did not release the mock response')
            return Response(200, {'data': [{'id': 'gpt-ignored'}]})

        with patch('cloud_ai.WindowsCredentialStore.supported', True), \
                patch('cloud_ai.WindowsCredentialStore.read', return_value=FAKE_KEY), fake_transport(respond):
            panel = self.select_openai()
            self.button(panel, 'Tải danh sách model').invoke()
            try:
                self.assertTrue(started.wait(5))
                self.app.cancel_job()
            finally:
                release.set()
            self.wait_for_worker()
            self.assertFalse(self.model_picker(panel)['values'])
            status = [self.app.getvar(str(w.cget('textvariable'))) for w in self.widgets(panel)
                      if isinstance(w, ttk.Label) and w.cget('textvariable')]
            self.assertIn('Đã dừng tải danh sách model.', status)
            self.assertNotIn('Đang tải danh sách model…', status)

    def test_qwen_catalog_opens_alibaba_docs_without_using_a_key(self):
        panel = self.select_openai()
        provider = next(w for w in self.widgets(panel) if isinstance(w, ttk.Combobox))
        provider.set(cloud_ai.PROVIDER_LABELS['qwen'])
        provider.event_generate('<<ComboboxSelected>>')
        self.app.update()
        self.assertEqual(self.model_picker(panel).get(), '')
        self.assertTrue(self.button(panel, 'Tải danh sách model').instate(['disabled']))
        with patch('app.webbrowser.open') as open_url, fake_transport(lambda *_: self.fail('No API request')):
            self.button(panel, 'Danh mục chính thức của Qwen').invoke()
        open_url.assert_called_once_with('https://www.alibabacloud.com/help/en/model-studio/models')

    def wait_for_worker(self):
        deadline = time.monotonic() + 5
        while self.app.worker and time.monotonic() < deadline:
            self.app.update()
            time.sleep(.02)
        self.assertIsNone(self.app.worker)

    def test_settings_mask_replace_check_saved_key_only_and_delete(self):
        records = {}
        with patch('cloud_ai.WindowsCredentialStore.supported', True), \
                patch('cloud_ai.WindowsCredentialStore.read', side_effect=records.get), \
                patch('cloud_ai.WindowsCredentialStore.write', side_effect=records.__setitem__), \
                patch('cloud_ai.WindowsCredentialStore.delete', side_effect=lambda p: records.pop(p, None)), \
                patch('app.messagebox.askyesno', return_value=True), patch('app.messagebox.showerror') as err:
            panel = self.select_openai('gpt-selected')
            entry = next(w for w in self.widgets(panel) if isinstance(w, ttk.Entry) and str(w.cget('show')))
            for token in (FAKE_KEY, FAKE_KEY+'-replacement'):
                entry.insert(0, token)
                self.button(panel, 'Lưu / thay khóa').invoke()
                self.assertEqual(records, {'openai': token})
                self.assertEqual(entry.get(), '')
            entry.insert(0, 'fake-unsaved-token')
            seen = []

            def respond(host, method, path, body, headers, _):
                seen.append((host, method, path, body, headers['Authorization']))
                return Response(200, {'data': []})

            with fake_transport(respond):
                self.button(panel, 'Kiểm tra khóa đã lưu').invoke()
                self.wait_for_worker()
            self.assertEqual(seen, [('api.openai.com', 'GET', '/v1/models', None, 'Bearer '+FAKE_KEY+'-replacement')])
            self.assertNotIn('fake-unsaved-token', str(records))
            self.button(panel, 'Xóa khóa').invoke()
            self.assertEqual(records, {})
            self.assertEqual(entry.get(), '')
            self.assertFalse(err.called)
        prefs = (self.root/'prefs'/'cloud-ai-preferences.json').read_text(encoding='utf-8')
        self.assertNotIn('fake-', prefs)
        self.assertNotIn('openai', engine.Settings.__annotations__)

    def test_every_cloud_review_run_requires_consent_and_preserves_local_checkpoint(self):
        a = self.app
        self.assertIn('cloud', a.pages, 'Desktop cloud settings page is missing')
        (self.root/'prefs').mkdir(exist_ok=True)
        with patch('cloud_ai.WindowsCredentialStore.supported', True), \
                patch('cloud_ai.WindowsCredentialStore.read', return_value=FAKE_KEY):
            self.select_openai('gpt-selected')
            zh = self.root/'auto.zh.srt'
            vi = self.root/'auto.vi.srt'
            project = self.root/'project.json'
            source = [engine.Cue(0, 2, '你好'), engine.Cue(2, 4, '再见')]
            draft = [engine.Cue(0, 2, 'Xin chào'), engine.Cue(2, 4, 'Tạm biệt')]
            engine.write_srt(zh, source)
            engine.write_srt(vi, draft)
            local = self.root/'context-review-state.json'
            local.write_text('{"local":true}', encoding='utf-8')
            a.project = (self.root, self.root/'sample.mp4', {'zh': str(zh), 'vi': str(vi), 'duration': 4})
            a.project_file = project
            a.active_srt = vi
            a.cues, a.zh = draft, source
            a.v['glossary'].set('')
            calls = []

            def respond(host, method, path, body, headers, _):
                data = json.loads(json.loads(body)['input'])
                calls.append((host, method, path, data))
                text = 'Bối cảnh mẫu.' if 'dialogue' in data else '1 | Chào bạn\n2 | Tạm biệt'
                return Response(200, generation_result('openai', text))

            def open_review():
                a.context_review_dialog()
                a.update()
                return next(w for w in a.winfo_children() if isinstance(w, tk.Toplevel))

            with fake_transport(respond), patch('app.messagebox.askyesno', side_effect=[False, True, False]) as consent, \
                    patch('app.messagebox.showinfo'), patch('app.messagebox.showerror') as err, \
                    patch.object(a, 'load_project'), patch('engine.preflight') as preflight:
                d = open_review()
                start = self.button(d, 'Bắt đầu / Tiếp tục hiệu đính')
                start.invoke()
                self.assertEqual(calls, [])
                self.assertIsNone(a.worker)
                start.invoke()
                self.wait_for_worker()
                self.assertFalse(err.called, err.call_args)
                self.assertFalse(preflight.called)
                self.assertTrue(calls)
                count = len(calls)
                d = open_review()
                self.button(d, 'Bắt đầu / Tiếp tục hiệu đính').invoke()
                self.assertEqual(len(calls), count)
                self.assertEqual(consent.call_count, 3)
                notice = consent.call_args.args[1]
                for disclosure in ('OpenAI API', 'tiếng Trung', 'bản nháp', 'từ điển', 'ngữ cảnh', 'video', 'phí'):
                    self.assertIn(disclosure, notice)
                d.destroy()
            self.assertEqual(local.read_text(encoding='utf-8'), '{"local":true}')
            self.assertEqual(engine.read_srt(vi), draft)
            self.assertEqual(engine.read_srt(self.root/'edited.vi.srt')[0].text, 'Chào bạn')
            self.assertEqual([(m, p) for _, m, p, _ in calls], [('POST', '/v1/responses')] * count)
            self.assertEqual(len(list(self.root.glob('context-review-cloud-*.json'))), 1)


if __name__ == '__main__':
    unittest.main()
