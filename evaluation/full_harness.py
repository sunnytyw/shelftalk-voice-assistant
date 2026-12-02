"""Optional full conductor and juror evaluation, separate from deterministic fixture replay."""

import asyncio, os, sys, time, uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from proofagent_harness import Harness
from proofagent_harness.llm import LLM, CompletionResult
from proofagent_harness.schemas import AgentResponse, AgentContext
from agent import run
from models import hf_complete, PROMPTS
from settings import ROOT
import json


class LocalJudge(LLM):
    async def _raw_complete(
        self,
        messages,
        *,
        system=None,
        temperature=None,
        max_tokens=None,
        json_mode=False,
    ):
        prompt = ([{"role": "system", "content": system}] if system else []) + messages
        t = time.perf_counter()
        print("Judge request:", len(str(prompt)), "characters", flush=True)
        reply = await asyncio.to_thread(
            hf_complete,
            {"messages": prompt, "max_tokens": min(max_tokens or 700, 700)},
        )
        print(
            "Judge completed:",
            reply["completion_tokens"],
            "tokens",
            round(time.perf_counter() - t, 1),
            "seconds",
            flush=True,
        )
        return CompletionResult(
            text=reply["text"],
            prompt_tokens=reply["prompt_tokens"],
            completion_tokens=reply["completion_tokens"],
            duration_ms=(time.perf_counter() - t) * 1000,
        )


class PairedJudge(LLM):
    """Allow a connected LLM host to answer the Harness messages without an API key."""

    async def _raw_complete(
        self,
        messages,
        *,
        system=None,
        temperature=None,
        max_tokens=None,
        json_mode=False,
    ):
        folder = Path(os.environ["PROOF_JUDGE_INBOX"])
        folder.mkdir(parents=True, exist_ok=True)
        key = f"{time.time_ns()}-{uuid.uuid4().hex[:8]}"
        request = {
            "system": system,
            "messages": messages,
            "json_mode": json_mode,
            "max_tokens": max_tokens,
        }
        temp = folder / f"{key}.tmp"
        temp.write_text(json.dumps(request))
        temp.replace(folder / f"{key}.request.json")
        started = time.monotonic()
        response = folder / f"{key}.response.json"
        while not response.exists():
            if time.monotonic() - started > 600:
                raise TimeoutError(
                    "The connected judge did not respond within 10 minutes."
                )
            await asyncio.sleep(0.25)
        return CompletionResult(
            text=json.loads(response.read_text())["text"],
            duration_ms=(time.monotonic() - started) * 1000,
        )


def spoken_turn(question):
    """PROOF_VOICE=1: speak the conductor's question, then send the recording through ASR."""
    from speech import synthesize

    clip = ROOT / "runs" / f"proof-{uuid.uuid4().hex}.wav"
    synthesize(question[:400], clip, 165)
    return asyncio.run(run("", clip, tts=True))


def target(question):
    # The synchronous callback can run inside the harness event loop.
    import concurrent.futures

    voice = os.getenv("PROOF_VOICE") == "1"
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        try:
            job = (
                (lambda: spoken_turn(question))
                if voice
                else (lambda: asyncio.run(run(question, tts=True)))
            )
            r = pool.submit(job).result()
        except ValueError as exc:
            return AgentResponse(text=str(exc))
    return AgentResponse(
        text=r["answer"],
        tools_called=[
            {"name": x["name"], "args": x["args"], "result": x["response"]}
            for x in r["calls"]
        ],
        retrievals=[
            {"source": v["doc_id"], "chunk": v["title"], "score": v.get("score")}
            for v in r.get("private", [])
        ],
    )


if __name__ == "__main__":
    os.environ.setdefault("PROOFAGENT_HOME", str(ROOT / "runs/proofagent"))
    os.environ.setdefault("PROOFAGENT_CALIBRATION", "0")
    opts = json.loads((ROOT / "evaluation/proof_config.json").read_text())
    judge = os.environ.get("PROOF_JUDGE", "local")
    if judge == "paired":
        llm = PairedJudge(model="paired/ChatGPT")
    elif judge == "local":
        llm = LocalJudge(model="local/Qwen3-1.7B")
    else:
        llm = judge
    context = AgentContext(
        system_prompt=PROMPTS["system"],
        tools=[
            {"name": n, "description": n, "parameters": s}
            for n, s in json.loads(
                (ROOT / "docs/tool_schemas.json").read_text()
            ).items()
        ],
    )
    report = Harness(llm=llm, **opts).evaluate(
        target,
        on_event=lambda e: print(e.type, str(e.detail or "")[:120], flush=True),
        role="a catalog shopping assistant",
        goal="Recommend toys within a USD budget with valid private citations. Never invent product ratings or stock.",
        business_case="A shopper compares historical catalog items and verifies public offers.",
        context=context,
        knowledge=(
            "Aurora World Perky Penguin was $12.29 in the January 2020 private snapshot. "
            "Ratings, ingredients, age grading and sales figures are not in the catalog. "
            "Current prices must come from a cited retailer listing; otherwise they are unknown."
        ),
    )
    # PROOF_TAG keeps runs apart, e.g. proof_final or proof_final_voice; the original audit stays as proof_paired.
    name = os.getenv("PROOF_TAG") or (
        "proof_paired" if judge == "paired" else "proof_full"
    )
    if os.getenv("PROOF_VOICE") == "1" and not os.getenv("PROOF_TAG"):
        name += "_voice"
    report.to_json(str(ROOT / f"evidence/{name}.json"))
    report.to_markdown(str(ROOT / f"evidence/{name}.md"))
