"""Data shapes shared by the parser, the ranking, the spec writer and the store."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

StepKind = Literal["start", "task", "decision", "end"]
Rules = Literal["high", "medium", "low"]
Mode = Literal["automate", "assist"]


class Step(BaseModel):
    id: str
    name: str
    kind: StepKind = "task"
    who: str | None = None
    work_min: float | None = None
    wait_min: float | None = None
    volume_per_month: float | None = None
    rules: Rules | None = None
    judgment: bool | None = None
    inputs: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    systems: list[str] = Field(default_factory=list)


class Edge(BaseModel):
    model_config = {"populate_by_name": True}

    from_: str = Field(alias="from")
    to: str
    label: str | None = None
    handoff: bool = False
    volume_per_month: float | None = None

    def key(self) -> tuple[str, str, str]:
        return (self.from_, self.to, self.label or "")


class ProcessMap(BaseModel):
    title: str | None = None
    steps: list[Step]
    edges: list[Edge]
    warnings: list[str] = Field(default_factory=list)

    def step(self, step_id: str) -> Step | None:
        return next((s for s in self.steps if s.id == step_id), None)


class Claim(BaseModel):
    """Who said a fact, in which session, and whether anyone has checked it."""

    value: object | None = None
    role: str
    session_id: str
    excerpt: str | None = None
    status: Literal["provisional", "confirmed", "pending", "disputed", "superseded"] = "provisional"
    revision: int
    at: str


class RankedStep(BaseModel):
    id: str
    name: str
    who: str | None
    score: float | None
    rank: int
    mode: Mode
    human_in_loop: bool
    provisional: bool
    wait_hours_per_month: float | None
    work_hours_per_month: float | None
    rules: Rules | None
    reasons: list[str]


class Ranking(BaseModel):
    revision: int | None = None
    weights: dict[str, float]
    steps: list[RankedStep]
    total_wait_hours_per_month: float
    total_work_hours_per_month: float
    automatable_wait_hours_per_month: float
    automatable_work_hours_per_month: float
    provisional: bool
    unknown: list[str]
    headline: str


class AgentSpec(BaseModel):
    step_id: str
    revision: int | None = None
    name: str
    goal: str
    trigger: str
    scope: str
    inputs: list[str]
    tools: list[str]
    human_approval_points: list[str]
    success_measure: str
    risks: list[str]
    mode: Mode
    provisional: bool
    open_questions: list[str]
    markdown: str
