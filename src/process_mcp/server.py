"""The MCP server: three analysis tools plus the operations a voice agent uses to build and review a map.

Run over stdio with ``uv run process-mcp`` (or ``python -m process_mcp.server``).
The hosted app in ``app/main.py`` serves the same server over streamable HTTP at ``/mcp``.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from . import service as svc

INSTRUCTIONS = """Process Map MCP maps how work moves between people, then shows where an agent would help.

Analysis (works on a map file or a stored map revision):
1. parse_map reads a Mermaid flowchart (subgraph = who, %% @ID fact lines) or a Markdown step table.
2. rank_steps scores each task 0 to 100 from queue time, hands-on time and how rule-bound it is.
   Steps that need judgment get mode "assist": the agent drafts and a person decides.
3. draft_agent_spec writes the agent spec for one step: goal, trigger, scope, systems,
   human approval points, success measure and risks. No API key needed.

Voice interviews and reviews (for a voice agent such as an ElevenLabs agent on a call or in a meeting):
- create_map, then start_session(kind="interview"). Ask the participant for consent and call
  record_consent before you capture anything. Add what they say with add_claims, quoting their words in `excerpt`.
- To check a claim with someone else, start_session(kind="review"), get consent, get_map, then
  propose_correction. Read the returned `readback` aloud. Only call confirm_correction with confirmed=true
  after the reviewer says yes to that readback. If they disagree or are unsure, call it with confirmed=false.
