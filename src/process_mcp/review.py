"""Maps that people build by talking, with revisions, sources and reviews.

* An interview session adds claims to a draft. Each change makes a new revision.
* A reviewer session is bound to one map and one revision. It proposes a correction,
  which stays pending until the reviewer confirms the readback.
* Confirming keeps the earlier claim (marked superseded) next to the new one.
* A disputed correction stays open with a named owner. It never counts as confirmed.
* The same idempotency key never makes a second correction.
* A review made against an old revision cannot silently overwrite a newer change.

The functions here work on a plain dict (the "map document") so any store can keep it.
"""

from __future__ import annotations

import copy
import secrets
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from .models import Edge, ProcessMap, Step
from .parse import MapParseError, parse_map

STEP_FIELDS = {
    "name",
    "kind",
    "who",
    "work_min",
    "wait_min",
    "volume_per_month",
    "rules",
    "judgment",
    "inputs",
    "outputs",
    "systems",
}


class ReviewError(ValueError):
    pass


class Change(BaseModel):
    """One elicited claim or correction.

    op:
      * ``add_step``: ``step`` holds the step (id and name at least).
      * ``set_fact``: ``step_id``, ``field`` and ``value``.
      * ``add_edge`` / ``remove_edge``: ``edge`` with from, to, label and an optional volume_per_month.
      * ``set_edge_volume``: ``edge`` (from, to) and ``value``.
      * ``add_question``: ``value`` is the question, ``owner`` is who can answer it.
      * ``resolve_question``: ``question_id``.
    """

    op: Literal["add_step", "set_fact", "add_edge", "remove_edge", "set_edge_volume", "add_question", "resolve_question"]
    step_id: str | None = None
    field: str | None = None
    value: Any = None
    step: dict[str, Any] | None = None
    edge: dict[str, Any] | None = None
    owner: str | None = None
    question_id: str | None = None
    excerpt: str | None = None


class Session(BaseModel):
    id: str
    map_id: str
    role: str
    kind: Literal["interview", "review"]
    channel: str = "api"
    status: Literal["invited", "active", "declined", "ended"] = "invited"
    revision: int | None = None
    scope: list[str] = Field(default_factory=list)
    created_at: str


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


# --- Document helpers ---------------------------------------------------------


def new_document(title: str, map_id: str | None = None) -> dict[str, Any]:
    map_id = map_id or new_id("map")
    empty = ProcessMap(title=title, steps=[], edges=[], warnings=[]).model_dump(by_alias=True)
    return {
        "map_id": map_id,
        "title": title,
        "version": 0,
        "current": 0,
        "revisions": [{"revision": 0, "map": empty, "created_at": now(), "by": None, "note": "Empty map"}],
        "claims": {},
        "sessions": {},
        "corrections": {},
        "idempotency": {},
        "questions": {},
    }


def import_document(title: str, source: str, role: str = "import", map_id: str | None = None) -> dict[str, Any]:
    """Start a map from a Mermaid or table file. Every imported fact is provisional, sourced to the import."""
    pmap = parse_map(source)
    doc = new_document(title or pmap.title or "Imported map", map_id)
    doc["revisions"].append({"revision": 1, "map": pmap.model_dump(by_alias=True), "created_at": now(), "by": f"import:{role}", "note": "Imported from a map file"})
    doc["current"] = 1
    for s in pmap.steps:
        for f in STEP_FIELDS - {"name", "kind"}:
            v = getattr(s, f)
            if v not in (None, []):
                _add_claim(doc, f"{s.id}.{f}", v, role, "import", None, "provisional", 1)
    return doc


def current_map(doc: dict[str, Any], revision: int | None = None) -> ProcessMap:
    rev = doc["current"] if revision is None else revision
    for r in doc["revisions"]:
        if r["revision"] == rev:
            return ProcessMap.model_validate(r["map"])
    raise ReviewError(f"Revision {rev} does not exist. The latest is {doc['current']}.")


