import argparse, asyncio, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent import run
from settings import save_json

p = argparse.ArgumentParser()
g = p.add_mutually_exclusive_group(required=True)
g.add_argument("--text")
g.add_argument("--audio", type=Path)
p.add_argument("--out", type=Path)
p.add_argument("--no-tts", action="store_true")
args = p.parse_args()
r = asyncio.run(run(args.text or "", args.audio, not args.no_tts))
if args.out:
    save_json(args.out, r)
print(
    json.dumps(
        {
            k: r.get(k)
            for k in (
                "question",
                "answer",
                "spoken",
                "status",
                "audio_seconds",
                "audio_file",
            )
        },
        indent=2,
    )
)
