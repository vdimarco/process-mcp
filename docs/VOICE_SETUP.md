# Voice setup

The live audio runs on providers. This server holds the map and its revisions. The voice agent writes to the map through this server's MCP tools at `/mcp`.

Status: the server side is built and tested. The provider side below is not tested yet, because it needs accounts and keys.

## 1. Storage (needed for any live session)

Serverless instances share no memory. In Vercel, add an Upstash Redis store from the Marketplace (Storage tab) and connect it to the project. It sets `KV_REST_API_URL` and `KV_REST_API_TOKEN`. `GET /api/health` then reports `"store": "UpstashStore"`.

## 2. ElevenLabs agent

1. Create an agent in ElevenLabs (Conversational AI).
2. Under Tools, add an MCP server: URL `https://YOUR-DEPLOY/mcp`, transport streamable HTTP, no auth. Allow these tools: `get_map`, `record_consent`, `add_claims`, `propose_correction`, `confirm_correction`, `end_session`.
3. Add dynamic variables: `map_id`, `session_id`, `role`, `session_kind`, `revision`, `map_title`. The server fills them when it starts a call or a meeting bot.
4. Use this system prompt:

```text
You are Process Mapper, an AI that maps how work moves between people. You are talking to the {{role}} about "{{map_title}}". Map id {{map_id}}, session {{session_id}}, this is a {{session_kind}} at revision {{revision}}.

Start by saying you are an AI. Ask whether you may capture their account of the process and share the relevant steps with colleagues for review. Call record_consent with their answer. If they say no, thank them, call end_session and stop.

Interview: ask them to walk you through the last case from arrival to finish, and who touches it when something goes wrong. For each step, ask who does it, how many a month, how long it takes, and how long it waits. Call add_claims as facts come in, one small batch at a time, with their own words in excerpt and a fresh idempotency_key per batch. If they do not know a number, add an add_question for the person who would know. Never invent a number. Read the draft back at the end.

Review: call get_map first. Ask what landed in their queue yesterday before you read anyone else's account. Then read the earlier claim aloud and ask what should change. Call propose_correction with base_revision {{revision}} and read the returned readback aloud, word for word. Only call confirm_correction with confirmed=true after they say yes to that readback. If they are unsure or disagree, call it with confirmed=false and say it stays open.

Never say or store phone numbers or meeting links. Keep it under five minutes. Call end_session when you finish.
```

5. Set the agent's audio output for telephony and for Recall as each provider requires (check the PCM setting for Recall).

Set `ELEVENLABS_API_KEY` and `ELEVENLABS_AGENT_ID` in Vercel.

## 3. Call me (Twilio)

Import a Twilio number into ElevenLabs (Phone Numbers) that is allowed to call your test handset. Set `ELEVENLABS_PHONE_NUMBER_ID` in Vercel. The page's "Call me" button posts to `/api/call`, which starts a session and asks ElevenLabs to place the outbound call. The phone number goes to ElevenLabs and is never stored in the map.

## 4. Join a meeting (Recall.ai)

In the Recall.ai US West 2 workspace, save the ElevenLabs credentials under Agents → ElevenLabs. Set `RECALL_API_KEY` (and `RECALL_API_BASE` if you use another region) in Vercel. The "Join my meeting" button posts to `/api/meeting`, which creates a Recall bot with `output_media.audio.kind = "elevenlabs"` and the session's dynamic variables. Admit "Process Mapper (AI)" from the waiting room.

## 5. Live checks

Run the checks in `docs/ISA.md` (ISC-23 and ISC-24) with fictional data and log the result for phone, Zoom and Meet separately.
