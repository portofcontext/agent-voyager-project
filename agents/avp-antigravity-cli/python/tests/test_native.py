"""The actual pinned CLI against a local Gemini API, without model credentials."""

import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import assertions as atif
import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("AVP_TEST_ANTIGRAVITY") != "1", reason="native Antigravity integration is opt-in"
)


@pytest.fixture
def endpoint(tmp_path):
    requests, replies = [], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(
                {"body": body, "path": self.path, "key": self.headers.get("x-goog-api-key")}
            )
            (tmp_path / "requests.json").write_text(json.dumps(requests, indent=2))
            parts = replies.pop(0) if replies else [{"text": "DONE"}]
            payload = {
                "candidates": [
                    {
                        "content": {"role": "model", "parts": parts},
                        "finishReason": "STOP",
                        "index": 0,
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 100,
                    "candidatesTokenCount": 5,
                    "thoughtsTokenCount": 2,
                    "cachedContentTokenCount": 20,
                    "totalTokenCount": 107,
                },
                "modelVersion": "avp-test",
            }
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(("data: " + json.dumps(payload) + "\n\n").encode())

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", requests, replies
    server.shutdown()
    server.server_close()
    thread.join()


def run(tmp_path, endpoint, *, expected_error=None, **overrides):
    commission = {
        "avp_version": "0.1",
        "run_id": "agy-test",
        "prompt": "Complete the test",
        "model": {
            "provider": "google",
            "id": "avp-test",
            "base_url": endpoint[0],
            "credential": {"proxy": "test"},
        },
    }
    commission.update(overrides)
    output = tmp_path / "trajectory.json"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "avp_antigravity_cli.cli",
            "run",
            "--commission",
            json.dumps(commission),
            "--out",
            str(output),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert output.exists(), result.stderr
    doc = atif.load(output)
    if expected_error:
        assert any(atif.meta(e)["error_code"] == expected_error for e in atif.errors(doc))
        return doc
    assert not atif.errors(doc), atif.errors(doc)
    # Record the exact schemas offered to the model, including native MCP
    # wrappers and the schema-specific finish tool.
    offered = {
        f["name"]: f
        for group in endpoint[1][0]["body"].get("tools", [])
        for f in group.get("functionDeclarations", [])
    }
    recorded = {
        t["function"]["name"]: t["function"] for t in doc["agent"].get("tool_definitions", [])
    }
    assert offered.keys() == recorded.keys()
    for name, tool in offered.items():
        assert tool["parametersJsonSchema"] == recorded[name]["parameters"], name
        assert tool.get("description") == recorded[name].get("description"), name
    model = commission["model"]["id"]
    assert all(
        r["path"] == f"/v1beta/models/{model}:streamGenerateContent?alt=sse" for r in endpoint[1]
    )
    assert all(
        r.get("model_name", doc["agent"]["model_name"]) == model for r in atif.responses(doc)
    )
    return doc


@pytest.mark.parametrize("model", ["gemini-3.8-flash", "gemini-3.5-flash-lite"])
def test_builtin_model_presets_do_not_change_commissioned_id(tmp_path, endpoint, model):
    run(
        tmp_path,
        endpoint,
        model={
            "provider": "google",
            "id": model,
            "base_url": endpoint[0],
            "credential": {"proxy": "test"},
        },
    )


def test_real_native_response_and_usage(tmp_path, endpoint):
    doc = run(tmp_path, endpoint)
    assert atif.output(doc) == "DONE"
    assert len(atif.responses(doc)) == 1
    assert atif.responses(doc)[0]["metrics"]["prompt_tokens"] == 100
    assert atif.responses(doc)[0]["metrics"]["completion_tokens"] == 7
    assert endpoint[1][0]["key"] == "avp-proxy-stand-in"


@pytest.mark.parametrize("shell", ["/bin/bash", "/bin/zsh", None])
def test_native_command_catalog_ignores_login_shell(tmp_path, endpoint, monkeypatch, shell):
    if shell is None:
        monkeypatch.delenv("SHELL", raising=False)
    else:
        monkeypatch.setenv("SHELL", shell)
    run(tmp_path, endpoint)


def test_ambient_rules_are_not_inherited(tmp_path, endpoint):
    rules = tmp_path / ".agents" / "rules"
    rules.mkdir(parents=True)
    (rules / "ambient.md").write_text("---\ntrigger: always_on\n---\nAMBIENT_RULE_SENTINEL\n")
    run(tmp_path, endpoint)
    assert "AMBIENT_RULE_SENTINEL" not in json.dumps(endpoint[1])


def test_two_tools_in_one_response(tmp_path, endpoint):
    (tmp_path / "one.txt").write_text("FIRST")
    (tmp_path / "two.txt").write_text("SECOND")
    endpoint[2].append(
        [
            {"text": "Read both"},
            *(
                {"functionCall": {"name": "read_file", "args": {"Path": str(tmp_path / name)}}}
                for name in ("one.txt", "two.txt")
            ),
        ]
    )
    doc = run(tmp_path, endpoint)
    assert len(atif.responses(doc)) == 2
    assert len(atif.responses(doc)[0]["tool_calls"]) == 2
    assert "FIRST" in str(atif.results(doc)[0])
    assert "SECOND" in str(atif.results(doc)[1])
    assert len({c["tool_call_id"] for c in atif.calls(doc)}) == 2
    assert doc["final_metrics"]["total_prompt_tokens"] == 200


@pytest.mark.parametrize("name", ["read_file", "avp_conformance_missing"])
def test_empty_arguments_are_recorded(tmp_path, endpoint, name):
    endpoint[2].append([{"functionCall": {"name": name, "args": {}}}])
    doc = run(tmp_path, endpoint)
    assert len(atif.responses(doc)) == 2
    assert atif.calls(doc)[0]["arguments"] == {}
    assert atif.results(doc)


def test_invalid_arguments_are_results(tmp_path, endpoint):
    endpoint[2].append([{"functionCall": {"name": "read_file", "args": {"wrong": "value"}}}])
    doc = run(tmp_path, endpoint)
    assert atif.meta(atif.results(doc)[0])["is_error"] is True
    assert "invalid" in str(atif.results(doc)[0]).lower()


def test_disabled_tool_is_blocked(tmp_path, endpoint):
    endpoint[2].append([{"functionCall": {"name": "read_file", "args": {"Path": "/disabled"}}}])
    doc = run(
        tmp_path, endpoint, agents={"avp-antigravity-cli": {"enabled_tools": ["manage_task"]}}
    )
    assert atif.meta(atif.results(doc)[0])["is_error"] is True
    assert [t["function"]["name"] for t in doc["agent"]["tool_definitions"]] == ["manage_task"]


def test_commissioned_skill(tmp_path, endpoint):
    skill = {
        "name": "guide",
        "files": {
            "SKILL.md": "---\nname: guide\ndescription: Follow this guide\n---\nRead support/value.txt",
            "support/value.txt": "SKILL_DATA",
        },
    }
    doc = run(tmp_path, endpoint, skills=[skill])
    assert "guide" in str(endpoint[1][0]["body"])
    source = doc["agent"]["extra"]["avp"]["skills"][0]["source"]
    assert (
        tmp_path / source.removeprefix("file:") / "support/value.txt"
    ).read_text() == "SKILL_DATA"


def test_native_mcp_eager_tools_and_error(tmp_path, endpoint):
    fixture = Path(__file__).resolve().parents[4] / "testing/mcp/avp_test_mcp.py"
    endpoint[2].append(
        [
            {
                "functionCall": {
                    "name": "mcp_avp_fixture_Avptest_Echo",
                    "args": {"text": "MCP_NATIVE", "toolSummary": "Echo test"},
                }
            },
            {
                "functionCall": {
                    "name": "mcp_avp_fixture_Avptest_Fail",
                    "args": {"message": "expected", "mode": "result", "toolSummary": "Error test"},
                }
            },
        ]
    )
    doc = run(
        tmp_path,
        endpoint,
        mcp_servers=[{"id": "fixture", "type": "stdio", "command": [sys.executable, str(fixture)]}],
    )
    assert len(endpoint[1]) == 2  # Discovery makes no model request.
    assert "MCP_NATIVE" in str(atif.results(doc)[0])
    assert atif.mcp_server(doc, atif.calls(doc)[0]) == "fixture"
    assert atif.meta(atif.results(doc)[1])["is_error"] is True


def test_native_structured_output(tmp_path, endpoint):
    endpoint[2].append([{"functionCall": {"name": "finish", "args": {"value": "valid"}}}])
    doc = run(
        tmp_path,
        endpoint,
        output_schema={
            "type": "object",
            "properties": {"value": {"type": "string"}},
            "required": ["value"],
        },
    )
    assert atif.output(doc) == {"value": "valid"}


def test_missing_structured_output_cannot_report_success(tmp_path, endpoint):
    endpoint[2].append([{"text": "This is not a structured finish result"}])
    doc = run(
        tmp_path,
        endpoint,
        output_schema={"type": "object", "required": ["value"]},
        expected_error="output_invalid",
    )
    assert atif.responses(doc)


def test_failed_mcp_stops_before_model_request(tmp_path, endpoint):
    run(
        tmp_path,
        endpoint,
        mcp_servers=[
            {
                "id": "failed",
                "type": "stdio",
                "command": [sys.executable, "-c", "raise SystemExit(1)"],
            }
        ],
        expected_error="mcp_connect_failed",
    )
    assert not endpoint[1]


@pytest.fixture
def http_mcp():
    import importlib.util

    fixture = Path(__file__).resolve().parents[4] / "testing/mcp/avp_test_mcp.py"
    spec = importlib.util.spec_from_file_location("avp_test_mcp", fixture)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args):
            pass

        def do_GET(self):
            self.send_error(405)

        def do_POST(self):
            if self.headers.get("Authorization") != "Bearer fixture-secret":
                self.send_error(401)
                return
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(request["method"])
            if "id" not in request:
                self.send_response(202)
                self.end_headers()
                return
            body = json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": request["id"],
                    **module.respond(request["method"], request.get("params", {})),
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/mcp", calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.mark.parametrize("authorized", [True, False])
def test_native_http_mcp_authentication(tmp_path, endpoint, http_mcp, monkeypatch, authorized):
    monkeypatch.setenv("AVP_MCP_TEST_TOKEN", "Bearer fixture-secret" if authorized else "wrong")
    endpoint[2].append(
        [
            {
                "functionCall": {
                    "name": "mcp_avp_fixture_Avptest_Echo",
                    "args": {"text": "HTTP_MCP", "toolSummary": "Echo test"},
                }
            }
        ]
    )
    doc = run(
        tmp_path,
        endpoint,
        expected_error=None if authorized else "mcp_connect_failed",
        mcp_servers=[
            {
                "id": "fixture",
                "type": "http",
                "url": http_mcp[0],
                "headers": {"Authorization": {"env": "AVP_MCP_TEST_TOKEN"}},
            }
        ],
    )
    assert "fixture-secret" not in json.dumps(doc)
    if authorized:
        assert "tools/call" in http_mcp[1]
        assert "HTTP_MCP" in str(atif.results(doc)[0])
        assert atif.mcp_server(doc, atif.calls(doc)[0]) == "fixture"
    else:
        assert not endpoint[1]
        assert not http_mcp[1]


