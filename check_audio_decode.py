"""Exercise the real Faster Whisper decoder without downloading a model."""
import sys
import tempfile
import wave
from pathlib import Path


def main():
    try:
        import av
        from faster_whisper.audio import decode_audio

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'probe.wav'
            with wave.open(str(path), 'wb') as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(16000)
                wav.writeframes(b'\x00\x20' * 16000)
            audio = decode_audio(str(path), sampling_rate=16000)
            if audio.shape != (16000,) or abs(float(audio.mean()) - 0.25) > 0.01:
                raise RuntimeError('Unexpected decoded WAV samples')
        print(f'Audio decoder OK (PyAV {av.__version__})')
        return 0
    except Exception as exc:
        print(f'Audio decoder FAILED: {exc}', file=sys.stderr)
        print('Run setup.bat to restore compatible dependencies (PyAV < 19).', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
