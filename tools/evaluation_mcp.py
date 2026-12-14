"""Expose the checked-in synthetic interview evaluation over local MCP."""

import json

from mcp.server import MCPServer

from backend.app.modules.docs.data_catalog import ROOT

server = MCPServer("SasthoSetu Evaluation Evidence")


@server.tool()
def interview_regression_summary() -> dict:
    """Read aggregate synthetic regression results and their evaluation scope."""
    report_path = ROOT / "backend/app/modules/docs/interview_evaluation.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    return {field: report[field] for field in ("scope", "cases", "passed", "groups")}


if __name__ == "__main__":
    server.run(transport="stdio")
