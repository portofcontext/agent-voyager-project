"""Replay pinned Antigravity transcripts and lifecycle observations through Recorder."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from avp.recorder import Call, Part, Reasoning, Recorder, Text, Usage


def lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    result = []
    raw = path.read_text().splitlines()
    for index, line in enumerate(raw):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            # A killed process can leave its final write unfinished.
            if index == len(raw) - 1:
                break
            raise
        if isinstance(value, dict):
            result.append(value)
    return result


class Clock:
    def __init__(self):
        self.value = datetime.now(UTC)

    def now(self) -> datetime:
        return self.value

    def advance(self, seconds: float):
        self.value += timedelta(seconds=max(0, seconds))


def usage(record: dict, streamed: dict) -> Usage | None:
    # Transcript token fields belong to this PLANNER_RESPONSE. The final
    # result's cumulative usage is intentionally never assigned to a step.
    native = streamed.get("usage") or record
    if "input_tokens" not in native or "output_tokens" not in native:
        return None
    return Usage(
        prompt_tokens=native["input_tokens"] + native.get("cache_read_tokens", 0),
        completion_tokens=native["output_tokens"],
        cached_tokens=native.get("cache_read_tokens"),
        reasoning_output_tokens=native.get("thinking_tokens"),
    )


async def replay(rec: Recorder, clock: Clock, root: Path, events: list[dict]) -> tuple[int, str]:
    hooks = lines(root / "hooks.jsonl")
    sessions = [h for h in hooks if h.get("hookEventName") == "SessionStart"]
    if not sessions:
        raise ValueError("Antigravity did not emit its required session hook")
    session = sessions[0]
    conversation = session["conversationId"]
    if any(h.get("conversationId") != conversation for h in hooks):
        raise ValueError("Antigravity started an unconfigured child conversation")
    transcript = Path(session["transcriptPath"]).resolve()
    if not transcript.is_relative_to(root.resolve()):
        raise ValueError("Antigravity transcript escaped the private profile")
    records = {r["step_index"]: r for r in lines(transcript) if "step_index" in r}
    updates = {}
    partial_text: dict[int, str] = {}
    for event in events:
        update = event.get("step_update")
        if not update or update.get("conversation_id") != conversation:
            continue
        idx = update["step_index"]
        updates[idx] = {**updates.get(idx, {}), **update}
        partial_text[idx] = partial_text.get(idx, "") + update.get("text_delta", "")
    # Interrupted responses may be visible in stdout before the durable
    # transcript is flushed. Only use response events actually exposed by agy.
    for idx, update in updates.items():
        if update.get("step_type") == "agent_response" and idx not in records:
            records[idx] = {
                "step_index": idx,
                "type": "PLANNER_RESPONSE",
                "content": partial_text[idx],
            }
    pre = {h["stepIdx"]: h for h in hooks if h.get("hookEventName") == "PreToolUse"}
    post = {h["stepIdx"]: h for h in hooks if h.get("hookEventName") == "PostToolUse"}
    count = 0
    last = ""
    for idx, record in sorted(records.items()):
        if record.get("type") != "PLANNER_RESPONSE":
            continue
        parts: list[Part] = []
        if record.get("thinking"):
            parts.append(Reasoning(text=record["thinking"]))
        last = record.get("content") or ""
        if last:
            parts.append(Text(text=last))
        calls = []
        for offset, native in enumerate(record.get("tool_calls") or [], 1):
            # Native protobuf JSON omits an empty arguments object.
            arguments = native.get("args", {})
            tool_index = idx + offset
            hook = pre.get(tool_index)
            if hook:
                called = hook["toolCall"]
                if called["name"] != native["name"] or called.get("args", {}) != arguments:
                    raise ValueError("Antigravity tool hook does not match its planner response")
                call_id = called["id"]
            else:
                # Invalid arguments are rejected before PreToolUse. agy creates
                # their result steps in the planner's call order, as in Harbor.
                call_id = f"agy-{conversation}-{tool_index}"
            calls.append((tool_index, call_id))
            parts.append(Call(id=call_id, name=native["name"], arguments=arguments))
        clock.advance(updates.get(idx, {}).get("duration_seconds", 0))
        await rec.step(
            parts,
            usage=usage(record, updates.get(idx, {})),
            model_name=session.get("modelName") or record.get("model"),
        )
        count += 1
        for tool_index, call_id in calls:
            result = records.get(tool_index)
            if result is None or result.get("status") not in {
                "DONE",
                "ERROR",
                "INVALID",
                "FAILED",
                "CANCELED",
            }:
                continue  # Recorder closes unfinished calls as errors at stop.
            if result.get("type") in {"PLANNER_RESPONSE", "USER_INPUT", "CHECKPOINT"}:
                raise ValueError("Antigravity tool result crossed a native response boundary")
            hook = post.get(tool_index) or pre.get(tool_index) or {}
            failed = (
                bool(result.get("error") or hook.get("error") or hook.get("avp_denied"))
                or result.get("status") != "DONE"
            )
            clock.advance(updates.get(tool_index, {}).get("duration_seconds", 0))
            await rec.result(
                call_id, result.get("content") or result.get("error") or "", is_error=failed
            )
    for event in hooks:
        if event.get("avp_error"):
            raise ValueError(event["avp_error"])
    return count, last
