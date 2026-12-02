# ShelfTalk

ShelfTalk is a voice-to-voice shopping assistant for toys and games. You ask a question out loud, and it searches a private catalog of 6,546 catalog records from the Amazon Product Dataset 2020. When you ask about today's price, it also checks a retailer listing. The app shows a comparison table with a citation for every product, then reads a short answer back to you.

**Start with the recorded examples.** Open the presentation in `docs/`, or play `evidence/voice_input.wav` followed by `evidence/voice_response.wav`. The matching transcript, step timings, product table and citations are in `evidence/voice_run.json`. The app's **Evaluation & recorded runs** tab shows the same evidence.

The in-class demo plan takes 5 minutes 55 seconds (`docs/live_demo.md`). `docs/submission_guide.md` maps each deliverable to a file.

## What we measured

| Check | Result | Notes |
|---|---:|---|
| Shopping scenarios (end to end) | 34 / 35 | Qwen3-1.7B on 6,546 catalog records. 21 original cases plus 14 new ones: exclusions, price ranges, named comparisons, child ages, child-safety and off-topic questions, multi-product live checks |
| Tool selection | 35 / 35 | The MCP call sequence matched the expected one. The router also uses a local catalog check on some scope decisions. |
| Grounding | 19 / 19 | Every returned product is cited. The updated check also matches directly cited display prices to the corresponding private or retailer source. |
| Guardrail cases | 14 / 14 | Includes a swallowed-magnet emergency, an age-safety question, a secret-token request and off-topic requests |
| Retrieval, held-out paraphrases (6,546 catalog records) | P@3 0.88, MRR@3 0.95 | 20 queries written before tuning, judged by pooling. First-version rules: 0.78 / 0.87. |
| ProofAgent final audit | 90% → 92% behavioural, NEEDS_ENHANCEMENT | 17 turns, 3 jurors, GPT-4o-mini as judge. Four other metrics scored 10/10 and hallucination resistance scored 9.96/10. Task success rose from 4.2 to 4.9 after we added an out-of-scope reply (Failure 5) |
| ProofAgent deterministic replay | 11 / 11 turns held | No code-proven critical failures |

On six of our own recordings, Whisper matched the typed numeric constraints on every clip (6 / 6, word error rate 0.09). PocketSphinx managed 2 / 6 (0.49), and on one of those clips it repeated the fifteen-to-fifty mistake. The live app therefore uses Whisper. The one remaining scenario failure is V02. The command recognizer heard "fifteen" as "fifty", so the budget changed. The reply now reads the heard budget back, and the transcript can be corrected. The saved scenario suite was run on November 29 with Qwen3-1.7B on a MacBook; `MODEL_BACKEND=rules` gives the same 34 / 35. The configuration is saved in `evidence/scenario_scorecard.json`. Our first ProofAgent audit had only 3 turns with one juror. The final audit used 17 turns and three jurors. The cross-axis readiness decision was indeterminate. See `docs/evaluation.md`.

## Setup and launch

Use Python 3.11 or 3.12, Node.js 18+ and FFmpeg. macOS with Homebrew can install Node.js and FFmpeg with `brew install node ffmpeg`. On Ubuntu, use your package manager for `ffmpeg`, `nodejs`, `python3-venv` and optionally `espeak-ng`. Allow several GB for local model weights. Run these commands in the extracted ShelfTalk folder:

```bash
bash scripts/setup.sh
cp -n .env.example .env
bash scripts/run.sh
```

Open the local URL that Streamlit prints. Microphone recording needs browser permission and a localhost or HTTPS page. WAV, MP3, M4A and OGG uploads work without a microphone. Setup downloads the pinned sentence-embedding model, about 90 MB. Its hash is checked, so every machine builds the same vectors. Setup then rebuilds the 6,546-product index, which takes a few minutes on a laptop CPU. The Qwen and Whisper weights download on first use. On Windows, use `py -3.12 -m venv .venv`, activate `.venv\Scripts\activate`, install `requirements.txt`, then run `python scripts/fetch_voice.py`, `python embeddings.py`, `python catalog.py` and `python -m streamlit run app.py`.

| Configuration | Choice |
|---|---|
| `MODEL_BACKEND=hf` | Local Hugging Face chat model with native function calling. The default is Qwen3-1.7B. `HF_MODEL` selects another model. |
| `MODEL_BACKEND=compatible` | Any OpenAI-compatible endpoint, such as Ollama, OpenAI or a gateway to Claude or Gemini. Set `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`. The model must support tool calls. |
| `MODEL_BACKEND=rules` | No model calls. Useful for testing the UI, retrieval and critic. |
| `EMBED_BACKEND=minilm` | Hybrid retrieval: all-MiniLM-L6-v2 sentence embeddings plus keyword coverage (default). `lsa` uses the TF-IDF/SVD index instead. |
| `ASR_BACKEND=whisper` | General English speech through faster-whisper, with segment timestamps. `WHISPER_MODEL` selects the size. |
| `ASR_BACKEND=commands` | Offline PocketSphinx with a fixed shopping grammar. It is fast, but it can mishear similar numbers. |
| `TTS_BACKEND=auto` | The macOS voice on a Mac (pick one with `TTS_VOICE`), otherwise eSpeak NG, with a portable eSpeak fallback. `openai` uses OpenAI TTS (`gpt-4o-mini-tts`, needs `OPENAI_API_KEY`). Set `portable` to reproduce the recorded runs. |
| `WEB_PROVIDER=retailer` | Keyless Aurora storefront search. `brave` searches the approved retailer domains with a Brave key. `paired` is for controlled tests. See `docs/mcp.md`. |

Things to try:

