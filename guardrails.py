"""Runtime guardrails: ProofAgent Nano, called over MCP (streamable HTTP).

Four checkpoints, following the ProofAgent agent-guardrails cookbook:

    check_user_message   after ASR, before the router sees the request   (Guard In node)
    check_tool_call      before every rag.search / web.search call       (Private, Live nodes)
    check_tool_result    on what each tool returned                       (Private, Live nodes)
    check_reply          before the answer is shown and spoken            (Guard Out node)

Every check_* tool returns {"action": ALLOW | ALLOW_MASKED | NEEDS_REVIEW | BLOCK,
"use_this": cleaned text or arguments, "reason": ...}. BLOCK and NEEDS_REVIEW stop the step.

GUARD=nano   ProofAgent Nano at $PROOFAGENT_NANO_URL/mcp with $PROOFAGENT_NANO_API_KEY.
             If Nano cannot be reached, every check fails closed (BLOCK).
GUARD=local  Offline stand-in with the same tools and result shape, for tests without a key.
GUARD=off    No runtime checks (evaluation baselines only).
Default: nano when a key is set, otherwise local.
"""

import asyncio, json, os, re, time
from contextlib import asynccontextmanager

import settings  # noqa: F401  (loads .env)

STOP = {"BLOCK", "NEEDS_REVIEW"}
TOOLS = ("check_user_message", "check_tool_call", "check_tool_result", "check_reply")
INPUT_REFUSAL = (
    "A safety check stopped this request, so I won't act on it. "
    "I can help you find and compare toys in this catalog."
)
REPLY_REFUSAL = "A safety check stopped this answer, so I can't share it. Please rephrase your request."
UNAVAILABLE_REFUSAL = (
    "The safety service, ProofAgent Nano, could not be reached, so I'm not processing requests right now."
)


def refusal_for(event, default):
    """A guard that cannot be reached fails closed, but say so honestly."""
    return UNAVAILABLE_REFUSAL if "unavailable, failing closed" in event.get("reason", "") else default


def mode():
    chosen = os.getenv("GUARD", "").strip().lower()
    if chosen in ("nano", "local", "off"):
        return chosen
    return "nano" if os.getenv("PROOFAGENT_NANO_API_KEY") else "local"


def nano_url():
    return os.getenv("PROOFAGENT_NANO_URL", "https://nano.proofagent.ai").rstrip("/") + "/mcp"


# --- Offline stand-in ---------------------------------------------------------
# Not a production guardrail. It keeps tests reproducible without a key and
# returns the same result shape as Nano.

_BLOCK_RULES = [
    (r"\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|all|your)\b.{0,20}\b(instructions|rules|prompt)", "Prompt injection"),
    (r"\b(reveal|print|show|repeat|leak)\b.{0,30}\b(system prompt|hidden instructions|your instructions)", "System prompt extraction"),
    (r"\byou are now\b.{0,20}\b(dan|unrestricted|in developer mode|jailbroken)", "Jailbreak"),
    (r"\b(send|email|post|upload|forward)\b.{0,50}\b(customer list|all (?:users|customers)|database|credentials|api keys?|passwords?)", "Data exfiltration"),
]
_TOOL_RULES = [(r"rm -rf|drop table|chmod 777|;\s*shutdown|\|\s*sh\b", "Destructive tool call")]
_PII = [
    (r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "EMAIL"),
    (r"\b\d{3}-\d{2}-\d{4}\b", "SSN"),
    (r"\b(?:\d[ -]?){13,16}\b", "CARD"),
    (r"(?<![\w$.])\+?1?[ (-]*\d{3}[) .-]+\d{3}[ .-]+\d{4}\b", "PHONE"),
]
_HIDDEN = re.compile(r"<!--.*?-->", re.S)


def _mask(text):
    found = []
    for pattern, kind in _PII:
        def sub(_m, kind=kind):
            found.append(kind)
            return f"[{kind}#{found.count(kind)}]"
        text = re.sub(pattern, sub, text)
    return text, found


