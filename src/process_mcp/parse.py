"""Parse a process map written as a Mermaid flowchart or a Markdown step table.

Rules the parser keeps:

* A subgraph (swimlane) is who does the step.
* A fact the map does not give is ``None`` plus a warning. The parser never guesses a number.
* An edge whose two ends have different owners is a handoff.
"""

from __future__ import annotations

import re
from typing import Literal

from .models import Edge, ProcessMap, Step

MapFormat = Literal["auto", "mermaid", "table"]

#: One working day, in minutes. ``1d`` means 8 working hours.
WORKDAY_MIN = 8 * 60
WEEKS_PER_MONTH = 4.33
WORKDAYS_PER_MONTH = 21


class MapParseError(ValueError):
    """The map cannot be read at all (as opposed to a missing fact, which is a warning)."""


# --- Units -----------------------------------------------------------------


def to_minutes(text: str | None) -> float | None:
    """``6m`` -> 6, ``4h`` -> 240, ``1d`` -> 480. Empty or unreadable -> None."""
    if text is None:
        return None
    t = text.strip().lower()
    if not t:
        return None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(m|min|mins|minutes?|h|hr|hrs|hours?|d|days?)?", t)
    if not m:
        return None
    n = float(m.group(1))
    unit = (m.group(2) or "m")[0]
    return {"m": n, "h": n * 60, "d": n * WORKDAY_MIN}[unit]


def to_volume_per_month(text: str | None) -> float | None:
    """``900/mo`` -> 900, ``50/wk`` -> 216.5, ``10/day`` -> 210. Unreadable -> None."""
    if text is None:
        return None
    t = text.strip().lower().replace(",", "")
    if not t:
        return None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:/|per|a)?\s*(mo|month|wk|week|day|d)?", t)
    if not m:
        return None
    n = float(m.group(1))
    unit = m.group(2) or "mo"
    factor = {"mo": 1, "month": 1, "wk": WEEKS_PER_MONTH, "week": WEEKS_PER_MONTH, "day": WORKDAYS_PER_MONTH, "d": WORKDAYS_PER_MONTH}[unit]
    return round(n * factor, 2)


def _rules(text: str | None) -> str | None:
    if not text:
        return None
    t = text.strip().lower()
    return t if t in ("high", "medium", "low") else None


def _judgment(text: str | None) -> bool | None:
    if not text:
        return None
    t = text.strip().lower()
    if t in ("yes", "y", "true"):
        return True
    if t in ("no", "n", "false"):
        return False
    return None


def _split(text: str | None) -> list[str]:
    if not text:
        return []
    return [p.strip() for p in text.split(",") if p.strip()]


# --- Facts shared by both formats -------------------------------------------

FACT_KEYS = {
    "work": "work",
    "wait": "wait",
    "volume": "volume",
    "rules": "rules",
    "judgment": "judgment",
    "inputs": "inputs",
    "input": "inputs",
    "outputs": "outputs",
    "output": "outputs",
    "system": "systems",
    "systems": "systems",
}


def _apply_facts(step: Step, facts: dict[str, str], warnings: list[str]) -> None:
    for key, raw in facts.items():
        raw = raw.strip()
        if not raw:
            continue
        if key == "work":
            step.work_min = to_minutes(raw)
            if step.work_min is None:
                warnings.append(f"{step.id}: could not read work time {raw!r}.")
        elif key == "wait":
            step.wait_min = to_minutes(raw)
            if step.wait_min is None:
                warnings.append(f"{step.id}: could not read wait time {raw!r}.")
        elif key == "volume":
            step.volume_per_month = to_volume_per_month(raw)
            if step.volume_per_month is None:
                warnings.append(f"{step.id}: could not read volume {raw!r}.")
        elif key == "rules":
            step.rules = _rules(raw)  # type: ignore[assignment]
            if step.rules is None:
                warnings.append(f"{step.id}: rules must be high, medium or low, not {raw!r}.")
        elif key == "judgment":
            step.judgment = _judgment(raw)
            if step.judgment is None:
                warnings.append(f"{step.id}: judgment must be yes or no, not {raw!r}.")
        elif key == "inputs":
            step.inputs = _split(raw)
        elif key == "outputs":
            step.outputs = _split(raw)
        elif key == "systems":
            step.systems = _split(raw)


