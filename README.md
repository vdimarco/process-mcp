# Process Map MCP

A voice agent calls a process owner or joins Zoom or Google Meet, maps how work moves between people, and asks the people doing the work to check the map. An MCP client can then rank the steps and draft an automation brief from a specific map revision.

Built for Agent Stack 48, Track 02 (Tools & Toolkits for AI Agents). All data in this repo is fictional.

**Live demo:** https://process-mcp.vercel.app · **MCP endpoint:** `https://process-mcp.vercel.app/mcp`

## Quick start

No install needed. Point any MCP client that speaks streamable HTTP at the hosted endpoint.

Claude Code:

```bash
claude mcp add --transport http process-map https://process-mcp.vercel.app/mcp
```

Claude Desktop, Cursor or another client (`mcpServers` config):

```json
{ "mcpServers": { "process-map": { "type": "http", "url": "https://process-mcp.vercel.app/mcp" } } }
```

Then ask: *"Read the invoice-approval sample resource, rank its steps, and draft an agent spec for the top one."*

## What it does

Most teams buy AI tools, but their operations stay the same, because nobody maps the real process first. The manager's account of a process is often not what the clerk does every day. Process Map MCP keeps both accounts, with who said what, and only changes the map when the person doing the work confirms a readback.

The MCP server has three analysis tools:

| Tool | What it does |
|---|---|
| `parse_map` | Reads a Mermaid flowchart (one swimlane per role, step facts in `%% @ID` comments) or a Markdown step table into steps and edges. A missing fact is `null` plus a warning. It never guesses a number. |
| `rank_steps` | Scores each task 0 to 100 from queue time, hands-on time and how rule-bound it is. Steps that need judgment get mode `assist`, so the agent drafts and a person decides. |
| `draft_agent_spec` | Writes an agent spec for one step: goal, trigger, scope, systems, human approval points, success measure and risks. Template logic, so it works with no API key. |
| `export_map` | Writes a map, or any stored revision, back out as Mermaid or a Markdown table. The output reads back through `parse_map` unchanged. |

And the session tools a voice agent uses: `create_map`, `start_session`, `record_consent`, `add_claims`, `get_map`, `propose_correction`, `confirm_correction`, `end_session`, `compare_revisions` and `list_maps`.

It also serves:

- **Resources:** the fictional invoice sample as Mermaid (`process-map://samples/invoice-approval.mmd`) and as a table (`process-map://samples/invoice-approval.md`), and the map format guide (`process-map://guide/format`).
- **Prompts:** `map_interview` (interview a process owner), `review_call` (check the map with a second person, with readback before any change) and `automation_brief` (a one-page brief from a reviewed revision).

Limits: a map can be up to 200,000 characters and 500 steps.

### The demo story

1. The AP manager describes invoice approval on a call. Every invoice seems to go through manual entry: 900 a month at 6 minutes, so 90 hours a month. That is revision 1, marked provisional.
2. The AP clerk reviews it in a separate meeting: 300 invoices arrive through a structured feed and skip manual entry. The agent reads the change back. The clerk confirms. That is revision 2, with both accounts kept.
3. An MCP client ranks revision 2 and drafts the spec for manual entry. It now covers 600 invoices and 60 hours a month, and the controller still approves invoices over $5,000.

`POST /api/scenario` (the "Play" button on the demo page) runs those two sessions through the same operations the voice agent calls.

## Run it

```bash
uv sync
uv run pytest                      # 37 tests
uv run process-mcp                 # MCP over stdio
uv run uvicorn app.main:app        # demo page at /, MCP over HTTP at /mcp, JSON API at /api
```

Add it to Claude Code:

```bash
claude mcp add process-map -- uv run --directory /path/to/process-mcp process-mcp
claude mcp add --transport http process-map https://YOUR-DEPLOY/mcp
```

## Layout

- `src/process_mcp/parse.py`, `rank.py`, `spec.py`: the three analysis tools.
- `src/process_mcp/review.py`: revisions, claims with sources, consent, corrections, readback, disputes, idempotent retries and stale-review checks.
- `src/process_mcp/store.py`: storage. Upstash Redis (Vercel KV) when `KV_REST_API_URL` and `KV_REST_API_TOKEN` are set, otherwise JSON files in `PROCESS_MCP_DATA_DIR`. Every write is compare-and-set.
- `src/process_mcp/export.py`: writes a map back to Mermaid or a table.
- `src/process_mcp/server.py`: the MCP server, its resources and prompts.
- `app/main.py`: the FastAPI app for Vercel. `public/index.html`: the demo page.
- `docs/VOICE_SETUP.md`: how to connect the ElevenLabs agent, Twilio and Recall.ai.

## Timeline

The design notes in `docs/` (PLAN, ISA, RULES, VIDEO) and the fictional samples in `samples/` were written before the kickoff on December 11 at 11:00 Montreal time. All code was written during the 48-hour build window, as the git history shows.

- [Build plan and transport choices](docs/PLAN.md)
- [Acceptance criteria](docs/ISA.md)
- [Event rules and submission timing](docs/RULES.md)
- [Voice setup](docs/VOICE_SETUP.md)
- [Original invoice process as a table](samples/invoice-approval.md) and [as Mermaid](samples/invoice-approval.mmd)
- [Rehearsal role cards](samples/voice-rehearsal.md) and [judges' run of show](docs/VIDEO.md)
