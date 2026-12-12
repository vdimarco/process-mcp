"""The hosted app: MCP over streamable HTTP at /mcp, a JSON API at /api, and the demo page.

Vercel finds ``app`` in this file. Locally: ``uv run uvicorn app.main:app --reload``.
"""

from __future__ import annotations

import os
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field

# Make src/ importable even when the platform does not install the package itself.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from process_mcp import scenario
from process_mcp import service as svc
from process_mcp.parse import MapParseError
from process_mcp.review import ReviewError
from process_mcp.server import mcp

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
SAMPLES = ROOT / "samples"

# Stateless JSON responses: serverless instances share no memory, so each request stands alone.
mcp_http = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
    host="0.0.0.0",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Process Map MCP", version="0.1.0", lifespan=lifespan)


@app.exception_handler(ReviewError)
@app.exception_handler(MapParseError)
@app.exception_handler(ValueError)
async def _bad_request(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"error": str(exc)}, status_code=400)


@app.exception_handler(KeyError)
async def _not_found(_: Request, exc: KeyError) -> JSONResponse:
    return JSONResponse({"error": f"Not found: {exc}"}, status_code=404)


# --- Analysis --------------------------------------------------------------------


class SourceIn(BaseModel):
    source: str | None = None
    format: Literal["auto", "mermaid", "table"] = "auto"
    map_id: str | None = None
    revision: int | None = None
    weights: dict[str, float] | None = None
    step_id: str | None = None
    context: str | None = None


@app.get("/api/health")
def health() -> dict[str, Any]:
    store = type(svc.store()).__name__
    return {
        "ok": True,
        "store": store,
        "durable": store == "UpstashStore" or not os.environ.get("VERCEL"),
        "voice": {"call": _call_configured(), "meeting": _meeting_configured()},
    }


@app.get("/api/selftest")
async def selftest() -> dict[str, Any]:
    """Call this deploy's own MCP endpoint in-process: initialize, list tools, rank the sample."""
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://selftest") as c:
        init = await c.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "selftest", "version": "0"}}},
        )
        tools = await c.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        call = await c.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "rank_steps", "arguments": {"source": (SAMPLES / "invoice-approval.mmd").read_text()}}},
        )
    result = call.json().get("result", {}) if call.status_code == 200 else {}
    top = (result.get("structuredContent") or {}).get("steps", [{}])[0].get("id")
    return {
        "initialize": init.status_code,
        "tools": [t["name"] for t in tools.json().get("result", {}).get("tools", [])] if tools.status_code == 200 else tools.status_code,
        "rank_steps_top": top,
        "ok": init.status_code == 200 and top == "S2",
    }


@app.get("/api/samples/{name}")
def sample(name: str) -> dict[str, str]:
    files = {"mermaid": "invoice-approval.mmd", "table": "invoice-approval.md"}
    if name not in files:
        raise HTTPException(404, "Unknown sample. Use mermaid or table.")
    return {"source": (SAMPLES / files[name]).read_text()}


@app.post("/api/parse")
def parse(body: SourceIn) -> dict[str, Any]:
    if not body.source:
        raise HTTPException(400, "source is required")
    return svc.op_parse(body.source, body.format)


@app.post("/api/rank")
def rank(body: SourceIn) -> dict[str, Any]:
    return svc.op_rank(body.source, body.map_id, body.revision, body.weights)


@app.post("/api/spec")
def spec(body: SourceIn) -> dict[str, Any]:
    if not body.step_id:
        raise HTTPException(400, "step_id is required")
    return svc.op_spec(body.step_id, body.source, body.map_id, body.revision, body.context)


class ExportIn(BaseModel):
    source: str | None = None
    map_id: str | None = None
    revision: int | None = None
    format: Literal["mermaid", "table"] = "mermaid"


@app.post("/api/export")
def export(body: ExportIn) -> dict[str, Any]:
    return svc.op_export(body.source, body.map_id, body.revision, body.format)


# --- Maps and reviews --------------------------------------------------------------


class MapIn(BaseModel):
    title: str = Field(max_length=120)
    source: str | None = None


@app.get("/api/maps")
def list_maps() -> list[dict[str, Any]]:
    return svc.op_list_maps()


@app.post("/api/maps")
def create_map(body: MapIn) -> dict[str, Any]:
    return svc.op_create_map(body.title, body.source)


@app.get("/api/maps/{map_id}")
def get_map(map_id: str, revision: int | None = None) -> dict[str, Any]:
    return svc.op_get_map(map_id, revision)


@app.get("/api/maps/{map_id}/compare")
def compare(map_id: str, from_revision: int, to_revision: int | None = None) -> dict[str, Any]:
    return svc.op_compare(map_id, from_revision, to_revision)


