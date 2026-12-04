"""Free preflight and native transcript translation checks."""

import asyncio
import json
import subprocess
import sys

import assertions as atif
import pytest
from pydantic import JsonValue

from avp.agent_cli import main
from avp.recorder import Recorder
from avp.utils.run_plan import plan_run
from avp_antigravity_cli.agent import run
from avp_antigravity_cli.descriptor import describe
from avp_antigravity_cli.translate import Clock, replay, usage

C: dict[str, JsonValue] = {
    "avp_version": "0.1",
    "run_id": "test",
    "prompt": "hello",
    "model": {"provider": "google", "id": "avp-test", "credential": {"proxy": "test"}},
}


def test_ping_and_describe_without_runtime():
    for command in ("ping", "describe"):
        p = subprocess.run(
            [sys.executable, "-m", "avp_antigravity_cli.cli", command],
            capture_output=True,
            text=True,
        )
        assert p.returncode == 0, p.stderr
        assert json.loads(p.stdout)


@pytest.mark.parametrize(
    "fields",
    [
        {"system_prompt": ""},
        {"model": {"provider": "unknown", "id": "test"}},
        {"agents": {"avp-antigravity-cli": {"enabled_tools": ["missing"]}}},
        {"agents": {"avp-antigravity-cli": {"enabled_tools": []}}},
    ],
)
def test_refusals_before_runtime(tmp_path, fields):
    out = tmp_path / "trajectory.json"
    main(
        run=run,
        describe=describe,
        argv=["run", "--commission", json.dumps({**C, **fields}), "--out", str(out)],
    )
    doc = atif.load(out)
    assert atif.meta(atif.errors(doc)[0])["error_code"] == "invalid_commission"
    assert not atif.responses(doc)


def test_unknown_and_zero_usage():
    assert usage({}, {}) is None
    zero = usage({"input_tokens": 0, "output_tokens": 0}, {})
    assert zero is not None and zero.prompt_tokens == 0


def test_native_transcript_through_recorder(tmp_path):
    transcript = tmp_path / "transcript.jsonl"
    response = {
        "step_index": 1,
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "status": "DONE",
        "model": "avp-test",
        "content": "Read",
        "thinking": "Inspect",
        "input_tokens": 100,
        "output_tokens": 5,
        "tool_calls": [{"name": "read_file", "args": {"Path": "/example"}}],
    }
    # Full native transcripts can repeat snapshots; a checkpoint is not a model response.
    records = [
        {**response, "status": "ACTIVE", "content": "Re"},
        response,
        {
            "step_index": 2,
            "source": "MODEL",
            "type": "GENERIC",
            "status": "ERROR",
            "error": "missing",
            "content": "No such file",
        },
        {"step_index": 3, "type": "CHECKPOINT"},
        {"step_index": 4, "type": "PLANNER_RESPONSE", "status": "DONE", "content": "Done"},
    ]
    transcript.write_text("".join(json.dumps(r) + "\n" for r in records))
    hooks = [
        {
            "hookEventName": "SessionStart",
            "conversationId": "native",
            "transcriptPath": str(transcript),
        },
        {
            "hookEventName": "PreToolUse",
            "conversationId": "native",
            "stepIdx": 2,
            "toolCall": {"id": "native-call", "name": "read_file", "args": {"Path": "/example"}},
        },
    ]
    (tmp_path / "hooks.jsonl").write_text("".join(json.dumps(h) + "\n" for h in hooks))

    async def record():
        async def sink(recording):
            recording.write(tmp_path / "trajectory.json")

        clock = Clock()
        rec = Recorder(sink, now=clock.now)
        c = await rec.begin(C, describe())
        assert c
        await rec.start(plan_run(c, describe()).agent, c.prompt)
        count, last = await replay(rec, clock, tmp_path, [])
        assert count == 2 and last == "Done"
        await rec.stop("converged")

    asyncio.run(record())
    doc = atif.load(tmp_path / "trajectory.json")
    assert len(atif.responses(doc)) == 2
    assert atif.responses(doc)[0]["reasoning_content"] == "Inspect"
    assert atif.calls(doc)[0]["tool_call_id"] == "native-call"
    assert atif.meta(atif.results(doc)[0])["is_error"] is True
    assert "metrics" not in atif.responses(doc)[1]
