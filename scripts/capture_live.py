"""Run one live question through the automated retailer provider and save the evidence.

    WEB_PROVIDER=retailer python scripts/capture_live.py
"""

import asyncio, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent import run
from settings import ROOT, save_json

QUESTION = "What is the current price of the Aurora World Perky Penguin plush?"


async def main():
    provider = os.getenv("WEB_PROVIDER", "retailer")
    if provider == "paired":
        raise SystemExit("Use an automated provider (retailer or brave) for this capture.")
    r = await run(QUESTION, tts=True)
    web = [c for c in r["calls"] if c["name"] == "web.search"]
    out = ROOT / f"evidence/live_run_{provider}.json"
    r = {**r, "audio_path": ""}
    save_json(out, r)
    print(r["answer"])
    for c in web:
        resp = c["response"]
        print(resp["status"], resp.get("provider"), resp.get("at"), [x["url"] for x in resp["results"]])
    print("Saved", out)


asyncio.run(main())
