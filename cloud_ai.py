"""Desktop-only cloud review adapters with fixed provider endpoints."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import hashlib
import http.client
import json
import re
import ssl
import sys
from urllib.parse import urlencode


@dataclass(frozen=True)
class Provider:
    label: str
    host: str
    models_path: str | None
    generate_path: str
    auth: str = 'Authorization'
    models_field: str = 'data'
    catalog_url: str | None = None


# Model names are editable. Endpoints and authentication are never user-configurable.
PROVIDERS = {
    'qwen': Provider('Qwen quốc tế (DashScope)', 'dashscope-intl.aliyuncs.com',
                     None, '/compatible-mode/v1/chat/completions',
                     catalog_url='https://www.alibabacloud.com/help/en/model-studio/models'),
    'deepseek': Provider('DeepSeek', 'api.deepseek.com', '/models', '/chat/completions'),
    'gemini': Provider('Google Gemini', 'generativelanguage.googleapis.com',
                       '/v1beta/models', '/v1beta/models/{model}:generateContent', 'x-goog-api-key', 'models'),
    'openai': Provider('OpenAI API', 'api.openai.com', '/v1/models', '/v1/responses'),
    'anthropic': Provider('Anthropic Claude', 'api.anthropic.com', '/v1/models', '/v1/messages'),
}
LOCAL_LABEL = 'Ollama trên máy (mặc định)'
PROVIDER_LABELS = {'local': LOCAL_LABEL, **{key: value.label for key, value in PROVIDERS.items()}}


class CloudError(RuntimeError):
    """Control flow and errors safe to display/log; never holds upstream content."""

    def __init__(self, category, message):
        super().__init__(message)
        self.category = category


def provider_config(provider):
    if not isinstance(provider, str) or provider not in PROVIDERS:
        raise ValueError('Chọn nhà cung cấp cloud được hỗ trợ.')
    return PROVIDERS[provider]


def validate_model(provider, value):
    provider_config(provider)
    if not isinstance(value, str):
        raise ValueError('ID model không hợp lệ; không nhập khóa API vào ô này.')
    value = value.strip(' ')
    if provider == 'gemini':
        value = value.removeprefix('models/')
    # Only plausible API IDs. Never accept a URL, query, or common API-key shapes.
    # OpenAI fine-tune IDs may contain colons but other supported routes need none.
    pattern = r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}'
    fine_tune = provider == 'openai' and re.fullmatch(r'ft:[A-Za-z0-9][A-Za-z0-9._:-]{0,124}', value)
    if (not (fine_tune or re.fullmatch(pattern, value)) or '..' in value
            or value.lower().startswith(('sk-', 'aiza', 'bearer-', 'api-key-', 'token-'))
            or re.search(r'[A-Za-z0-9_]{32,}', value)):
        raise ValueError('ID model không hợp lệ; không nhập khóa API vào ô này.')
    return value


def review_state_path(root, provider, model):
    if provider == 'local':
        return root / 'context-review-state.json'
    model = validate_model(provider, model)
    identifier = hashlib.sha256(model.encode('ascii')).hexdigest()[:24]
    return root / f'context-review-cloud-{provider}-{identifier}.json'


def validate_token(key):
    if not isinstance(key, str) or not re.fullmatch(r'[!-~]{1,2560}', key):
        raise CloudError('key_format', 'Nhập khóa API hợp lệ, không kèm khoảng trắng hoặc tiền tố Bearer.')
    return key


_CREDENTIAL_PREFIX = 'VietsubStudio/CloudAI/'
_CRED_TYPE_GENERIC = 1
_CRED_PERSIST_LOCAL_MACHINE = 2  # Persistent for this user on this device; not roaming.
_ERROR_NOT_FOUND = 1168


class _Credential(ctypes.Structure):
    _fields_ = [
        ('Flags', wintypes.DWORD), ('Type', wintypes.DWORD), ('TargetName', wintypes.LPWSTR),
        ('Comment', wintypes.LPWSTR), ('LastWritten', wintypes.FILETIME),
        ('CredentialBlobSize', wintypes.DWORD), ('CredentialBlob', ctypes.POINTER(wintypes.BYTE)),
        ('Persist', wintypes.DWORD), ('AttributeCount', wintypes.DWORD),
        ('Attributes', ctypes.c_void_p), ('TargetAlias', wintypes.LPWSTR), ('UserName', wintypes.LPWSTR),
    ]


_CredentialPointer = ctypes.POINTER(_Credential)


class WindowsCredentialStore:
    @property
    def supported(self):
        return sys.platform == 'win32'

    def _api(self, provider, name, *argtypes, restype=wintypes.BOOL):
        provider_config(provider)
        if not self.supported:
            raise CloudError('unsupported', 'Lưu khóa API chỉ hỗ trợ Windows Credential Manager; không lưu khóa ra tệp.')
        try:
            fn = getattr(ctypes.WinDLL('Advapi32.dll', use_last_error=True), name)
            fn.argtypes = argtypes
            fn.restype = restype
        except (OSError, AttributeError):
            raise CloudError('storage', 'Không mở được Windows Credential Manager.') from None
        return fn

    def read(self, provider):
        read = self._api(provider, 'CredReadW', wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                         ctypes.POINTER(_CredentialPointer))
        free = self._api(provider, 'CredFree', ctypes.c_void_p, restype=None)
        credential = _CredentialPointer()
        if not read(_CREDENTIAL_PREFIX + provider, _CRED_TYPE_GENERIC, 0, ctypes.byref(credential)):
            if ctypes.get_last_error() == _ERROR_NOT_FOUND:
                return None
            raise CloudError('storage', 'Không đọc được khóa API trong Windows Credential Manager.')
        try:
            blob = credential.contents
            if not 1 <= blob.CredentialBlobSize <= 2560 or not blob.CredentialBlob:
                raise CloudError('storage', 'Khóa đã lưu không hợp lệ; hãy thay khóa.')
            try:
                return validate_token(ctypes.string_at(blob.CredentialBlob, blob.CredentialBlobSize).decode('ascii'))
            except UnicodeDecodeError:
                raise CloudError('storage', 'Khóa đã lưu không hợp lệ; hãy thay khóa.') from None
        finally:
            free(credential)

    def write(self, provider, key):
        write = self._api(provider, 'CredWriteW', _CredentialPointer, wintypes.DWORD)
        key = validate_token(key)
        buffer = ctypes.create_string_buffer(key.encode('ascii'))
        try:
            credential = _Credential(Type=_CRED_TYPE_GENERIC, TargetName=_CREDENTIAL_PREFIX + provider,
                                     CredentialBlobSize=len(key), Persist=_CRED_PERSIST_LOCAL_MACHINE,
                                     CredentialBlob=ctypes.cast(buffer, ctypes.POINTER(wintypes.BYTE)))
            if not write(ctypes.byref(credential), 0):
                raise CloudError('storage', 'Không lưu được khóa API trong Windows Credential Manager.')
        finally:
            ctypes.memset(buffer, 0, len(buffer))

    def delete(self, provider):
        delete = self._api(provider, 'CredDeleteW', wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD)
        if not delete(_CREDENTIAL_PREFIX + provider, _CRED_TYPE_GENERIC, 0):
            if ctypes.get_last_error() != _ERROR_NOT_FOUND:
                raise CloudError('storage', 'Không xóa được khóa API trong Windows Credential Manager.')


def _status_error(status):
    if 300 <= status < 400:
        return CloudError('redirect', 'Máy chủ yêu cầu chuyển hướng; ứng dụng đã chặn.')
    if status == 401:
        return CloudError('auth', 'Xác thực thất bại (HTTP 401); kiểm tra hoặc thay khóa API.')
    if status == 403:
        return CloudError('permission', 'Không có quyền truy cập (HTTP 403); kiểm tra quyền của khóa và khu vực.')
    if status == 429:
        return CloudError('rate_limit', 'Máy chủ báo giới hạn yêu cầu (HTTP 429); kiểm tra tài khoản trước khi thử lại.')
    if status in (408, 425) or 500 <= status <= 599:
        return CloudError('unavailable', 'Dịch vụ tạm thời không khả dụng; thử lại sau.')
    if status == 404:
        return CloudError('not_found', 'Không tìm thấy API hoặc model (HTTP 404); kiểm tra ID model và quyền truy cập.')
    if status in (400, 422):
        return CloudError('request', 'Máy chủ từ chối yêu cầu; kiểm tra khóa và model hỗ trợ văn bản.')
    return CloudError('request', 'Yêu cầu cloud không thành công.')


class CloudClient:
    def __init__(self, provider, token):
        self.provider = provider
        self.config = provider_config(provider)
        self._token = validate_token(token)

    def _request(self, method, path, data, timeout):
        config = self.config
        auth_value = 'Bearer ' + self._token if config.auth == 'Authorization' else self._token
        headers = {config.auth: auth_value, 'Accept': 'application/json'}
        if self.provider == 'anthropic':
            headers['anthropic-version'] = '2026-10-21'
        body = None
        if data is not None:
            headers['Content-Type'] = 'application/json'
            body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        limit = 1024 * 1024
        try:
            # Direct HTTPS to the configured host; no proxy discovery or redirect handler.
            # Default trust store, hostname and certificate verification remain enabled.
            with_connection = http.client.HTTPSConnection(config.host, timeout=timeout,
                                                           context=ssl.create_default_context())
            try:
                with_connection.request(method, path, body=body, headers=headers)
                response = with_connection.getresponse()
                if response.status != 200:
                    raise _status_error(response.status)
                raw = response.read(limit+1)
            finally:
                with_connection.close()
        except (OSError, http.client.HTTPException):
            raise CloudError('unavailable', 'Không kết nối được dịch vụ qua HTTPS; kiểm tra Internet và TLS.') from None
        if len(raw) > limit:
            raise CloudError('response', 'Phản hồi cloud vượt giới hạn dung lượng.')
        try:
            result = json.loads(raw)
        except (ValueError, RecursionError):
            raise CloudError('response', 'Phản hồi cloud không có định dạng hợp lệ.') from None
        if not isinstance(result, dict) or result.get('error'):
            raise CloudError('response', 'Phản hồi cloud không có định dạng hợp lệ.')
        return result

    def check_key(self):
        """Authenticated reachability only: one GET with no dialogue or generation."""
        if self.config.models_path is None:
            raise CloudError('check_unsupported', 'Đã lưu; chưa xác minh qua danh sách model. Không gửi yêu cầu tạo nội dung.')
        self._model_page(self.config.models_path)

    def _model_page(self, path):
        result = self._request('GET', path, None, timeout=12)
        if not isinstance(result.get(self.config.models_field), list):
            raise CloudError('response', 'API không trả về danh sách model hợp lệ.')
        return result

    def list_models(self, check=lambda: None):
        """Keep catalog order; never infer release dates from IDs."""
        base = self.config.models_path
        if base is None:
            raise CloudError('check_unsupported', 'Chưa có API danh sách được xác minh; xem danh mục của hãng.')
        path = base
        ids, seen_cursors = {}, set()
        for _ in range(10):
            check()
            result = self._model_page(path)
            check()
            for row in result[self.config.models_field]:
                if not isinstance(row, dict) or row.get('lifecycle') == 'retired':
                    continue
                if self.provider == 'gemini':
                    methods = row.get('supportedGenerationMethods')
                    if not isinstance(methods, list) or 'generateContent' not in methods:
                        continue
                    value = row.get('name')
                else:
                    value = row.get('id')
                    modalities = row.get('output_modalities')
                    if isinstance(modalities, list) and 'text' not in modalities:
                        continue
                try:
                    model = validate_model(self.provider, value)
                except ValueError:
                    continue
                if self._token not in model:
                    ids[model] = None
            if self.provider == 'gemini' and result.get('nextPageToken'):
                parameter, cursor = 'pageToken', result['nextPageToken']
            elif self.provider in ('openai', 'anthropic') and result.get('has_more') is True:
                parameter = 'after' if self.provider == 'openai' else 'after_id'
                cursor = result.get('last_id')
            else:
                return tuple(ids)
            if (not isinstance(cursor, str) or not re.fullmatch(r'[!-~]{1,2048}', cursor)
                    or self._token in cursor or cursor in seen_cursors):
                raise CloudError('response', 'API trả về mốc phân trang không hợp lệ.')
            seen_cursors.add(cursor)
            path = f'{base}?{urlencode({parameter: cursor})}'
        raise CloudError('response', 'Danh sách model vượt giới hạn 10 trang; có thể nhập ID từ trang của hãng.')

    def reject_token(self, *values):
        """Check raw strings before JSON escaping or saving user settings."""
        for value in values:
            if isinstance(value, str) and self._token in value:
                raise CloudError('request', 'Nội dung có chứa khóa API đã lưu; hãy xóa khóa khỏi nội dung văn bản.')
            if isinstance(value, dict):
                for k, v in value.items():
                    self.reject_token(k, v)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    self.reject_token(item)

    def ask(self, model, payload, timeout):
        """Convert a bounded subtitle prompt into a text-generation request."""
        model = validate_model(self.provider, model)
        system, user = (entry['content'] for entry in payload['messages'])
        self.reject_token(model, system, user)
        limit = payload['options']['num_predict']
        if self.provider == 'gemini':
            data = {'systemInstruction': {'parts': [{'text': system}]},
                    'contents': [{'role': 'user', 'parts': [{'text': user}]}],
                    'generationConfig': {'maxOutputTokens': limit}}
        elif self.provider == 'anthropic':
            data = {'model': model, 'system': system, 'max_tokens': limit,
                    'messages': [{'role': 'user', 'content': user}]}
        elif self.provider == 'openai':
            data = {'model': model, 'instructions': system, 'input': user,
                    'max_output_tokens': limit, 'store': False}
        else:
            data = {'model': model, 'messages': [{'role': 'system', 'content': system},
                                                 {'role': 'user', 'content': user}], 'max_tokens': limit}
            if self.provider == 'qwen':
                data['enable_thinking'] = False
            else:
                data['thinking'] = {'type': 'disabled'}
        result = self._request('POST', self.config.generate_path.format(model=model), data, timeout)
        try:
            text = self._text(result)
            if not isinstance(text, str) or not text.strip() or self._token in text:
                raise ValueError
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            # Content failures are retried/split by context_review's existing policy.
            # The underlying output/error must never leak in a traceback or log.
            raise ValueError('Phản hồi hiệu đính bị cắt, bị chặn hoặc không có văn bản hợp lệ.') from None
        return {'done': True, 'done_reason': 'stop', 'message': {'content': text}}

    def _text(self, result):
        if self.provider == 'gemini':
            candidate = result['candidates'][0]
            if candidate['finishReason'] == 'STOP':
                return ''.join(p['text'] for p in candidate['content']['parts'] if 'text' in p and not p.get('thought'))
        elif self.provider == 'anthropic':
            if result['stop_reason'] == 'end_turn':
                return ''.join(p['text'] for p in result['content'] if p['type'] == 'text')
        elif self.provider == 'openai':
            if result['status'] == 'completed':
                messages = [m for m in result['output'] if m['type'] == 'message' and m['role'] == 'assistant']
                if len(messages) != 1 or messages[0]['status'] != 'completed':
                    return None
                parts = messages[0]['content']
                if all(p['type'] == 'output_text' for p in parts):
                    return ''.join(p['text'] for p in parts)
        else:
            choice = result['choices'][0]
            if choice['finish_reason'] == 'stop' and not choice['message'].get('refusal'):
                return choice['message']['content']
        return None
