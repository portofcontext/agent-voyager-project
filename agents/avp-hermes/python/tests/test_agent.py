"""Free translation and CLI tests without installing the Hermes runtime."""

import asyncio
import json
import subprocess
import sys
from types import SimpleNamespace

import assertions as atif
import pytest
from pydantic import JsonValue

from avp.agent_cli import main
from avp.commission import Commission
from avp.recorder import Call, Recorder, Text
from avp.utils.run_plan import plan_run
from avp_hermes import commission as cm
from avp_hermes import translate
from avp_hermes.agent import run
from avp_hermes.descriptor import describe
from avp_hermes.observe import Observer

C: dict[str, JsonValue] = {
    "avp_version": "0.1",
    "run_id": "hermes-test",
    "prompt": "hello",
    "model": {"provider": "openai", "id": "test", "credential": {"proxy": "test"}},
}


def test_native_payloads_through_recorder(tmp_path):
    async def record():
        async def sink(recording):
            recording.write(tmp_path / "trajectory.json")

        rec = Recorder(sink)
        c = await rec.begin(C, describe())
        assert c
        await rec.start(plan_run(c, describe()).agent, c.prompt)
        native = SimpleNamespace(
            content="Read",
            reasoning_content="Check first",
            refusal=None,
            tool_calls=[
                SimpleNamespace(
                    id="call-1",
                    function=SimpleNamespace(name="read_file", arguments='{"path":"a"}'),
                )
            ],
        )
        await rec.step(
            translate.parts(native),
            usage=translate.usage(
                {
                    "prompt_tokens": 100,
                    "output_tokens": 12,
                    "cache_read_tokens": 40,
                    "cache_write_tokens": 5,
                    "reasoning_tokens": 2,
                }
            ),
        )
        await rec.result("call-1", '{"error":"missing"}', is_error=True)
        await rec.step(
            translate.parts(SimpleNamespace(content="Done", tool_calls=[])),
            usage=translate.usage(None),
        )
        await rec.stop("converged")

    asyncio.run(record())
    doc = atif.load(tmp_path / "trajectory.json")
    assert atif.responses(doc)[0]["reasoning_content"] == "Check first"
    assert atif.responses(doc)[0]["metrics"]["prompt_tokens"] == 100
    assert "prompt_tokens" not in atif.responses(doc)[1].get("metrics", {})
    assert atif.calls(doc)[0]["tool_call_id"] == atif.results(doc)[0]["source_call_id"]
    assert atif.meta(atif.results(doc)[0])["is_error"] is True


def test_zero_usage_is_preserved():
    usage = translate.usage({"prompt_tokens": 0, "output_tokens": 0})
    assert usage is not None and usage.prompt_tokens == usage.completion_tokens == 0


@pytest.mark.parametrize(
    "content,structured,failed",
    [
        (' {"temperature": 72} ', {"temperature": 72}, False),
        (
            '{"result":"Readings","structuredContent":{"temperature":72}}',
            {"temperature": 72},
            False,
        ),
        ('{"result":"Empty","structuredContent":{}}', {}, False),
        ('{"result":{"temperature":72}}', {"result": {"temperature": 72}}, False),
        ('{"result":"{\\"temperature\\":72}"}', {"result": '{"temperature":72}'}, False),
        ('{"error":"missing"}', {"error": "missing"}, True),
        ("[1,2]", [1, 2], False),
        ("false", False, False),
        ("0", 0, False),
        ("plain text", None, False),
        ('{"truncated":', None, False),
    ],
)
def test_tool_result_json_through_recorder(tmp_path, content, structured, failed):
    async def record():
        async def sink(recording):
            recording.write(tmp_path / "trajectory.json")

        rec = Recorder(sink)
        c = await rec.begin(C, describe())
        assert c is not None
        plan = plan_run(c, describe())
        await rec.start(plan.agent, c.prompt)
        await rec.step([Call(id="call-1", name="read_file", arguments={"path": "fixture"})])
        pending = []
        observer = Observer(rec, pending.append, c, plan, [], {}, None)
        observer.result("call-1", content)
        observer.history([{"role": "tool", "tool_call_id": "call-1", "content": content}])
        for operation in pending:
            await operation
        await rec.stop("converged")

    asyncio.run(record())
    results = atif.results(atif.load(tmp_path / "trajectory.json"))
    assert len(results) == 1
    assert results[0]["content"] == content
    metadata = atif.meta(results[0])
    if structured is None:
        assert "structured_content" not in metadata
    else:
        assert metadata["structured_content"] == structured
    assert bool(metadata.get("is_error")) == failed