def _add_claim(doc: dict[str, Any], key: str, value: Any, role: str, session_id: str, excerpt: str | None, status: str, revision: int) -> None:
    doc["claims"].setdefault(key, []).append(
        {"value": value, "role": role, "session_id": session_id, "excerpt": excerpt, "status": status, "revision": revision, "at": now()}
    )


def _session(doc: dict[str, Any], session_id: str) -> Session:
    raw = doc["sessions"].get(session_id)
    if raw is None:
        raise ReviewError("This session does not belong to this map.")
    return Session.model_validate(raw)


def _recompute(pmap: ProcessMap) -> ProcessMap:
    by_id = {s.id: s for s in pmap.steps}
    for e in pmap.edges:
        a, b = by_id.get(e.from_), by_id.get(e.to)
        e.handoff = bool(a and b and a.who and b.who and a.who != b.who)
    return pmap


def _claim_key(ch: Change) -> str | None:
    if ch.op == "set_fact":
        return f"{ch.step_id}.{ch.field}"
    if ch.op == "set_edge_volume" and ch.edge:
        return f"edge:{ch.edge.get('from')}->{ch.edge.get('to')}.volume_per_month"
    if ch.op in ("add_edge", "remove_edge") and ch.edge:
        return f"edge:{ch.edge.get('from')}->{ch.edge.get('to')}"
    if ch.op == "add_step" and ch.step:
        return f"{ch.step.get('id')}"
    return None


def _apply(doc: dict[str, Any], pmap: ProcessMap, ch: Change) -> None:
    if ch.op == "add_step":
        if not ch.step or not ch.step.get("id"):
            raise ReviewError("add_step needs a step with an id.")
        if pmap.step(ch.step["id"]):
            raise ReviewError(f"Step {ch.step['id']} already exists.")
        pmap.steps.append(Step.model_validate(ch.step))
    elif ch.op == "set_fact":
        s = pmap.step(ch.step_id or "")
        if s is None:
            raise ReviewError(f"No step {ch.step_id!r}.")
        if ch.field not in STEP_FIELDS:
            raise ReviewError(f"{ch.field!r} is not a step field. Use one of: {', '.join(sorted(STEP_FIELDS))}.")
        data = s.model_dump()
        data[ch.field] = ch.value
        new = Step.model_validate(data)
        pmap.steps[pmap.steps.index(s)] = new
    elif ch.op == "add_edge":
        if not ch.edge:
            raise ReviewError("add_edge needs an edge.")
        e = Edge.model_validate(ch.edge)
        if not pmap.step(e.from_) or not pmap.step(e.to):
            raise ReviewError(f"Edge {e.from_} -> {e.to} names a step that is not in the map.")
        if any(x.key() == e.key() for x in pmap.edges):
            raise ReviewError(f"Edge {e.from_} -> {e.to} already exists.")
        pmap.edges.append(e)
    elif ch.op == "remove_edge":
        if not ch.edge:
            raise ReviewError("remove_edge needs an edge.")
        before = len(pmap.edges)
        pmap.edges = [x for x in pmap.edges if not (x.from_ == ch.edge.get("from") and x.to == ch.edge.get("to"))]
        if len(pmap.edges) == before:
            raise ReviewError(f"No edge {ch.edge.get('from')} -> {ch.edge.get('to')}.")
    elif ch.op == "set_edge_volume":
        if not ch.edge:
            raise ReviewError("set_edge_volume needs an edge.")
        hit = [x for x in pmap.edges if x.from_ == ch.edge.get("from") and x.to == ch.edge.get("to")]
        if not hit:
            raise ReviewError(f"No edge {ch.edge.get('from')} -> {ch.edge.get('to')}.")
        for x in hit:
            x.volume_per_month = None if ch.value is None else float(ch.value)
    elif ch.op == "add_question":
        qid = new_id("q")
        doc["questions"][qid] = {"id": qid, "text": str(ch.value), "owner": ch.owner, "status": "open", "step_id": ch.step_id, "at": now()}
    elif ch.op == "resolve_question":
        if ch.question_id:
            q = doc["questions"].get(ch.question_id)
            if q is None:
                raise ReviewError(f"No question {ch.question_id!r}.")
            hits = [q]
        else:
            hits = [q for q in doc["questions"].values() if q["status"] == "open" and q.get("step_id") == ch.step_id]
            if not hits:
                raise ReviewError(f"No open question on {ch.step_id!r}.")
        for q in hits:
            q["status"] = "resolved"


