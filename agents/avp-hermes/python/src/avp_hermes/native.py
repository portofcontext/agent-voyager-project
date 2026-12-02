"""Run Hermes's own conversation loop and observe its native lifecycle hooks."""

import asyncio
import importlib.util
import json
import os
import subprocess
from contextlib import suppress
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, ValidationError
from pydantic import JsonValue

from avp.agent_cli import TrajectorySink, main
from avp.descriptor import Tool
from avp.recorder import Recorder
from avp.utils.run_plan import plan_run
from avp_hermes import commission as cm
from avp_hermes.descriptor import RUNTIME_REVISION, describe
from avp_hermes.observe import Observer, RecordingFailed


def native_tools(definitions: list[dict], owners: dict[str, str]) -> list[Tool]:
    result = []
    for definition in definitions:
        tool = definition["function"]
        result.append(
            Tool(
                name=tool["name"],
                description=tool.get("description"),
                inputSchema=tool["parameters"],
                mcp_server_id=owners.get(tool["name"]),
            )
        )
    return result


async def run(received: JsonValue, sink: TrajectorySink) -> None:
    declared = describe()
    rec = Recorder(sink)
    c = await rec.begin(received, declared)
    if c is None:
        return
    plan = plan_run(c, declared)
    if refusal := cm.refusal(c, plan):
        await rec.error("invalid_commission", refusal)
        return
    home = Path(os.environ["HERMES_HOME"])
    options = cm.profile(c, home)
    loop = asyncio.get_running_loop()
    runtime: Any = None
    observer = None

    def report(coroutine):
        try:
            return asyncio.run_coroutine_threadsafe(coroutine, loop).result()
        except Exception as exc:
            raise RecordingFailed(str(exc)) from exc

    def execute():
        nonlocal runtime, observer
        spec = importlib.util.find_spec("run_agent")
        if spec is None or spec.origin is None:
            raise RuntimeError("Install avp-hermes into the pinned Hermes source environment")
        source = Path(spec.origin).parent
        if (source / ".env").exists():
            raise RuntimeError("The Hermes source checkout must not contain a .env file")
        revision = subprocess.run(
            ["git", "-C", str(source), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if revision != RUNTIME_REVISION:
            raise RuntimeError(f"avp-hermes requires Hermes source {RUNTIME_REVISION}")
        from hermes_cli.plugins import PluginContext, PluginManifest, get_plugin_manager  # ty: ignore[import-not-found]
        from run_agent import AIAgent  # ty: ignore[import-not-found]
        from tools.mcp.discovery import discover_mcp_tools, get_mcp_status  # ty: ignore[import-not-found]
        from tools.mcp.lifecycle import shutdown_mcp_servers  # ty: ignore[import-not-found]
        from tools.registry import registry  # ty: ignore[import-not-found]
        from tools.toolsets import TOOLSETS  # ty: ignore[import-not-found]

        names = [
            t.name
            for t in declared.tools or []
            if t.name not in plan.turned_off.tools
            and not (t.name == "delegate_task" and plan.turned_off.subagents)
        ]
        try:
            discover_mcp_tools(allowed_mcp_names=[s.id for s in c.mcp_servers or []])
            statuses = {s["name"]: s for s in get_mcp_status()}
            for server in c.mcp_servers or []:
                if statuses.get(server.id, {}).get("status") != "connected":
                    report(
                        rec.error("mcp_connect_failed", f"Hermes could not connect to {server.id}")
                    )
                    return None
            owners = {}
            for server in c.mcp_servers or []:
                for name in registry.get_tool_names_for_toolset(f"mcp-{server.id}"):
                    owners[name] = server.id
            toolset = "avp"
            reserved = set(TOOLSETS) | {s.id for s in c.mcp_servers or []}
            while toolset in reserved:
                toolset += "_"
            TOOLSETS[toolset] = {
                "description": "Commission-selected native tools",
                "tools": names,
                "includes": [],
            }
            runtime = AIAgent(
                **options, enabled_toolsets=[toolset, *(f"mcp-{s.id}" for s in c.mcp_servers or [])]
            )
            if runtime.api_mode != options["api_mode"]:
                raise RuntimeError("This Hermes model requires an unsupported API mode")
            offered = native_tools(runtime.tools, owners)
            expected = set(names) | set(owners)
            if {t.name for t in offered} != expected:
                raise RuntimeError("Hermes's effective tool catalog differs from the Commission")
            # Replace the plan's static catalog with Hermes's session-specific schemas.
            actual_plan = plan.model_copy(
                update={"agent": plan.agent.model_copy(update={"tool_definitions": None})}
            )

            observer = Observer(rec, report, c, actual_plan, offered, owners, runtime)
            context = PluginContext(PluginManifest(name="avp-recorder"), get_plugin_manager())
            handles = observer.register(context)
            try:
                with observer.native_auxiliary_events(), observer.native_mcp_events():
                    outcome = runtime.run_conversation(plan.prompt)
                observer.history(outcome.get("messages", []))
                return outcome
            finally:
                for handle in handles:
                    handle.dispose()
        finally:
            if runtime is not None:
                runtime.close()
            shutdown_mcp_servers()

    task = asyncio.create_task(asyncio.to_thread(execute))
    try:
        result = await asyncio.shield(task)
        if result is None:
            return
        output = result.get("final_response")
        if c.output_schema is not None and isinstance(output, str):
            # Preserve malformed JSON for the schema check and final trajectory.
            with suppress(ValueError):
                output = json.loads(output)
        if result.get("interrupted"):
            await rec.stop("interrupted", output)
        elif result.get("completed") and observer and observer.response_count:
            reason = "refused" if observer.refused else "converged"
            if c.output_schema is not None and reason == "converged":
                try:
                    Draft202012Validator(c.output_schema).validate(output)
                except ValidationError as exc:
                    await rec.error("output_invalid", str(exc))
                    reason = "error"
            await rec.stop(reason, output)
        else:
            await rec.error(
                "agent_crash", result.get("error") or "Hermes stopped without completing"
            )
            await rec.stop("error")
    except asyncio.CancelledError:
        if runtime is not None:
            runtime.interrupt(hard_cancel=True)
        with suppress(Exception, RecordingFailed):
            await asyncio.wait_for(asyncio.shield(task), timeout=5)
        await rec.stop("interrupted")
        raise
    except (Exception, RecordingFailed) as exc:
        await rec.error("agent_crash", str(exc) or type(exc).__name__)
        await rec.stop("error")


if __name__ == "__main__":
    raise SystemExit(main(run=run, describe=describe, prog="avp-hermes-worker"))
