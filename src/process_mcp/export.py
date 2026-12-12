"""Write a map back out as a Mermaid flowchart or a Markdown step table.

Both outputs read back through ``parse_map`` to the same steps and edges, so a map built
in a voice interview can be saved, edited by hand and loaded again.
"""

from __future__ import annotations

import re
from typing import Literal

from .models import ProcessMap, Step

ExportFormat = Literal["mermaid", "table"]


def fmt_minutes(minutes: float | None) -> str:
    if minutes is None:
        return ""
    m = float(minutes)
    for unit, size in (("d", 480), ("h", 60)):
        if m >= size and m % size == 0:
            return f"{int(m // size)}{unit}"
    return f"{m:g}m"


def fmt_volume(volume: float | None) -> str:
    return "" if volume is None else f"{volume:g}/mo"


def _lane_id(who: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", who).strip("_") or "Lane"


def _label(text: str) -> str:
    # Mermaid labels cannot hold brackets or quotes unescaped; keep them readable.
    return re.sub(r'[\[\]\(\)\{\}"|]', " ", text).strip() or "step"


def _node(step: Step) -> str:
    name = _label(step.name)
    if step.kind == "decision":
        return f"{step.id}{{{name}}}"
    if step.kind in ("start", "end"):
        return f"{step.id}([{name}])"
    return f"{step.id}[{name}]"


def _facts(step: Step) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if step.work_min is not None:
        out.append(("work", fmt_minutes(step.work_min)))
    if step.wait_min is not None:
        out.append(("wait", fmt_minutes(step.wait_min)))
    if step.volume_per_month is not None:
        out.append(("volume", fmt_volume(step.volume_per_month)))
    if step.rules:
        out.append(("rules", step.rules))
    if step.judgment is not None:
        out.append(("judgment", "yes" if step.judgment else "no"))
    if step.inputs:
        out.append(("inputs", ", ".join(step.inputs)))
    if step.outputs:
        out.append(("outputs", ", ".join(step.outputs)))
    if step.systems:
        out.append(("system", ", ".join(step.systems)))
    return out


def to_mermaid(pmap: ProcessMap) -> str:
    lines = ["flowchart LR"]
    if pmap.title:
        lines.append(f"  %% title: {pmap.title}")
    lanes: dict[str | None, list[Step]] = {}
    for s in pmap.steps:
        lanes.setdefault(s.who, []).append(s)
    for who, steps in lanes.items():
        if who is None:
            lines += [f"  {_node(s)}" for s in steps]
            continue
        lines.append(f"  subgraph {_lane_id(who)}[{_label(who)}]")
        lines += [f"    {_node(s)}" for s in steps]
        lines.append("  end")
    lines.append("")
    for e in pmap.edges:
        arrow = f" -- {_label(e.label)} --> " if e.label else " --> "
        lines.append(f"  {e.from_}{arrow}{e.to}")
    facts = [(s.id, _facts(s)) for s in pmap.steps]
    if any(f for _, f in facts):
        lines.append("")
        width = max(len(sid) for sid, _ in facts)
        for sid, f in facts:
            if f:
                body = " | ".join(f"{k}: {v}" for k, v in f)
                lines.append(f"%% @{sid.ljust(width)} {body}")
    return "\n".join(lines) + "\n"


def _cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ").strip()


def to_table(pmap: ProcessMap) -> str:
    head = ["ID", "Step", "Who", "Kind", "Work", "Wait", "Volume", "Rules", "Judgment", "Inputs", "Outputs", "System", "Next"]
    rows = [f"# {pmap.title}" if pmap.title else "# Process map", "", "| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    nexts: dict[str, list[str]] = {}
    for e in pmap.edges:
        nexts.setdefault(e.from_, []).append(f"{_cell(e.label)}: {e.to}" if e.label else e.to)
    for s in pmap.steps:
        cells = [
            s.id,
            _cell(s.name),
            _cell(s.who or ""),
            s.kind,
            fmt_minutes(s.work_min),
            fmt_minutes(s.wait_min),
            fmt_volume(s.volume_per_month),
            s.rules or "",
            "" if s.judgment is None else ("yes" if s.judgment else "no"),
            _cell(", ".join(s.inputs)),
            _cell(", ".join(s.outputs)),
            _cell(", ".join(s.systems)),
            "; ".join(nexts.get(s.id, [])),
        ]
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows) + "\n"


def export_map(pmap: ProcessMap, format: ExportFormat = "mermaid") -> str:
    return to_mermaid(pmap) if format == "mermaid" else to_table(pmap)
