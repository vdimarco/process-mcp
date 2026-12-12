"""Rank task steps by where an agent would save the most queue time and touch time.

score = 100 x (wait weight x normalized wait load
             + work weight x normalized work load
             + rules weight x rule-bound value)

wait load = wait hours x volume per month, work load = work hours x volume per month.
Loads are normalized against the largest load in the map. Steps that need human
judgment keep a person in the loop: their mode is ``assist``.
"""

from __future__ import annotations

from .models import ProcessMap, RankedStep, Ranking

DEFAULT_WEIGHTS = {"wait": 0.4, "work": 0.3, "rules": 0.3}
RULE_VALUE = {"high": 1.0, "medium": 0.5, "low": 0.1}


def _hours_per_month(minutes: float | None, volume: float | None) -> float | None:
    if minutes is None or volume is None:
        return None
    return round(minutes / 60 * volume, 2)


def _fmt_hours(h: float) -> str:
    return f"{h:,.0f}" if h >= 10 else f"{h:,.1f}"


def rank_steps(pmap: ProcessMap, weights: dict[str, float] | None = None, revision: int | None = None) -> Ranking:
    w = dict(DEFAULT_WEIGHTS)
    if weights:
        unknown = set(weights) - set(w)
        if unknown:
            raise ValueError(f"Unknown weight(s): {', '.join(sorted(unknown))}. Use wait, work and rules.")
        w.update({k: float(v) for k, v in weights.items()})
    total_w = sum(w.values())
    if total_w <= 0:
        raise ValueError("Weights must add up to more than 0.")
    w = {k: v / total_w for k, v in w.items()}

    tasks = [s for s in pmap.steps if s.kind == "task"]
    wait = {s.id: _hours_per_month(s.wait_min, s.volume_per_month) for s in tasks}
    work = {s.id: _hours_per_month(s.work_min, s.volume_per_month) for s in tasks}
    max_wait = max((v for v in wait.values() if v is not None), default=0.0) or 1.0
    max_work = max((v for v in work.values() if v is not None), default=0.0) or 1.0

    unknown: list[str] = []
    rows: list[tuple[float, RankedStep]] = []
    for s in tasks:
        missing = [
            label
            for label, v in (("wait", s.wait_min), ("work", s.work_min), ("volume", s.volume_per_month), ("rules", s.rules), ("judgment", s.judgment))
            if v is None
        ]
        for m in missing:
            unknown.append(f"{s.id} {m}")
        wn = (wait[s.id] or 0.0) / max_wait
        kn = (work[s.id] or 0.0) / max_work
        rv = RULE_VALUE.get(s.rules or "", 0.0)
        score = round(100 * (w["wait"] * wn + w["work"] * kn + w["rules"] * rv), 1)
        human = s.judgment is True or s.judgment is None
        mode = "assist" if human else "automate"
        reasons: list[str] = []
        if wait[s.id] is not None:
            reasons.append(f"{_fmt_hours(wait[s.id])} queue hours a month ({s.wait_min:g} min wait x {s.volume_per_month:g} a month)")
        if work[s.id] is not None:
            reasons.append(f"{_fmt_hours(work[s.id])} hours of hands-on work a month")
        if s.rules:
            reasons.append(f"rule-bound: {s.rules}")
        if s.judgment is True:
            reasons.append("needs human judgment, so the agent drafts and a person decides")
        elif s.judgment is None:
            reasons.append("judgment is unknown, so a person stays in the loop until someone confirms it")
        if missing:
            reasons.append(f"provisional: unknown {', '.join(missing)}")
        rows.append(
            (
                score,
                RankedStep(
                    id=s.id,
                    name=s.name,
                    who=s.who,
                    score=score,
                    rank=0,
                    mode=mode,
                    human_in_loop=human,
                    provisional=bool(missing),
                    wait_hours_per_month=wait[s.id],
                    work_hours_per_month=work[s.id],
                    rules=s.rules,
                    reasons=reasons,
                ),
            )
        )

    # Highest score first. Ties break on step id so the same input always gives the same order.
    rows.sort(key=lambda r: (-r[0], r[1].id))
    ranked = []
    for i, (_, r) in enumerate(rows, start=1):
        r.rank = i
        ranked.append(r)

    total_wait = round(sum(r.wait_hours_per_month or 0 for r in ranked), 2)
    total_work = round(sum(r.work_hours_per_month or 0 for r in ranked), 2)
    auto_wait = round(sum(r.wait_hours_per_month or 0 for r in ranked if r.mode == "automate"), 2)
    auto_work = round(sum(r.work_hours_per_month or 0 for r in ranked if r.mode == "automate"), 2)
    share = (auto_wait / total_wait * 100) if total_wait else 0
    if total_wait:
        headline = (
            f"Work waits {_fmt_hours(total_wait)} hours a month in queues. {share:.0f}% of that waiting "
            f"({_fmt_hours(auto_wait)} hours) sits in steps an agent could run, plus {_fmt_hours(auto_work)} hours of hands-on work."
        )
    else:
        headline = (
            f"{_fmt_hours(auto_work)} of {_fmt_hours(total_work)} hours of hands-on work a month sit in steps an agent could run. "
            "Queue time is unknown."
        )
    if unknown:
        headline += " Provisional: some facts are unknown."
    return Ranking(
        revision=revision,
        weights={k: round(v, 4) for k, v in w.items()},
        steps=ranked,
        total_wait_hours_per_month=total_wait,
        total_work_hours_per_month=total_work,
        automatable_wait_hours_per_month=auto_wait,
        automatable_work_hours_per_month=auto_work,
        provisional=bool(unknown),
        unknown=unknown,
        headline=headline,
    )
