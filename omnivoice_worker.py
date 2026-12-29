"""Private entry point for the optional OmniVoice Python environment."""

import json
import os
import sys
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

OMNIVOICE_VERSION = '0.2.1'
OFFLINE_ENV = dict(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
MODEL_FILES = (
    'config.json', 'model.safetensors', 'tokenizer.json', 'tokenizer_config.json',
    'audio_tokenizer/config.json', 'audio_tokenizer/model.safetensors',
    'audio_tokenizer/preprocessor_config.json',
)
MAX_CUES = 64
MAX_TEXT_LENGTH = 500
RATE = 24000
MAX_FRAMES = RATE * 120
MIN_SPEED, MAX_SPEED = 0.70, 5.00
# Voice-design tokens accepted by OmniVoice 0.2.1 for Vietnamese synthesis.
# Do not list English accents, Chinese dialects or unsupported styles.
VOICE_TRAITS = {
    'gender': ('Giới tính', {'male': 'Nam', 'female': 'Nữ'}),
    'age': ('Độ tuổi', {'child': 'Trẻ em', 'teenager': 'Thiếu niên', 'young adult': 'Người trẻ',
                        'middle-aged': 'Trung niên', 'elderly': 'Cao tuổi'}),
    'pitch': ('Cao độ', {'very low pitch': 'Rất trầm', 'low pitch': 'Trầm', 'moderate pitch': 'Vừa',
                         'high pitch': 'Cao', 'very high pitch': 'Rất cao'}),
    'style': ('Cách nói', {'whisper': 'Thì thầm'}),
}
CUSTOM_VOICE_ID = 'custom'


@dataclass(frozen=True)
class VoiceDesign:
    gender: str = ''
    age: str = ''
    pitch: str = ''
    style: str = ''

    def tokens(self) -> tuple[str, ...]:
        tokens = []
        for name, (label, choices) in VOICE_TRAITS.items():
            value = getattr(self, name)
            if not isinstance(value, str) or (value and value not in choices):
                raise ValueError(f'OmniVoice: lựa chọn {label.lower()} không hợp lệ.')
            tokens.append(value)
        return tuple(tokens)


VOICE_PRESETS = {
    'auto': ('Tự động', None),
    'female-child': ('Bé gái · giọng cao', 'female, child, high pitch'),
    'female-child-bright': ('Bé gái · giọng rất cao', 'female, child, very high pitch'),
    'female-teen-mid': ('Nữ thiếu niên · giọng vừa', 'female, teenager, moderate pitch'),
    'female-teen': ('Nữ thiếu niên · giọng cao', 'female, teenager, high pitch'),
    'female-teen-bright': ('Nữ thiếu niên · giọng rất cao', 'female, teenager, very high pitch'),
    'female-young-deep': ('Nữ trẻ · giọng trầm', 'female, young adult, low pitch'),
    'female-young-mid': ('Nữ trẻ · giọng vừa', 'female, young adult, moderate pitch'),
    'female-bright': ('Nữ trẻ · giọng cao', 'female, young adult, high pitch'),
    'female-young-whisper': ('Nữ trẻ · thì thầm', 'female, young adult, moderate pitch, whisper'),
    'female-deep': ('Nữ trung niên · giọng trầm', 'female, middle-aged, low pitch'),
    'female-mid': ('Nữ trưởng thành · giọng vừa', 'female, middle-aged, moderate pitch'),
    'female-middle-bright': ('Nữ trung niên · giọng cao', 'female, middle-aged, high pitch'),
    'female-middle-whisper': ('Nữ trung niên · thì thầm', 'female, middle-aged, low pitch, whisper'),
    'female-elder-deep': ('Nữ cao tuổi · giọng rất trầm', 'female, elderly, very low pitch'),
    'female-elder': ('Nữ cao tuổi · giọng trầm', 'female, elderly, low pitch'),
    'female-elder-mid': ('Nữ cao tuổi · giọng vừa', 'female, elderly, moderate pitch'),
    'male-child-mid': ('Bé trai · giọng vừa', 'male, child, moderate pitch'),
    'male-child': ('Bé trai · giọng cao', 'male, child, high pitch'),
    'male-child-bright': ('Bé trai · giọng rất cao', 'male, child, very high pitch'),
    'male-teen-deep': ('Nam thiếu niên · giọng trầm', 'male, teenager, low pitch'),
    'male-teen': ('Nam thiếu niên · giọng vừa', 'male, teenager, moderate pitch'),
    'male-teen-bright': ('Nam thiếu niên · giọng cao', 'male, teenager, high pitch'),
    'male-young-deep': ('Nam trẻ · giọng trầm', 'male, young adult, low pitch'),
    'male-mid': ('Nam trẻ · giọng vừa', 'male, young adult, moderate pitch'),
    'male-young-bright': ('Nam trẻ · giọng cao', 'male, young adult, high pitch'),
    'male-young-whisper': ('Nam trẻ · thì thầm', 'male, young adult, moderate pitch, whisper'),
    'male-very-deep': ('Nam trung niên · giọng rất trầm', 'male, middle-aged, very low pitch'),
    'male-deep': ('Nam trung niên · giọng trầm', 'male, middle-aged, low pitch'),
    'male-middle-mid': ('Nam trung niên · giọng vừa', 'male, middle-aged, moderate pitch'),
    'male-middle-whisper': ('Nam trung niên · thì thầm', 'male, middle-aged, low pitch, whisper'),
    'male-elder-deep': ('Nam cao tuổi · giọng rất trầm', 'male, elderly, very low pitch'),
    'male-elder': ('Nam cao tuổi · giọng trầm', 'male, elderly, low pitch'),
    'male-elder-mid': ('Nam cao tuổi · giọng vừa', 'male, elderly, moderate pitch'),
}


def checked_voice_options(voice, speed, design=None):
    if type(speed) not in (float, int) or not MIN_SPEED <= speed <= MAX_SPEED:
        raise ValueError(f'OmniVoice: tốc độ giọng phải từ {MIN_SPEED:.2f}× đến {MAX_SPEED:.2f}×.')
    if voice == CUSTOM_VOICE_ID and isinstance(design, VoiceDesign):
        instruct = ', '.join(filter(None, design.tokens()))
    elif isinstance(voice, str) and voice in VOICE_PRESETS and design is None:
        instruct = VOICE_PRESETS[voice][1]
    else:
        raise ValueError('OmniVoice: lựa chọn mẫu giọng hoặc thông số tự thiết kế không hợp lệ.')
    options = {}
    if instruct:
        options['instruct'] = instruct
    if speed != 1.0:
        options['speed'] = float(speed)
    return options


def checked_steps(steps):
    if type(steps) is not int or not 1 <= steps <= 64:
        raise ValueError('OmniVoice: số bước sinh giọng phải là số nguyên từ 1 đến 64.')
    return steps


def checked_texts(texts):
    if isinstance(texts, (str, bytes, bytearray)) or len(texts) > MAX_CUES:
        raise ValueError(f'OmniVoice: mỗi lượt nhận tối đa {MAX_CUES} câu.')
    result = list(texts)
    for number, text in enumerate(result, 1):
        if not isinstance(text, str) or len(text) > MAX_TEXT_LENGTH or not text.strip() or '\0' in text:
            raise ValueError(f'OmniVoice: câu {number} phải có lời thoại hợp lệ (tối đa {MAX_TEXT_LENGTH} ký tự).')
        try:
            text.encode('utf-8')
        except UnicodeEncodeError as exc:
            raise ValueError(f'OmniVoice: câu {number} không phải UTF-8 hợp lệ.') from exc
    return result


def check_model_files(model_dir):
    for name in MODEL_FILES:
        path = model_dir / name
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f'OmniVoice: thiếu tệp model cục bộ {name}.')


