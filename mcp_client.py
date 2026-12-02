import json, os, sys
from contextlib import asynccontextmanager
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from settings import ROOT


@asynccontextmanager
async def connect():
    names = (
        "WEB_PROVIDER",
        "WEB_DOMAINS",
        "BRAVE_SEARCH_API_KEY",
        "SHELF_SEARCH_INBOX",
        "SHELF_SEARCH_TIMEOUT",
        "SHELF_RUN_DIR",
        "EMBED_BACKEND",
        "EMBED_MODEL_DIR",
        "EMBED_THREADS",
        "HF_HOME",
        "HF_HUB_OFFLINE",
        "PATH",
        "HOME",
        "SYSTEMROOT",
        "TEMP",
        "TMPDIR",
        "PYTHONPATH",
    )
    env = {k: os.environ[k] for k in names if k in os.environ}
    params = StdioServerParameters(
        command=sys.executable, args=[str(ROOT / "mcp_server.py")], env=env
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            schemas = {t.name: t.inputSchema for t in tools}
            if set(schemas) != {"rag.search", "web.search"}:
                raise ValueError("Unexpected MCP discovery response")
            yield session, schemas


async def invoke(session, name, args):
    reply = await session.call_tool(name, args)
    if reply.isError:
        return {"status": "tool_error", "results": []}
    data = reply.structuredContent or json.loads(reply.content[0].text)
    return data.get("result", data)
