"""Launch the native CLI once, then record its actual responses and tool results."""

import asyncio
import json
import os
import shutil
import signal
from contextlib import suppress
from copy import deepcopy
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator
from pydantic import JsonValue

from avp.agent_cli import TrajectorySink
from avp.descriptor import Tool
from avp.recorder import Recorder
from avp.utils.run_plan import plan_run
from avp_antigravity_cli import commission as cm
from avp_antigravity_cli.descriptor import MODEL_ALIAS, RUNTIME_VERSION, describe
from avp_antigravity_cli.translate import Clock, lines, replay


async def launch(args: list[str], env: dict[str, str], root: Path) -> tuple[int, bool]:
    interrupted = False
    with (root / "stream.jsonl").open("wb") as out, (root / "stderr.log").open("wb") as err:
        process = await asyncio.create_subprocess_exec(
            *args, env=env, stdout=out, stderr=err, start_new_session=True
        )
        try:
            await process.wait()
        except asyncio.CancelledError:
            interrupted = True
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGTERM)
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except TimeoutError:
                os.killpg(process.pid, signal.SIGKILL)
                await process.wait()
    return process.returncode or 0, interrupted


def enable_mcp(root: Path) -> list[Tool]:
    catalog = json.loads((root / "mcp-catalog.json").read_text())
    native = json.loads(files("avp_antigravity_cli").joinpath("mcp-tools.json").read_text())

    def schema(tool):
        value = deepcopy(tool["parameters"])
        value.setdefault("properties", {})["toolSummary"] = native["summary"]
        value.setdefault("required", []).append("toolSummary")
        return value

    tools = [
        Tool(
            name=f"mcp_avp_{server}_{tool['name']}",
            description=f"This is a tool from the avp_{server} MCP server.\n{tool.get('description', '')}",
            inputSchema=schema(tool),
            mcp_server_id=server,
        )
        for server, entries in catalog.items()
        for tool in entries
    ]
    tools.extend(Tool.model_validate(t) for t in native["tools"])
    config_path = root / "profile/.gemini/config/plugins/avp/mcp_config.json"
    config = json.loads(config_path.read_text())
    for server, entries in catalog.items():
        config["mcpServers"][server]["tools"] = {
            tool["name"]: {"eager": True, "background": "off"} for tool in entries
        }
    config_path.write_text(json.dumps(config))
    hook_path = root / "hook-config.json"
    hook_config = json.loads(hook_path.read_text())
    hook_config.update(discover=False, catalog=catalog)
    hook_config["tools"].extend(t.name for t in tools)
    hook_path.write_text(json.dumps(hook_config))
    # The real native session must establish its own connections. Cached
    # files from the discovery session cannot count as connection evidence.
    shutil.rmtree(root / "profile/.gemini/antigravity-cli/mcp")
    (root / "hooks.jsonl").write_text("")
    return tools


async def run(received: JsonValue, sink: TrajectorySink) -> None:
    clock = Clock()
    rec = Recorder(sink, now=clock.now)
    descriptor = describe()
    c = await rec.begin(received, descriptor)
    if c is None:
        return
    plan = plan_run(c, descriptor)
    if reason := cm.refusal(c, plan):
        await rec.error("invalid_commission", reason)
        return
    executable = os.environ.get("AVP_ANTIGRAVITY_CLI") or shutil.which("agy")
    if not executable:
        await rec.error(
            "agent_crash", f"Install Antigravity CLI {RUNTIME_VERSION} or set AVP_ANTIGRAVITY_CLI"
        )
        return
    with TemporaryDirectory(prefix="avp-antigravity-") as directory:
        root = Path(directory)
        try:
            env, settings = cm.configure(c, plan, root)
        except ValueError as exc:
            await rec.error("auth_error", str(exc))
            return
        version = await asyncio.create_subprocess_exec(
            executable,
            "--version",
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await version.communicate()
        if version.returncode or stdout.decode().strip() != RUNTIME_VERSION:
            await rec.error(
                "agent_crash", f"This adapter requires Antigravity CLI {RUNTIME_VERSION}"
            )
            return
        args = [
            executable,
            "--print",
            c.prompt,
            "--agent",
            "avp",
            "--model",
            MODEL_ALIAS,
            "--output-format",
            "stream-json",
            "--settings",
            str(settings),
            "--dangerously-skip-permissions",
            "--disable-slash-commands",
        ]
        if c.output_schema is not None:
            args.extend(["--json-schema", json.dumps(c.output_schema)])
        managed = []
        if c.mcp_servers:
            _, interrupted = await launch(args, env, root)
            discovery = lines(root / "hooks.jsonl")
            failure = next((h["avp_mcp_error"] for h in discovery if "avp_mcp_error" in h), None)
            if interrupted or failure or not (root / "mcp-catalog.json").exists():
                await rec.error(
                    "mcp_connect_failed", failure or "Antigravity MCP discovery did not complete"
                )
                return
            managed = enable_mcp(root)
        if c.output_schema is not None:
            managed.append(
                Tool(
                    name="finish",
                    description="End your task and return its result. Only call this once you are confident the task is complete and correct.",
                    inputSchema=c.output_schema,
                )
            )
        returncode, interrupted = await launch(args, env, root)
        hooks = lines(root / "hooks.jsonl")
        events = lines(root / "stream.jsonl")
        if failure := next((h["avp_mcp_error"] for h in hooks if "avp_mcp_error" in h), None):
            await rec.error("mcp_connect_failed", failure)
            return
        if not any(h.get("hookEventName") == "PreInvocation" for h in hooks):
            await rec.error("agent_crash", "Antigravity stopped before its first invocation")
            return
        await rec.start(plan.connected(managed), plan.prompt)
        try:
            count, last = await replay(rec, clock, root, events)
            result = next((e["result"] for e in reversed(events) if "result" in e), {})
            if interrupted:
                await rec.stop("interrupted")
            elif returncode or result.get("status") != "SUCCESS" or not count:
                # Native errors can echo request data, so don't put raw stderr
                # (which may contain credentials) into a trajectory.
                await rec.error(
                    "agent_crash",
                    f"Antigravity exited {returncode} with status {result.get('status', 'missing')}",
                )
                await rec.stop("error")
            else:
                output = result.get("structured_output") if c.output_schema is not None else last
                if c.output_schema is not None and not Draft202012Validator(
                    c.output_schema
                ).is_valid(output):
                    await rec.error(
                        "output_invalid", "Antigravity's final output did not match output_schema"
                    )
                    await rec.stop("error", output)
                    return
                await rec.stop("converged", output)
        except Exception as exc:
            await rec.error("agent_crash", str(exc))
            await rec.stop("error")
        if interrupted:
            raise asyncio.CancelledError
