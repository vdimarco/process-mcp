"""Write an agent spec for one step of a map. Template logic only: no model, no API key."""

from __future__ import annotations

import re

from .models import AgentSpec, ProcessMap, Step
from .parse import WORKDAY_MIN

MONEY = re.compile(r"\b(pay|payment|bank|remit|refund|wire|cash)\b", re.I)
EXTERNAL = re.compile(r"\b(email|e-mail|vendor|customer|phone)\b", re.I)


def fmt_duration(minutes: float | None) -> str:
    if minutes is None:
        return "unknown"
    if minutes >= WORKDAY_MIN and minutes % WORKDAY_MIN == 0:
        return f"{minutes / WORKDAY_MIN:g}d"
    if minutes >= 60 and minutes % 60 == 0:
        return f"{minutes / 60:g}h"
    return f"{minutes:g}m"


def _n(v: float | None) -> str:
    return "an unknown number" if v is None else f"{v:,.0f}"


def _target_wait(minutes: float) -> float:
    """The success target: one hour, or half of today's wait if that is already under an hour."""
    return 60.0 if minutes > 60 else max(1.0, round(minutes / 2))


def draft_agent_spec(pmap: ProcessMap, step_id: str, context: str | None = None, revision: int | None = None) -> AgentSpec:
    step = pmap.step(step_id)
    if step is None:
        ids = ", ".join(s.id for s in pmap.steps if s.kind == "task")
        raise ValueError(f"No step {step_id!r} in this map. Task steps: {ids}.")
    if step.kind != "task":
        raise ValueError(f"{step_id} is a {step.kind}, not a task. Pick a task step.")

    by_id = {s.id: s for s in pmap.steps}
    incoming = [e for e in pmap.edges if e.to == step.id]
    outgoing = [e for e in pmap.edges if e.from_ == step.id]
    human = step.judgment is not False
    mode = "assist" if human else "automate"
    who = step.who or "the step owner"
    outputs = ", ".join(step.outputs) or "its output"
    open_questions: list[str] = []
    for label, v in (("work time", step.work_min), ("wait time", step.wait_min), ("volume", step.volume_per_month), ("rules", step.rules), ("judgment", step.judgment)):
        if v is None:
            open_questions.append(f"What is the {label} for {step.id}?")
    if step.who is None:
        open_questions.append(f"Who owns {step.id} today?")

    # Goal
    if mode == "automate":
        goal = f"Do \"{step.name}\" for the {_n(step.volume_per_month)} cases a month that reach it, without a person, and send anything outside the rules to {who}."
    else:
        goal = f"Prepare \"{step.name}\" so that {who} only reviews and decides, for the {_n(step.volume_per_month)} cases a month that reach it."

    # Trigger
    triggers = []
    for e in incoming:
        src = by_id[e.from_]
        if src.kind == "decision":
            triggers.append(f"\"{src.name}\" answers \"{e.label or 'yes'}\"")
        elif src.outputs:
            triggers.append(f"{', '.join(src.outputs)} arrives from \"{src.name}\"")
        else:
            triggers.append(f"\"{src.name}\" finishes")
    trigger = "When " + " or when ".join(triggers) + "." if triggers else f"When {', '.join(step.inputs) or 'new work'} arrives."

    # Scope: how much work reaches this step, and what goes around it.
    scope = f"{_n(step.volume_per_month)} cases a month reach this step."
    bypass = []
    for e in incoming:
        for sib in pmap.edges:
            if sib.from_ == e.from_ and sib.to != step.id and sib.volume_per_month:
                bypass.append(f"{sib.volume_per_month:,.0f} a month go from \"{by_id[sib.from_].name}\" straight to \"{by_id[sib.to].name}\" and are out of scope")
    if bypass:
        scope += " " + "; ".join(bypass) + "."
    if step.work_min is not None and step.volume_per_month is not None:
        scope += f" Hands-on work in scope: {step.volume_per_month:,.0f} x {step.work_min:g} min = {step.work_min * step.volume_per_month / 60:,.0f} hours a month."

    tools = [f"{sys}: read {', '.join(step.inputs) or 'inputs'}; write {outputs}" for sys in step.systems] or ["Unknown: the map names no system for this step"]

    # Human approval points
    approvals: list[str] = []
    if mode == "assist":
        approvals.append(f"{who} approves the drafted {outputs} before it moves on. The agent never sends it on alone.")
    else:
        approvals.append(f"{who} reviews every case the agent flags as an exception (missing, unreadable or conflicting data) before it continues.")
    if MONEY.search(" ".join([step.name, *step.systems, *step.outputs])):
        approvals.append("A person approves before any money moves.")
    # Approvals that stay with people further down the flow.
    seen: set[str] = set()
    frontier = [e.to for e in outgoing]
    downstream: list[Step] = []
    while frontier:
        sid = frontier.pop(0)
        if sid in seen or sid == step.id:
            continue
        seen.add(sid)
        s = by_id[sid]
        if s.kind == "task" and s.judgment and "approv" in s.name.lower():
            downstream.append(s)
            continue
        frontier.extend(e.to for e in pmap.edges if e.from_ == sid)
    for s in downstream:
        approvals.append(f"{s.who or 'The owner'} keeps \"{s.name}\". The agent does not touch it.")

    # Success measure
    parts = []
    if step.wait_min is not None:
        target = _target_wait(step.wait_min)
        parts.append(f"queue time at {step.id} drops from {fmt_duration(step.wait_min)} to {fmt_duration(target)} or less")
    if step.work_min is not None and step.volume_per_month is not None:
        hours = step.work_min * step.volume_per_month / 60
        verb = "moves to the agent" if mode == "automate" else "shrinks to review time"
        parts.append(f"{hours:,.0f} hours a month of hands-on work {verb}")
    success = (", and ".join(parts) or "the step is measured first: its time and volume are unknown") + f", at {_n(step.volume_per_month)} cases a month."
    success = success[0].upper() + success[1:]
    success += " Accuracy is at least as good as a person's on a 50-case shadow run before the agent goes live."

    # Risks
    risks: list[str] = []
    if step.rules == "low":
        risks.append("Low rule-bound: cases differ a lot, so expect many exceptions.")
    elif step.rules == "medium":
        risks.append("Medium rule-bound: write down the rules a person uses before the agent copies them.")
    if any(EXTERNAL.search(s) for s in step.systems + step.outputs):
        risks.append("The step talks to people outside the team. Keep a person on anything that leaves the company until the shadow run passes.")
    if MONEY.search(" ".join([step.name, *step.systems, *step.outputs])):
        risks.append("Money moves in or near this step.")
    handoffs = [e for e in incoming + outgoing if e.handoff]
    if handoffs:
        risks.append(f"{len(handoffs)} handoff{'s' if len(handoffs) != 1 else ''} touch{'es' if len(handoffs) == 1 else ''} this step. Make sure the receiving role knows when the agent did the work.")
    if open_questions:
        risks.append("Some facts are unknown, so the savings here are provisional.")
    if not risks:
        risks.append("Data the agent reads may be messier than the map suggests. Run a shadow sample first.")

    if context:
        open_questions.append(f"Context from the request: {context.strip()}")

    name = f"{step.name} agent"
    md = [
        f"# {name}",
        f"Step {step.id} · owner {who} · mode **{mode}**" + (f" · revision {revision}" if revision is not None else ""),
        "",
        f"**Goal.** {goal}",
        "",
        f"**Trigger.** {trigger}",
        "",
        f"**Scope.** {scope}",
        "",
        "**Inputs.** " + (", ".join(step.inputs) or "unknown"),
        "",
        "**Tools and systems.**",
        *[f"- {t}" for t in tools],
        "",
        "**Human approval points.**",
        *[f"- {a}" for a in approvals],
        "",
        f"**Success measure.** {success}",
        "",
        "**Risks.**",
        *[f"- {r}" for r in risks],
    ]
    if open_questions:
        md += ["", "**Open questions.**", *[f"- {q}" for q in open_questions]]

    return AgentSpec(
        step_id=step.id,
        revision=revision,
        name=name,
        goal=goal,
        trigger=trigger,
        scope=scope,
        inputs=step.inputs or ["unknown"],
        tools=tools,
        human_approval_points=approvals,
        success_measure=success,
        risks=risks,
        mode=mode,
        provisional=bool(open_questions and any(q.startswith("What") or q.startswith("Who") for q in open_questions)),
        open_questions=open_questions,
        markdown="\n".join(md),
    )
