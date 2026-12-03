# Video script outline

Target: 4:00 to 4:30. Hard limit under 5:00, MP4, under 300 MB (ISC-20). Record Sat 06:00 to 08:00 Montreal.

All data on screen is the fictional invoice-approval map. No client names, no real screens.

Numbers marked `[from rank_steps]` come from the real tool output on recording day. Don't fill them in by hand.

## Beats

| # | Time | Beat | On screen | Voice-over (draft) |
|---|---|---|---|---|
| 1 | 0:00 to 0:20 | Hook | The rendered map, `samples/invoice-approval.png` | "This invoice takes about 25 minutes of real work. It takes 10 days to get paid. Where do the other nine and a half days go?" |
| 2 | 0:20 to 0:50 | Problem | One slide with the thesis line | "Most companies buy AI tools, but their operations stay the same, because nobody maps the real process first. So agents get built for the wrong steps." |
| 3 | 0:50 to 1:30 | The map | The `.mmd` file next to its render. Zoom on one `%% @S2` fact line. | "This is a normal Mermaid flowchart. Swimlanes are who does the work. Comment lines carry the facts: touch time, wait time, volume, how rule-bound the step is. It still renders on GitHub." |
| 4 | 1:30 to 2:10 | `parse_map` | Claude Code calls the tool. The JSON result shows 13 nodes and the handoff edges. | "I give it to Claude. It calls `parse_map` and gets back structured steps. Every handoff between people is flagged, because that is where work waits." |
| 5 | 2:10 to 3:00 | `rank_steps` | The ranked table on the demo page. Highlight the top 3 and the assist rows. | "`rank_steps` weighs wait, work and how rule-bound each step is. Keying and matching come out on top: `[from rank_steps]` hours of waiting a month. The approvals are marked assist. The agent drafts, a person still decides." |
| 6 | 3:00 to 3:40 | `draft_agent_spec` | The spec for S2 and the spec for S7, side by side | "For each step, `draft_agent_spec` writes the agent brief: trigger, inputs, systems, where a human approves, and a success target, like wait cut from a day to an hour at 900 invoices a month. No API key needed." |
| 7 | 3:40 to 4:05 | It's a tool, not a demo | The hosted `/mcp` URL in a client config, then a second fictional map ranked | "It's an MCP server, so any agent can run this analysis. Here it is on a different process." (Cut the second map if it got cut in the build.) |
| 8 | 4:05 to 4:20 | Close | Thesis line, repo URL, demo URL | "Map the value stream before you build the agent." |

## Recording notes

- Record the screen at 1920x1080. The cover and slides are 16:9 too.
- Record beats 4 to 7 live against the deployed demo if it's up. Otherwise record locally over stdio, which is the PLAN fallback.
- Record the voice-over separately and cut to it. Clean the audio before the final export.
- Check with `ffprobe`: duration, container, size.

## Judging criteria and where each one shows

- Technical execution: beats 4 to 6, real tool calls with no mock-ups.
- Innovation: beat 3, a process map as plain Mermaid that an agent can read.
- Practical utility: beat 1, the 25 minutes against 10 days, and the success target in beat 6.
- Demonstrated functionality: beat 7, a second map and a hosted endpoint.

## Open

- Voice: Vaughn's own voice or the DA voice? Default: Vaughn's.
- Does the 10-day number hold up once `rank_steps` computes it? If it changes, change the hook line.