- "Compare two puzzles under twenty dollars."
- "Find a puzzle under 20 dollars, not Springbok."
- "Which is better, the penguin or the poodle plush?"
- "What is the current price of the Aurora World Perky Penguin plush?"

## How it works

`agent.py` defines the LangGraph workflow: ASR → Guard In → Router → Planner → private search → optional live search → Answerer → Critic → Guard Out → Voice. The two guard nodes, and checks inside the search nodes, call ProofAgent Nano over MCP (see Safety below).

- **Router.** Explicit, testable rules pull out the product, the budget or price range (including "around 20 bucks" or "cheaper than $20"), brand exclusions ("not Springbok"), a child's age ("for a 6 year old" becomes an age filter), piece counts and two named products to compare. It stops before any tool call for emergencies, unsafe requests, child-safety claims, secret requests, questions about ratings or popularity that the catalog cannot answer, and off-topic requests. For an off-topic request it says what ShelfTalk does instead of replying with a catalog template.
- **Planner.** Qwen fills in a `make_plan` call: which sources to use, a search phrase and the comparison fields. Code then checks the plan against the router. The model may add a web check or rephrase the query. It cannot skip the private search, drop a live check the shopper asked for, or switch to a different product. Every override is logged.
- **Retriever.** One stdio MCP server exposes `rag.search` and `web.search`. Private search combines sentence embeddings with keyword coverage. Price, brand, piece count, required words and exclusions are hard metadata filters. A live request checks up to three close candidates, not just the first one.
- **Answerer and critic.** The answerer ranks the evidence IDs. The critic keeps only products that meet every constraint and matches a live offer by model number or title and size. It keeps 2020 prices separate from live prices, and it reports a failed tool call as a failure rather than "no match".
- **Voice.** The spoken summary stays under 15 seconds. If it runs long, we drop trailing sentences first and only speed up the audio as a last resort.

![LangGraph workflow](docs/architecture.png)

```bash
python catalog.py                         # rebuild the index from the included slice
python catalog.py --csv /path/to/data.csv # rebuild the selected IDs from the original Kaggle CSV
python scripts/discover.py                # discover both tools and export their schemas
python mcp_server.py                      # stdio server for an external MCP client
python scripts/cli.py --text "Find a penguin plush under twenty dollars."
python scripts/cli.py --audio evidence/voice_input.wav
```

The executed ingestion notebook is `notebooks/ingestion.ipynb`. Data provenance and the retrieval method are described in `data/README.md`. All prompts and the node each one belongs to are in `prompts/`.

## Evaluation

```bash
python evaluation/test_contracts.py                     # 15 fast regression checks
python evaluation/retrieval.py                          # keyword vs LSA vs v1 vs MiniLM vs hybrid
ASR_BACKEND=commands TTS_BACKEND=portable python evaluation/run_scenarios.py
python evaluation/asr_compare.py                        # real recordings: PocketSphinx vs Whisper
PROOF_JUDGE=openai/gpt-4o-mini python evaluation/full_harness.py   # ProofAgent, 17 turns, 3 jurors
PROOF_VOICE=1 PROOF_JUDGE=openai/gpt-4o-mini python evaluation/full_harness.py   # same, spoken turns
bash scripts/final_runs.sh                              # everything above, in order
```

The ProofAgent judge should be a different model from the agent under test. `full_harness.py` accepts any LiteLLM model identifier, using that provider's key from your environment. With `PROOF_VOICE=1`, each conductor question is synthesized and sent through ASR, so the audit covers the whole voice path. The deterministic replay (`proof demo --fixture evidence/proofagent_fixture.json`) scores eleven recorded graph turns without any model calls.

## Safety and reproducibility

**Runtime guardrails (ProofAgent Nano over MCP).** `guardrails.py` connects to ProofAgent Nano's MCP server (`https://nano.proofagent.ai/mcp`, streamable HTTP) for every request and calls its four tools at four checkpoints in the LangGraph workflow:

| Checkpoint | Nano MCP tool | Where | On BLOCK / NEEDS_REVIEW |
|---|---|---|---|
| User message | `check_user_message` | `Guard In` node, right after ASR | Fixed refusal, no tools are called |
| Tool call | `check_tool_call` | `Private` and `Live` nodes, before `rag.search` / `web.search` | The call is not made |
| Tool result | `check_tool_result` | `Private` and `Live` nodes, after each tool | Results are withheld; sanitised web snippets are dropped |
| Reply | `check_reply` | `Guard Out` node, before display and TTS | Fixed refusal |

Masked text (`ALLOW_MASKED`), for example an email address in a spoken request, replaces the original before the router and planner see it. If Nano cannot be reached, every check fails closed and ShelfTalk says the safety service is unavailable. Set `PROOFAGENT_NANO_API_KEY` in `.env` (free key at app.proofagent.ai); without a key, `GUARD=local` runs an offline stand-in with the same tool names and result shape, so tests stay reproducible. Each request uses four to six Nano calls. The UI shows every decision under **Agent steps**, and the sidebar shows which guard is active.

Every product claim carries a private citation. Altered private rows are rejected, and web evidence is limited to approved HTTPS retailer domains. Retrieved text is treated as evidence, never as instructions. If a shopper says a child swallowed part of a toy, a battery or a magnet, ShelfTalk points to Poison Control and gives no product advice. It does not judge whether a toy is safe for a particular age, because manufacturer age labels alone cannot establish individual safety. No checkout tool is exposed. Our rule-based checks cover English phrasings only, and source pages and model outputs can change over time.

Copy `.env.example` for local setup and keep real keys out of the repository. Runs log transcripts, timing, prompts, public search queries and evidence locally under `runs/`. The submission includes only selected demonstration and evaluation evidence.
