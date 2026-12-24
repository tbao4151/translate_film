"""Bounded Ollama retry and partial translation checkpoints.

Transport adaptation must not change the existing recognition/revision keys or
replace the selected translator. Only accepted translations are checkpointed.
"""
import re
from urllib.error import URLError


HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]')


def generation_budget(texts):
    """Positive, bounded output budget, including JSON overhead and long cues."""
    return min(2048, max(160, sum(80 + min(432, 4*len(t)) for t in texts)))


def check_generation(raw):
    if not isinstance(raw, dict) or raw.get('error') or raw.get('done') is False:
        raise ValueError('Invalid Ollama response')
    if raw.get('done_reason') == 'length':
        raise ValueError('Ollama reached num_predict; incomplete response rejected')


def plain_translation(raw, source):
    """Reject truncated, empty, Chinese, wrapped, or explanatory fallback output."""
    check_generation(raw)
    text = raw['message']['content']
    if not isinstance(text, str):
        raise ValueError('Invalid plain translation')
    text = text.strip()
    if (not text or HAN.search(text) or not any(c.isalpha() for c in text)
            or any(c in text for c in '\r\n{}') or text.startswith(('[', '```', 'Bản dịch:', 'Dịch:', 'Translation:'))
            or len(text) > max(180, min(600, len(source)*8+80))):
        raise ValueError('Invalid plain translation')
    return text


def is_timeout(exc):
    if isinstance(exc, TimeoutError):
        return True
    if isinstance(exc, URLError):
        reason = exc.reason
        return isinstance(reason, TimeoutError) or (
            isinstance(reason, str) and reason.strip().lower() in {'timed out', 'timeout'})
    return False


def retryable_content(exc):
    return is_timeout(exc) or isinstance(exc, (ValueError, KeyError, TypeError))


class RetryPolicy:
    def __init__(self):
        self.compact = False
        self.limit = 4

    def request(self, size, call, split, check, log, cancelled, fallback=None):
        err = None
        for attempt in range(2):
            check()
            timeout = 120 if size == 1 else 180
            try:
                if attempt and size == 1 and fallback is not None and retryable_content(err):
                    log('Thử lại một câu bằng prompt gọn, không ép JSON.')
                    return fallback(timeout)
                return call(self.compact, timeout)
            except cancelled:
                raise
            except Exception as exc:
                err = exc
                log(f'Ollama thử {attempt+1}/2 lỗi: {exc}')
                if is_timeout(exc):
                    self.compact = True
                    self.limit = min(self.limit, max(1, size//2))
                    if size > 1:
                        break  # Do not repeat an oversized timed-out request.
        if size > 1 and retryable_content(err):
            check()
            log('Chia nhỏ batch Ollama để thử lại.' + (' Giảm ngữ cảnh sau timeout.' if self.compact else ''))
            return split()
        raise RuntimeError(f'Ollama không trả được bản dịch hợp lệ: {err}. Checkpoint đã hoàn thành được giữ; kiểm tra Ollama/model rồi tiếp tục.') from err


def validate_texts(values, maximum):
    if not isinstance(values, list) or len(values) > maximum or any(
        not isinstance(t, str) or not t.strip() for t in values):
        raise ValueError('Checkpoint/batch dịch không hợp lệ.')


def resumable_batch(partial, start, end, load, save, translate, check, log, request_size=4):
    """Keep old 16-cue full checkpoints, and persist accepted 1–4-cue prefixes.

    `translate(a, b, accepted)` receives the previously saved prefix for history.
    Caller publishes its existing full checkpoint before removing the sidecar.
    """
    if end <= start:
        raise ValueError('Invalid translation batch')
    values = load(partial) if partial.exists() else []
    validate_texts(values, end-start)
    if values:
        log(f'Dùng lại {len(values)}/{end-start} câu đã dịch trong batch dở.')
    while start+len(values) < end:
        check()
        a = start+len(values)
        size = request_size() if callable(request_size) else request_size
        if type(size) is not int or size < 1:
            raise ValueError('Invalid request size')
        b = min(end, a+size)
        new = translate(a, b, list(values))
        validate_texts(new, b-a)
        if len(new) != b-a:
            raise ValueError('Batch dịch bị thiếu câu.')
        check()
        values.extend(new)
        save(partial, values)
        log(f'Dịch {b} câu; checkpoint nhỏ đã lưu ({len(values)}/{end-start}).')
    return values
