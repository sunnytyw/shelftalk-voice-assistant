import asyncio, html, json, os, re, sqlite3, tempfile, uuid
from pathlib import Path
import pandas as pd
import streamlit as st
from agent import run
from guardrails import mode as guard_mode
from settings import ROOT, DATA

st.set_page_config(page_title="ShelfTalk", page_icon="🎙", layout="wide")

M = "#800000"  # UChicago maroon
SERIF = 'Garamond,"EB Garamond","Adobe Garamond Pro",Georgia,serif'
SANS = '-apple-system,BlinkMacSystemFont,"Segoe UI","Helvetica Neue",Arial,sans-serif'
CSS = """<style>
header[data-testid="stHeader"]{background:transparent}
.block-container{max-width:980px;padding-top:2.2rem;padding-bottom:7rem}
[data-testid="stAppViewContainer"] *:not([data-testid*="Icon"]):not(code),
[data-testid="stSidebar"] *:not([data-testid*="Icon"]){font-family:SANS}
[data-testid="stSidebar"]{background:#F7F6F3;border-right:1px solid #ECEAE4}
.brand{display:flex;align-items:center;gap:.65rem;margin:.2rem 0 1.4rem}
.mark{width:36px;height:36px;border-radius:9px;background:MAROON;color:#fff;display:flex;align-items:center;
  justify-content:center;font-family:SERIF !important;font-size:1.3rem}
.brand .name{font-family:SERIF !important;font-size:1.55rem;color:#1d1d1d;line-height:1}
.brand .org{font-size:.68rem;letter-spacing:.08em;text-transform:uppercase;color:#8a8a8a;margin-top:.25rem}
.sys{font-size:.85rem;color:#444;line-height:1.9}
.sys .k{color:#8a8a8a;display:inline-block;width:84px}
.dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:#2E7D4F;margin-right:.4rem;vertical-align:.08em}
.side-note{font-size:.78rem;color:#8a8a8a;line-height:1.5}
.label{font-size:.7rem;letter-spacing:.12em;text-transform:uppercase;color:#8a8a8a;margin:.2rem 0 .5rem}
/* welcome */
.welcome{text-align:center;margin:8vh 0 1.8rem}
.welcome .icon{width:56px;height:56px;border-radius:16px;background:MAROON;color:#fff;margin:0 auto 1.1rem;
  display:flex;align-items:center;justify-content:center;font-family:SERIF !important;font-size:1.9rem}
.welcome h1{font-family:SERIF !important;font-weight:400;font-size:2.6rem;color:#1d1d1d;margin:0;padding:0}
.welcome p{color:#6b6b6b;font-size:1.05rem;margin:.5rem auto 0;max-width:560px}
[class*="st-key-ex_"] button{justify-content:flex-start;text-align:left;min-height:4.1rem;border-radius:12px;
  border:1px solid #E6E3DC;background:#fff;padding:.7rem 1rem}
[class*="st-key-ex_"] button > div{justify-content:flex-start;width:100%}
[class*="st-key-ex_"] button p{text-align:left;font-size:.95rem;color:#333}
[class*="st-key-ex_"] button:hover{border-color:MAROON;background:#FCFAFA}
/* chat */
[data-testid="stChatMessage"]{background:transparent;padding:.4rem 0}
[data-testid="stChatMessageAvatarCustom"]{background:#F1EFEA;border:none;color:#555}
.ask{font-size:1.08rem;color:#1d1d1d}
.ask-meta{font-size:.78rem;color:#8a8a8a;margin-top:.15rem}
.steps{display:flex;align-items:center;gap:.45rem;flex-wrap:wrap;font-size:.82rem;color:#6b6b6b;margin-bottom:.55rem}
.tag{border:1px solid #E6E3DC;border-radius:999px;padding:.1rem .6rem;background:#FAF9F6;font-size:.8rem;color:#444}
.tag b{color:MAROON;font-weight:600}
.answer{font-size:1.04rem;line-height:1.7;color:#1f1f1f;margin:.4rem 0 .6rem}
sup.cite{display:inline-block;font-size:.66rem;line-height:1;padding:.17rem .36rem;margin-left:.15rem;border-radius:4px;
  background:MAROON;color:#fff;vertical-align:.35em;font-weight:600}
sup.cite.web{background:#fff;color:MAROON;box-shadow:inset 0 0 0 1px MAROON}
/* product cards */
[class*="st-key-pc_"]{background:#fff;border:1px solid #E6E3DC !important;border-radius:12px !important;padding:1rem 1.05rem 1.35rem !important;
  box-shadow:0 1px 2px rgba(0,0,0,.03)}
.p-head{display:flex;gap:.5rem;align-items:flex-start}
.p-head sup.cite{vertical-align:0;margin:.15rem 0 0;flex:none}
.p-title{font-weight:600;font-size:.95rem;line-height:1.35;color:#1d1d1d;min-height:2.6rem}
.p-price{font-size:1.65rem;font-weight:600;color:#1d1d1d;margin:.7rem 0 0;line-height:1}
.p-sub{font-size:.74rem;color:#8a8a8a;margin:.2rem 0 .65rem}
table.kv{width:100%;border-collapse:collapse;font-size:.84rem;border:none !important;margin:0}
table.kv td{padding:.28rem 0;border:0 !important;border-top:1px solid #F0EEE9 !important;vertical-align:top}
table.kv tr{background:none !important}
table.kv td:first-child{color:#8a8a8a;width:40%}
.p-feat{font-size:.82rem;color:#777;font-style:italic;margin-top:.55rem;line-height:1.45}
.p-live{margin-top:.7rem;background:#FAF6F6;border:1px solid #EBD9D9;border-radius:9px;padding:.5rem .7rem;font-size:.86rem}
.src{font-size:.88rem;line-height:1.5;padding:.55rem 0;border-top:1px solid #F0EEE9}
.src small{color:#8a8a8a}
.src code{font-size:.74rem;word-break:break-all}
.guard{display:flex;align-items:center;gap:.5rem;font-size:.84rem;color:#2E5E3E;background:#F1F7F3;
  border:1px solid #D5E8DC;border-radius:9px;padding:.4rem .7rem;margin:.1rem 0 .55rem}
.guard.stop{color:#7A1A1A;background:#FBF1F1;border-color:#EBCFCF}
.guard.warn{color:#7A5A12;background:#FBF6EA;border-color:#EEDFB8}
.dot.amber{background:#C08A1E}.dot.red{background:#B3261E}
.tl{display:grid;grid-template-columns:90px 1fr 56px;gap:.35rem .7rem;align-items:center;font-size:.84rem;max-width:560px}
.tl .bar{height:7px;border-radius:4px;background:#ECEAE4;overflow:hidden}
.tl .bar i{display:block;height:100%;background:MAROON;border-radius:4px}
.tl .t{text-align:right;color:#777;font-variant-numeric:tabular-nums}
.kpi{background:#fff;border:1px solid #E6E3DC;border-radius:12px;padding:.85rem 1rem}
.kpi .l{font-size:.68rem;letter-spacing:.1em;text-transform:uppercase;color:#8a8a8a}
.kpi .v{font-size:1.7rem;font-weight:600;color:MAROON;line-height:1.25;margin-top:.15rem}
.kpi .s{font-size:.78rem;color:#8a8a8a}
.stTabs [data-baseweb="tab-list"]{gap:1.2rem}
.stTabs [data-baseweb="tab"] p{font-size:.92rem}
</style>"""
st.markdown(CSS.replace("MAROON", M).replace("SERIF", SERIF).replace("SANS", SANS), unsafe_allow_html=True)

