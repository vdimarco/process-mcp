"""The MCP server: three analysis tools plus the operations a voice agent uses to build and review a map.

Run over stdio with ``uv run process-mcp`` (or ``python -m process_mcp.server``).
The hosted app in ``app/main.py`` serves the same server over streamable HTTP at ``/mcp``.
"""

from __future__ import annotations

from pathlib import Path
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
Always pass map_id and revision to rank_steps and draft_agent_spec so results are tied to a revision.
export_map writes any revision back out as Mermaid or a Markdown table.
Resources: the fictional invoice-approval sample in both formats and the map format guide.
Prompts: map_interview, review_call and automation_brief."""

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


@mcp.tool(title="Export a map")
def export_map(
    source: Source = None,
    map_id: MapId = None,
    revision: Revision = None,
    format: Annotated[Literal["mermaid", "table"], Field(description="mermaid for a flowchart, table for a Markdown step table.")] = "mermaid",
) -> dict[str, Any]:
    """Write a map, or a stored map at a revision, as a Mermaid flowchart or a Markdown step table.
    The text reads back through parse_map, so a reviewed map can be saved, edited and loaded again."""
    return svc.op_export(source, map_id, revision, format)


# --- Resources --------------------------------------------------------------------

SAMPLES = Path(__file__).resolve().parents[2] / "samples"

FORMAT_GUIDE = """# Process map format

Mermaid (first line `flowchart LR`):
- `subgraph` = who does the step (one swimlane per role or team)
- `[Task]`, `{Decision?}`, `([Start or end])`
- An edge between two swimlanes is a handoff. Label branches: `D1 -- yes --> S6`.
- Facts go at the end, one line per step:
  `%% @S2 work: 6m | wait: 1d | volume: 900/mo | rules: high | judgment: no | inputs: invoice PDF | outputs: ERP draft | system: ERP`
- Units: m, h, d (a working day is 8 hours), wk. Volume per day, wk, mo or yr.

Markdown table: columns ID, Step, Who, Work, Wait, Volume, Rules, Judgment, Inputs, Outputs, System, Next.
In Next, separate targets with `;` and label a branch as `yes: S6`.

A missing fact stays empty. The parser warns and never guesses a number.
"""


def _sample(name: str) -> str:
    path = SAMPLES / name
    return path.read_text(encoding="utf-8") if path.exists() else ""


@mcp.resource("process-map://samples/invoice-approval.mmd", name="invoice-approval-mermaid", title="Sample map: invoice approval (Mermaid)", mime_type="text/plain")
def sample_mermaid() -> str:
    """A fictional invoice-approval process with 13 steps, as a Mermaid flowchart with fact lines."""
    return _sample("invoice-approval.mmd")


@mcp.resource("process-map://samples/invoice-approval.md", name="invoice-approval-table", title="Sample map: invoice approval (table)", mime_type="text/markdown")
def sample_table() -> str:
    """The same fictional process as a Markdown step table."""
    return _sample("invoice-approval.md")


@mcp.resource("process-map://guide/format", name="format-guide", title="Map format guide", mime_type="text/markdown")
def format_guide() -> str:
    """How to write a map the parser can read."""
    return FORMAT_GUIDE


# --- Prompts ----------------------------------------------------------------------


@mcp.prompt(title="Interview a process owner")
def map_interview(process: str, role: str) -> str:
    """Script for a voice agent that maps a process with the person who owns it."""
    return (
        f"You are mapping the process '{process}' with the {role}. Be brief and friendly.\n"
        "1. Call create_map, then start_session(kind='interview', role=the participant's role).\n"
        "2. Ask for consent to record their account and share it for review. Call record_consent with their answer. "
        "If they decline, stop.\n"
        "3. Walk the process in order. For each step ask: who does it, how long the hands-on work takes, how long it waits "
        "before someone starts it, how many times a month it happens, and whether it follows fixed rules or needs judgment.\n"
        "4. Add each answer with add_claims. Put their own words in excerpt. Never guess a number: leave it empty and "
        "add_question instead.\n"
        "5. Before you end, read back the three steps with the most waiting and ask if those numbers sound right.\n"
        "6. Call end_session, then rank_steps with map_id."
    )


@mcp.prompt(title="Check a map with a second person")
def review_call(map_id: str, role: str) -> str:
    """Script for a voice agent that checks a draft map with someone who does the work."""
    return (
        f"You are checking map {map_id} with the {role}.\n"
        "1. start_session(kind='review'), ask for consent, record_consent.\n"
        "2. get_map and read out only the steps this person does, with their numbers.\n"
        "3. When they correct something, call propose_correction with their words in excerpt. Read the returned readback "
        "aloud word for word and ask: is that right?\n"
        "4. Call confirm_correction with confirmed=true only after a clear yes. If they hesitate or say no, call it with "
        "confirmed=false and name who should settle it.\n"
        "5. End with compare_revisions so they hear what changed."
    )


@mcp.prompt(title="Write an automation brief")
def automation_brief(map_id: str) -> str:
    """Turn a reviewed map into a one-page brief: where the time goes and what to automate first."""
    return (
        f"Use map {map_id}.\n"
        "1. Call rank_steps with map_id. Quote the headline.\n"
        "2. Call draft_agent_spec for the top two steps in automate mode and the top step in assist mode.\n"
        "3. Write a one-page brief: where the hours go, the first agent to build and why, what a person still approves, "
        "how to measure success, and any open questions or unconfirmed facts. Say which facts are still provisional."
    )


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