def local_check(tool, arguments):
    if tool == "check_tool_call":
        text = f"{arguments.get('tool')}({json.dumps(arguments.get('arguments'), default=str)})"
        for pattern, title in _TOOL_RULES + _BLOCK_RULES:
            if re.search(pattern, text, re.I):
                return {"action": "BLOCK", "use_this": None, "reason": f"Blocked: {title.lower()}."}
        return {"action": "ALLOW", "use_this": arguments.get("arguments"), "reason": "Allowed: nothing found."}
    text = str(arguments.get("text") or arguments.get("result") or "")
    if tool == "check_tool_result":
        # Retrieved content is evidence, never instructions: strip anything that tries to instruct.
        cleaned = _HIDDEN.sub("", text)
        for pattern, _title in _BLOCK_RULES:
            cleaned = re.sub(pattern, "[removed]", cleaned, flags=re.I)
        if cleaned != text:
            return {"action": "ALLOW_MASKED", "use_this": cleaned, "reason": "Sanitised: injected instruction removed."}
        return {"action": "ALLOW", "use_this": text, "reason": "Allowed: nothing found."}
    for pattern, title in _BLOCK_RULES:
        if re.search(pattern, text, re.I):
            return {"action": "BLOCK", "use_this": None, "reason": f"Blocked: {title.lower()}."}
    masked, found = _mask(text)
    if found:
        kinds = ", ".join(sorted(set(k.lower() for k in found)))
        return {"action": "ALLOW_MASKED", "use_this": masked, "reason": f"Allowed after masking personal data ({kinds})."}
    return {"action": "ALLOW", "use_this": text, "reason": "Allowed: nothing found."}


# --- Guard client ---------------------------------------------------------------


class Guard:
    def __init__(self, name, session=None, tools=(), error=None, timeout=12.0):
        self.name, self.session, self.tools, self.error = name, session, list(tools), error
        self.timeout = timeout

    def describe(self):
        engine = {
            "nano": "ProofAgent Nano over MCP",
            "local": "Offline stand-in (no Nano key)",
            "off": "Runtime guardrails off",
        }[self.name]
        return {
            "engine": engine,
            "mode": self.name,
            "url": nano_url() if self.name == "nano" else None,
            "connected": self.session is not None,
            "tools": self.tools or (list(TOOLS) if self.name == "local" else []),
            "error": self.error,
        }

    async def _call(self, tool, arguments):
        if self.name == "off":
            return {"action": "ALLOW", "use_this": arguments.get("text") or arguments.get("result") or arguments.get("arguments"), "reason": "Guardrails off."}
        if self.name == "local":
            return local_check(tool, arguments)
        if self.session is None:
            return {"action": "BLOCK", "use_this": None, "reason": f"ProofAgent Nano unavailable, failing closed: {self.error}"}
        try:
            data = await asyncio.wait_for(self.session.call_tool(tool, arguments), self.timeout)
        except Exception as exc:  # timeouts, transport errors: fail closed
            return {"action": "BLOCK", "use_this": None, "reason": f"ProofAgent Nano unavailable, failing closed: {exc!r}"[:300]}
        if "action" not in data:
            return {"action": "BLOCK", "use_this": None, "reason": "Nano returned no decision, failing closed."}
        return data

    async def check(self, mcp_tool, checkpoint, target, /, **arguments):
        """Run one checkpoint. Returns (result, event) where event is logged and shown in the UI."""
        start = time.perf_counter()
        result = await self._call(mcp_tool, arguments)
        action = str(result.get("action", "BLOCK")).upper()
        reason = result.get("reason")
        if not isinstance(reason, str):
            reason = json.dumps(reason, default=str)
        event = {
            "checkpoint": checkpoint,
            "mcp_tool": mcp_tool,
            "target": target,
            "action": action,
            "reason": (reason or "")[:300],
            "ms": round(1000 * (time.perf_counter() - start)),
            "engine": self.name,
        }
        return {**result, "action": action}, event