def main(args):
    os.environ.update(OFFLINE_ENV)
    try:
        model_dir, manifest, output = (Path(arg).resolve(strict=True) for arg in args[:3])
        num_step = checked_steps(int(args[3]))
        design = None
        if len(args) == 4:
            voice, speed = 'auto', '1.0'
        elif len(args) == 10:
            voice, speed, *traits = args[4:]
            design = VoiceDesign(*traits)
        else:
            voice, speed = args[4:]
        options = checked_voice_options(voice, float(speed), design)
        check_model_files(model_dir)
        # Only the internal array of dialogue strings is accepted by this worker.
        texts = json.loads(manifest.read_text(encoding='utf-8'))
        if not isinstance(texts, list) or not texts:
            raise ValueError('Invalid dialogue manifest')
        texts = checked_texts(texts)
    except (ValueError, OSError, IndexError):
        print('OMNIVOICE_ERROR INPUT', file=sys.stderr)
        return 1

    try:
        if version('omnivoice') != OMNIVOICE_VERSION:
            raise ValueError('Unsupported OmniVoice version')
        import numpy as np
        import soundfile as sf
        import torch
        from omnivoice import OmniVoice
    except Exception:
        print('OMNIVOICE_ERROR ENVIRONMENT', file=sys.stderr)
        return 1

    try:
        torch.set_num_threads(min(6, os.cpu_count() or 1))
        model = OmniVoice.from_pretrained(str(model_dir), device_map='cpu', dtype=torch.float32,
                                         load_asr=False, local_files_only=True, use_safetensors=True)
        if model.sampling_rate != RATE:
            raise ValueError('Invalid model sampling rate')
    except Exception:
        print('OMNIVOICE_ERROR MODEL', file=sys.stderr)
        return 1

    for number, text in enumerate(texts, 1):
        try:
            with torch.inference_mode():
                samples, = model.generate(text=text, language='vi', num_step=num_step, **options)
            samples = np.asarray(samples)
            if samples.ndim != 1 or not 0 < samples.size <= MAX_FRAMES or not np.isfinite(samples).all():
                raise ValueError('Invalid audio samples')
            with (output / f'{number:06}.wav').open('xb') as stream:
                sf.write(stream, samples, RATE, format='WAV', subtype='PCM_16')
        except Exception:
            # Do not echo model logs or dialogue to the main application.
            print(f'OMNIVOICE_ERROR CUE {number}', file=sys.stderr)
            return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
