# Plan: process-map MCP server

Status: design only. The event rules say all building happens in the 48-hour window (from Dec 11 at 11:00 Montreal, with a planning cutoff of Dec 13 at 10:00). See `RULES.md`. Before kickoff, this repo holds only docs and sample data.

## The pitch

Ask the manager how invoice entry works. Then ask the clerk which invoices they actually key. Process Map MCP turns those conversations into a reviewable map and gives another agent the revised scope for automation. The hiring question is concrete: how much manual work would a pilot actually reach?

Track 02, Tools & Toolkits for AI Agents. Voice is the main input. The same map remains available as structured data to other MCP clients. Use fictional data throughout the demo.

## Voice and review flow

| Entry | Proposed transport | First live check at kickoff |
|---|---|---|
| Call me | ElevenLabs agent on a Twilio number enabled for outbound calls. The participant requests their own callback. | A test handset rings, the participant speaks and hears a relevant follow-up, and the resulting draft appears. |
| Join Zoom | Recall.ai joins a host-provided link as a named AI participant and connects both directions of meeting audio to ElevenLabs. | Admit the bot to a private Zoom room. Have the clerk interrupt or correct a readback, then check the resulting revision. |
| Join Google Meet | Same Recall.ai integration with a Meet link. | Repeat in a separate private Meet room with a new session. Check audibility in both directions and that ending the session removes the bot. |