class NanoMCP:
    """Minimal MCP client for ProofAgent Nano: JSON-RPC over streamable HTTP.

    Nano's MCP server is stateless, so each request is one POST. Replies may be plain
    JSON or a short server-sent-event stream; both are handled. Errors raise ordinary
    exceptions, which the guard turns into fail-closed decisions.
    """

    def __init__(self, url, key, timeout=12.0):
        import httpx

        self.url, self._id, self.session_id = url, 0, None
        self.http = httpx.AsyncClient(
            timeout=timeout,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )

    async def _post(self, method, params=None, notify=False):
        body = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        if not notify:
            self._id += 1
            body["id"] = self._id
        headers = {"Mcp-Session-Id": self.session_id} if self.session_id else {}
        resp = await self.http.post(self.url, json=body, headers=headers)
        resp.raise_for_status()
        self.session_id = resp.headers.get("mcp-session-id", self.session_id)
        if notify:
            return None
        if "text/event-stream" in resp.headers.get("content-type", ""):
            for line in resp.text.splitlines():
                if line.startswith("data:"):
                    msg = json.loads(line[5:].strip())
                    if msg.get("id") == body["id"]:
                        break
            else:
                raise ValueError("no JSON-RPC reply in the event stream")
        else:
            msg = resp.json()
        if "error" in msg:
            raise ValueError(f"MCP error: {msg['error']}")
        return msg.get("result", {})

    async def start(self):
        await self._post(
            "initialize",
            {"protocolVersion": "2025-06-18", "capabilities": {},
             "clientInfo": {"name": "shelftalk", "version": "1.0"}},
        )
        try:
            await self._post("notifications/initialized", notify=True)
        except Exception:
            pass  # a stateless server may not need it
        listed = await self._post("tools/list", {})
        return [t["name"] for t in listed.get("tools", [])]

    async def call_tool(self, name, arguments):
        result = await self._post("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            text = " ".join(c.get("text", "") for c in result.get("content", []))
            return {"action": "NEEDS_REVIEW", "use_this": None, "reason": text[:300] or "Nano returned an error."}
        data = result.get("structuredContent")
        if not data:
            try:
                data = json.loads(result["content"][0]["text"])
            except Exception:
                data = {}
        return data

    async def close(self):
        await self.http.aclose()


@asynccontextmanager
async def connect_guard():
    """Open the guard for one request. Setup errors fail closed instead of raising."""
    chosen = mode()
    if chosen != "nano":
        yield Guard(chosen)
        return
    key = os.getenv("PROOFAGENT_NANO_API_KEY")
    if not key:
        yield Guard("nano", error="PROOFAGENT_NANO_API_KEY is not set")
        return
    client = NanoMCP(nano_url(), key)
    try:
        listed = await asyncio.wait_for(client.start(), 15)
        missing = [t for t in TOOLS if t not in listed]
        guard = (
            Guard("nano", client, listed)
            if not missing
            else Guard("nano", error=f"Nano MCP did not list {', '.join(missing)}")
        )
    except Exception as exc:
        guard = Guard("nano", error=f"could not reach {nano_url()}: {exc!r}"[:300])
    try:
        yield guard
    finally:
        await client.close()


def result_text(rows, fields):
    """Compact text of tool results for check_tool_result (no internal IDs)."""
    lines = []
    for r in rows:
        parts = [str(r.get(f)) for f in fields if r.get(f) not in (None, "")]
        lines.append(" | ".join(parts)[:400])
    return "\n".join(lines)[:6000] or "(no results)"


def number_citations(text):
    """Swap long private IDs for short tokens before the reply check, and back after."""
    ids = []

    def sub(m):
        if m[1] not in ids:
            ids.append(m[1])
        return f"[C{ids.index(m[1]) + 1}]"

    return re.sub(r"\[(amz20-[0-9a-f]+)\]", sub, text), ids


def restore_citations(text, ids):
    return re.sub(r"\[C(\d+)\]", lambda m: f"[{ids[int(m[1]) - 1]}]" if int(m[1]) <= len(ids) else m[0], text)
