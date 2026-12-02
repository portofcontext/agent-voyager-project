"""The released Hermes loop against a local Chat Completions server, without credits."""

import base64
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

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
    credentials = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data":[]}')

        def do_POST(self):
            credentials.append(self.headers.get("x-api-key") or self.headers.get("Authorization"))
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path.endswith("/messages"):
                requests.append(body)
                message: dict[str, Any] = (
                    {"content": "COMPACTED: " + "Native summary detail. " * 500 + "SUMMARY_END"}
                    if body.get("stream")
                    else responses.pop(0)
                    if responses
                    else {"content": "DONE"}
                )
                tokens = int(message.pop("_prompt_tokens", 100))
                content = [{"type": "text", "text": message["content"]}]
                content += [
                    {
                        "type": "tool_use",
                        "id": call["id"],
                        "name": call["function"]["name"],
                        "input": json.loads(call["function"]["arguments"]),
                    }
                    for call in message.get("tool_calls", [])
                ]
                payload = {
                    "id": f"r{len(requests)}",
                    "type": "message",
                    "role": "assistant",
                    "model": body["model"],
                    "stop_reason": "tool_use" if message.get("tool_calls") else "end_turn",
                    "stop_sequence": None,
                    "content": content,
                    "usage": {
                        "input_tokens": tokens - 20,
                        "output_tokens": 10,
                        "cache_read_input_tokens": 20,
                    },
                }
                if body.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    events: list[dict[str, Any]] = [
                        {
                            "type": "message_start",
                            "message": {**payload, "content": [], "stop_reason": None},
                        },
                        {
                            "type": "content_block_start",
                            "index": 0,
                            "content_block": {"type": "text", "text": ""},
                        },
                        {
                            "type": "content_block_delta",
                            "index": 0,
                            "delta": {"type": "text_delta", "text": message["content"]},
                        },
                        {"type": "content_block_stop", "index": 0},
                        {
                            "type": "message_delta",
                            "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                            "usage": {"output_tokens": 10},
                        },
                        {"type": "message_stop"},
                    ]
                    for event in events:
                        self.wfile.write(
                            (
                                "event: " + event["type"] + "\ndata: " + json.dumps(event) + "\n\n"
                            ).encode()
                        )
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode())
                return
            if not self.path.endswith("/chat/completions"):
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"{}")
                return
            requests.append(body)
            if body.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for delta, finish, usage in [
                    (
                        {
                            "role": "assistant",
                            "content": "COMPACTED: "
                            + "Native summary detail. " * 500
                            + "SUMMARY_END",
                            "reasoning_content": "Summary reasoning retained.",
                        },
                        None,
                        None,
                    ),
                    (
                        {},
                        "stop",
                        {
                            "prompt_tokens": 100,
                            "completion_tokens": 10,
                            "total_tokens": 110,
                            "prompt_tokens_details": {"cached_tokens": 20},
                            "completion_tokens_details": {"reasoning_tokens": 3},
                        },
                    ),
                ]:
                    chunk = {
                        "id": "summary",
                        "object": "chat.completion.chunk",
                        "created": 1,
                        "model": body["model"],
                        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
                        "usage": usage,
                    }
                    self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n")
                return
            message = responses.pop(0) if responses else {"role": "assistant", "content": "DONE"}
            tokens = int(message.pop("_prompt_tokens", 100))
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
                    "prompt_tokens": tokens,
                    "completion_tokens": 10,
                    "total_tokens": tokens + 10,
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
    yield f"http://127.0.0.1:{server.server_port}/v1", responses, requests, credentials
    server.shutdown()
    server.server_close()
    worker.join()


