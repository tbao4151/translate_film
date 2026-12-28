"""Compare local Mandarin transcription on the three AISHELL-1 rows from whisper-smoke.ps1."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine  # noqa: E402

REFERENCE = "甚至出现交易几乎停滞的情况一二线城市虽然也处于调整中但因为聚集了过多公共资源"


def distance(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))
    for index, actual in enumerate(reference, 1):
        current = [index]
        for column, predicted in enumerate(hypothesis, 1):
            current.append(min(current[-1] + 1, previous[column] + 1,
                               previous[column - 1] + (actual != predicted)))
        previous = current
    return previous[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--video", type=Path, help="Run Faster Whisper small CPU on the public smoke-test video")
    source.add_argument("--srt", type=Path, help="Score a transcript for the same video")
    args = parser.parse_args()
    result = {}
    if args.video:
        os.environ["HF_HUB_OFFLINE"] = "1"
        with TemporaryDirectory() as folder:
            settings = engine.Settings(output=folder, whisper_model="small", whisper_device="cpu")
            meta = engine.probe_info(args.video)
            start = perf_counter()
            cues = engine.recognize_asr(args.video, settings, engine.Job(log=lambda _: None), meta, Path(folder), None)
            result["seconds"] = round(perf_counter() - start, 3)
    else:
        cues = engine.read_srt(args.srt)
    hypothesis = re.sub(r"[^\u3400-\u9fff]", "", "".join(c.text for c in cues))
    errors = distance(REFERENCE, hypothesis)
    result.update(cues=len(cues), edits=errors, reference_chars=len(REFERENCE), cer=round(errors / len(REFERENCE), 6))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
