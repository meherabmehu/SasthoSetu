"""Verify release evidence and public references over MCP stdio."""

import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters


async def read_tool(module: str, tool_name: str, arguments: dict, expected_field: str) -> dict:
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", module],
        env={"PYTHONPATH": os.environ["PYTHONPATH"]} if "PYTHONPATH" in os.environ else {},
    )
    async with Client(server) as client:
        available = await client.list_tools()
        if tool_name not in {tool.name for tool in available.tools}:
            raise RuntimeError(f"{module} did not expose {tool_name}")
        result = await client.call_tool(tool_name, arguments)
        if not result.is_error:
            for entry in [result.structured_content, *(getattr(item, "text", None) for item in result.content)]:
                data = json.loads(entry) if isinstance(entry, str) else entry
                if isinstance(data, dict) and expected_field in data:
                    return data
        raise RuntimeError(f"{module}.{tool_name} did not return the expected data")


async def run() -> dict:
    provenance = await read_tool(
        "tools.data_catalog_mcp", "dataset_provenance", {"dataset_id": "synthetic-interview"}, "records",
    )
    evaluation = await read_tool("tools.evaluation_mcp", "interview_regression_summary", {}, "cases")
    capabilities = await read_tool("tools.fhir_capability_mcp", "deployed_fhir_capabilities", {}, "fhir_version")
    references = await read_tool(
        "tools.reference_catalog_mcp", "search_medical_reference", {"query": "ডেঙ্গু"}, "sources",
    )
    if not references["sources"]:
        raise RuntimeError("The approved reference catalog returned no dengue sources")
    source_id = references["sources"][0]["id"]
    source = await read_tool(
        "tools.reference_catalog_mcp", "get_source_provenance", {"source_id": source_id}, "url",
    )
    if source != references["sources"][0] or not source["url"].startswith("https://www.who.int/"):
        raise RuntimeError("Dengue reference search and provenance must return the same WHO source")
    if evaluation["cases"] != provenance["records"] or evaluation["passed"] != evaluation["cases"]:
        raise RuntimeError("Synthetic evaluation does not match the catalog or contains a failure")
    if capabilities["fhir_version"] != "4.0.1" or not capabilities["resource_types"]:
        raise RuntimeError("The deployed FHIR R4 endpoint did not advertise resource types")
    return {
        "transport": "stdio",
        "servers_called": ["SasthoSetu Data Catalog", "SasthoSetu Evaluation Evidence",
                           "SasthoSetu FHIR Interoperability", "SasthoSetu Reference Catalog"],
        "passed_synthetic_cases": evaluation["passed"],
        "synthetic_scope": evaluation["scope"],
        "fhir": capabilities,
        "reference_source": source_id,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
