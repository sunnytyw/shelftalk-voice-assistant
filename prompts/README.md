# Prompt disclosure

| Node | Instruction source | What actually runs |
|---|---|---|
| Router | `nodes.json → router` (design spec) | No model call. The router is the explicit rule set in `agent.parse`: budgets and price ranges, exclusions, ages, piece counts, named comparisons, emergency and safety routing. We kept it rule-based on purpose, so hard constraints are testable (`test_contracts.py`). |
| Planner | `system` + `planner`, tool `make_plan` | The model receives the question plus the router's query, budget and live flag. It returns `use_rag`, `use_web`, `search_query`, `comparison_fields` and `reason`. `agent.validate_plan` accepts what is safe (adding a web check, rephrasing, choosing fields) and overrides what is not (skipping private search, dropping a requested live check, changing the product). Overrides are logged in `model_plan.validation_notes`. |
| Private / Live tools | Tool docstrings in `mcp_server.py`, `docs/tool_schemas.json` | The client discovers both tools over MCP. Retrieved descriptions and web snippets are treated as evidence, never as instructions. |
| Answerer | `system` + `answerer`, tool `select_recommendations` | For several private results, the model sees only titles, prices, piece counts, document IDs and the planner's comparison fields. It returns a ranked list of those IDs. |
| Critic / guardrails | `critic`, `guardrail` (design spec) | Executable checks: evidence identity, budget and price range, live-offer matching, separate 2020 and live prices, tool-failure reporting, unsupported claims. |
| Runtime guardrails | ProofAgent Nano MCP tools `check_user_message`, `check_tool_call`, `check_tool_result`, `check_reply` (`guardrails.py`) | No prompt of ours: Nano applies its own policy. Nodes `Guard In` (user message), `Private` / `Live` (tool calls and results) and `Guard Out` (reply) call the tools and enforce the decision in code. |
| ASR / TTS | `speech.py` | No chat prompt. The spoken summary is built from the same checked rows as the table. |
| Evaluation | `evaluation/proof_config.json`, `full_harness.py`, `scenarios.json` | Harness role, goal, business case, ground truth and pinned traps. ProofAgent supplies its own versioned conductor and juror prompts. |

All prompts are zero-shot. The exact messages and tool schemas sent at each model call, with the validated reply or the fallback reason, are logged to `runs/events.jsonl`. `evidence/model_prompt_examples.json` has examples from the first submission, when the planner tool was still `rag_search`. New runs log the `make_plan` format.
