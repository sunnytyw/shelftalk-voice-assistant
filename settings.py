from pathlib import Path
import json, os
from datetime import datetime, timezone
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env", override=False)
DATA = ROOT / "data"
RUNS = Path(os.environ.get("SHELF_RUN_DIR", ROOT / "runs"))
RUNS.mkdir(parents=True, exist_ok=True)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def log_event(event):
    with (RUNS / "events.jsonl").open("a", encoding="utf-8") as output:
        output.write(json.dumps({"at": now(), **event}, ensure_ascii=False) + "\n")
