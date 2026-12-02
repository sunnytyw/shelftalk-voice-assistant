"""Persistent JSON-lines worker. Qwen's chat template supplies the native tool schema."""

import json, os, sys
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM

model_id = os.getenv("HF_MODEL", "Qwen/Qwen3-1.7B")
torch.set_num_threads(int(os.getenv("TORCH_THREADS", str(os.cpu_count() or 4))))
tokenizer = AutoTokenizer.from_pretrained(model_id)


def load(device):
    # Apple GPU (MPS) runs Qwen3-1.7B several times faster than the CPU; fp16 there, default dtype on CPU.
    dtype = torch.float16 if device == "mps" else "auto"
    return AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=dtype).to(device).eval()


device = os.getenv("HF_DEVICE") or ("mps" if torch.backends.mps.is_available() else "cpu")
try:
    model = load(device)
except Exception:
    device, model = "cpu", load("cpu")


def generate(ids, max_tokens):
    global device, model
    try:
        with torch.inference_mode():
            return model.generate(
                **{k: v.to(device) for k, v in ids.items()},
                max_new_tokens=max_tokens,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            ).cpu()
    except Exception:
        if device == "cpu":
            raise
        device, model = "cpu", load("cpu")  # an MPS failure falls back to the CPU once
        return generate(ids, max_tokens)
for line in sys.stdin:
    try:
        req = json.loads(line)
        prompt = tokenizer.apply_chat_template(
            req["messages"],
            tools=req.get("tools"),
            add_generation_prompt=True,
            tokenize=False,
            enable_thinking=False,
        )
        ids = tokenizer(prompt, return_tensors="pt")
        out = generate(ids, int(req.get("max_tokens", 150)))
        reply = tokenizer.decode(
            out[0, ids.input_ids.shape[1] :], skip_special_tokens=True
        )
        print(
            json.dumps(
                {
                    "text": reply,
                    "prompt_tokens": int(ids.input_ids.shape[1]),
                    "completion_tokens": int(out.shape[1] - ids.input_ids.shape[1]),
                }
            ),
            flush=True,
        )
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__}), flush=True)
