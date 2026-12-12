"""The fictional invoice scenario from samples/voice-rehearsal.md, played through the real operations.

Revision 1 is the AP manager's account from a phone interview. Revision 2 is the AP clerk's
confirmed correction from a separate meeting review: 300 of the 900 invoices arrive through a
structured feed and skip manual entry, so manual workload falls from 90 to 60 hours a month.

FICTIONAL DATA. No client data.
"""

from __future__ import annotations

from typing import Any

from . import service as svc

MANAGER = "AP Manager"
CLERK = "AP Clerk"


def _step(sid: str, name: str, who: str | None, **facts: Any) -> dict[str, Any]:
    return {"op": "add_step", "step": {"id": sid, "name": name, "who": who, **facts}}


def _edge(a: str, b: str, label: str | None = None, volume: float | None = None) -> dict[str, Any]:
    e: dict[str, Any] = {"from": a, "to": b}
    if label:
        e["label"] = label
    if volume is not None:
        e["volume_per_month"] = volume
    return {"op": "add_edge", "edge": e}


MANAGER_CLAIMS: list[dict[str, Any]] = [
    _step("S1", "Invoice arrives from vendor", "Vendor", kind="start", volume_per_month=900, outputs=["invoice PDF"], systems=["email"]),
    {**_step("S2", "Key invoice header into ERP", CLERK, work_min=6, volume_per_month=900, rules="high", judgment=False, inputs=["invoice PDF"], outputs=["ERP invoice draft"], systems=["shared inbox", "ERP"]),
     "excerpt": "The clerk enters every invoice header in the ERP, usually six minutes each."},
    _step("S3", "Three-way match: PO, receipt, invoice", CLERK, work_min=8, volume_per_month=900, rules="high", judgment=False, inputs=["ERP invoice draft", "PO", "goods receipt"], outputs=["match result"], systems=["ERP"]),
    _step("D1", "Match OK?", CLERK, kind="decision", volume_per_month=900),
    _step("S5", "Resolve mismatch with vendor and warehouse", "Buyer", work_min=20, volume_per_month=180, rules="low", judgment=True, inputs=["mismatch"], outputs=["corrected PO or credit note"], systems=["email", "phone"]),
    _step("S6", "Route for approval by amount", CLERK, work_min=2, volume_per_month=900, rules="high", judgment=False, inputs=["matched invoice"], outputs=["approval request"], systems=["ERP"]),
    _step("S7", "Approve invoice up to 5k", "Department Manager", work_min=3, volume_per_month=760, rules="medium", judgment=True, inputs=["approval request"], outputs=["approval"], systems=["email"]),
    {**_step("S8", "Approve invoice over 5k", "Controller", work_min=10, volume_per_month=140, rules="low", judgment=True, inputs=["approval request"], outputs=["approval"], systems=["email"]),
     "excerpt": "A matched invoice over five thousand goes to the controller."},
    _step("E1", "Invoice approved", MANAGER, kind="end"),
    _edge("S1", "S2", volume=900),
    _edge("S2", "S3"),
    _edge("S3", "D1"),
    _edge("D1", "S6", "yes"),
    _edge("D1", "S5", "no"),
    _edge("S5", "S3"),
    _edge("S6", "S7", "up to 5k"),
    _edge("S6", "S8", "over 5k"),
    _edge("S7", "E1"),
    _edge("S8", "E1"),
    {"op": "add_question", "value": "How long does the buyer take to resolve a mismatch?", "owner": "Buyer", "step_id": "S5",
     "excerpt": "I don't know how long the buyer takes."},
    {"op": "add_question", "value": "Does every invoice pass through manual entry? Ask the clerk who runs the daily queue.", "owner": CLERK, "step_id": "S2"},
]

CLERK_CORRECTION: list[dict[str, Any]] = [
    {"op": "set_fact", "step_id": "S2", "field": "volume_per_month", "value": 600,
     "excerpt": "Of the roughly 900 a month, 300 come through the structured feed. I only key the other 600."},
    {"op": "set_edge_volume", "edge": {"from": "S1", "to": "S2"}, "value": 600},
    _edge("S1", "S3", "structured feed", 300),
    {"op": "resolve_question", "step_id": "S2"},
]


def play(stop_after: int = 2) -> dict[str, Any]:
    """Build the scenario in the current store. Returns the map id and the session ids."""
    created = svc.op_create_map("Invoice approval (fictional, voice scenario)")
    map_id = created["map_id"]
    mgr = svc.op_start_session(map_id, MANAGER, "interview", channel="phone")
    svc.op_consent(map_id, mgr["id"], True)
    svc.op_add_claims(map_id, mgr["id"], MANAGER_CLAIMS, idempotency_key=f"{mgr['id']}:walkthrough")
    svc.op_end_session(map_id, mgr["id"])
    out: dict[str, Any] = {"map_id": map_id, "manager_session": mgr["id"], "draft_revision": 1}
    if stop_after < 2:
        return out
    clerk = svc.op_start_session(map_id, CLERK, "review", channel="meeting", scope=["S1", "S2", "S3"])
    svc.op_consent(map_id, clerk["id"], True)
    prop = svc.op_propose(map_id, clerk["id"], 1, CLERK_CORRECTION, idempotency_key=f"{clerk['id']}:intake-split",
                          excerpt="300 arrive through a structured feed that already creates the ERP draft.")
    conf = svc.op_confirm(map_id, clerk["id"], prop["id"], True, note="Clerk confirmed the readback.")
    svc.op_end_session(map_id, clerk["id"])
    out.update({"clerk_session": clerk["id"], "correction_id": prop["id"], "reviewed_revision": conf["result_revision"], "readback": prop["readback"]})
    return out
