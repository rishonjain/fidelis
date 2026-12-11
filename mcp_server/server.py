"""MCP server: read-only tools over prepared cases, for use from Claude or other MCP clients.

Run (stdio): python -m mcp_server.server
Nothing here changes a case or makes a decision.
"""
from mcp.server.fastmcp import FastMCP

from api import db
from pipeline import llm

mcp = FastMCP("loan-file-prep")


def _case(c, case_id):
    case = c.execute("SELECT * FROM cases WHERE id = %s", (case_id,)).fetchone()
    if not case or not case["result"]:
        raise ValueError(f"Case {case_id} not found or not processed yet")
    return case


@mcp.tool()
def list_cases(status: str = "ready") -> list[dict]:
    """List recent cases with a given status (queued, processing, ready, failed, decided)."""
    with db.connect() as c:
        return c.execute("SELECT id, applicant_name, status, decision, updated_at::text FROM cases "
                         "WHERE status = %s ORDER BY id DESC LIMIT 50", (status,)).fetchall()


@mcp.tool()
def get_case_summary(case_id: int) -> str:
    """The prepared credit memo (markdown) for a case. Numbers cite their source pages in the app."""
    with db.connect() as c:
        case = _case(c, case_id)
    return llm.mask_pii(case["result"]["memo"]["markdown"])


@mcp.tool()
def recompute_foir(case_id: int, proposed_emi: float) -> dict:
    """What-if: FOIR for a different proposed EMI. Does not save anything."""
    with db.connect() as c:
        m = _case(c, case_id)["result"]["metrics"]
    income, obligations = m["monthly_income"]["value"], m["obligations"]["value"]
    if not income:
        return {"foir": None, "note": "No monthly income found"}
    return {"monthly_income": income, "obligations": obligations, "proposed_emi": proposed_emi,
            "foir": round((obligations + proposed_emi) / income, 4)}


@mcp.tool()
def check_policy(case_id: int) -> list[dict]:
    """Policy checks for a case: pass, fail or review, with the limit used."""
    with db.connect() as c:
        return [{k: v for k, v in ch.items() if k != "quote"} for ch in _case(c, case_id)["result"]["checks"]]


@mcp.tool()
def list_red_flags(case_id: int) -> list[dict]:
    """Red flags found in the case documents, most severe first."""
    order = {"high": 0, "medium": 1, "low": 2}
    with db.connect() as c:
        flags = _case(c, case_id)["result"]["flags"]
    return sorted(({"severity": f["severity"], "message": llm.mask_pii(f["message"])} for f in flags),
                  key=lambda f: order[f["severity"]])


if __name__ == "__main__":
    mcp.run()