def _finish(title: str | None, steps: list[Step], edges: list[Edge], warnings: list[str]) -> ProcessMap:
    if not steps:
        raise MapParseError("No steps found. Use a Mermaid flowchart or a Markdown table with an ID column.")
    if len(steps) > MAX_STEPS:
        raise MapParseError(f"The map has {len(steps)} steps. The limit is {MAX_STEPS}.")
    ids = {s.id for s in steps}
    kept: list[Edge] = []
    for e in edges:
        if e.from_ not in ids or e.to not in ids:
            warnings.append(f"Edge {e.from_} -> {e.to} points to a step that is not in the map, so it was dropped.")
            continue
        kept.append(e)
    edges = kept

    incoming = {e.to for e in edges}
    outgoing = {e.from_ for e in edges}
    by_id = {s.id: s for s in steps}
    for s in steps:
        if s.kind != "decision":
            if s.id not in incoming and s.id in outgoing:
                s.kind = "start"
            elif s.id not in outgoing and s.id in incoming:
                s.kind = "end"
            elif s.id not in incoming and s.id not in outgoing:
                warnings.append(f"{s.id}: not connected to any other step.")
    for e in edges:
        a, b = by_id[e.from_], by_id[e.to]
        e.handoff = bool(a.who and b.who and a.who != b.who)

    for s in steps:
        if s.who is None and s.kind != "end":
            warnings.append(f"{s.id}: no owner (who). Put it inside a subgraph or fill the Who column.")
        if s.kind == "task":
            for field, label in (
                ("work_min", "work time"),
                ("wait_min", "wait time"),
                ("volume_per_month", "volume"),
                ("rules", "rules"),
                ("judgment", "judgment"),
            ):
                if getattr(s, field) is None:
                    warnings.append(f"{s.id}: {label} is unknown.")
        elif s.kind == "decision" and s.volume_per_month is None:
            warnings.append(f"{s.id}: volume is unknown.")
    return ProcessMap(title=title, steps=steps, edges=edges, warnings=warnings)


# --- Mermaid ----------------------------------------------------------------

_NODE = re.compile(
    r"^(?P<id>[A-Za-z0-9_]+)\s*"
    r"(?P<shape>\(\[.*\]\)|\(\(.*\)\)|\[\[.*\]\]|\[\(.*\)\]|\{\{.*\}\}|\[.*\]|\{.*\}|\(.*\)|>.*\])?$"
)
_ARROW = re.compile(r"\s*(?:--\s+([^->|][^>]*?)\s+-->|-->\s*\|([^|]*)\||-\.->|==>|-->)\s*")
_FACT_LINE = re.compile(r"^%%\s*@(?P<id>[A-Za-z0-9_]+)\s+(?P<body>.+)$")
_SUBGRAPH = re.compile(r"^subgraph\s+(?P<id>[A-Za-z0-9_]+)(?:\s*\[(?P<label>[^\]]+)\])?\s*$")


def parse_mermaid(source: str) -> ProcessMap:
    lines = source.splitlines()
    first = next((ln.strip() for ln in lines if ln.strip()), "")
    if not re.match(r"^(flowchart|graph)\s+(LR|RL|TD|TB|BT)\b", first):
        raise MapParseError("A Mermaid map must start with 'flowchart LR' (or TD) on its first line.")

    steps: dict[str, Step] = {}
    order: list[str] = []
    edges: list[Edge] = []
    warnings: list[str] = []
    lanes: list[str] = []
    facts: dict[str, dict[str, str]] = {}
    title: str | None = None

    def node(token: str) -> Step | None:
        m = _NODE.match(token.strip())
        if not m:
            warnings.append(f"Could not read the node {token.strip()!r}.")
            return None
        sid, shape = m.group("id"), m.group("shape")
        s = steps.get(sid)
        if s is None:
            s = Step(id=sid, name=sid, who=lanes[-1] if lanes else None)
            steps[sid] = s
            order.append(sid)
        if shape:
            inner = re.sub(r"^[\[\(\{>]+|[\]\)\}]+$", "", shape).strip().strip('"')
            s.name = inner
            if shape.startswith("{"):
                s.kind = "decision"
        return s

    for raw in lines[1:]:
        line = raw.strip()
        if not line:
            continue
        fm = _FACT_LINE.match(line)
        if fm:
            body = fm.group("body")
            parsed: dict[str, str] = {}
            for part in body.split("|"):
                if ":" not in part:
                    continue
                k, v = part.split(":", 1)
                key = FACT_KEYS.get(k.strip().lower())
                if key:
                    parsed[key] = v
                else:
                    warnings.append(f"{fm.group('id')}: unknown fact {k.strip()!r}.")
            facts.setdefault(fm.group("id"), {}).update(parsed)
            continue
        if line.startswith("%%"):
            tm = re.match(r"^%%\s*title:\s*(.+)$", line, re.I)
            if tm:
                title = tm.group(1).strip()
            continue
        if re.match(r"^(classDef|class|style|linkStyle|click|direction)\b", line):
            continue
        sg = _SUBGRAPH.match(line)
        if sg:
            lanes.append((sg.group("label") or sg.group("id")).strip().strip('"'))
            continue
        if line == "end":
            if lanes:
                lanes.pop()
            continue

        parts = _ARROW.split(line)
        # re.split with two groups yields: node, label1, label2, node, label1, label2, node ...
        tokens = parts[0::3]
        labels = [(a or b) for a, b in zip(parts[1::3], parts[2::3])]
        prev: Step | None = None
        for i, tok in enumerate(tokens):
            s = node(tok)
            if s and prev:
                label = labels[i - 1]
                edges.append(Edge(**{"from": prev.id, "to": s.id, "label": label.strip() if label else None}))
            prev = s

    for sid, f in facts.items():
        if sid not in steps:
            warnings.append(f"Facts given for {sid}, which is not a node in the map.")
            continue
        _apply_facts(steps[sid], f, warnings)

    if title is None:
        for raw in lines[1:4]:
            tm = re.match(r"^\s*%%\s*([^@].*?)(?:\.|,|$)", raw)
            if tm:
                title = tm.group(1).strip()
                break
    return _finish(title, [steps[i] for i in order], edges, warnings)


