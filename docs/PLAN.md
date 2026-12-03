# Plan: process-map MCP server

Status: design only. The event rules say all building happens in the 48-hour window (Dec 11, 11:00 to Dec 13, 11:00 Montreal). See `RULES.md`. Before kickoff, this repo holds only docs and sample data.

## The pitch

Most companies buy AI tools, but their operations stay the same, because nobody maps the real process before automating it. This MCP server takes a process map and returns the steps worth automating first, with a draft agent spec for each one. Any MCP client (Claude, Cursor, an agent) can then do value-stream analysis as a tool call.

Track: **Track 02, Tools & Toolkits for AI Agents** (MCP servers are named in the track).

It also works as a sales demo for Uptick.systems AI BizOps. A prospect sees their own process ranked in minutes. Public repo and demo use **fictional data only**.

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
- Demo URL: a small page that sends a pasted map to the tools and shows the ranked table with the Mermaid render. **Deploying needs Vaughn's approval.**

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
| Thu 11:00 to 12:00 | Kickoff and Q&A. Check the event form for anything that changed. Check Wellknown and Sandcovery fit. |
| Thu 12:00 to 18:00 | Scaffold. `parse_map` for Mermaid and tables, with tests on both samples. MCP server on stdio, tested from Claude. |
| Thu evening | `rank_steps`, with tests, tuned on the sample. |
| Fri morning | `draft_agent_spec`, with tests. End-to-end run in an MCP client. |
| Fri afternoon | HTTP transport and the demo page. Ask Vaughn before going public with the repo and before deploying. |
| Fri evening | A second fictional map (employee onboarding or support ticket triage) to show it generalizes. README and architecture diagram. |
| Sat 06:00 to 09:00 | Record the video (under 5 minutes), slides as PDF, 16:9 cover image. Submit by 09:00. Hard deadline 11:00. |

## Cut list if time runs short

Cut in this order: the LLM polish, the second sample map, the demo page (fall back to a hosted MCP endpoint plus a recorded client session), the table input format.

## Before kickoff (allowed: not building)

- Dec 3, 09:00: Vaughn enrolls on lablab.
- Pick the hosting target and confirm the free tier.
- Outline the video script: problem, map, rank, spec, "map the value stream before you build the agent".
