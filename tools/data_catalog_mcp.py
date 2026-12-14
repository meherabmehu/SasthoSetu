"""Read-only release catalog tools for an MCP host running locally."""

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from backend.app.modules.docs.data_catalog import data_catalog

server = MCPServer("SasthoSetu Data Catalog")


@server.tool()
def list_datasets() -> list[dict]:
    """List approved dataset provenance and usage limits."""
    return list(data_catalog())


@server.tool()
def dataset_provenance(dataset_id: str) -> dict:
    """Retrieve provenance for an ID returned by list_datasets."""
    for entry in data_catalog():
        if entry["id"] == dataset_id:
            return entry
    raise ToolError("Unknown dataset ID")


if __name__ == "__main__":
    server.run(transport="stdio")
