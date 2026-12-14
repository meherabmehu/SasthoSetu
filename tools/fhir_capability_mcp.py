"""Expose the deployed product's public FHIR conformance metadata via MCP."""

import json
from urllib.error import URLError
from urllib.request import urlopen

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

METADATA_URL = "https://sasthosetu.onrender.com/api/v1/fhir/metadata"
server = MCPServer("SasthoSetu FHIR Interoperability")


@server.tool()
def deployed_fhir_capabilities() -> dict:
    """Check the live public CapabilityStatement and list supported resource types."""
    try:
        with urlopen(METADATA_URL, timeout=12) as response:
            document = json.load(response)
    except (URLError, TimeoutError, ValueError) as exc:
        raise ToolError("The public FHIR metadata endpoint is unavailable.") from exc
    if not isinstance(document, dict) or document.get("resourceType") != "CapabilityStatement":
        raise ToolError("The public FHIR endpoint did not return a CapabilityStatement.")
    return {
        "source_url": METADATA_URL,
        "resource_type": document["resourceType"],
        "fhir_version": document.get("fhirVersion"),
        "resource_types": sorted({
            resource["type"]
            for block in document.get("rest", [])
            for resource in block.get("resource", [])
        }),
    }


if __name__ == "__main__":
    server.run(transport="stdio")
