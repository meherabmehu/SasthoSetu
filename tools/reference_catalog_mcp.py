"""Allow an MCP client to look up approved public reference metadata."""

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from backend.app.ai.guidance_sources import guidance_source, search_guidance_catalog

server = MCPServer("SasthoSetu Reference Catalog")


@server.tool()
def search_medical_reference(query: str) -> dict:
    """Find published references using a topic in Bangla, Banglish or English."""
    query = query.strip()
    if not 2 <= len(query) <= 160:
        raise ToolError("Use a topic of 2 to 160 characters")
    return {"sources": search_guidance_catalog(query)}


@server.tool()
def get_source_provenance(source_id: str) -> dict:
    """Return the title, publisher, scope and URL for a catalog source ID."""
    source = guidance_source(source_id)
    if source is None:
        raise ToolError("Unknown source ID")
    return source


if __name__ == "__main__":
    server.run(transport="stdio")
