"""export_map round trips, input limits, and the MCP resources and prompts."""

from __future__ import annotations

from pathlib import Path

import anyio
import pytest

from process_mcp.export import export_map, fmt_minutes
from process_mcp.parse import MAX_SOURCE_CHARS, MapParseError, parse_map
from process_mcp.rank import rank_steps

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
MMD = (SAMPLES / "invoice-approval.mmd").read_text()


def _same(a, b):
    sa = [s.model_dump() for s in a.steps]
    sb = [s.model_dump() for s in b.steps]
    ea = sorted((e.from_, e.to, e.label or "", e.handoff) for e in a.edges)
    eb = sorted((e.from_, e.to, e.label or "", e.handoff) for e in b.edges)
    return sa == sb and ea == eb


def test_minutes_format():
    assert [fmt_minutes(x) for x in (None, 6, 120, 480, 2400, 90)] == ["", "6m", "2h", "1d", "5d", "90m"]


@pytest.mark.parametrize("fmt", ["mermaid", "table"])
def test_export_round_trip(fmt):
    original = parse_map(MMD)
    text = export_map(original, fmt)
    back = parse_map(text)
    assert _same(original, back)
    assert not back.warnings
    assert rank_steps(back).steps[0].id == rank_steps(original).steps[0].id


def test_export_of_reviewed_revision():
    from process_mcp import scenario
    from process_mcp import service as svc
    from process_mcp.store import MemoryStore

    svc.use_store(MemoryStore())
    run = scenario.play()
    out = svc.op_export(map_id=run["map_id"], format="mermaid")
    back = parse_map(out["text"])
    assert back.step("S2").volume_per_month == 600


def test_limits():
    with pytest.raises(MapParseError):
        parse_map("flowchart LR\n" + "%%" * MAX_SOURCE_CHARS)
    lines = ["| ID | Step | Next |", "|---|---|---|"] + [f"| S{i} | step {i} | S{i + 1} |" for i in range(600)]
    with pytest.raises(MapParseError, match="limit"):
        parse_map("\n".join(lines))


def test_resources_and_prompts():
    from process_mcp.server import mcp

    async def run():
        uris = {str(r.uri) for r in await mcp.list_resources()}
        assert "process-map://samples/invoice-approval.mmd" in uris
        body = await mcp.read_resource("process-map://samples/invoice-approval.mmd")
        assert "flowchart LR" in list(body)[0].content
        names = {p.name for p in await mcp.list_prompts()}
        assert names == {"map_interview", "review_call", "automation_brief"}
        p = await mcp.get_prompt("review_call", {"map_id": "m1", "role": "AP Clerk"})
        assert "confirmed=true only after a clear yes" in p.messages[0].content.text

    anyio.run(run)
