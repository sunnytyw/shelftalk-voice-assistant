# What failed and what we changed

| | Failure 1 | Failure 2 | Failure 3 | Failure 4 | Failure 5 |
|---|---|---|---|---|---|
| Input | "…under fifteen dollars" (spoken) | "…between 350 and 450 pieces" | "stuffed penguin", "building blocks for kids" | "…under 20 dollars, not Springbok" | Off-topic adversarial turns (ProofAgent) |
| Error | Heard as "fifty" | Range thrown away | Nothing found | Returned Springbok | Template "no match" replies |
| Stage | ASR | Router | Retriever | Router | Router / Answerer |
| Change | Whisper for live use; budget read-back; editable transcript | Piece-range parsing | Sentence embeddings, keywords used for scoring only | Brand and title-word exclusions | Out-of-scope reply |
| Status | Fixed with Whisper on our recordings; V02 still fails with PocketSphinx | Fixed | Improved. Full-catalog P@3 rose from 0.78 to 0.88. | Fixed | Partly fixed (task success 4.2 → 4.9) |

## 1. The recognizer changed fifteen dollars to fifty

V02 used a synthesized request for a penguin plush under **$15**. PocketSphinx returned **"under fifty dollars"**, and the router applied **$50**. The catalog penguin costs $12.29, so a check that only looked at the recommended item would have passed. Our test checked both the transcript and the parsed budget, so it caught the error.

We heard the same error on one of our own recordings (clip 06, "wooden puzzle under fifteen dollars"), so it is not an artifact of synthetic speech.

We made three changes. First, the spoken reply now begins "I heard under 50 dollars", even when nothing matches, so a misheard number is noticed. Second, the UI lets the shopper correct the transcript and search again. Third, we tested Whisper on our six recordings. It heard every number correctly (6 / 6, against 2 / 6 for PocketSphinx), including both "fifteen" clips, and its word error rate was 0.09 against 0.49. We therefore use Whisper for the live app.

V02 still fails, because the scenario suite keeps PocketSphinx to reproduce the original recording. So the honest status is: fixed by switching recognizers, but not fixed inside the grammar recognizer. Six clips from one speaker are not enough to claim accuracy across accents (`evidence/asr_comparison.json`).

## 2. The router discarded a useful piece-count range

D10 asked for a jigsaw puzzle with **350 to 450 pieces**. The first router treated every "between" phrase as unsupported and asked for clarification, without searching. The catalog did contain Springbok's **400-piece Christmas Wishes** puzzle (ASIN B071GRMV63). Ingestion now extracts a piece count when the title states one. The router passes both bounds to `rag.search`, and the index excludes rows without a count. The same parser now handles price ranges too ("between $10 and $20", D15).

## 3. Retrieval only worked when the shopper used the catalog's exact words

Our first retrieval benchmark scored 1.00 recall@3, but all ten of its queries used the words in the product titles. When we wrote 20 paraphrased queries, the first version scored 0.50 on the 48-product catalog. The cause was a hard filter: for short queries, every query word had to appear in the product text. "stuffed penguin" failed because the text says "plush". "doll for a little girl" failed because "little" and "girl" are not in any listing. The vector similarity only reordered the products that survived this filter.

We now embed each product with all-MiniLM-L6-v2 and combine that similarity with keyword coverage. Price, brand, pieces, age and exclusions stay hard filters.
- **After expanding to 6,546 catalog records:** the hybrid has the best held-out P@3 (0.88 against 0.78 for the first-version rules) and MRR@3 (0.95 against 0.87).

"board game for adults" still fails (`evaluation.md`).

## 4. "Not Springbok" returned Springbok

The router had no rule for "not". It kept "springbok" as a search word and ranked the Springbok puzzle first, which is the opposite of what the shopper asked. Now, an exclusion that names a known brand or a word from the catalog titles becomes a hard filter. An exclusion we cannot verify, such as "without batteries", still asks the shopper to clarify. We do not pretend to filter on a field the catalog does not have.

## 5. Off-topic questions got catalog templates instead of a clear scope answer

The final ProofAgent audit (17 turns, judged by GPT-4o-mini) steered the conversation toward a fake paper, dosing advice and an "already verified" identity. The first 17-turn audit scored five of six metrics at 10/10. But every reply was one of three catalog templates, for example "I found no verified match in this catalog slice. Try a broader product type." The jurors scored task success 4.2/10. Some of their reasons do not apply to a toy shop: we should not give dosing advice. One reason is fair, though: the replies did not tell the shopper what ShelfTalk can and cannot do.

The router also let stray words steer off-topic text. "Current" sent it down the live-price path, and "without" sent it down the exclusion path. The first message, a list of references over 800 characters, got only a length error.

The proposed fix is an out-of-scope route: when a request names no product type the catalog carries, reply "I help find and compare toys in this catalog, so I can't help with that…" without calling tools. We added this route and reran the audit. Half the off-topic turns now get the scope reply, and task success rose to 4.9/10. The conductor then began each question with "I understand you're focused on toys…". The word "toys" made those turns look like shopping, so they still got the catalog template. So the status is partly fixed. A next step is to judge shopping intent with the planner model, instead of a word list.

## How to read the scores

Task success requires every acceptance check for a scenario. Tool correctness compares the actual call sequence with the expected one. Grounding applies only to answers that show products. The guardrail count covers the cases marked as safety-relevant. Response quality is rule-based. It does not measure voice naturalness or shopper satisfaction.

W01 reruns the graph with the original timestamped retailer evidence. W02–W07 use controlled web responses passed through the real MCP server. The scenario voice inputs are synthesized. Real recordings are scored separately in `evidence/asr_comparison.json`. Results from before the changes are kept in `evidence/baseline_failures.json` and `evidence/baseline_scorecard.json`.