Use the [US West 2 workspace](https://us-west-2.recall.ai/dashboard/agents/elevenlabs) for both meeting platforms. In its ElevenLabs settings, select the data residency of the ElevenLabs agent. Recall’s workspace region and ElevenLabs’ data residency are separate settings. For the callback, check for an existing Twilio voice number or verified outbound caller ID before provisioning a number.

First-hour dependencies are an ElevenLabs agent and credentials, a Twilio number permitted to call the test handset, a Recall workspace connected to that agent, and a host for each test room. Verify the agent’s PCM setting for Recall and actual telephone audio independently. The providers handle the live audio connection. Our service handles map operations and session state. [ElevenLabs outbound call API](https://elevenlabs.io/docs/api-reference/integrations/twilio/outbound-call) · [Recall meeting platforms](https://docs.recall.ai/docs/meeting-agents-overview) · [Recall’s ElevenLabs integration](https://docs.recall.ai/docs/meeting-agents-elevenlabs)

Each session starts with the agent introducing itself and asking permission to capture and share process notes. Only open the reviewer session after that participant accepts. Start with the reviewer’s own walkthrough, then read back specific differences. A declined or missed callback, rejected meeting admission or interrupted session leaves the map at its last confirmed state. Offer a fresh session against that revision.

The primary demo follows a requested callback with a separate clerk review in Zoom or Meet. Both meeting routes get their own live check. If phone provisioning delays the first interview, use an admitted meeting for the interview and label phone pending until it passes. The [role cards](../samples/voice-rehearsal.md) and [run of show](VIDEO.md) cover the same story.

## MCP operations for voice

- Create a draft with stable map and step IDs from elicited claims. Each claim carries its role, session, source turn or excerpt, and review status. Capture steps, owners, handoffs, exceptions and missing facts. Ask which speaker owns an account when meeting audio is ambiguous.
- Retrieve the exact revision and its open questions when a stakeholder joins. Bind the invited reviewer to their session and scope. Keep phone numbers and meeting URLs out of exported maps.
- Propose a field or edge correction against that revision. Display it beside the earlier account. Apply the change after explicit readback confirmation and keep both sources. A disagreement remains visible for a named owner. A retry must not duplicate an edit and a stale review must be reconciled before it can replace a newer one.
- Persist revisions and review decisions in durable storage across provider callbacks and serverless instances. Limit each session to its assigned map. Run ranking and spec drafting against an explicit revision and return that revision with the result. Surface unknown metrics as unknown and mark partial rankings as provisional.

## Tools

### `parse_map(source, format?)`

Input: Mermaid flowchart text or a Markdown step table (`format` is `mermaid`, `table` or `auto`).

Output: `{ steps: Step[], edges: Edge[], warnings: string[] }`.

`Step` = `id, name, kind (start|task|decision|end), who, work_min, wait_min, volume_per_month, rules (high|medium|low|null), judgment (bool|null), inputs[], outputs[], systems[]`.
`Edge` = `from, to, label, handoff (true when who changes)`.

A missing fact is `null` plus a warning. The parser never guesses a number.

### `rank_steps(steps, edges, weights?)`

Scores each task step from 0 to 100. Starting formula (tune it in the window against the sample):

- wait load = wait hours x volume per month (40%)
- work load = work hours x volume per month (30%)
- rule-bound = high 1.0, medium 0.5, low 0.1 (30%)

Loads are normalized across the map. Steps with `judgment: true` get the flag `human_in_loop` and the mode `assist` (the agent drafts, a person decides). Other steps get the mode `automate`. The output also gives per-step and total hours per month, so the demo can say "X hours of waiting a month sit in steps an agent could do".

### `draft_agent_spec(step, context?)`

Writes an agent spec for one ranked step: goal, trigger, inputs, tools or systems it touches, human approval points, success measure (for example, wait cut from 1d to 1h at 900 per month), and risks. It is deterministic and template-driven, so it can be tested offline. An optional LLM pass adds polish, but the tool must work without an API key.

## Map format

Mermaid stays valid Mermaid, so the same file renders on GitHub:

- `flowchart LR` must be line 1. Mermaid 11 (mermaid-cli 12.2.0) fails with a parse error if comments come before it, so header comments go after it.
- `subgraph` = who (one swimlane per role).
- Node shapes: `[]` task, `{}` decision, `([ ])` start or end.
- An edge between subgraphs is a handoff.
- Step facts sit in Mermaid comments: `%% @S2 work: 6m | wait: 1d | volume: 900/mo | rules: high | judgment: no | inputs: a, b | outputs: c | system: ERP`.
- Units: `m`, `h`, `d` (1d = 8 working hours; confirm this in the window). Volume is `N/mo`, `N/wk` or `N/day`.

The step table uses the same columns. See `samples/invoice-approval.md`.

## Stack (decide at kickoff, default below)

- Python 3.12+, `uv`, and the official `mcp` SDK (FastMCP). This is the same stack as reachy-mini-mcp.
- Transports: stdio for local clients, and streamable HTTP for the hosted demo URL.
- `pytest` with fixtures from `samples/`.
- Demo URL: a small page for requesting a callback, joining a meeting, viewing the attributed map, and comparing the reviewed revision with the draft. **Deploying needs Vaughn's approval.**

## Hosting: Vercel (decided 2026-12-03)

One FastAPI app runs as a single Vercel Function. Vercel finds the `app` instance in `app/main.py` without extra config. That one app serves:

- `/mcp`: the FastMCP streamable-HTTP app, mounted with `stateless_http=True` and `json_response=True`. Serverless instances share no memory, so each request has to stand alone.
- `/api/*`: plain JSON routes that the demo page calls.
- `/`: the static demo page through `app.frontend()`, served from the CDN.

Why Vercel: the account is already connected ("vdimarco's projects"), it's free, there's one deploy, the page and the MCP endpoint share one URL, and the Vercel MCP tools in this harness can read deploy logs.

Runner-up: a Hugging Face Space with Gradio `launch(mcp_server=True)`, which gives a UI and an MCP endpoint in one file. It lost because no HF account is set up or logged in here, the Space would sleep when idle, and a Gradio UI would look generic in the video.

Caveats:
- The Hobby plan is for non-commercial use. A hackathon demo fits. If this becomes a sales demo for Uptick, move it to a Pro team or self-host.
- The Vercel CLI isn't installed. Use `bunx vercel` (CLI 48.1.8 or later) or the Vercel MCP deploy tool. Run `vercel dev` locally before the first deploy.
- Fallback if the MCP SDK fights the serverless runtime: deploy only the `/api` routes and page on Vercel, and show MCP over stdio in the video.

## 48-hour schedule (Montreal time)

| When | Work |
|---|---|
| Fri 11:00 to 12:00 | After the kickoff briefing, verify the event form, provider access and permissions. Open a test handset and two private rooms. Prove a two-way exchange on each route as access becomes available. |
| Fri afternoon | Ship one vertical slice: voice interview, structured draft, durable revision and readback. Get it working from a blank map. |
| Fri evening | Connect a second participant by a different route. Exercise confirm, correct, disagree, decline and duplicate callback. |
| Sat morning | Finish remaining transport checks, then run parse, rank and spec in a real MCP client on the reviewed revision. Test both original import fixtures. |
| Sat afternoon | Finish the map comparison and pilot brief, deploy with approval and exercise the public judge path with fictional data. |
| Sat evening | Rehearse twice with separate participants, including an unexpected correction. Record a successful phone and meeting exchange while both people are available. |
| Sun 06:00 to 09:00 | Record final video under five minutes, export slides and cover, verify the demo from outside the workspace and submit by 09:00. The live dashboard lists a 10:00 cutoff. |

Cut optional LLM polish, the second process example and cosmetic UI work first. Keep the second-person review, source history and visible workload correction in the demo.