- Never put phone numbers or meeting links into claims.
Always pass map_id and revision to rank_steps and draft_agent_spec so results are tied to a revision."""

mcp = MCPServer(name="process-map-mcp", title="Process Map MCP", instructions=INSTRUCTIONS, version="0.1.0")

Source = Annotated[str | None, Field(description="A process map as Mermaid flowchart text or a Markdown step table. Leave empty when you pass map_id.")]
MapId = Annotated[str | None, Field(description="A stored map's id. Leave empty when you pass source.")]
Revision = Annotated[int | None, Field(description="Which revision of the stored map. Defaults to the latest.")]
ChangeList = Annotated[
    list[dict[str, Any]],
    Field(
        description=(
            "Changes. Each has op and its fields: "
            "add_step {step: {id, name, who, kind, work_min, wait_min, volume_per_month, rules, judgment, inputs, outputs, systems}}; "
            "set_fact {step_id, field, value}; add_edge {edge: {from, to, label, volume_per_month}}; remove_edge {edge: {from, to}}; "
            "set_edge_volume {edge: {from, to}, value}; add_question {value, owner, step_id}; resolve_question {question_id or step_id}. "
            "Add excerpt with the speaker's own words."
        )
    ),
]


@mcp.tool(title="Parse a process map")
def parse_map(
    source: Annotated[str, Field(description="Mermaid flowchart text or a Markdown step table.")],
    format: Annotated[Literal["auto", "mermaid", "table"], Field(description="Map format. auto detects it.")] = "auto",
) -> dict[str, Any]:
    """Read a process map into steps (who, work and wait minutes, volume per month, rules, judgment,
    inputs, outputs, systems) and edges (a handoff is an edge between two owners). A missing fact is
    null plus a warning: the parser never guesses a number."""
    return svc.op_parse(source, format)


@mcp.tool(title="Rank steps for agent fit")
def rank_steps(
    source: Source = None,
    map_id: MapId = None,
    revision: Revision = None,
    weights: Annotated[dict[str, float] | None, Field(description="Optional weights for wait, work and rules. Default 0.4, 0.3, 0.3.")] = None,
) -> dict[str, Any]:
    """Score each task step 0 to 100 for agent fit, highest first, with total queue and work hours per month.
    Judgment steps get mode assist and human_in_loop true. Unknown facts make the ranking provisional."""
    return svc.op_rank(source, map_id, revision, weights)


@mcp.tool(title="Draft an agent spec for one step")
def draft_agent_spec(
    step_id: Annotated[str, Field(description="The task step to write a spec for, for example S2.")],
    source: Source = None,
    map_id: MapId = None,
    revision: Revision = None,
    context: Annotated[str | None, Field(description="Optional notes from the requester to carry into the spec.")] = None,
) -> dict[str, Any]:
    """Write an agent spec for one step: goal, trigger, scope (how many cases reach it), tools and systems,
    human approval points, success measure, risks and open questions. Deterministic, no API key."""
    return svc.op_spec(step_id, source, map_id, revision, context)


@mcp.tool(title="Create a map")
def create_map(
    title: Annotated[str, Field(description="A short name for the process.")],
    source: Annotated[str | None, Field(description="Optional Mermaid or table map to import. Leave empty to start blank for an interview.")] = None,
) -> dict[str, Any]:
    """Create a stored map, blank or imported from a map file. Returns map_id and revision."""
    return svc.op_create_map(title, source)


@mcp.tool(title="List maps")
def list_maps() -> list[dict[str, Any]]:
    """List stored maps with their latest revision."""
    return svc.op_list_maps()


@mcp.tool(title="Get a map revision")
def get_map(map_id: str, revision: Revision = None, session_id: Annotated[str | None, Field(description="A session on this map, if you have one.")] = None) -> dict[str, Any]:
    """Get a map at a revision with who said each fact, open questions and pending corrections."""
    return svc.op_get_map(map_id, revision, session_id)


@mcp.tool(title="Start an interview or review session")
def start_session(
    map_id: str,
    role: Annotated[str, Field(description="The participant's role, for example AP Manager. Never a phone number.")],
    kind: Annotated[Literal["interview", "review"], Field(description="interview adds claims to the draft; review proposes corrections.")],
    channel: Annotated[str, Field(description="phone, meeting or api.")] = "api",
    scope: Annotated[list[str] | None, Field(description="For a review, the step ids this reviewer may correct.")] = None,
) -> dict[str, Any]:
    """Open a session bound to this map. It starts as invited: call record_consent once the participant answers."""
    return svc.op_start_session(map_id, role, kind, channel, scope)


@mcp.tool(title="Record consent")
def record_consent(map_id: str, session_id: str, accepted: bool) -> dict[str, Any]:
    """Record whether the participant agreed to have their account captured and shared for review.
    A declined session cannot add anything, and the map stays at its last confirmed state."""
    return svc.op_consent(map_id, session_id, accepted)


@mcp.tool(title="Add interview claims")
def add_claims(
    map_id: str,
    session_id: str,
    changes: ChangeList,
    idempotency_key: Annotated[str | None, Field(description="Reuse the same key on a retry so nothing is added twice.")] = None,
) -> dict[str, Any]:
    """Add what an interviewee said to the draft. Makes a new revision. Every claim keeps its speaker's role,
    session and excerpt, and stays provisional until someone reviews it."""
    return svc.op_add_claims(map_id, session_id, changes, idempotency_key)


@mcp.tool(title="Propose a correction")
def propose_correction(
    map_id: str,
    session_id: str,
    base_revision: Annotated[int, Field(description="The revision the reviewer is looking at.")],
    changes: ChangeList,
    idempotency_key: Annotated[str, Field(description="A key for this proposal. A retry with the same key returns the same correction.")],
    excerpt: Annotated[str | None, Field(description="The reviewer's own words.")] = None,
) -> dict[str, Any]:
    """Propose a change from a reviewer. It stays pending. Read the returned readback aloud and ask the
    reviewer to confirm it before calling confirm_correction."""
    return svc.op_propose(map_id, session_id, base_revision, changes, idempotency_key, excerpt)


@mcp.tool(title="Confirm or dispute a correction")
def confirm_correction(
    map_id: str,
    session_id: str,
    correction_id: str,
    confirmed: Annotated[bool, Field(description="true only after the reviewer said yes to the readback.")],
    note: str | None = None,
    owner: Annotated[str | None, Field(description="If disputed, who should settle it.")] = None,
) -> dict[str, Any]:
    """Apply a pending correction after an explicit yes, making a new revision that keeps both sources.
    confirmed=false keeps it open as a dispute. A review based on an older revision that clashes with a
    newer change comes back as stale and changes nothing."""
    return svc.op_confirm(map_id, session_id, correction_id, confirmed, note, owner)


@mcp.tool(title="End a session")
def end_session(map_id: str, session_id: str) -> dict[str, Any]:
    """End a session. Anything still pending stays pending."""
    return svc.op_end_session(map_id, session_id)


@mcp.tool(title="Compare two revisions")
def compare_revisions(map_id: str, from_revision: int, to_revision: Revision = None) -> dict[str, Any]:
    """Show what changed between two revisions, with who said what, and the work and wait hours before and after."""
    return svc.op_compare(map_id, from_revision, to_revision)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