@app.post("/api/scenario")
def play_scenario() -> dict[str, Any]:
    """Build the fictional manager interview and clerk review (revisions 1 and 2) through the real operations.

    Returns everything the page shows in one response, so it works even where storage does not last between requests.
    """
    run = scenario.play()
    mid = run["map_id"]
    return {
        "run": run,
        "rev1": svc.op_get_map(mid, 1),
        "rev2": svc.op_get_map(mid, 2),
        "compare": svc.op_compare(mid, 1, 2),
        "rank2": svc.op_rank(map_id=mid, revision=2),
        "spec2": svc.op_spec("S2", map_id=mid, revision=2),
        "export2": svc.op_export(map_id=mid, revision=2, format="mermaid")["text"],
    }


# --- Voice: call me, join a meeting --------------------------------------------------
# The live audio runs on ElevenLabs (agent), Twilio (phone) and Recall.ai (meetings). The agent
# uses this server's MCP tools at /mcp to write the map. Phone numbers and meeting links are passed
# to the provider and never stored in a map.


def _call_configured() -> bool:
    return all(os.environ.get(k) for k in ("ELEVENLABS_API_KEY", "ELEVENLABS_AGENT_ID", "ELEVENLABS_PHONE_NUMBER_ID"))


def _meeting_configured() -> bool:
    return all(os.environ.get(k) for k in ("RECALL_API_KEY", "ELEVENLABS_AGENT_ID"))


class CallIn(BaseModel):
    map_id: str
    role: str = Field(max_length=60)
    kind: Literal["interview", "review"] = "interview"
    phone: str = Field(description="E.164 number to call back, for example +14165550100.")
    scope: list[str] | None = None


class MeetingIn(BaseModel):
    map_id: str
    role: str = Field(max_length=60)
    kind: Literal["interview", "review"] = "review"
    meeting_url: str
    scope: list[str] | None = None


def _variables(map_id: str, session: dict[str, Any]) -> dict[str, Any]:
    snap = svc.op_get_map(map_id)
    return {
        "map_id": map_id,
        "session_id": session["id"],
        "role": session["role"],
        "session_kind": session["kind"],
        "revision": snap["revision"],
        "map_title": snap["title"],
    }


@app.post("/api/call")
def call_me(body: CallIn) -> dict[str, Any]:
    if not _call_configured():
        raise HTTPException(503, "Phone calls are not set up on this deploy yet.")
    if not re.fullmatch(r"\+[1-9]\d{7,14}", body.phone):
        raise HTTPException(400, "Use a full international number, for example +14165550100.")
    session = svc.op_start_session(body.map_id, body.role, body.kind, "phone", body.scope)
    r = httpx.post(
        "https://api.elevenlabs.io/v1/convai/twilio/outbound-call",
        headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]},
        json={
            "agent_id": os.environ["ELEVENLABS_AGENT_ID"],
            "agent_phone_number_id": os.environ["ELEVENLABS_PHONE_NUMBER_ID"],
            "to_number": body.phone,
            "conversation_initiation_client_data": {"dynamic_variables": _variables(body.map_id, session)},
        },
        timeout=20,
    )
    if r.status_code >= 400:
        svc.op_end_session(body.map_id, session["id"])
        raise HTTPException(502, f"The call did not start ({r.status_code}).")
    return {"session_id": session["id"], "status": "calling"}


@app.post("/api/meeting")
def join_meeting(body: MeetingIn) -> dict[str, Any]:
    if not _meeting_configured():
        raise HTTPException(503, "Meeting join is not set up on this deploy yet.")
    if not re.match(r"^https://([a-z0-9-]+\.)*(zoom\.us|meet\.google\.com)/", body.meeting_url):
        raise HTTPException(400, "Use a Zoom or Google Meet link.")
    session = svc.op_start_session(body.map_id, body.role, body.kind, "meeting", body.scope)
    base = os.environ.get("RECALL_API_BASE", "https://us-west-2.recall.ai")
    r = httpx.post(
        f"{base}/api/v1/bot/",
        headers={"Authorization": f"Token {os.environ['RECALL_API_KEY']}"},
        json={
            "meeting_url": body.meeting_url,
            "bot_name": os.environ.get("BOT_NAME", "Process Mapper (AI)"),
            "output_media": {
                "audio": {
                    "kind": "elevenlabs",
                    "config": {"agent_id": os.environ["ELEVENLABS_AGENT_ID"], "dynamic_variables": _variables(body.map_id, session)},
                }
            },
        },
        timeout=20,
    )
    if r.status_code >= 400:
        svc.op_end_session(body.map_id, session["id"])
        raise HTTPException(502, f"The meeting bot did not start ({r.status_code}).")
    return {"session_id": session["id"], "status": "joining", "bot_id": r.json().get("id")}


# --- Page and MCP --------------------------------------------------------------------

if not os.environ.get("VERCEL"):
    # On Vercel, public/ is served from the CDN. Locally, serve the page here.
    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(PUBLIC / "index.html")


# Mounted last, so /api routes win. The MCP endpoint is /mcp.
app.mount("/", mcp_http)
