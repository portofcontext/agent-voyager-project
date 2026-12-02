"""The released Hermes loop against a local Chat Completions server, without credits."""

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
    os.environ.get("AVP_TEST_HERMES") != "1", reason="native Hermes integration is opt-in"
)
PYTHON = os.environ.get("AVP_HERMES_TEST_PYTHON", sys.executable)


@pytest.fixture
def endpoint():
    requests = []
    responses = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data":[]}')

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if not self.path.endswith("/chat/completions"):
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"{}")
                return
            requests.append(body)
            message = responses.pop(0) if responses else {"role": "assistant", "content": "DONE"}
            payload = {
                "id": f"r{len(requests)}",
                "object": "chat.completion",
                "created": 1,
                "model": body["model"],
                "choices": [
                    {
                        "index": 0,
                        "message": message,
                        "finish_reason": "tool_calls" if message.get("tool_calls") else "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 10,
                    "total_tokens": 110,
                    "prompt_tokens_details": {"cached_tokens": 20},
                    "completion_tokens_details": {"reasoning_tokens": 3},
                },
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    yield f"http://127.0.0.1:{server.server_port}/v1", responses, requests
    server.shutdown()
    server.server_close()
    worker.join()


def run(tmp_path, endpoint, **fields):
    url, _, _ = endpoint
    c = {
        "avp_version": "0.1",
        "run_id": "hermes-native",
        "prompt": "Say DONE",
        "model": {
            "provider": "openai",
            "id": "test-model",
            "base_url": url,
            "credential": {"proxy": "test"},
        },
    }
    c.update(fields)
    output = tmp_path / "trajectory.json"
    p = subprocess.run(
        [
            PYTHON,
            "-m",
            "avp_hermes.cli",
            "run",
            "--commission",
            json.dumps(c),
            "--out",
            str(output),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert output.exists(), p.stderr
    doc = atif.load(output)
    assert not atif.errors(doc), (atif.errors(doc), p.stderr)
    return doc


def test_native_response_and_prompt_override(tmp_path, endpoint):
    doc = run(tmp_path, endpoint, system_prompt="", agents={"avp-hermes": {"enabled_tools": []}})
    assert atif.output(doc) == "DONE"
    assert len(atif.responses(doc)) == 1
    assert atif.responses(doc)[0]["metrics"]["prompt_tokens"] == 100
    assert atif.responses(doc)[0]["metrics"]["cached_tokens"] == 20
    assert endpoint[2][0]["messages"][0] == {"role": "system", "content": ""}
    assert not endpoint[2][0].get("tools")


def test_native_tool_round_trip(tmp_path, endpoint):
    (tmp_path / "message.txt").write_text("native fixture")
    endpoint[1].append(
        {
            "role": "assistant",
            "content": "Read it",
            "tool_calls": [
                {
                    "id": "read-1",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": json.dumps({"path": str(tmp_path / "message.txt")}),
                    },
                }
            ],
        }
    )
    doc = run(tmp_path, endpoint, agents={"avp-hermes": {"enabled_tools": ["read_file"]}})
    assert len(atif.responses(doc)) == 2
    assert atif.calls(doc)[0]["tool_call_id"] == "read-1"
    assert "native fixture" in atif.results(doc)[0]["content"]
    assert doc["final_metrics"]["total_prompt_tokens"] == 200
    assert [t["function"]["name"] for t in endpoint[2][0]["tools"]] == ["read_file"]


def test_native_mcp(tmp_path, endpoint):
    fixture = Path(__file__).resolve().parents[4] / "testing/mcp/avp_test_mcp.py"
    endpoint[1].append(
        {
            "role": "assistant",
            "content": "Use MCP",
            "tool_calls": [
                {
                    "id": "mcp-1",
                    "type": "function",
                    "function": {
                        "name": "mcp__fixture__Avptest_Echo",
                        "arguments": '{"text":"from Hermes"}',
                    },
                }
            ],
        }
    )
    doc = run(
        tmp_path,
        endpoint,
        agents={"avp-hermes": {"enabled_tools": []}},
        mcp_servers=[{"id": "fixture", "type": "stdio", "command": [PYTHON, str(fixture)]}],
    )
    assert atif.mcp_server(doc, atif.calls(doc)[0]) == "fixture"
    assert "from Hermes" in atif.results(doc)[0]["content"]


def test_native_skill_files(tmp_path, endpoint):
    endpoint[1].append(
        {
            "role": "assistant",
            "content": "Read skill",
            "tool_calls": [
                {
                    "id": "skill-1",
                    "type": "function",
                    "function": {"name": "skill_view", "arguments": '{"name":"fixture-skill"}'},
                }
            ],
        }
    )
    doc = run(
        tmp_path,
        endpoint,
        skills=[
            {
                "name": "fixture-skill",
                "files": {
                    "SKILL.md": "---\nname: fixture-skill\ndescription: Test skill\n---\nReturn SKILL_SUCCESS.\n",
                    "support.txt": "saved support",
                },
            }
        ],
    )
    assert "SKILL_SUCCESS" in atif.results(doc)[0]["content"]
    assert next((tmp_path / "skills").rglob("support.txt")).read_text() == "saved support"


def test_native_parallel_calls_and_error(tmp_path, endpoint):
    (tmp_path / "present.txt").write_text("present")
    endpoint[1].append(
        {
            "role": "assistant",
            "content": "Read both",
            "tool_calls": [
                {
                    "id": name,
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": json.dumps({"path": str(tmp_path / name)}),
                    },
                }
                for name in ("present.txt", "absent.txt")
            ],
        }
    )
    doc = run(tmp_path, endpoint, agents={"avp-hermes": {"enabled_tools": ["read_file"]}})
    assert len(atif.responses(doc)) == 2
    assert {r["source_call_id"] for r in atif.results(doc)} == {"present.txt", "absent.txt"}
    assert (
        atif.meta(next(r for r in atif.results(doc) if r["source_call_id"] == "absent.txt"))[
            "is_error"
        ]
        is True
    )


def test_native_cancellation(tmp_path, endpoint):
    import time

    marker = tmp_path / "started"
    endpoint[1].append(
        {
            "role": "assistant",
            "content": "Wait",
            "tool_calls": [
                {
                    "id": "wait-1",
                    "type": "function",
                    "function": {
                        "name": "terminal",
                        "arguments": json.dumps(
                            {"command": f"touch {marker}; sleep 30", "timeout": 40}
                        ),
                    },
                }
            ],
        }
    )
    c = {
        "avp_version": "0.1",
        "run_id": "cancel",
        "prompt": "Wait",
        "model": {
            "provider": "openai",
            "id": "test-model",
            "base_url": endpoint[0],
            "credential": {"proxy": "test"},
        },
        "agents": {"avp-hermes": {"enabled_tools": ["terminal"]}},
    }
    output = tmp_path / "trajectory.json"
    process = subprocess.Popen(
        [
            PYTHON,
            "-m",
            "avp_hermes.cli",
            "run",
            "--commission",
            json.dumps(c),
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
        assert marker.exists(), "Hermes never started the native command"
        process.terminate()
        _, stderr = process.communicate(timeout=20)
        assert output.exists(), stderr
        assert atif.meta(atif.load(output))["stop_reason"] == "interrupted"
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
