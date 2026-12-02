# Changes after the review (Nov 29)

**Data.** The catalog grew from 48 products to 6,546. It now holds every Toys & Games row with an ASIN and one listed price, and the original 48 are kept. 73% of products carry a manufacturer age range, which is now shown in the UI and used as a filter ("for a 6 year old").

**Retrieval.** We added all-MiniLM-L6-v2 sentence embeddings (ONNX, pinned and hash-checked) next to the LSA vectors.
- Keyword coverage now ranks results but no longer filters them out on its own.
- When some titles contain every query word, only those are shown.
- Price, brand, piece count, child's age and exclusions stay hard filters.
- Held-out paraphrases, judged by pooling 260 query–product pairs: the hybrid has P@3 0.88 and MRR@3 0.95. The first-version rules score 0.78 and 0.87.

**Router.**
- New phrasings: "around 20 bucks", "cheaper than $20", "for $20", "$10 to $20", "not Springbok", "without Christmas", a child's age, and two named products to compare.
- Safety routes: a swallowed toy part, battery or magnet points to Poison Control; "is it safe for a 1 year old" abstains; popularity questions abstain.
- Off-topic requests get an explicit out-of-scope reply.

**Planner.** Qwen now proposes a full plan (`make_plan`: sources, search phrase, comparison fields). Code accepts the safe parts and logs any override.

**Live check.** A live request checks up to three close candidates, each with its own citation, instead of only the first product.

**Critic and voice.**
- A failed tool call is reported as a failure, not as "no match".
- The heard budget is read back even when nothing matches.
- Spoken names drop brand prefixes and model numbers.
- Long replies drop trailing sentences before the audio is sped up.

**UI.** The Rating and Ingredients columns (always empty) are replaced by category, pieces, manufacturer age and price per 100 pieces. Agent execution shows the planner's proposal and validation notes.

**Evaluation.**
- 35 scenarios, up from 21, with property-based acceptance criteria for the larger catalog.
- Stricter grounding: every product cited, every dollar amount traceable.
- Rule-based response quality.
- 18 contract tests, up from 7.
- A real-voice ASR comparison on six of our own recordings: Whisper got the numbers right in 6 / 6 clips, PocketSphinx in 2 / 6.
- ProofAgent raised to 17 turns, 3 jurors and all 6 metrics, with an optional spoken-turn mode.

**Final runs (Nov 29, MacBook, Qwen3-1.7B).**
- Scenario suite: 34 / 35. The only failure is V02, PocketSphinx hearing "fifteen" as "fifty".
- Qwen's `make_plan` calls passed validation on shopping requests and set `use_web` correctly for every live question.
- Automated retailer re-check: none of the four returned listings matched model 03395, so ShelfTalk correctly gave no live price.
- ProofAgent: 90% behavioural with task success 4.2/10 before the out-of-scope fix, and 92% with 4.9/10 after. The other metrics were 10/10; hallucination was 9.96 after a check misattributed a question to the agent.
- We found and fixed a harness crash: requests over the length limit raised the error inside the MCP connection. The limit is now 800 characters and is checked first.

**Presentation review.** The revised slide deck includes a timed script, the actual recorded puzzle reply and both dated retailer outcomes. The revised evaluator also checks directly cited prices against their individual sources. Swapping the two saved puzzle prices now fails. All 19 eligible saved answers still pass. The app uses precise wording for age-range matches and preserves the retailer citation when an offer cannot be quoted.

**Runtime guardrails (Dec 2).** ShelfTalk now calls ProofAgent Nano over MCP at four checkpoints: user message, tool call, tool result and reply (`guardrails.py`, new `Guard In` / `Guard Out` graph nodes). Decisions are enforced in code, fail closed, and appear in the UI. With the offline stand-in, the scenario suite still scores 34 / 35 and the 18 contract tests pass.

**UI (Dec 2).** The Streamlit app is now a chat interface: voice, upload or text in one input, and each answer shows agent steps, guardrail decisions, product cards, a comparison table and sources.