def _new_revision(doc: dict[str, Any], pmap: ProcessMap, by: str, note: str) -> int:
    rev = doc["current"] + 1
    doc["revisions"].append({"revision": rev, "map": _recompute(pmap).model_dump(by_alias=True), "created_at": now(), "by": by, "note": note})
    doc["current"] = rev
    return rev


# --- Sessions -------------------------------------------------------------------


def start_session(
    doc: dict[str, Any],
    role: str,
    kind: Literal["interview", "review"],
    channel: str = "api",
    scope: list[str] | None = None,
) -> Session:
    s = Session(
        id=new_id("ses"),
        map_id=doc["map_id"],
        role=role,
        kind=kind,
        channel=channel,
        revision=doc["current"],
        scope=scope or [],
        created_at=now(),
    )
    doc["sessions"][s.id] = s.model_dump()
    return s


def record_consent(doc: dict[str, Any], session_id: str, accepted: bool) -> Session:
    s = _session(doc, session_id)
    if s.status not in ("invited", "active"):
        raise ReviewError(f"Session is {s.status}.")
    s.status = "active" if accepted else "declined"
    if s.kind == "review":
        s.revision = doc["current"]
    doc["sessions"][s.id] = s.model_dump()
    return s


def end_session(doc: dict[str, Any], session_id: str) -> Session:
    s = _session(doc, session_id)
    if s.status != "declined":
        s.status = "ended"
    doc["sessions"][s.id] = s.model_dump()
    # Anything still pending from this session stays pending. Nothing becomes confirmed.
    return s


def _require_active(s: Session) -> None:
    if s.status == "invited":
        raise ReviewError("The participant has not agreed to have notes captured yet. Ask for consent first.")
    if s.status != "active":
        raise ReviewError(f"Session is {s.status}. Start a fresh session against the latest revision.")


# --- Interview: claims go straight into the draft ---------------------------------


def add_claims(doc: dict[str, Any], session_id: str, changes: list[Change], idempotency_key: str | None = None) -> dict[str, Any]:
    s = _session(doc, session_id)
    _require_active(s)
    if s.kind != "interview":
        raise ReviewError("A reviewer proposes corrections; only an interview session adds claims directly.")
    if idempotency_key and idempotency_key in doc["idempotency"]:
        return {"revision": doc["idempotency"][idempotency_key], "duplicate": True}
    pmap = current_map(doc)
    for ch in changes:
        _apply(doc, pmap, ch)
    rev = _new_revision(doc, pmap, f"{s.role} ({s.id})", f"{len(changes)} claim(s) from {s.role}")
    for ch in changes:
        if ch.op == "add_step" and ch.step:
            for f, v in ch.step.items():
                if f in STEP_FIELDS - {"name", "kind"} and v not in (None, []):
                    _add_claim(doc, f"{ch.step['id']}.{f}", v, s.role, s.id, ch.excerpt, "provisional", rev)
            continue
        key = _claim_key(ch)
        if key:
            _add_claim(doc, key, ch.value if ch.op != "add_edge" else ch.edge, s.role, s.id, ch.excerpt, "provisional", rev)
    if idempotency_key:
        doc["idempotency"][idempotency_key] = rev
    return {"revision": rev, "duplicate": False}


# --- Review: propose, read back, confirm --------------------------------------


