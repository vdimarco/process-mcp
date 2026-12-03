---
project: process-map-mcp
event: Agent Stack 48 (lablab.ai), Track 02
deadline: 2026-12-13T11:00:00-05:00
status: design
---

# ISA: process-map MCP server

## Ideal State

### L3 · One sentence

An MCP server takes a process map, returns the steps worth automating first, ranked, with a draft agent spec for each, and is submitted to Agent Stack 48 by Dec 13, 11:00 Montreal.

### L2 · Summary

Any MCP client can do value-stream analysis as a tool call, and a prospect watching the demo sees that the cost sits in the waits and handoffs.

- `parse_map`, `rank_steps` and `draft_agent_spec` run over stdio and HTTP, with tests.
- The ranking is deterministic, and steps that need human judgment get an assist mode where a person approves.
- The demo runs end to end on a fictional invoice-approval map, in a video under 5 minutes.
- All code is written inside the 48-hour window, with no client data and nothing public until Vaughn approves.

### L1 · Full articulation

Most companies buy AI tools, but their operations stay the same, because nobody maps the real process before automating it. This project turns that thesis into a tool. A user or an agent hands the server a process map, either a Mermaid flowchart with swimlanes and step facts in comments, or a Markdown step table. The server parses it into structured steps with who does each one, its inputs and outputs, touch time, queue time, monthly volume and handoffs.

The ranking then shows where the time goes. It weighs wait load, work load and how rule-bound each step is, so high-volume, rule-bound steps with long queues come first. Steps that need human judgment are not dropped. They are marked for an assist mode where the agent drafts and a person decides. For any ranked step, the server writes an agent spec with goal, trigger, inputs, systems touched, human approval points, a measurable success target and risks. Template logic does this without an API key, so it is testable and repeatable.

The deliverable is a lablab submission for Track 02 (Tools & Toolkits for AI Agents): a public repo, a hosted demo, a video, slides and a cover. All code is written between Dec 11 at 11:00 and Dec 13 at 11:00 Montreal, as the rules require. The design notes in the repo predate kickoff and say so. The demo data is fictional, because the project doubles as a sales demo for Uptick.systems and must never carry client information. Pushing the repo public and deploying the demo wait for Vaughn's approval.

## Criteria

Each criterion is a yes or no, checked as written.

### Rules and safety

- **ISC-1:** No server code, tests or package scaffold is committed before Dec 11, 11:00 Montreal. Check: `git log --before` shows only `docs/`, `samples/` and `README.md` before kickoff.
- **ISC-2:** The README says which design docs came before kickoff. Check: read the README.
- **ISC-3:** The repo and demo hold only fictional data. Check: every sample file is marked FICTIONAL. A grep for every current and past client name finds nothing.
- **ISC-4:** The repo goes public and the demo is deployed only after Vaughn says yes. Check: his approval is in the session log.

### parse_map

- **ISC-5:** It parses `samples/invoice-approval.mmd` into 13 nodes (10 tasks, 1 decision, 1 start, 1 end) with the right `who` for each. Check: pytest.
- **ISC-6:** It reads every `%% @` fact (work, wait, volume, rules, judgment, inputs, outputs, systems) into typed fields, with units converted to minutes and to volume per month. Check: pytest field by field on S2 and S8.
- **ISC-7:** It marks every edge between swimlanes as a handoff. Check: pytest (S4 to S5 is a handoff, S2 to S3 is not).
- **ISC-8:** The Mermaid file and the table file give the same steps and edges. Check: pytest equality.
- **ISC-9:** A missing fact gives `null` plus a warning, never an invented value. Check: pytest on a map with the facts stripped.

### rank_steps

- **ISC-10:** On the sample, S2 and S3 rank in the top 3. Check: pytest.
- **ISC-11:** S5, S7, S8 and S10 have `human_in_loop` and the mode `assist`. Check: pytest.
- **ISC-12:** The output gives total wait hours and work hours per month, and the per-step numbers add up to the totals. Check: pytest.
- **ISC-13:** Weights can be overridden, and the same input always gives the same ranking. Check: pytest.

### draft_agent_spec

- **ISC-14:** A spec has goal, trigger, inputs, tools or systems, human approval points, success measure and risks, and none of them is empty. Check: pytest on S2 and S7.
- **ISC-15:** A judgment step's spec names at least one human approval point. Check: pytest on S7.
- **ISC-16:** It works with no API key set. Check: pytest with the environment cleared.

### Server and demo

- **ISC-17:** The server lists the three tools over stdio, and a real MCP client (Claude Code) calls all three on the sample. Check: a recorded client session.
- **ISC-18:** The HTTP transport answers at a public demo URL. Check: a call from outside this machine.
- **ISC-19:** The full test suite passes on a clean clone with `uv run pytest`. Check: run it in a fresh directory.

### Submission

- **ISC-20:** The video is under 5 minutes, MP4 or MOV, under 300 MB, and shows map, rank, spec and the thesis line. Check: ffprobe.
- **ISC-21:** The title is 50 characters or fewer, the short description 255 or fewer, and the long description 100 words or more. Check: character count.
- **ISC-22:** Slides (PDF), a 16:9 cover, the repo URL and the demo URL are on the form, and it is submitted by Dec 13, 09:00 Montreal. Check: a screenshot of the lablab submission page.

## Open questions

- Does a working day mean 8 hours (affects `d` to minutes)? Default 8h.
- Which host gives a free public HTTP MCP endpoint with the least setup? Decide before kickoff.
- Is a sponsor prize (Wellknown, Sandcovery) worth chasing? Decide at kickoff.
