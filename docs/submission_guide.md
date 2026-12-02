# Submission guide

| Assignment item | Where to find it |
|---|---|
| Week 6 proposal and related work | `docs/checkpoint_1_proposal.pdf` |
| Data ingestion and target schema | `catalog.py --toys` (current 6,546-toy selection), `data/README.md`, `data/products.parquet`; `notebooks/ingestion.ipynb` documents the first 48-item slice |
| Week 8 architecture, wireframe and initial evaluation plan | `docs/checkpoint_2.md`, `docs/architecture.png`, `docs/mcp.md`, `docs/tool_schemas.json` |
| Working voice-to-voice application | `app.py`, `agent.py`, `speech.py`, `scripts/setup.sh`, `scripts/run.sh`, `.env.example` |
| Private retrieval, MCP and live comparison | `catalog.py`, `mcp_server.py`, `mcp_client.py`, `web_search.py`, `evidence/live_run.json` (paired host), `evidence/live_run_retailer.json` (automated) |
| Prompt disclosure | `prompts/README.md`, `prompts/nodes.json`, `evidence/model_prompt_examples.json` |
| ProofAgent configuration, scenarios and results | `evaluation/`, `evidence/proof_paired.*` (first audit), `evidence/proof_final.*` (final audit), `evidence/proof_final_v2.*` (after the out-of-scope fix), `evidence/proofagent_report.md`, `evidence/proofagent_scorecard.json` |
| Product-specific evaluation and failure analysis | `docs/evaluation.md`, `evidence/scenario_scorecard.json`, `evidence/scenario_traces.json`, `docs/failures.md` |
| Retrieval ablation (keyword / LSA / MiniLM / hybrid) | `evaluation/retrieval.py`, `evaluation/retrieval_heldout.json`, `evaluation/relevance_labels.json`, `evidence/retrieval_scorecard.json` |
| Real-voice ASR comparison | `evaluation/asr_compare.py`, `evaluation/human_voice/`, `evidence/asr_comparison.json` |
| One-command final runs | `scripts/final_runs.sh`, `scripts/capture_live.py` |
| Short presentation and live demo | `docs/ShelfTalk_Presentation.pptx`, `docs/live_demo.md` |

The archive contains the runnable repository and prepared materials. The live presentation itself takes place in class.
