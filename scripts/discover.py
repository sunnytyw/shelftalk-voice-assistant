import asyncio, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mcp_client import connect
from settings import ROOT, save_json


async def main():
    async with connect() as (_, schemas):
        save_json(ROOT / "docs/tool_schemas.json", schemas)
        print(", ".join(schemas))


if __name__ == "__main__":
    asyncio.run(main())
