# MCP server

ShelfTalk starts one official Python SDK server over stdio. The client initializes the connection and calls `tools/list` before the graph uses a tool. The discovered schemas are in `tool_schemas.json`. To regenerate them, run `python scripts/discover.py` from the project root.

| Tool | Request | Response and authority |
|---|---|---|
| `rag.search` | Product query, optional budget and minimum price, inclusive boundary, brand, brands or title words to exclude, minimum/maximum puzzle pieces, required attributes, sort and limit (1–5) | Source label plus ranked local rows. Every row carries the original record ID and ASIN. The price belongs to the 2020 snapshot. |
| `web.search` | Public product query (1–300 characters) | Status, UTC retrieval time, provider, cache flag, and URL-bearing search results. Price, stock, and currency can be unknown. |

## Search providers

The default retailer provider calls the Aurora US storefront's Shopify Predictive Search API. It verifies single-variant products through the Shopify product API and confirms USD currency before quoting a price. This provider only covers Aurora's store. The Brave provider searches across the configured domain list and requires a search key. General snippets supply links. A bare dollar amount in a snippet is insufficient to establish a current price.

Our first recorded live comparison used a paired web-search host. For the final version, `scripts/capture_live.py` repeats the same question through the automated retailer provider and saves `evidence/live_run_retailer.json`. The running MCP server emitted a query containing the public product title. The host searched the web and read the manufacturer's product page, then returned the normalized results to the waiting server. User transcripts, budgets and private records were kept out of that external search. The captured run and citations are in `evidence/live_run.json`. The search index reported that it had crawled the manufacturer page the previous week. Retrieval time and merchant update time are distinct.

The paired adapter also makes fault tests possible with the real stdio server. Set `WEB_PROVIDER=paired` and `SHELF_SEARCH_INBOX` to a fresh local directory. The host reads a UUID-named `.request.json` and atomically publishes the corresponding `.response.json` with a `results` array. A timeout produces an unavailable status. Controlled fault results are labeled separately in the scenario traces. Use `WEB_PROVIDER=retailer` or `brave` for unattended use.

## Several products in one request

A live request checks up to three close private candidates, with one `web.search` call each. A single named product gets one call, and a request for two products gets two. Each verified offer gets its own citation (W1, W2…). With the 180-second cache and 8 uncached calls per minute, a three-product check stays well inside the limit.

## Limits and audit

The SQLite cache lasts 180 seconds. The same database enforces eight uncached search requests per rolling minute across server processes that share a run directory. A transaction serializes admission. Cache hits reuse their original timestamp. Network errors and missing keys return an explicit status. Tool requests and normalized responses use local JSONL logs. Authentication headers never enter these logs. Only HTTPS results with an approved hostname can be displayed. The client treats returned text as evidence and renders product facts from verified fields.

## Provider documentation

- [Shopify Predictive Search](https://shopify.dev/docs/api/ajax/reference/predictive-search)
- [Shopify Product API](https://shopify.dev/docs/api/ajax/reference/product)
- [Brave Web Search API](https://api-dashboard.search.brave.com/app/documentation/web-search/get-started)
- [Official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
