import atexit, json, os, re, subprocess, sys, threading
from settings import ROOT, log_event

PROMPTS = json.loads((ROOT / "prompts/nodes.json").read_text())
_lock = threading.Lock()
_worker = None


def stop():
    global _worker
    if _worker is not None:
        _worker.terminate()
        _worker = None


atexit.register(stop)


def hf_complete(request):
    global _worker
    with _lock:
        if _worker is None or _worker.poll() is not None:
            _worker = subprocess.Popen(
                [
                    os.getenv("SHELF_MODEL_PYTHON", sys.executable),
                    str(ROOT / "tools/hf_worker.py"),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        _worker.stdin.write(json.dumps(request) + "\n")
        _worker.stdin.flush()
        return json.loads(_worker.stdout.readline())


def tool_call(stage, payload, schemas, run_id):
    global _worker
    mode = os.getenv("MODEL_BACKEND", "hf")
    messages = [
        {"role": "system", "content": PROMPTS["system"] + " " + PROMPTS[stage]},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    tools = [
        {
            "type": "function",
            "function": {"name": name, "description": desc, "parameters": params},
        }
        for name, (desc, params) in schemas.items()
    ]
    meta = {
        "stage": stage,
        "run_id": run_id,
        "backend": mode,
        "prompt": messages,
        "tools": tools,
    }
    # Prompt disclosure is static. Run logs hold only the messages actually sent.
    if mode == "rules":
        log_event({**meta, "status": "rules_only"})
        return None
    try:
        if mode == "hf":
            packet = hf_complete({"messages": messages, "tools": tools})
            raw = packet["text"]
            match = re.search(r"<tool_call>\s*(.*?)\s*</tool_call>", raw, re.S)
            result = json.loads(match[1] if match else raw.strip())
        elif mode == "compatible":
            from openai import OpenAI

            client = OpenAI(
                base_url=os.environ["LLM_BASE_URL"],
                api_key=os.environ.get("LLM_API_KEY", "local"),
                timeout=35,
                max_retries=1,
            )
            completion = client.chat.completions.create(
                model=os.environ["LLM_MODEL"],
                messages=messages,
                tools=tools,
                tool_choice="required",
                temperature=0,
            )
            call = completion.choices[0].message.tool_calls[0].function
            result = {"name": call.name, "arguments": json.loads(call.arguments)}
        else:
            raise ValueError("Unknown MODEL_BACKEND")
        args = result["arguments"]
        if isinstance(args, str):
            args = json.loads(args)
        if result["name"] not in schemas or not isinstance(args, dict):
            raise ValueError("Invalid model tool call")
        from jsonschema import validate

        validate(args, schemas[result["name"]][1])
        log_event(
            {
                **meta,
                "status": "accepted",
                "response": {"name": result["name"], "arguments": args},
            }
        )
        return result["name"], args
    except Exception as exc:
        log_event({**meta, "status": "fallback", "reason": type(exc).__name__})
        return None