FIELD_WORDS = {
    "volume_per_month": "monthly volume",
    "work_min": "hands-on minutes",
    "wait_min": "wait in minutes",
    "who": "owner",
    "rules": "how rule-bound it is",
    "judgment": "needs judgment",
}


def _say(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        return f"{v:g}"
    if v is None:
        return "unknown"
    if isinstance(v, list):
        return ", ".join(map(str, v)) or "none"
    return str(v)


def _readback(doc: dict[str, Any], changes: list[Change]) -> str:
    pmap = current_map(doc)
    name = lambda sid: (pmap.step(sid).name if pmap.step(sid) else sid)  # noqa: E731
    lines = []
    for ch in changes:
        if ch.op == "set_fact":
            s = pmap.step(ch.step_id or "")
            old = getattr(s, ch.field or "", None) if s else None
            lines.append(f"{name(ch.step_id or '')}: {FIELD_WORDS.get(ch.field or '', ch.field)} changes from {_say(old)} to {_say(ch.value)}.")
        elif ch.op == "add_step" and ch.step:
            lines.append(f"Add a step: {ch.step.get('name', ch.step.get('id'))}.")
        elif ch.op == "add_edge" and ch.edge:
            a, b = pmap.step(ch.edge.get("from", "")), pmap.step(ch.edge.get("to", ""))
            vol = ch.edge.get("volume_per_month")
            lines.append(
                f"Add a path from {a.name if a else ch.edge.get('from')} to {b.name if b else ch.edge.get('to')}"
                + (f" for {vol:g} a month" if vol else "")
                + "."
            )
        elif ch.op == "remove_edge" and ch.edge:
            lines.append(f"Remove the path {ch.edge.get('from')} to {ch.edge.get('to')}.")
        elif ch.op == "set_edge_volume" and ch.edge:
            lines.append(f"{_say(float(ch.value))} a month go from {name(ch.edge.get('from', ''))} to {name(ch.edge.get('to', ''))}.")
        elif ch.op == "add_question":
            lines.append(f"Open question for {ch.owner or 'someone'}: {ch.value}")
        elif ch.op == "resolve_question":
            lines.append(f"Close the open question on {name(ch.step_id or '')}." if not ch.question_id else f"Close question {ch.question_id}.")
    return " ".join(lines)


def propose_correction(
    doc: dict[str, Any],
    session_id: str,
    base_revision: int,
    changes: list[Change],
    idempotency_key: str,
    excerpt: str | None = None,
) -> dict[str, Any]:
    s = _session(doc, session_id)
    _require_active(s)
    if s.kind != "review":
        raise ReviewError("Only a reviewer session proposes corrections.")
    if idempotency_key in doc["idempotency"]:
        return {**doc["corrections"][doc["idempotency"][idempotency_key]], "duplicate": True}
    if not changes:
        raise ReviewError("A correction needs at least one change.")
    if s.scope:
        for ch in changes:
            touched = ch.step_id or (ch.step or {}).get("id") or (ch.edge or {}).get("from")
            if touched and touched not in s.scope and (ch.edge or {}).get("to") not in s.scope:
                raise ReviewError(f"{touched} is outside this reviewer's scope ({', '.join(s.scope)}).")
    # Check the change applies to the base revision before anyone confirms it.
    trial = current_map(doc, base_revision)
    for ch in changes:
        _apply(copy.deepcopy(doc), trial, ch)
    cid = new_id("cor")
    corr = {
        "id": cid,
        "session_id": s.id,
        "role": s.role,
        "base_revision": base_revision,
        "changes": [c.model_dump() for c in changes],
        "excerpt": excerpt,
        "status": "pending",
        "readback": _readback(doc, changes),
        "created_at": now(),
        "result_revision": None,
        "owner": None,
        "note": None,
    }
    doc["corrections"][cid] = corr
    doc["idempotency"][idempotency_key] = cid
    return {**corr, "duplicate": False}


def _changed_since(doc: dict[str, Any], base: int, keys: set[str]) -> list[str]:
    hits = []
    for key in keys:
        for c in doc["claims"].get(key, []):
            if c["revision"] > base:
                hits.append(key)
                break
    return hits


def confirm_correction(
    doc: dict[str, Any],
    session_id: str,
    correction_id: str,
    confirmed: bool,
    note: str | None = None,
    owner: str | None = None,
) -> dict[str, Any]:
    """The reviewer heard the readback. ``confirmed=False`` keeps the correction open as a dispute."""
    s = _session(doc, session_id)
    corr = doc["corrections"].get(correction_id)
    if corr is None or corr["session_id"] != s.id:
        raise ReviewError("This correction does not belong to this session.")
    if corr["status"] == "confirmed":
        return {**corr, "duplicate": True}
    if corr["status"] != "pending" and corr["status"] != "disputed":
        raise ReviewError(f"Correction is {corr['status']}.")
    _require_active(s)
    if not confirmed:
        corr["status"] = "disputed"
        corr["owner"] = owner or s.role
        corr["note"] = note
        return corr

    changes = [Change.model_validate(c) for c in corr["changes"]]
    keys = {k for k in (_claim_key(c) for c in changes) if k}
    if corr["base_revision"] != doc["current"]:
        clash = _changed_since(doc, corr["base_revision"], keys)
        if clash:
            corr["status"] = "stale"
            corr["note"] = f"Revision {doc['current']} changed {', '.join(sorted(clash))} after this review began. Read back the newer facts and propose again."
            return corr

    pmap = current_map(doc)
    for ch in changes:
        _apply(doc, pmap, ch)
    rev = _new_revision(doc, pmap, f"{s.role} ({s.id})", f"Correction confirmed by {s.role}")
    for ch in changes:
        key = _claim_key(ch)
        if not key:
            continue
        for c in doc["claims"].get(key, []):
            if c["status"] in ("provisional", "confirmed"):
                c["status"] = "superseded"
        _add_claim(doc, key, ch.value if ch.op not in ("add_step", "add_edge") else (ch.step or ch.edge), s.role, s.id, ch.excerpt or corr["excerpt"], "confirmed", rev)
    corr["status"] = "confirmed"
    corr["result_revision"] = rev
    corr["note"] = note
    return corr


# --- Read ------------------------------------------------------------------------------


def snapshot(doc: dict[str, Any], revision: int | None = None, session_id: str | None = None) -> dict[str, Any]:
    """What a client sees: the map at a revision, its sources, open questions and pending corrections.

    Phone numbers and meeting links are never stored, so they never appear here.
    """
    if session_id:
        s = _session(doc, session_id)
        if revision is None and s.kind == "review" and s.revision is not None and s.status == "invited":
            revision = s.revision
    rev = doc["current"] if revision is None else revision
    pmap = current_map(doc, rev)
    sources = {k: [c for c in v if c["revision"] <= rev] for k, v in doc["claims"].items()}
    return {
        "map_id": doc["map_id"],
        "title": doc["title"],
        "revision": rev,
        "latest_revision": doc["current"],
        "map": pmap.model_dump(by_alias=True),
        "sources": {k: v for k, v in sources.items() if v},
        "open_questions": [q for q in doc["questions"].values() if q["status"] == "open"],
        "corrections": [c for c in doc["corrections"].values() if c["status"] in ("pending", "disputed", "stale")],
        "history": [{k: r[k] for k in ("revision", "created_at", "by", "note")} for r in doc["revisions"]],
    }


__all__ = [
    "Change",
    "MapParseError",
    "ReviewError",
    "Session",
    "add_claims",
    "confirm_correction",
    "current_map",
    "end_session",
    "import_document",
    "new_document",
    "propose_correction",
    "record_consent",
    "snapshot",
    "start_session",
]
