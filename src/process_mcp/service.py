"""One place for every operation, used by both the MCP server and the HTTP API."""

from __future__ import annotations

from typing import Any, Literal

from . import review as rv
from .export import ExportFormat, export_map
from .models import ProcessMap
from .parse import MapFormat, parse_map
from .rank import rank_steps
from .spec import draft_agent_spec
from .store import Store, create, default_store, update

_store: Store | None = None


def store() -> Store:
    global _store
    if _store is None:
        _store = default_store()
    return _store


def use_store(s: Store) -> None:
    global _store
    _store = s


def _load(map_id: str) -> dict[str, Any]:
    doc = store().get(map_id)
    if doc is None:
        raise rv.ReviewError(f"No map {map_id!r}.")
    return doc


def resolve_map(source: str | None, map_id: str | None, revision: int | None, format: MapFormat = "auto") -> tuple[ProcessMap, int | None]:
    """Analysis tools take either a map file (``source``) or a stored map and revision."""
    if map_id:
        doc = _load(map_id)
        rev = doc["current"] if revision is None else revision
        return rv.current_map(doc, rev), rev
    if source:
        return parse_map(source, format), None
    raise ValueError("Pass either source (a Mermaid or table map) or map_id.")


# --- Analysis -------------------------------------------------------------------


def op_parse(source: str, format: MapFormat = "auto") -> dict[str, Any]:
    return parse_map(source, format).model_dump(by_alias=True)


def op_rank(source: str | None = None, map_id: str | None = None, revision: int | None = None, weights: dict[str, float] | None = None) -> dict[str, Any]:
    pmap, rev = resolve_map(source, map_id, revision)
    out = rank_steps(pmap, weights, revision=rev).model_dump()
    if map_id:
        out["map_id"] = map_id
    return out


def op_spec(step_id: str, source: str | None = None, map_id: str | None = None, revision: int | None = None, context: str | None = None) -> dict[str, Any]:
    pmap, rev = resolve_map(source, map_id, revision)
    out = draft_agent_spec(pmap, step_id, context=context, revision=rev).model_dump()
    if map_id:
        out["map_id"] = map_id
        doc = _load(map_id)
        out["sources"] = {k: v for k, v in rv.snapshot(doc, rev)["sources"].items() if k.startswith(f"{step_id}.")}
    return out


def op_export(source: str | None = None, map_id: str | None = None, revision: int | None = None, format: ExportFormat = "mermaid") -> dict[str, Any]:
    pmap, rev = resolve_map(source, map_id, revision)
    out: dict[str, Any] = {"format": format, "revision": rev, "text": export_map(pmap, format)}
    if map_id:
        out["map_id"] = map_id
    return out


# --- Maps and sessions ----------------------------------------------------------------


def op_create_map(title: str, source: str | None = None, role: str = "import") -> dict[str, Any]:
    doc = rv.import_document(title, source, role) if source else rv.new_document(title)
    create(store(), doc)
    return rv.snapshot(doc)


def op_get_map(map_id: str, revision: int | None = None, session_id: str | None = None) -> dict[str, Any]:
    return rv.snapshot(_load(map_id), revision, session_id)


def op_list_maps() -> list[dict[str, Any]]:
    out = []
    for mid in store().list_ids():
        d = store().get(mid)
        if d:
            out.append({"map_id": mid, "title": d["title"], "revision": d["current"]})
    return out


def op_start_session(map_id: str, role: str, kind: Literal["interview", "review"], channel: str = "api", scope: list[str] | None = None) -> dict[str, Any]:
    return update(store(), map_id, lambda d: rv.start_session(d, role, kind, channel, scope).model_dump())


def op_consent(map_id: str, session_id: str, accepted: bool) -> dict[str, Any]:
    return update(store(), map_id, lambda d: rv.record_consent(d, session_id, accepted).model_dump())


def op_end_session(map_id: str, session_id: str) -> dict[str, Any]:
    return update(store(), map_id, lambda d: rv.end_session(d, session_id).model_dump())


def op_add_claims(map_id: str, session_id: str, changes: list[dict[str, Any]], idempotency_key: str | None = None) -> dict[str, Any]:
    chs = [rv.Change.model_validate(c) for c in changes]
    res = update(store(), map_id, lambda d: rv.add_claims(d, session_id, chs, idempotency_key))
    return {**res, "map": op_get_map(map_id)}


def op_propose(map_id: str, session_id: str, base_revision: int, changes: list[dict[str, Any]], idempotency_key: str, excerpt: str | None = None) -> dict[str, Any]:
    chs = [rv.Change.model_validate(c) for c in changes]
    return update(store(), map_id, lambda d: rv.propose_correction(d, session_id, base_revision, chs, idempotency_key, excerpt))


def op_confirm(map_id: str, session_id: str, correction_id: str, confirmed: bool, note: str | None = None, owner: str | None = None) -> dict[str, Any]:
    return update(store(), map_id, lambda d: rv.confirm_correction(d, session_id, correction_id, confirmed, note, owner))


def op_compare(map_id: str, from_revision: int, to_revision: int | None = None) -> dict[str, Any]:
    doc = _load(map_id)
    to = doc["current"] if to_revision is None else to_revision
    a, b = rv.current_map(doc, from_revision), rv.current_map(doc, to)
    changes: list[dict[str, Any]] = []
    a_steps = {s.id: s for s in a.steps}
    b_steps = {s.id: s for s in b.steps}
    for sid in sorted(set(a_steps) | set(b_steps)):
        sa, sb = a_steps.get(sid), b_steps.get(sid)
        if sa is None:
            changes.append({"kind": "step_added", "step_id": sid, "name": sb.name})  # type: ignore[union-attr]
        elif sb is None:
            changes.append({"kind": "step_removed", "step_id": sid, "name": sa.name})
        else:
            for f in rv.STEP_FIELDS:
                va, vb = getattr(sa, f), getattr(sb, f)
                if va != vb:
                    key = f"{sid}.{f}"
                    claims = [c for c in doc["claims"].get(key, []) if c["revision"] <= to]
                    changes.append({"kind": "field", "step_id": sid, "name": sb.name, "field": f, "before": va, "after": vb, "sources": claims})
    ea = {e.key(): e for e in a.edges}
    eb = {e.key(): e for e in b.edges}
    for k in sorted(set(ea) | set(eb)):
        if k not in ea:
            changes.append({"kind": "edge_added", "edge": eb[k].model_dump(by_alias=True)})
        elif k not in eb:
            changes.append({"kind": "edge_removed", "edge": ea[k].model_dump(by_alias=True)})
        elif ea[k].volume_per_month != eb[k].volume_per_month:
            changes.append({"kind": "edge_volume", "edge": eb[k].model_dump(by_alias=True), "before": ea[k].volume_per_month, "after": eb[k].volume_per_month})
    ra, rb = rank_steps(a), rank_steps(b)
    return {
        "map_id": map_id,
        "from_revision": from_revision,
        "to_revision": to,
        "changes": changes,
        "work_hours_per_month": {"before": ra.total_work_hours_per_month, "after": rb.total_work_hours_per_month},
        "wait_hours_per_month": {"before": ra.total_wait_hours_per_month, "after": rb.total_wait_hours_per_month},
    }
