"""The MCP server over stdio and the hosted app over HTTP (ISC-17, ISC-18 locally)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import anyio
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
MMD = (ROOT / "samples" / "invoice-approval.mmd").read_text()
ANALYSIS = {"parse_map", "rank_steps", "draft_agent_spec"}
VOICE = {"create_map", "get_map", "start_session", "record_consent", "add_claims", "propose_correction", "confirm_correction", "end_session", "compare_revisions"}


def _structured(result) -> dict:
    if getattr(result, "structured_content", None):
        return result.structured_content
    return json.loads(result.content[0].text)


def test_stdio_client_calls_all_three_tools(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "process_mcp.server"],
            env={"PROCESS_MCP_DATA_DIR": str(tmp_path), "PATH": "/usr/bin:/bin"},
        )
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                assert ANALYSIS <= names and VOICE <= names
                parsed = _structured(await s.call_tool("parse_map", {"source": MMD}))
                assert len(parsed["steps"]) == 13
                ranked = _structured(await s.call_tool("rank_steps", {"source": MMD}))
                assert ranked["steps"][0]["id"] == "S2"
                spec = _structured(await s.call_tool("draft_agent_spec", {"source": MMD, "step_id": "S7"}))
                assert spec["mode"] == "assist"
                bad = await s.call_tool("draft_agent_spec", {"source": MMD, "step_id": "NOPE"})
                assert bad.is_error

    anyio.run(run)


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    # The MCP session manager starts once per process, so the app runs once for this module.
    tmp_path = tmp_path_factory.mktemp("data")
    from process_mcp import service as svc
    from process_mcp.store import FileStore

    svc.use_store(FileStore(tmp_path))
    from app.main import app

    with TestClient(app) as c:
        yield c


def test_http_api(client):
    assert client.get("/api/health").json()["ok"] is True
    assert client.get("/api/selftest").json()["ok"] is True
    src = client.get("/api/samples/table").json()["source"]
    assert client.post("/api/parse", json={"source": src}).json()["steps"][1]["id"] == "S2"
    played = client.post("/api/scenario").json()
    assert played["spec2"]["revision"] == 2 and played["rank2"]["revision"] == 2
    assert "S1 -- structured feed --> S3" in played["export2"]
    out = played["run"]
    spec = client.post("/api/spec", json={"map_id": out["map_id"], "step_id": "S2"}).json()
    assert spec["revision"] == 2 and "600 cases" in spec["scope"]
    assert client.post("/api/spec", json={"source": src, "step_id": "D1"}).status_code == 400
    assert client.post("/api/call", json={"map_id": out["map_id"], "role": "AP Manager", "phone": "+14165550100"}).status_code == 503


def test_http_mcp_endpoint(client):
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}},
    }
    r = client.post("/mcp", json=init, headers=headers)
    assert r.status_code == 200, r.text
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, headers=headers)
    names = {t["name"] for t in r.json()["result"]["tools"]}
    assert ANALYSIS <= names
    r = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "rank_steps", "arguments": {"source": MMD}}},
        headers=headers,
    )
    body = r.json()["result"]
    assert not body.get("isError")