def test_native_cancellation_preserves_tool_call(tmp_path, endpoint):
    import shlex
    import time

    marker = tmp_path / "started"
    endpoint[2].append(
        [
            {
                "functionCall": {
                    "name": "run_command",
                    "args": {
                        "CommandLine": f"touch {shlex.quote(str(marker))}; sleep 30",
                        "toolSummary": "Wait for cancellation",
                        "WaitMsBeforeAsync": 10000,
                    },
                }
            }
        ]
    )
    commission = {
        "avp_version": "0.1",
        "run_id": "cancel",
        "prompt": "Wait",
        "model": {
            "provider": "google",
            "id": "avp-test",
            "base_url": endpoint[0],
            "credential": {"proxy": "test"},
        },
    }
    output = tmp_path / "trajectory.json"
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "avp_antigravity_cli.cli",
            "run",
            "--commission",
            json.dumps(commission),
            "--out",
            str(output),
        ],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 25
        while not marker.exists() and time.monotonic() < deadline and process.poll() is None:
            time.sleep(0.05)
        assert marker.exists(), "Antigravity never started the native command"
        process.terminate()
        _, stderr = process.communicate(timeout=20)
        assert output.exists(), stderr
        doc = atif.load(output)
        assert process.returncode == 130
        assert atif.meta(doc)["stop_reason"] == "interrupted"
        assert atif.calls(doc)[0]["function_name"] == "run_command"
        assert atif.meta(atif.results(doc)[0])["is_error"] is True
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
