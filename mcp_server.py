"""The server publishes exactly two discovery-visible tools over stdio."""

from typing import Annotated
from pydantic import Field
from mcp.server.fastmcp import FastMCP
from catalog import search
from web_search import search_web
from settings import log_event

server = FastMCP("ShelfTalk")
Query = Annotated[str, Field(min_length=1, max_length=300)]


@server.tool(name="rag.search")
def rag_search(
    query: Query,
    budget: Annotated[float, Field(ge=0)] | None = None,
    inclusive: bool = False,
    brand: str | None = None,
    required: list[str] | None = None,
    cheapest: bool = False,
    limit: Annotated[int, Field(ge=1, le=5)] = 3,
    piece_min: Annotated[int, Field(ge=0)] | None = None,
    piece_max: Annotated[int, Field(ge=0)] | None = None,
    min_price: Annotated[float, Field(ge=0)] | None = None,
    exclude_brands: list[str] | None = None,
    exclude_terms: list[str] | None = None,
    child_age: Annotated[float, Field(ge=0, le=18)] | None = None,
) -> dict:
    """Search private 2020 Amazon documents with semantic + keyword ranking. Budget and min_price are USD. Required terms must appear in evidence; excluded brands or title words are removed. child_age (years) keeps products whose manufacturer age range is known and includes that age."""
    args = locals().copy()
    results = search(**args)
    result = {
        "status": "ok",
        "source": "Amazon Product Dataset 2020",
        "results": results,
    }
    log_event({"tool": "rag.search", "request": args, "response": result})
    return result


@server.tool(name="web.search")
def web_search(query: Query) -> dict:
    """Search approved public retail sources. Missing current price or stock is unknown."""
    result = search_web(query)
    log_event({"tool": "web.search", "request": {"query": query}, "response": result})
    return result


if __name__ == "__main__":
    server.run(transport="stdio")
