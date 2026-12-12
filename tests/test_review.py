"""Interviews, reviews and revisions (ISC-25 to ISC-27), with the fictional manager and clerk."""

from __future__ import annotations

import json

import pytest

from process_mcp import scenario
from process_mcp import service as svc
from process_mcp.review import ReviewError
from process_mcp.store import FileStore, MemoryStore


@pytest.fixture(autouse=True)
def memory_store():
    svc.use_store(MemoryStore())
    yield


def test_manager_draft_is_provisional():
    out = scenario.play(stop_after=1)
    snap = svc.op_get_map(out["map_id"])
    assert snap["revision"] == 1
    claims = snap["sources"]["S2.volume_per_month"]
    assert claims[0]["role"] == "AP Manager" and claims[0]["status"] == "provisional"
    rank = svc.op_rank(map_id=out["map_id"])
    s2 = next(s for s in rank["steps"] if s["id"] == "S2")
    assert s2["work_hours_per_month"] == 90
    assert rank["provisional"] is True


# ISC-26
def test_clerk_review_changes_scope_from_90_to_60_hours():
    out = scenario.play()
    mid = out["map_id"]
    assert out["reviewed_revision"] == 2
    assert "changes from 900 to 600" in out["readback"]
    s2_hours = lambda rev: next(s for s in svc.op_rank(map_id=mid, revision=rev)["steps"] if s["id"] == "S2")["work_hours_per_month"]
    assert s2_hours(1) == 90 and s2_hours(2) == 60

    m2 = svc.op_get_map(mid, 2)
    edges = {(e["from"], e["to"]): e for e in m2["map"]["edges"]}
    assert edges[("S1", "S3")]["volume_per_month"] == 300  # the feed goes straight to matching
    assert edges[("S1", "S2")]["volume_per_month"] == 600

    spec = svc.op_spec("S2", map_id=mid)
    assert spec["revision"] == 2
    assert "600 cases a month reach this step" in spec["scope"]
    assert "300 a month go from" in spec["scope"]
    assert "60 hours a month" in spec["scope"]
    assert any("Controller keeps" in a for a in spec["human_approval_points"])

    open_q = svc.op_get_map(mid)["open_questions"]
    assert [q["owner"] for q in open_q] == ["Buyer"]  # buyer turnaround is still unknown

    # Both accounts stay readable, with their sources.
    claims = m2["sources"]["S2.volume_per_month"]
    assert [(c["role"], c["status"], c["value"]) for c in claims] == [("AP Manager", "superseded", 900), ("AP Clerk", "confirmed", 600)]
    cmp = svc.op_compare(mid, 1, 2)
    assert any(c["kind"] == "edge_added" for c in cmp["changes"])
    assert cmp["work_hours_per_month"]["before"] - cmp["work_hours_per_month"]["after"] == pytest.approx(30)


# ISC-25
def test_correction_waits_for_readback_and_dispute_is_not_confirmation():
    out = scenario.play(stop_after=1)
    mid = out["map_id"]
    clerk = svc.op_start_session(mid, "AP Clerk", "review", "meeting")
    with pytest.raises(ReviewError):  # no consent yet
        svc.op_propose(mid, clerk["id"], 1, scenario.CLERK_CORRECTION, "k1")
    svc.op_consent(mid, clerk["id"], True)
    prop = svc.op_propose(mid, clerk["id"], 1, scenario.CLERK_CORRECTION, "k1")
    assert prop["status"] == "pending"
    assert svc.op_get_map(mid)["revision"] == 1  # nothing applied yet
    disputed = svc.op_confirm(mid, clerk["id"], prop["id"], False, note="Not sure about the split", owner="AP Manager")
    assert disputed["status"] == "disputed" and disputed["owner"] == "AP Manager"
    snap = svc.op_get_map(mid)
    assert snap["revision"] == 1
    assert [c["status"] for c in snap["corrections"]] == ["disputed"]
    # The reviewer can still confirm after hearing the readback again.
    done = svc.op_confirm(mid, clerk["id"], prop["id"], True)
    assert done["status"] == "confirmed" and done["result_revision"] == 2


