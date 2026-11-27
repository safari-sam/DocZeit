"""Read-only catalogue MCP. Never provide patient records or document text to tools."""
import os
from mcp.server.fastmcp import FastMCP
from pydantic import Field
from typing import Annotated
from clinical_terminology import search_icd10gm as search,get_icd10gm as get,validate_icd10gm as valid,lookup_atc as atc,validate_atc as valid_atc,catalogue_info as info

mcp=FastMCP('Clinical terminology',host=os.getenv('MCP_HOST','0.0.0.0'),port=int(os.getenv('MCP_PORT','8100')),stateless_http=True,json_response=True)
@mcp.tool()
def search_icd10gm(text:Annotated[str,Field(max_length=500)],limit:Annotated[int,Field(ge=1,le=10)]=5)->list[dict]:
    """Search ICD-10-GM by diagnosis wording only. Never send patient details."""
    return search(text,limit)
@mcp.tool()
def get_icd10gm(code:Annotated[str,Field(max_length=20)])->dict:
    """Read one catalogue entry."""
    return get(code) or {}
@mcp.tool()
def validate_icd10gm(code:Annotated[str,Field(max_length=20)])->dict:
    """Check that a code is a terminal ICD-10-GM entry."""
    return {'valid':valid(code),**info()['icd10gm']}
@mcp.tool()
def lookup_atc(substance_or_brand:Annotated[str,Field(max_length=200)])->list[dict]:
    """Exact known substance/brand lookup only; no inferred medication coding."""
    return atc(substance_or_brand)
@mcp.tool()
def validate_atc(code:Annotated[str,Field(max_length=20)])->dict:
    """Check the installed ATC mapping."""
    return {'valid':valid_atc(code),**info()['atc']}
@mcp.tool()
def catalogue_info()->dict:
    """Return catalogue versions and demo-subset indicators."""
    return info()

if __name__=='__main__':mcp.run(transport='streamable-http')
