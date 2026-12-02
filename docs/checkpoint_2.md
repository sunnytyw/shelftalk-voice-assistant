# Checkpoint 2 · Design and evaluation plan

The assistant should let a shopper hear a short answer and inspect precisely which catalog row supports it. A user asking what an item costs today should see both the historical value and the retailer evidence.

![Graph of the routing and tool decisions](architecture.png)

The router extracts hard constraints and flags vague or unsafe questions. The planner requests private retrieval first. The retriever adds web search for a current-price or availability request with a private candidate. The critic withholds any current price it cannot bind to a matching product and labels absent data. TTS reads the checked reply.

## UI wireframe

| View | First element | User action | Result |
|---|---|---|---|
| Ask | Microphone, upload or text | Submit a request | Transcript and timestamps, recommendation and spoken reply |
| Product comparison | Product rows | Inspect a private record or open a retailer source | Price basis, listed attributes, source IDs and URLs |
| Agent execution | Collapsed steps | Expand | Node timing, tool arguments, evidence and decisions |
| Evaluation | Scorecard and saved runs | Select a recorded example | Grader checks, failures, input and output audio when recorded |

## Planned tests

1. Label target ASINs for single-product requests and allowable sets for comparisons. Include a similar product as a hard negative.
2. Test exact budget boundaries. Under a price should exclude the exact value. Up to that price should include it.
3. Check discovery and the actual call sequence in each run. Add controlled current-price conflicts, sold-out status, missing prices and a different bundle.
4. Save the intended wording for each voice test before inference. Compare recognized words and the parsed dollar amount. Measure final WAV duration directly.
5. Run ProofAgent against the developed agent. Keep model-judged and deterministic scores separate, preserve unsettled checks and inspect actual failures by graph node.

The full test configuration is in `evaluation/`. The MCP contract and generated schemas are in this directory.
