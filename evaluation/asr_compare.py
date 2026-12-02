"""Compare speech recognizers on real recordings: WER, numbers heard, end-to-end outcome, latency.

Put the recordings in evaluation/human_voice/ and list them in manifest.json:
  [{"file": "01.m4a", "text": "Find a penguin plush under fifteen dollars.", "speaker": "S1"}, ...]

Run (Whisper downloads base.en the first time):
  python evaluation/asr_compare.py                  # every available backend
  python evaluation/asr_compare.py --backends whisper
Each backend is saved separately, so results from two machines can be merged.
"""

import argparse, asyncio, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent import parse, run, words_to_nums
from settings import ROOT, now, save_json
import speech

VOICE = Path(os.getenv("ASR_VOICE_DIR", ROOT / "evaluation/human_voice"))
OUT = Path(os.getenv("ASR_OUT", ROOT / "evidence/asr_comparison.json"))


def words(text):
    # Normalise number formatting so "fifteen dollars", "15 dollars" and "$15" count as the same words.
    text = words_to_nums(text.lower())
    text = re.sub(r"\$\s*(\d+(?:\.\d+)?)", r"\1 dollars", text)
    return re.findall(r"[a-z0-9]+", text)


def wer(ref, hyp):
    r, h = words(ref), words(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)] / max(len(r), 1)


def numbers(route):
    """The constraints a misheard number would change."""
    return {
        k: route[k]
        for k in ("stated_budget", "min_price", "piece_min", "piece_max", "limit")
    }


async def outcome(question=None, audio=None):
    r = await run(question or "", audio, tts=False)
    return {
        "status": r["status"],
        "top": [p["sku"] for p in r.get("rows", [])][:1],
        "tools": [c["name"] for c in r["calls"]],
        "heard": r["question"],
    }


def summarize(clips):
    n = len(clips)
    timed = clips[1:] or clips  # the first clip includes loading the model
    return dict(
        clips=n,
        mean_wer=round(sum(c["wer"] for c in clips) / n, 3),
        numbers_correct=f"{sum(c['numbers_correct'] for c in clips)}/{n}",
        end_to_end_same_as_text=f"{sum(c['end_to_end_same'] for c in clips)}/{n}",
        mean_asr_seconds=round(sum(c["asr_seconds"] for c in clips) / n, 2),
        mean_asr_seconds_after_first=round(
            sum(c["asr_seconds"] for c in timed) / len(timed), 2
        ),
    )


def rescore():
    """Recompute WER and summaries from saved transcripts, without running ASR again."""
    saved = json.loads(OUT.read_text())
    for name, b in saved["backends"].items():
        for c in b["clips"]:
            c["wer"] = round(wer(c["text"], c["heard"]), 3)
        b["summary"] = summarize(b["clips"])
        print(name.ljust(9), b["summary"])
    save_json(OUT, saved)


async def main(backends):
    manifest = json.loads((VOICE / "manifest.json").read_text())
    missing = [m["file"] for m in manifest if not (VOICE / m["file"]).exists()]
    if missing:
        print("Skipping recordings not found in", VOICE, ":", ", ".join(missing))
    manifest = [m for m in manifest if m["file"] not in missing]
    if not manifest:
        return
    saved = json.loads(OUT.read_text()) if OUT.exists() else {"backends": {}}
    for backend in backends:
        os.environ["ASR_BACKEND"] = backend
        clips = []
        for item in manifest:
            path = VOICE / item["file"]
            t = time.perf_counter()
            try:
                heard = speech.transcribe(path)["text"]
                error = None
            except Exception as exc:  # an unusable transcript still counts as a failure
                heard, error = "", f"{type(exc).__name__}: {exc}"
                print(backend, item["file"], "ASR error:", error, flush=True)
            latency = time.perf_counter() - t
            expected = await outcome(question=item["text"])
            got = (
                await outcome(question=heard)
                if heard
                else {"status": "asr_error", "top": [], "tools": []}
            )
            clips.append(
                dict(
                    file=item["file"],
                    speaker=item.get("speaker"),
                    text=item["text"],
                    heard=heard,
                    error=error,
                    wer=round(wer(item["text"], heard), 3),
                    numbers_correct=(
                        numbers(parse(heard)) == numbers(parse(item["text"]))
                        if heard
                        else False
                    ),
                    end_to_end_same=(got["status"], got["top"], got["tools"])
                    == (expected["status"], expected["top"], expected["tools"]),
                    expected=expected,
                    observed=got,
                    asr_seconds=round(latency, 2),
                )
            )
            print(
                backend, item["file"], repr(heard), "WER", clips[-1]["wer"], flush=True
            )
        saved["backends"][backend] = dict(
            at=now(),
            model=(
                os.getenv("WHISPER_MODEL", "base.en")
                if backend == "whisper"
                else "PocketSphinx shopping grammar"
            ),
            summary=summarize(clips),
            clips=clips,
        )
        save_json(OUT, saved)
    for name, b in saved["backends"].items():
        print(name.ljust(9), b["summary"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--backends", nargs="+", default=["commands", "whisper"])
    p.add_argument(
        "--rescore", action="store_true", help="recompute scores from saved transcripts"
    )
    args = p.parse_args()
    if args.rescore:
        rescore()
    else:
        asyncio.run(main(args.backends))
