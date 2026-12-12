"""parse_map, rank_steps and draft_agent_spec on the fictional invoice sample (ISC-5 to ISC-16)."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest

from process_mcp.parse import parse_map, to_minutes, to_volume_per_month
from process_mcp.rank import rank_steps
from process_mcp.spec import draft_agent_spec

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
MMD = (SAMPLES / "invoice-approval.mmd").read_text()
TABLE = (SAMPLES / "invoice-approval.md").read_text()


@pytest.fixture(scope="module")
def mmd():
    return parse_map(MMD)


@pytest.fixture(scope="module")
def table():
    return parse_map(TABLE)


def test_units():
    assert to_minutes("6m") == 6
    assert to_minutes("4h") == 240
    assert to_minutes("1d") == 480
    assert to_minutes("") is None
    assert to_volume_per_month("900/mo") == 900
    assert to_volume_per_month("10/day") == 210
    assert to_volume_per_month("50/wk") == pytest.approx(216.5)


# ISC-5
def test_mermaid_nodes_and_owners(mmd):
    assert len(mmd.steps) == 13
    assert Counter(s.kind for s in mmd.steps) == {"task": 10, "decision": 1, "start": 1, "end": 1}
    who = {s.id: s.who for s in mmd.steps}
    assert who["S1"] == "Vendor"
    assert all(who[i] == "AP Clerk" for i in ("S2", "S3", "D1", "S4", "S6", "S9", "S11"))
    assert who["S5"] == "Buyer"
    assert who["S7"] == "Department Manager"
    assert who["S8"] == "Controller"
    assert who["S10"] == who["E1"] == "AP Manager"
    assert mmd.warnings == []


# ISC-6
def test_mermaid_facts_are_typed(mmd):
    s2, s8 = mmd.step("S2"), mmd.step("S8")
    assert (s2.work_min, s2.wait_min, s2.volume_per_month, s2.rules, s2.judgment) == (6, 480, 900, "high", False)
    assert s2.inputs == ["invoice PDF"] and s2.outputs == ["ERP invoice draft"] and s2.systems == ["shared inbox", "ERP"]
    assert (s8.work_min, s8.wait_min, s8.volume_per_month, s8.rules, s8.judgment) == (10, 1440, 140, "low", True)
    assert s8.inputs == ["approval request", "budget report"] and s8.systems == ["email", "spreadsheet"]


# ISC-7
def test_handoffs(mmd):
    edges = {(e.from_, e.to): e for e in mmd.edges}
    assert edges[("S4", "S5")].handoff is True
    assert edges[("S2", "S3")].handoff is False
    assert edges[("D1", "S6")].label == "yes"
    assert edges[("S6", "S8")].label == "over 5k"


# ISC-8
def test_mermaid_and_table_agree(mmd, table):
    a = sorted((s.model_dump() for s in mmd.steps), key=lambda s: s["id"])
    b = sorted((s.model_dump() for s in table.steps), key=lambda s: s["id"])
    assert a == b
    key = lambda e: (e["from"], e["to"])  # noqa: E731
    assert sorted((e.model_dump(by_alias=True) for e in mmd.edges), key=key) == sorted((e.model_dump(by_alias=True) for e in table.edges), key=key)
    assert table.warnings == []


# ISC-9
def test_missing_facts_are_null_with_warnings():
    stripped = "\n".join(ln for ln in MMD.splitlines() if not ln.startswith("%% @"))
    m = parse_map(stripped)
    s2 = m.step("S2")
    assert s2.work_min is None and s2.wait_min is None and s2.volume_per_month is None and s2.rules is None and s2.judgment is None
    assert any(w.startswith("S2: work time is unknown") for w in m.warnings)
    assert any(w.startswith("S2: volume is unknown") for w in m.warnings)
    r = rank_steps(m)
    assert r.provisional is True


def test_bad_maps_raise():
    with pytest.raises(ValueError):
        parse_map("")
    with pytest.raises(ValueError):
        parse_map("no table here")


# ISC-10
def test_s2_s3_in_top_three(mmd):
    top3 = [s.id for s in rank_steps(mmd).steps[:3]]
    assert "S2" in top3 and "S3" in top3


# ISC-11
def test_judgment_steps_are_assist(mmd):
    by = {s.id: s for s in rank_steps(mmd).steps}
    for sid in ("S5", "S7", "S8", "S10"):
        assert by[sid].human_in_loop is True and by[sid].mode == "assist"
    for sid in ("S2", "S3", "S9", "S11"):
        assert by[sid].mode == "automate"


# ISC-12
def test_totals_add_up(mmd):
    r = rank_steps(mmd)
    assert sum(s.wait_hours_per_month for s in r.steps) == pytest.approx(r.total_wait_hours_per_month)
    assert sum(s.work_hours_per_month for s in r.steps) == pytest.approx(r.total_work_hours_per_month)
    assert r.total_work_hours_per_month == pytest.approx(468.33, abs=0.01)
    assert r.provisional is False


# ISC-13
def test_weights_and_determinism(mmd):
    assert rank_steps(mmd).model_dump() == rank_steps(mmd).model_dump()
    rules_only = rank_steps(mmd, {"wait": 0, "work": 0, "rules": 1})
    assert all(s.score == 100 for s in rules_only.steps if s.rules == "high")
    with pytest.raises(ValueError):
        rank_steps(mmd, {"speed": 1})


# ISC-14
@pytest.mark.parametrize("sid", ["S2", "S7"])
def test_spec_fields_filled(mmd, sid):
    spec = draft_agent_spec(mmd, sid)
    for field in ("goal", "trigger", "inputs", "tools", "human_approval_points", "success_measure", "risks"):
        assert getattr(spec, field), field


# ISC-15
def test_judgment_spec_has_approval(mmd):
    spec = draft_agent_spec(mmd, "S7")
    assert spec.mode == "assist"
    assert any("approves" in a for a in spec.human_approval_points)


def test_s2_spec_keeps_expensive_approvals_with_people(mmd):
    spec = draft_agent_spec(mmd, "S2")
    assert any("Controller keeps" in a for a in spec.human_approval_points)
    assert "1d to 1h" in spec.success_measure
    assert "90 hours a month" in spec.success_measure


# ISC-16
def test_spec_needs_no_api_key(mmd, monkeypatch):
    for k in list(__import__("os").environ):
        if re.search(r"KEY|TOKEN|SECRET", k):
            monkeypatch.delenv(k, raising=False)
    assert draft_agent_spec(mmd, "S3").markdown.startswith("# ")


def test_spec_rejects_non_task(mmd):
    with pytest.raises(ValueError):
        draft_agent_spec(mmd, "D1")