def test_refusal_without_content_is_preserved():
    parts = translate.parts(SimpleNamespace(content=None, refusal="Cannot comply", tool_calls=[]))
    assert parts == [Text(text="Cannot comply", refusal=True)]


def test_corrupt_tool_arguments_fail_visibly():
    native = SimpleNamespace(
        content="",
        tool_calls=[
            SimpleNamespace(id="call-1", function=SimpleNamespace(name="read_file", arguments="{"))
        ],
    )
    with pytest.raises(ValueError):
        translate.parts(native)


def test_ping_and_describe_without_hermes():
    for command in ("ping", "describe"):
        p = subprocess.run(
            [sys.executable, "-m", "avp_hermes.cli", command], capture_output=True, text=True
        )
        assert p.returncode == 0, p.stderr
        assert json.loads(p.stdout)


@pytest.mark.parametrize(
    "fields",
    [
        {"model": {"provider": "unsupported", "id": "test"}},
        {"agents": {"avp-hermes": {"enabled_tools": ["nonexistent"]}}},
    ],
)
def test_refusals_do_not_start_runtime(tmp_path, fields):
    out = tmp_path / "trajectory.json"
    c = {**C, **fields}
    main(run=run, describe=describe, argv=["run", "--commission", json.dumps(c), "--out", str(out)])
    doc = atif.load(out)
    assert atif.errors(doc)
    assert not atif.responses(doc)


def test_profile_resolves_secrets_and_writes_skills(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_TOKEN", "fixture-secret")
    c = Commission.model_validate(
        {
            **C,
            "mcp_servers": [
                {
                    "id": "mcp",
                    "type": "http",
                    "url": "https://example.test/mcp",
                    "headers": {
                        "X-Key": {"env": "TEST_TOKEN"},
                        "Authorization": {"proxy": "managed"},
                    },
                },
                {
                    "id": "stdio",
                    "type": "stdio",
                    "command": ["fixture"],
                    "env": {"TOKEN": {"env": "TEST_TOKEN"}},
                },
            ],
            "skills": [
                {
                    "name": "demo",
                    "files": {
                        "SKILL.md": "---\nname: demo\ndescription: Demo\n---\nbody",
                        "sub/data.txt": "support",
                    },
                }
            ],
        }
    )
    kwargs = cm.profile(c, tmp_path)
    config = json.loads((tmp_path / "config.yaml").read_text())
    assert config["mcp_servers"]["mcp"]["headers"] == {"X-Key": "${env:TEST_TOKEN}"}
    assert config["mcp_servers"]["stdio"]["env"] == {"TOKEN": "${env:TEST_TOKEN}"}
    assert "fixture-secret" not in (tmp_path / "config.yaml").read_text()
    assert kwargs["api_key"] == "avp-proxy-stand-in"
    assert cm.referenced_environment(c) == {"TEST_TOKEN"}
    assert (tmp_path / "skills/demo/sub/data.txt").read_text() == "support"


@pytest.mark.parametrize("provider", ["openai", "openrouter", "anthropic"])
@pytest.mark.parametrize("explicit", [False, True])
def test_model_credentials_are_not_written_to_profile(tmp_path, monkeypatch, provider, explicit):
    name = "MODEL_FIXTURE_KEY" if explicit else f"{provider.upper()}_API_KEY"
    monkeypatch.setenv(name, "model-fixture-secret")
    model = {"provider": provider, "id": "test"}
    if explicit:
        model["credential"] = {"env": name}
    c = Commission.model_validate({**C, "model": model})
    options = cm.profile(c, tmp_path)
    saved = (tmp_path / "config.yaml").read_text()
    assert "model-fixture-secret" not in saved
    assert json.loads(saved)["auxiliary"]["compression"]["api_key"] == "${env:" + name + "}"
    assert options["api_key"] == "model-fixture-secret"


def test_missing_model_credential_is_refused(tmp_path, monkeypatch):
    monkeypatch.delenv("ABSENT_KEY", raising=False)
    c = {**C, "model": {"provider": "openai", "id": "test", "credential": {"env": "ABSENT_KEY"}}}
    out = tmp_path / "trajectory.json"
    main(run=run, describe=describe, argv=["run", "--commission", json.dumps(c), "--out", str(out)])
    assert atif.meta(atif.errors(atif.load(out))[0])["error_code"] == "auth_error"
