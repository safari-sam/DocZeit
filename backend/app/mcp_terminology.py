"""KIS-side MCP client. No direct catalogue import and no patient context on the wire."""
import asyncio,json,os
from contextlib import asynccontextmanager
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

@asynccontextmanager
async def connection():
    async with asyncio.timeout(30):
        async with streamablehttp_client(os.getenv('TERMINOLOGY_MCP_URL','http://terminology-mcp:8100/mcp')) as (read,write,_):
            async with ClientSession(read,write) as session:
                await session.initialize()
                yield session

async def call(session,name,arguments):
    result=await session.call_tool(name,arguments)
    if result.isError:raise ValueError('Terminology MCP tool failed')
    structured=getattr(result,'structuredContent',None)
    if structured is not None:return structured.get('result',structured) if isinstance(structured,dict) else structured
    blocks=[json.loads(c.text) for c in result.content if getattr(c,'type',None)=='text']
    return blocks[0] if len(blocks)==1 else blocks

async def _batch(calls):
    async with connection() as session:return [await call(session,name,args) for name,args in calls]

def batch(calls):return asyncio.run(_batch(calls))