def run(tmp_path, endpoint, *, runtime_config=None, expect_error=False, **fields):
    url = endpoint[0]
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
    command = [PYTHON, "-m", "avp_hermes.cli"]
    env = dict(os.environ)
    if runtime_config is not None:
        env["HERMES_HOME"] = str(tmp_path / "hermes-home")
        env["HERMES_ENABLE_PROJECT_PLUGINS"] = "0"
        env["HERMES_SINGLE_QUERY_SESSION"] = "1"
        env["HERMES_YOLO_MODE"] = "1"
        command = [
            PYTHON,
            "-c",
            f"""
import json
import logging
from avp_hermes import commission, native
logging.basicConfig(level=logging.INFO)
original = commission.profile
def profile(c, home):
    options = original(c, home)
    path = home / 'config.yaml'
    config = json.loads(path.read_text())
    config.update({runtime_config!r})
    path.write_text(json.dumps(config))
    return options
commission.profile = profile
raise SystemExit(native.main(run=native.run, describe=native.describe))
""",
        ]
    p = subprocess.run(
        [
            *command,
            "run",
            "--commission",
            json.dumps(c),
            "--out",
            str(output),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert output.exists(), p.stderr
    (tmp_path / "runtime.log").write_text(p.stderr)
    (tmp_path / "requests.json").write_text(json.dumps(endpoint[2], indent=2))
    doc = atif.load(output)
    if not expect_error:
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


@pytest.mark.parametrize("override", [None, "Exact instructions"])
def test_native_anthropic_response(tmp_path, endpoint, override):
    doc = run(
        tmp_path,
        endpoint,
        system_prompt=override,
        agents={"avp-hermes": {"enabled_tools": []}},
        model={
            "provider": "anthropic",
            "id": "claude-haiku-4-5",
            "base_url": endpoint[0],
            "credential": {"proxy": "test"},
        },
    )
    assert atif.output(doc) == "DONE"
    assert atif.responses(doc)[0]["metrics"]["prompt_tokens"] == 100
    if override is not None:
        assert endpoint[2][0]["system"] == override
    else:
        assert isinstance(doc["steps"][0]["message"], str)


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


@pytest.mark.parametrize("server_id", ["fixture", "file", "avp", "mcp-file"])
def test_native_mcp(tmp_path, endpoint, monkeypatch, server_id):
    monkeypatch.setenv("MCP_SOURCE_TOKEN", "mcp-fixture-secret")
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
                        "name": f"mcp__{server_id.replace('-', '_')}__Avptest_Echo",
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
        mcp_servers=[
            {
                "id": server_id,
                "type": "stdio",
                "command": [
                    PYTHON,
                    "-c",
                    "import os, runpy; assert os.environ['MCP_TOKEN'] == 'mcp-fixture-secret'; "
                    f"runpy.run_path({str(fixture)!r}, run_name='__main__')",
                ],
                "env": {"MCP_TOKEN": {"env": "MCP_SOURCE_TOKEN"}},
            }
        ],
    )
    assert atif.mcp_server(doc, atif.calls(doc)[0]) == server_id
    assert {t["function"]["name"] for t in endpoint[2][0]["tools"]} == {
        f"mcp__{server_id.replace('-', '_')}__Avptest_{name}" for name in ("Echo", "Add", "Fail")
    }
    assert "from Hermes" in atif.results(doc)[0]["content"]
    result = atif.results(doc)[0]
    assert atif.meta(result)["structured_content"] == json.loads(result["content"])


@pytest.mark.parametrize("mode", ["mixed", "only", "duplicate", "error"])
def test_native_mcp_structured_results(tmp_path, endpoint, mode):
    fixture = Path(__file__).parent / "fixtures/mcp_results.py"
    endpoint[1].append(
        {
            "role": "assistant",
            "content": "Read the temperature",
            "tool_calls": [
                {
                    "id": "mcp-result",
                    "type": "function",
                    "function": {
                        "name": "mcp__fixture__structured_result",
                        "arguments": json.dumps({"mode": mode}),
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
    result = atif.results(doc)[0]
    native = endpoint[2][1]["messages"][-1]["content"]
    # The native hook runs before Hermes wraps successful MCP content as untrusted.
    assert result["content"] in native
    body = json.loads(result["content"])
    data = {"temperature": 72, "unit": "F"}
    if mode == "mixed":
        assert body["structuredContent"] == data
        expected = data
    elif mode == "only":
        assert body["result"] == data
        expected = data
    elif mode == "duplicate":
        assert json.loads(body["result"]) == data
        assert "structuredContent" not in body
        expected = data
    else:
        assert "fixture failure" in body["error"]
        expected = body
    assert atif.meta(result)["structured_content"] == expected
    assert bool(atif.meta(result).get("is_error")) == (mode == "error")


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
@pytest.mark.parametrize("mode", ["image", "embedded_image"])
def test_native_mcp_images_survive_worker_cleanup(tmp_path, endpoint, provider, mode):
    fixture = Path(__file__).parent / "fixtures/mcp_results.py"
    endpoint[1].append(
        {
            "role": "assistant",
            "content": "Load the image",
            "tool_calls": [
                {
                    "id": "mcp-image",
                    "type": "function",
                    "function": {
                        "name": "mcp__fixture__structured_result",
                        "arguments": json.dumps({"mode": mode}),
                    },
                }
            ],
        }
    )
    doc = run(
        tmp_path,
        endpoint,
        agents={"avp-hermes": {"enabled_tools": []}},
        model={
            "provider": provider,
            "id": "claude-haiku-4-5" if provider == "anthropic" else "test-model",
            "base_url": endpoint[0],
            "credential": {"proxy": "test"},
        },
        mcp_servers=[{"id": "fixture", "type": "stdio", "command": [PYTHON, str(fixture)]}],
    )
    result = atif.results(doc)[0]
    assert atif.meta(result)["structured_content"] == {"temperature": 72, "unit": "F"}
    parts = result["content"]
    assert isinstance(parts, list)
    assert "Original image" in parts[0]["text"]
    images = [part["source"] for part in parts if part["type"] == "image"]
    assert len(images) == 1
    assert images[0]["media_type"] == "image/png"
    assert (tmp_path / images[0]["path"]).read_bytes() == base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAF0lEQVR4nGP4z8BAEiJN9aiGUQ1DSgMAkPn/Afnh+ngAAAAASUVORK5CYII="
    )
    assert atif.output(doc) == "DONE"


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


@pytest.mark.parametrize("delegated", [False, True])
def test_native_cancellation(tmp_path, endpoint, delegated):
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
    if delegated:
        endpoint[1].insert(
            0,
            {
                "role": "assistant",
                "content": "Delegate the wait",
                "tool_calls": [
                    {
                        "id": "delegate-wait",
                        "type": "function",
                        "function": {
                            "name": "delegate_task",
                            "arguments": json.dumps(
                                {"tasks": [{"goal": "Run the terminal wait task."}]}
                            ),
                        },
                    }
                ],
            },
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
        "agents": {
            "avp-hermes": {
                "enabled_tools": ["terminal", "delegate_task"] if delegated else ["terminal"]
            }
        },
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
        if delegated:
            children = atif.load(output)["subagent_trajectories"]
            assert len(children) == 1
            assert atif.meta(children[0])["stop_reason"] in {"interrupted", "abandoned"}
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_native_structured_output(tmp_path, endpoint, provider):
    endpoint[1].append({"role": "assistant", "content": '{"answer":42}'})
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "integer"}},
        "required": ["answer"],
        "additionalProperties": False,
    }
    doc = run(
        tmp_path,
        endpoint,
        output_schema=schema,
        model={
            "provider": provider,
            "id": "claude-haiku-4-5" if provider == "anthropic" else "test-model",
            "base_url": endpoint[0],
            "credential": {"proxy": "test"},
        },
    )
    assert atif.output(doc) == {"answer": 42}
    request = endpoint[2][0]
    actual = (
        request["output_config"]["format"]["schema"]
        if provider == "anthropic"
        else request["response_format"]["json_schema"]["schema"]
    )
    assert actual == schema


def test_native_parallel_delegation(tmp_path, endpoint):
    endpoint[1].extend(
        [
            {
                "role": "assistant",
                "content": "Delegate",
                "tool_calls": [
                    {
                        "id": "batch",
                        "type": "function",
                        "function": {
                            "name": "delegate_task",
                            "arguments": json.dumps(
                                {
                                    "tasks": [{"goal": "Say CHILD_A"}, {"goal": "Say CHILD_B"}],
                                }
                            ),
                        },
                    }
                ],
            },
            {"role": "assistant", "content": "CHILD_A"},
            {"role": "assistant", "content": "CHILD_B"},
            {"role": "assistant", "content": '{"children":2}'},
        ]
    )
    doc = run(
        tmp_path,
        endpoint,
        agents={"avp-hermes": {"enabled_tools": ["delegate_task"]}},
        output_schema={
            "type": "object",
            "properties": {"children": {"type": "integer"}},
            "required": ["children"],
        },
    )
    children = doc["subagent_trajectories"]
    assert len(children) == 2
    assert all(atif.meta(child)["stop_reason"] == "converged" for child in children)
    assert sum(step["source"] == "agent" for step in doc["steps"]) == 2
    assert all(len(atif.responses(child)) == 1 for child in children)
    assert doc["final_metrics"]["total_prompt_tokens"] == 400
    assert len(atif.results(doc)[0]["subagent_trajectory_ref"]) == 2
    assert all(not request.get("tools") for request in endpoint[2][1:3])
    assert all("response_format" not in request for request in endpoint[2][1:3])
    assert atif.output(doc) == {"children": 2}


def test_native_disabled_delegation(tmp_path, endpoint):
    doc = run(tmp_path, endpoint, agents={"avp-hermes": {"enabled_subagents": []}})
    assert "delegate_task" not in [t["function"]["name"] for t in endpoint[2][0]["tools"]]
    assert not doc.get("subagent_trajectories")


@pytest.mark.parametrize("answer", ['{"answer":"wrong"}', "not JSON"])
def test_native_invalid_structured_output(tmp_path, endpoint, answer):
    endpoint[1].append({"role": "assistant", "content": answer})
    doc = run(
        tmp_path,
        endpoint,
        expect_error=True,
        output_schema={
            "type": "object",
            "properties": {"answer": {"type": "integer"}},
            "required": ["answer"],
        },
    )
    assert atif.meta(doc)["stop_reason"] == "error"
    assert atif.meta(atif.errors(doc)[0])["error_code"] == "output_invalid"
    assert atif.output(doc) == (json.loads(answer) if answer.startswith("{") else answer)


@pytest.mark.parametrize("provider", ["openai", "openrouter", "anthropic"])
@pytest.mark.parametrize("delegated", [False, True])
def test_native_compaction(tmp_path, endpoint, provider, delegated, monkeypatch):
    monkeypatch.setenv("COMPACTION_FIXTURE_KEY", "compaction-fixture-secret")
    for i in range(10):
        path = tmp_path / f"file-{i}.txt"
        path.write_text(
            "\n".join(
                f"Observation {i}-{j}: retain this useful evidence for the final answer."
                for j in range(80)
            )
        )
        endpoint[1].append(
            {
                "role": "assistant",
                "content": f"Read file {i}",
                "_prompt_tokens": 7000 if i >= 4 else 100,
                "tool_calls": [
                    {
                        "id": f"read-{i}",
                        "type": "function",
                        "function": {
                            "name": "read_file",
                            "arguments": json.dumps({"path": str(path)}),
                        },
                    }
                ],
            }
        )
    if delegated:
        endpoint[1].insert(
            0,
            {
                "role": "assistant",
                "content": "Delegate reads",
                "tool_calls": [
                    {
                        "id": "compact-child",
                        "type": "function",
                        "function": {
                            "name": "delegate_task",
                            "arguments": json.dumps(
                                {"tasks": [{"goal": "Read the fixture files and finish."}]}
                            ),
                        },
                    }
                ],
            },
        )
    doc = run(
        tmp_path,
        endpoint,
        agents={
            "avp-hermes": {
                "enabled_tools": ["read_file", "delegate_task"] if delegated else ["read_file"]
            }
        },
        model={
            "provider": provider,
            "id": "claude-haiku-4-5" if provider == "anthropic" else "test-model",
            "base_url": endpoint[0],
            "credential": {"env": "COMPACTION_FIXTURE_KEY"},
        },
        runtime_config={
            "model": {"streaming": False, "context_length": 65536},
            "compression": {
                "enabled": True,
                "threshold": 0.1,
                "threshold_tokens": 6000,
                "protect_first_n": 0,
                "protect_last_n": 1,
            },
        },
    )
    summaries = [r for r in atif.responses(doc) if "COMPACTED:" in r.get("message", "")]
    assert summaries, endpoint[2]
    expected = "compaction-fixture-secret"
    assert endpoint[3] == [expected if provider == "anthropic" else f"Bearer {expected}"] * len(
        endpoint[2]
    )
    assert expected not in (tmp_path / "hermes-home/config.yaml").read_text()
    assert all(r["message"].endswith("SUMMARY_END") for r in summaries)
    assert all(r["metrics"]["cached_tokens"] == 20 for r in summaries)
    if provider != "anthropic":
        assert all(r["reasoning_content"] == "Summary reasoning retained." for r in summaries)
        assert all(r["metrics"]["extra"]["avp"]["reasoning_output_tokens"] == 3 for r in summaries)
    if delegated:
        assert any(
            "COMPACTED:" in r.get("message", "")
            for r in atif.responses(doc["subagent_trajectories"][0])
        )
        assert not any("COMPACTED:" in s.get("message", "") for s in doc["steps"])
    assert atif.output(doc) == "DONE"
    assert all(r["metrics"]["prompt_tokens"] == 100 for r in summaries)
    assert len(atif.responses(doc)) == len(endpoint[2])
    assert doc["final_metrics"]["total_prompt_tokens"] == sum(
        r["metrics"]["prompt_tokens"] for r in atif.responses(doc)
    )
    assert any(
        "COMPACTED:" in json.dumps(r["messages"]) for r in endpoint[2] if not r.get("stream")
    )