# --- Markdown table ---------------------------------------------------------

_COLUMN = {
    "id": "id",
    "step": "name",
    "name": "name",
    "who": "who",
    "role": "who",
    "owner": "who",
    "work": "work",
    "wait": "wait",
    "volume": "volume",
    "rules": "rules",
    "judgment": "judgment",
    "inputs": "inputs",
    "outputs": "outputs",
    "system": "systems",
    "systems": "systems",
    "next": "next",
    "kind": "kind",
}


def _cells(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def parse_table(source: str) -> ProcessMap:
    lines = source.splitlines()
    title: str | None = None
    for ln in lines:
        hm = re.match(r"^#\s+(.+)$", ln.strip())
        if hm:
            title = re.sub(r":\s*step table$", "", hm.group(1).strip(), flags=re.I)
            break

    header: list[str] | None = None
    rows: list[list[str]] = []
    for ln in lines:
        s = ln.strip()
        if not s.startswith("|"):
            if header is not None and rows:
                break
            continue
        cells = _cells(s)
        if header is None:
            mapped = [_COLUMN.get(c.lower()) for c in cells]
            if "id" in mapped:
                header = [m or "" for m in mapped]
            continue
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        rows.append(cells)
    if header is None:
        raise MapParseError("No step table found. The table needs an ID column.")

    steps: list[Step] = []
    edges: list[Edge] = []
    warnings: list[str] = []
    for cells in rows:
        row = {header[i]: (cells[i] if i < len(cells) else "") for i in range(len(header)) if header[i]}
        sid = row.get("id", "").strip()
        if not sid:
            continue
        name = row.get("name", "").strip() or sid
        step = Step(id=sid, name=name, who=row.get("who") or None)
        kind = row.get("kind", "").strip().lower()
        if kind in ("start", "task", "decision", "end"):
            step.kind = kind  # type: ignore[assignment]
        elif name.endswith("?"):
            step.kind = "decision"
        _apply_facts(step, {k: row.get(k, "") for k in ("work", "wait", "volume", "rules", "judgment", "inputs", "outputs", "systems")}, warnings)
        steps.append(step)
        for part in re.split(r";", row.get("next", "")):
            part = part.strip()
            if not part:
                continue
            if ":" in part:
                label, target = part.rsplit(":", 1)
                edges.append(Edge(**{"from": sid, "to": target.strip(), "label": label.strip() or None}))
            else:
                edges.append(Edge(**{"from": sid, "to": part}))
    return _finish(title, steps, edges, warnings)


# --- Entry point ------------------------------------------------------------


def detect_format(source: str) -> Literal["mermaid", "table"]:
    first = next((ln.strip() for ln in source.splitlines() if ln.strip()), "")
    if re.match(r"^(flowchart|graph)\b", first):
        return "mermaid"
    return "table"


MAX_SOURCE_CHARS = 200_000
MAX_STEPS = 500


def parse_map(source: str, format: MapFormat = "auto") -> ProcessMap:
    if not source or not source.strip():
        raise MapParseError("The map is empty.")
    if len(source) > MAX_SOURCE_CHARS:
        raise MapParseError(f"The map is too long ({len(source):,} characters). The limit is {MAX_SOURCE_CHARS:,}.")
    fmt = detect_format(source) if format == "auto" else format
    if fmt == "mermaid":
        return parse_mermaid(source)
    return parse_table(source)