def test_declined_session_changes_nothing():
    out = scenario.play(stop_after=1)
    mid = out["map_id"]
    clerk = svc.op_start_session(mid, "AP Clerk", "review", "phone")
    svc.op_consent(mid, clerk["id"], False)
    with pytest.raises(ReviewError):
        svc.op_propose(mid, clerk["id"], 1, scenario.CLERK_CORRECTION, "k1")
    assert svc.op_get_map(mid)["revision"] == 1


# ISC-27
def test_replayed_callback_makes_one_change():
    out = scenario.play(stop_after=1)
    mid = out["map_id"]
    clerk = svc.op_start_session(mid, "AP Clerk", "review")
    svc.op_consent(mid, clerk["id"], True)
    a = svc.op_propose(mid, clerk["id"], 1, scenario.CLERK_CORRECTION, "same-key")
    b = svc.op_propose(mid, clerk["id"], 1, scenario.CLERK_CORRECTION, "same-key")
    assert a["id"] == b["id"] and b["duplicate"] is True
    svc.op_confirm(mid, clerk["id"], a["id"], True)
    again = svc.op_confirm(mid, clerk["id"], a["id"], True)
    assert again["duplicate"] is True
    snap = svc.op_get_map(mid)
    assert snap["revision"] == 2 and len(snap["history"]) == 3


def test_stale_review_cannot_overwrite_newer_revision():
    out = scenario.play(stop_after=1)
    mid = out["map_id"]
    first = svc.op_start_session(mid, "AP Clerk", "review")
    second = svc.op_start_session(mid, "AP Clerk", "review")
    for s in (first, second):
        svc.op_consent(mid, s["id"], True)
    newer = svc.op_propose(mid, first["id"], 1, [{"op": "set_fact", "step_id": "S2", "field": "volume_per_month", "value": 660}], "nov")
    older = svc.op_propose(mid, second["id"], 1, [{"op": "set_fact", "step_id": "S2", "field": "volume_per_month", "value": 600}], "typ")
    svc.op_confirm(mid, first["id"], newer["id"], True)
    stale = svc.op_confirm(mid, second["id"], older["id"], True)
    assert stale["status"] == "stale"
    assert svc.op_get_map(mid)["map"]["steps"][1]["volume_per_month"] == 660


def test_reviewer_of_another_map_is_refused():
    a = scenario.play(stop_after=1)
    b = scenario.play(stop_after=1)
    reviewer_b = svc.op_start_session(b["map_id"], "AP Clerk", "review")
    with pytest.raises(ReviewError):
        svc.op_consent(a["map_id"], reviewer_b["id"], True)
    with pytest.raises(ReviewError):
        svc.op_propose(a["map_id"], reviewer_b["id"], 1, scenario.CLERK_CORRECTION, "x")


def test_reviewer_scope_is_enforced():
    out = scenario.play(stop_after=1)
    mid = out["map_id"]
    clerk = svc.op_start_session(mid, "AP Clerk", "review", scope=["S2"])
    svc.op_consent(mid, clerk["id"], True)
    with pytest.raises(ReviewError):
        svc.op_propose(mid, clerk["id"], 1, [{"op": "set_fact", "step_id": "S8", "field": "who", "value": "CFO"}], "x")


def test_no_phone_numbers_or_links_in_maps():
    out = scenario.play()
    blob = json.dumps(svc.op_get_map(out["map_id"]))
    assert "+1" not in blob and "zoom.us" not in blob and "meet.google" not in blob


def test_file_store_round_trip(tmp_path):
    svc.use_store(FileStore(tmp_path))
    out = scenario.play()
    assert (tmp_path / f"{out['map_id']}.json").exists()
    assert svc.op_get_map(out["map_id"])["revision"] == 2


def test_import_map_file():
    from pathlib import Path

    src = (Path(__file__).resolve().parent.parent / "samples" / "invoice-approval.mmd").read_text()
    snap = svc.op_create_map("Invoice approval", src)
    assert snap["revision"] == 1 and len(snap["map"]["steps"]) == 13
    assert svc.op_rank(map_id=snap["map_id"])["steps"][0]["id"] == "S2"
