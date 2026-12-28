"""Prepare original Chinese dialogue tests and collect blind bilingual reviews offline."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine  # noqa: E402

DATA = Path(__file__).with_name("dialogue-v1.json")
CATEGORIES = ("meaning", "name", "address", "term", "consistency", "omission", "invention")


def cases():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    seen = set()
    for case in data:
        slug = case["id"]
        if not re.fullmatch("[a-z]+", slug) or slug in seen or not case["lines"]:
            raise ValueError("Invalid or duplicate case ID")
        seen.add(slug)
        if not case["context"].strip() or not case["genre"].strip():
            raise ValueError(f"Missing context for {slug}")
        for line in case["lines"]:
            if not all(line[k].strip() for k in ("zh", "vi", "check")):
                raise ValueError(f"Incomplete reference for {slug}")
    return data


def source(case):
    return [engine.Cue(i * 4, i * 4 + 3.8, line["zh"]) for i, line in enumerate(case["lines"])]


def review_rows(case, candidate):
    expected = source(case)
    # This test measures translation with a fixed source, before editor retiming.
    if [(c.start, c.end) for c in candidate] != [(c.start, c.end) for c in expected]:
        raise ValueError(f"{case['id']}: missing, extra or retimed cue. Check the source before rating.")
    return [dict(id=f"{case['id']}-{i}", genre=case["genre"], context=case["context"],
                 **line, candidate=cue.text, errors=None, naturalness=None)
            for i, (line, cue) in enumerate(zip(case["lines"], candidate), 1)]


def score(rows):
    references = {f"{case['id']}-{i}": dict(genre=case["genre"], context=case["context"], **line) for case in cases()
                  for i, line in enumerate(case["lines"], 1)}
    if len(rows) != len(references) or {row["id"] for row in rows} != references.keys():
        raise ValueError("Review has duplicate, missing or unknown IDs")
    for row in rows:
        if not row["candidate"].strip() or any(row[k] != v for k, v in references[row["id"]].items()):
            raise ValueError(f"Invalid candidate or changed reference for {row['id']}")
        errors, rating = row["errors"], row["naturalness"]
        if errors is None and rating is None:
            continue
        if (not isinstance(errors, list) or any(e not in CATEGORIES for e in errors)
                or len(errors) != len(set(errors)) or type(rating) is not int or not 1 <= rating <= 5):
            raise ValueError(f"Invalid rating for {row['id']}")
    reviewed = [r for r in rows if r["errors"] is not None]
    return {
        "version": DATA.stem, "lines": len(rows),
        "han_flags": sum(bool(re.search(r"[\u3400-\u9fff]", r["candidate"])) for r in rows),
        "reviewed": len(reviewed),
        "error_lines": {k: sum(k in r["errors"] for r in reviewed) for k in CATEGORIES} if reviewed else None,
        "mean_naturalness": round(sum(r["naturalness"] for r in reviewed) / len(reviewed), 3) if reviewed else None,
    }


def prepare(out, data, video):
    for case in data:
        name = case["id"]
        cues = source(case)
        engine.write_srt(out / f"{name}.zh.srt", cues)
        if video:
            subprocess.run(["ffmpeg", "-nostdin", "-n", "-v", "error", "-f", "lavfi", "-i",
                            f"color=c=#214567:size=640x360:r=12:d={len(cues)*4}",
                            "-an", "-c:v", "libx264", "-g", "12", str(out / f"{name}.mp4")], check=True)


def nllb(out, data):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    job = engine.Job(log=lambda _: None)
    started = perf_counter()
    translator = engine.NLLBTranslator(engine.Settings(str(out)), engine.load_glossary(""), job)
    loaded = perf_counter()
    try:
        for case in data:
            cues = source(case)
            texts = translator.run(cues, 0, len(cues), job)
            translated = [engine.Cue(c.start, c.end, text) for c, text in zip(cues, texts, strict=True)]
            engine.write_srt(out / f"{case['id']}.vi.srt", translated)
        return dict(model=engine.NLLB, device="cpu", load_seconds=round(loaded - started, 3),
                    translation_and_write_seconds=round(perf_counter() - loaded, 3))
    finally:
        translator.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="New output directory")
    parser.add_argument("--video", action="store_true", help="Create silent test clips using FFmpeg")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--nllb", action="store_true", help="Run the cached Python baseline on CPU")
    modes.add_argument("--candidate", type=Path, help="Directory containing <id>.vi.srt from another run")
    modes.add_argument("--review", type=Path, help="Summarize a filled review.json")
    args = parser.parse_args()
    if args.review:
        if args.video or args.out:
            parser.error("--review reads an existing file and takes no output options")
        print(json.dumps(score(json.loads(args.review.read_text(encoding="utf-8-sig")))))
        return
    if not args.out:
        parser.error("--out is required to generate a new fixture")
    data = cases()
    args.out.mkdir(parents=True, exist_ok=False)
    prepare(args.out, data, args.video)
    details = {}
    if args.nllb:
        details = nllb(args.out, data)
    if args.nllb or args.candidate:
        rows = []
        for case in data:
            path = (args.candidate or args.out) / f"{case['id']}.vi.srt"
            rows.extend(review_rows(case, engine.read_srt(path)))
        result = dict(**score(rows), **details)
        for name, payload in (("review", rows), ("result", result)):
            (args.out / f"{name}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result))


if __name__ == "__main__":
    main()