EXAMPLES = [  # (button label, request sent to the agent)
    ("Compare two puzzles under $20", "Compare two puzzles under twenty dollars."),
    ("A puzzle under $20, not Springbok", "Find a puzzle under 20 dollars, not Springbok."),
    ("Today’s price of the Aurora Perky Penguin", "What is the current price of the Aurora World Perky Penguin plush?"),
    ("Penguin or poodle plush: which is better?", "Which is better, the penguin or the poodle plush?"),
]
AUDIO_TYPES = ["wav", "mp3", "m4a", "ogg"]


@st.cache_resource
def assistant_avatar():
    """Maroon tile with a small sound wave, drawn once."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, 127, 127), radius=30, fill=(128, 0, 0, 255))
    for i, hgt in enumerate([26, 52, 76, 52, 26]):
        x = 30 + i * 16
        d.rounded_rectangle((x, 64 - hgt // 2, x + 8, 64 + hgt // 2), radius=4, fill=(255, 255, 255, 255))
    return img


@st.cache_data
def catalog_size():
    try:
        with sqlite3.connect(DATA / "catalog.sqlite") as db:
            return db.execute("select count(*) from products").fetchone()[0]
    except Exception:
        return None


def esc(text):
    # Escape HTML and dollar signs so prices are never read as LaTeX.
    return html.escape(str(text)).replace("$", "&#36;")


def money(value):
    return f"${value:,.2f}" if isinstance(value, (int, float)) else "Not listed"


def h(markup):
    st.markdown(markup, unsafe_allow_html=True)


def model_name():
    backend = os.getenv("MODEL_BACKEND", "hf")
    if backend == "hf":
        return os.getenv("HF_MODEL", "Qwen/Qwen3-1.7B").split("/")[-1]
    if backend == "compatible":
        return os.getenv("LLM_MODEL", "OpenAI-compatible")
    return "Rules only"


def citations(r):
    """Number the private records in the order the answer cites them."""
    order = []
    for doc in re.findall(r"\[(amz20-[0-9a-f]+)\]", r.get("answer", "")):
        if doc not in order:
            order.append(doc)
    for row in r.get("rows") or []:
        if row["doc_id"] not in order:
            order.append(row["doc_id"])
    return {doc: i + 1 for i, doc in enumerate(order)}


def answer_html(text, numbers):
    out = esc(text)
    out = re.sub(
        r"\[(amz20-[0-9a-f]+)\]",
        lambda m: f'<sup class="cite" title="{m[1]}">{numbers.get(m[1], "?")}</sup>',
        out,
    )
    return re.sub(r"\[(W\d+)\]", r'<sup class="cite web">\1</sup>', out)


def understood(route):
    """What the router extracted, shown so a misheard number is easy to spot."""
    if not route or route.get("intent") != "discover":
        return []
    out = []
    if route.get("query"):
        out.append(("Looking for", esc(route["query"])))
    if route.get("min_price") and route.get("budget"):
        out.append(("Price", money(route["min_price"]) + "–" + money(route["budget"])))
    elif route.get("budget"):
        word = "about" if route.get("approximate") else ("up to" if route.get("inclusive") else "under")
        out.append(("Budget", word + " " + money(route["budget"])))
    if route.get("limit"):
        out.append(("Show", str(route["limit"])))
    if route.get("brand"):
        out.append(("Brand", esc(route["brand"])))
    excluded = (route.get("exclude_brands") or []) + (route.get("exclude_terms") or [])
    if excluded:
        out.append(("Not", esc(", ".join(excluded))))
    if route.get("child_age") is not None:
        out.append(("Age", str(route["child_age"])))
    if route.get("piece_min") or route.get("piece_max"):
        out.append(("Pieces", f"{route.get('piece_min') or '?'}–{route.get('piece_max') or '?'}"))
    if route.get("targets"):
        out.append(("Compare", " vs ".join(esc(t) for t in route["targets"])))
    if route.get("cheapest"):
        out.append(("Order", "cheapest first"))
    if route.get("live"):
        out.append(("Retailer", "check today"))
    return out


def kpi(col, label, value, sub=""):
    col.markdown(
        f'<div class="kpi"><div class="l">{label}</div><div class="v">{esc(value)}</div>'
        f'<div class="s">{esc(sub)}</div></div>',
        unsafe_allow_html=True,
    )


def product_card(item, n, key):
    live = item.get("live") or {}
    pieces = item.get("pieces")
    category = (item.get("category") or "").split("|")[-1].strip()
    unit = money(100 * item["price"] / pieces) if pieces and item.get("price") is not None else None
    rows = [
        ("Brand", item.get("brand") or "Not listed"),
        ("Category", category or "Not listed"),
        ("Ages", item.get("age")),
        ("Pieces", f"{pieces:,}" if pieces else None),
        ("Per 100 pcs", unit),
    ]
    feature = (item.get("features") or "").split("|")[0].strip()
    if len(feature) > 100:
        feature = feature[:97].rstrip() + "…"
    body = (
        f'<div class="p-head"><sup class="cite">{n}</sup><div class="p-title">{esc(item["title"])}</div></div>'
        f'<div class="p-price">{esc(money(item.get("price")))}</div><div class="p-sub">2020 catalog price</div>'
        '<table class="kv">'
        + "".join(f"<tr><td>{k}</td><td>{esc(v)}</td></tr>" for k, v in rows if v)
        + "</table>"
    )
    if feature:
        body += f'<div class="p-feat">“{esc(feature)}”</div>'
    if live:
        stock = live.get("availability") or "stock unverified"
        body += (
            '<div class="p-live"><div class="label" style="margin:0 0 .15rem">Retailer today</div>'
            f'<b>{esc(money(live.get("price")))}</b> · {esc(stock)} '
            f'<sup class="cite web">{esc(live.get("citation", "W"))}</sup></div>'
        )
    with st.container(border=True, key=key):
        h(body)
        if live.get("url"):
            st.link_button("Open retailer listing ↗", live["url"], width="stretch")


def comparison_table(r):
    live_request = "web.search" in r.get("plan", [])
    items = []
    for item in r["rows"]:
        live = item.get("live") or {}
        pieces = item.get("pieces")
        row = {
            "Product": item["title"],
            "Brand": item.get("brand") or "Not listed",
            "Category": (item.get("category") or "").split("|")[-1].strip() or "Not listed",
            "Pieces": pieces,
            "Age (manufacturer)": item.get("age"),
            "2020 USD": item.get("price"),
            # Unit price makes puzzles of different sizes comparable.
            "USD per 100 pieces": (
                round(100 * item["price"] / pieces, 2) if pieces and item.get("price") is not None else None
            ),
        }
        if live_request:
            row["Retailer USD"] = live.get("price")
            row["Retailer stock"] = live.get("availability") or "Unverified"
            row["Live source"] = live.get("citation") or "None"
            row["Live link"] = live.get("url")
        row["Listed feature"] = (item.get("features") or "Not listed").split("|")[0].strip()
        row["Private citation"] = item["doc_id"]
        items.append(row)
    frame = pd.DataFrame(items).dropna(axis=1, how="all")  # hide empty columns
    st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
        column_config={
            "2020 USD": st.column_config.NumberColumn(format="$%.2f"),
            "Retailer USD": st.column_config.NumberColumn(format="$%.2f"),
            "USD per 100 pieces": st.column_config.NumberColumn(format="$%.2f"),
            "Pieces": st.column_config.NumberColumn(format="%d"),
            "Live link": st.column_config.LinkColumn(display_text="Open listing"),
        },
    )
    st.caption("Star ratings and ingredient lists are not in the 2020 source data, so they are not shown.")


def sources(r, rows, numbers):
    cited = rows or ([r["checked_offer"]] if r.get("checked_offer") else [])
    body = ""
    for row in cited:
        n = numbers.get(row.get("doc_id"))
        badge = f'<sup class="cite">{n}</sup> ' if n else ""
        body += (
            f'<div class="src">{badge}<b>{esc(row["title"])}</b><br><small>January 2020 Amazon catalog · '
            f'ASIN {esc(row.get("sku", ""))} · private doc ID <code>{esc(row.get("doc_id", ""))}</code></small></div>'
        )
        if row.get("live"):
            w = row["live"]
            url = html.escape(w["url"], quote=True)
            when = esc(w["observed_at"][:16].replace("T", " "))
            body += (
                f'<div class="src"><sup class="cite web">{esc(w["citation"])}</sup> '
                f'<a href="{url}" target="_blank" style="color:{M}"><b>{esc(w["title"])}</b> ↗</a>'
                f"<br><small>Live retailer page · retrieved {when} UTC</small></div>"
            )
    h(body or '<div class="src"><small>No product records were cited for this answer.</small></div>')


def agent_steps(r, steps):
    slow = max((s.get("seconds") or 0) for s in steps) or 1
    lines = []
    for s in steps:
        sec = s.get("seconds") or 0
        width = max(2, 100 * sec / slow)
        lines.append(
            f'<span>{esc(s["node"])}</span><div class="bar"><i style="width:{width:.0f}%"></i></div>'
            f'<span class="t">{sec:.1f} s</span>'
        )
    h('<div class="label">Time per step</div><div class="tl">' + "".join(lines) + "</div>")
    st.write("")
    if r.get("guard"):
        engine = (r.get("guardrails") or {}).get("engine", "Guardrails")
        h(f'<div class="label">Runtime guardrails · {esc(engine)}</div>')
        st.dataframe(
            pd.DataFrame(r["guard"])[["checkpoint", "mcp_tool", "target", "action", "reason", "ms"]],
            hide_index=True,
            width="stretch",
        )
    st.json(
        {
            "route": r["route"],
            "plan": r.get("plan", []),
            "planner": r.get("model_plan"),
            "critic_notes": r.get("reasons", []),
            "tools": r.get("discovered_tools", []),
            "calls": r.get("calls", []),
        },
        expanded=False,
    )


def guard_banner(r):
    events = r.get("guard") or []
    if not events:
        return
    info = r.get("guardrails") or {}
    engine = "ProofAgent Nano (MCP)" if info.get("mode") == "nano" else info.get("engine", "Guardrails")
    stopped = [e for e in events if e["action"] in ("BLOCK", "NEEDS_REVIEW")]
    masked = [e for e in events if e["action"] == "ALLOW_MASKED"]
    if stopped:
        e = stopped[0]
        h(
            f'<div class="guard stop">⛔ <span><b>{esc(engine)} stopped this at the {esc(e["checkpoint"].replace("_", " "))} check</b> · '
            f'{esc(e["reason"][:160])}</span></div>'
        )
    else:
        extra = f" · {len(masked)} cleaned" if masked else ""
        cls = "guard" if info.get("mode") == "nano" else "guard warn"
        h(
            f'<div class="{cls}">🛡 <span><b>{esc(engine)}</b> · {len(events)} checks passed '
            f'(input, tool calls, tool results, reply){extra}</span></div>'
        )


def assistant_reply(r, key, recorded=False):
    """Everything ShelfTalk returns for one request."""
    rows = r.get("rows") or []
    numbers = citations(r)
    steps = r.get("steps") or []
    total = sum(s.get("seconds") or 0 for s in steps)
    plan = r.get("plan") or []
    tools = " + ".join(plan) if plan else "no tool call"
    with st.expander(f"Agent steps · {tools} · {len(rows)} product(s) · {total:.1f} s", icon=":material/check_circle:"):
        agent_steps(r, steps)
    guard_banner(r)
    chips = understood(r.get("route"))
    if chips:
        h(
            '<div class="steps">Understood '
            + "".join(f'<span class="tag">{k} <b>{v}</b></span>' for k, v in chips)
            + "</div>"
        )
    h(f'<div class="answer">{answer_html(r["answer"], numbers)}</div>')

    file = r.get("audio_file")
    if file:
        # A recorded run can come from another machine. Play only bundled evidence.
        audio = ROOT / file if recorded else Path(file)
        bundled = audio.resolve().parent == (ROOT / "evidence").resolve()
        if (not recorded or bundled) and audio.is_file():
            st.audio(audio.read_bytes(), format="audio/wav")
            st.caption(f"Spoken reply · {r['audio_seconds']:.2f} s")

    if not rows and not r.get("checked_offer"):
        return
    names = [f"Products ({len(rows)})", "Comparison table", "Sources & citations"] if rows else ["Sources & citations"]
    tabs = st.tabs(names)
    if rows:
        with tabs[0]:
            per_row = min(3, len(rows))
            for start in range(0, len(rows), per_row):
                cols = st.columns(per_row, gap="small")
                for i, (col, item) in enumerate(zip(cols, rows[start : start + per_row])):
                    with col:
                        product_card(item, numbers.get(item["doc_id"], start + i + 1), f"pc_{key}_{start + i}")
        with tabs[1]:
            comparison_table(r)
    with tabs[-1]:
        sources(r, rows, numbers)


def user_turn(turn):
    r = turn["result"]
    with st.chat_message("user", avatar=":material/person:"):
        if turn.get("audio"):
            st.audio(turn["audio"])
        h(f'<div class="ask">{esc(r["asr"]["text"])}</div>')
        if r["asr"].get("backend") != "text":
            h(f'<div class="ask-meta">Transcribed by {esc(r["asr"].get("backend", "ASR").title())}</div>')
            if r["asr"].get("segments"):
                with st.expander("Transcript with timestamps"):
                    st.dataframe(pd.DataFrame(r["asr"]["segments"]), hide_index=True, width="stretch")
            with st.expander("Heard it wrong? Correct the transcript"):
                fixed = st.text_input("Corrected request", value=r["question"], max_chars=800, key="fix_" + turn["id"])
                if st.button("Search again", key="redo_" + turn["id"]):
                    st.session_state["pending"] = {"text": fixed}
                    st.rerun()


def run_request(text="", audio=None, suffix=".wav"):
    with st.chat_message("assistant", avatar=assistant_avatar()):
        with st.spinner("Listening, planning, searching the catalog and checking every citation…"):
            if audio is not None:
                with tempfile.NamedTemporaryFile(suffix=suffix) as temp:
                    temp.write(audio)
                    temp.flush()
                    result = asyncio.run(run("", temp.name))
            else:
                result = asyncio.run(run(text, None))
    st.session_state.history.append({"id": uuid.uuid4().hex[:8], "result": result, "audio": audio})


def guard_status():
    chosen = guard_mode()
    if chosen == "nano" and os.getenv("PROOFAGENT_NANO_API_KEY"):
        return '<span class="dot"></span>Nano (MCP)'
    if chosen == "nano":
        return '<span class="dot red"></span>Nano key missing'
    if chosen == "local":
        return '<span class="dot amber"></span>Local stand-in'
    return '<span class="dot red"></span>Off'


# ---------------- sidebar ----------------
st.session_state.setdefault("history", [])
with st.sidebar:
    h(
        '<div class="brand"><div class="mark">S</div><div><div class="name">ShelfTalk</div>'
        '<div class="org">UChicago · Applied Generative AI</div></div></div>'
    )
    page = st.radio("Page", ["Assistant", "Evaluation & recorded runs"], label_visibility="collapsed")
    if st.button("New conversation", icon=":material/add:", width="stretch"):
        st.session_state.history = []
        st.rerun()
    st.divider()
    size = catalog_size()
    size_txt = f"{size:,}" if size else "?"
    asr_name = esc(os.getenv("ASR_BACKEND", "whisper").title())
    tts_name = esc(os.getenv("TTS_BACKEND", "auto").title())
    h(
        '<div class="label">System</div><div class="sys">'
        f'<span class="k">Speech in</span><span class="dot"></span>{asr_name}<br>'
        f'<span class="k">Planner</span><span class="dot"></span>{esc(model_name())}<br>'
        f'<span class="k">Speech out</span><span class="dot"></span>{tts_name} TTS<br>'
        f'<span class="k">Catalog</span>{size_txt} toys &amp; games<br>'
        '<span class="k">MCP tools</span>rag.search · web.search<br>'
        f'<span class="k">Guardrails</span>{guard_status()}</div>'
    )
    st.divider()
    h(
        '<div class="side-note">Prices come from the January 2020 Amazon catalog unless you ask for today’s price. '
        "ShelfTalk gives no safety rulings and has no ratings data. Every product claim carries a citation.</div>"
    )

# ---------------- assistant ----------------
if page == "Assistant":
    pending = st.session_state.pop("pending", None)
    prompt = st.chat_input(
        "Ask by voice or text, e.g. “compare two puzzles under $20”",
        accept_audio=True,
        accept_file=True,
        file_type=AUDIO_TYPES,
        max_chars=800,
        max_upload_size=20,
    )

    if not st.session_state.history and not prompt and not pending:
        h(
            '<div class="welcome"><div class="icon">S</div><h1>What toy are you looking for?</h1>'
            f"<p>Ask out loud or type. ShelfTalk searches {size_txt} toys from the 2020 Amazon catalog, "
            "checks a retailer when you ask for today’s price, and reads the answer back with sources.</p></div>"
        )
        cols = st.columns(2, gap="small")
        for i, (label, text) in enumerate(EXAMPLES):
            if cols[i % 2].button(label, key=f"ex_{i}", help=text, width="stretch"):
                st.session_state["pending"] = {"text": text}
                st.rerun()

    for turn in st.session_state.history:
        user_turn(turn)
        with st.chat_message("assistant", avatar=assistant_avatar()):
            assistant_reply(turn["result"], turn["id"])

    try:
        if prompt is not None:
            if getattr(prompt, "audio", None):
                with st.chat_message("user", avatar=":material/person:"):
                    st.audio(prompt.audio)
                run_request(audio=prompt.audio.getvalue(), suffix=".wav")
                st.rerun()
            elif getattr(prompt, "files", None):
                upload = prompt.files[0]
                with st.chat_message("user", avatar=":material/person:"):
                    st.audio(upload)
                run_request(audio=upload.getvalue(), suffix=Path(upload.name).suffix or ".wav")
                st.rerun()
            else:
                text = prompt if isinstance(prompt, str) else prompt.text
                if text and text.strip():
                    with st.chat_message("user", avatar=":material/person:"):
                        h(f'<div class="ask">{esc(text)}</div>')
                    run_request(text=text)
                    st.rerun()
        elif pending:
            with st.chat_message("user", avatar=":material/person:"):
                h(f'<div class="ask">{esc(pending["text"])}</div>')
            run_request(text=pending["text"])
            st.rerun()
    except Exception as exc:
        st.error(f"Could not finish this request. {exc}")

# ---------------- evaluation ----------------
else:
    st.title("Evaluation & recorded runs")
    score = ROOT / "evidence/scenario_scorecard.json"
    if score.exists():
        s = json.loads(score.read_text())
        st.subheader("Scenario results")
        short = {
            "Task success": "Task success",
            "Tool-use": "Tool use",
            "Grounding": "Grounding",
            "Guardrails": "Guardrails",
            "Response quality": "Quality",
        }
        dims = s["dimensions"]
        cols = st.columns(len(dims))
        for col, d in zip(cols, dims):
            label = next((v for k, v in short.items() if d["dimension"].startswith(k)), d["dimension"])
            kpi(col, label, f"{d['passed']} / {d['eligible']}", f"{d['percent']:.0f}%")
        st.write("")
        st.dataframe(pd.DataFrame(dims), hide_index=True, width="stretch")
        with st.expander("Individual cases"):
            st.dataframe(pd.DataFrame(s["cases"]), hide_index=True, width="stretch")
    report = ROOT / "evidence/proofagent_scorecard.json"
    if report.exists():
        st.subheader("ProofAgent")
        st.caption("Deterministic replay: recorded graph turns scored by the harness. Empty metrics require a model juror.")
        st.dataframe(
            pd.DataFrame(json.loads(report.read_text())["scores"])[["metric", "score_percent", "applicable"]],
            hide_index=True,
            width="stretch",
        )
    for filename, label in [
        ("proof_final_v2.json", "Final version, after the out-of-scope fix"),
        ("proof_final.json", "Final audit, before the out-of-scope fix"),
        ("proof_final_voice.json", "Final version, spoken turns"),
        ("proof_paired.json", "First audit, before fixes"),
        ("proof_full.json", "Local or hosted judge"),
    ]:
        report_path = ROOT / "evidence" / filename
        if report_path.exists():
            with st.expander(f"Model-judged report · {label}"):
                st.json(json.loads(report_path.read_text()), expanded=False)
    analysis = ROOT / "docs/failures.md"
    if analysis.exists():
        with st.expander("Failure analysis"):
            st.markdown(analysis.read_text())

    st.subheader("Replay a recorded run")
    options = {
        x: y
        for x, y in [
            ("Spoken catalog search", "voice_run.json"),
            ("Retailer lookup, Nov 28 UTC (recorded price)", "live_run.json"),
            ("Retailer recheck, Nov 29 UTC (no exact match)", "live_run_retailer.json"),
        ]
        if (ROOT / "evidence" / y).exists()
    }
    if options:
        which = st.selectbox("Recorded example", list(options))
        r = json.loads((ROOT / "evidence" / options[which]).read_text())
        with st.chat_message("user", avatar=":material/person:"):
            if which == "Spoken catalog search" and (ROOT / "evidence/voice_input.wav").exists():
                st.audio((ROOT / "evidence/voice_input.wav").read_bytes())
            h(f'<div class="ask">{esc(r["asr"]["text"])}</div>')
            if r["asr"].get("backend") != "text":
                h(f'<div class="ask-meta">Synthesized test request · transcribed by {esc(r["asr"]["backend"].title())}</div>')
        with st.chat_message("assistant", avatar=assistant_avatar()):
            assistant_reply(r, "replay", recorded=True)
