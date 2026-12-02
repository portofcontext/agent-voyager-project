"""Run Hermes's own conversation loop and observe its native lifecycle hooks."""

import asyncio
import importlib.util
import os
import subprocess
from contextlib import suppress
from pathlib import Path
from typing import Any

from pydantic import JsonValue

from avp.agent_cli import TrajectorySink, main
from avp.descriptor import Tool
from avp.recorder import Recorder
from avp.utils.run_plan import plan_run
from avp_hermes import commission as cm
from avp_hermes import translate
from avp_hermes.descriptor import RUNTIME_REVISION, describe


class RecordingFailed(BaseException):
    """Escape Hermes's fail-open observer dispatch when recording fails."""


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
    started = False
    response_count = 0
    refused = False
    reported_results: set[str] = set()

    def report(coroutine):
        try:
            return asyncio.run_coroutine_threadsafe(coroutine, loop).result()
        except Exception as exc:
            raise RecordingFailed(str(exc)) from exc

    def execute():
        nonlocal runtime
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

        names = [t.name for t in declared.tools or [] if t.name not in plan.turned_off.tools]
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
            TOOLSETS["avp"] = {
                "description": "Commission-selected native tools",
                "tools": names,
                "includes": [],
            }
            runtime = AIAgent(
                **options, enabled_toolsets=["avp", *(s.id for s in c.mcp_servers or [])]
            )
            if runtime.api_mode != "chat_completions":
                raise RuntimeError("This Hermes model requires an unsupported API mode")
            offered = native_tools(runtime.tools, owners)
            expected = set(names) | set(owners)
            if {t.name for t in offered} != expected:
                raise RuntimeError("Hermes's effective tool catalog differs from the Commission")
            # Replace the plan's static catalog with Hermes's session-specific schemas.
            actual_plan = plan.model_copy(
                update={"agent": plan.agent.model_copy(update={"tool_definitions": None})}
            )

            def request(request, **kwargs):
                if request.get("model") != c.model.id:
                    raise RecordingFailed("Hermes attempted a different model")
                if c.system_prompt is not None:
                    request = {
                        **request,
                        "messages": [
                            {"role": "system", "content": c.system_prompt},
                            *(
                                m
                                for m in request["messages"]
                                if m["role"] not in ("system", "developer")
                            ),
                        ],
                    }
                return {"request": request}

            def history(messages):
                for message in messages:
                    call_id = message.get("tool_call_id")
                    if message.get("role") == "tool" and call_id not in reported_results:
                        report(rec.result(call_id, translate.content(message.get("content", ""))))
                        reported_results.add(call_id)

            def before(system_prompt, conversation_history, **kwargs):
                nonlocal started
                if not started:
                    report(
                        rec.start(
                            actual_plan.connected(offered), plan.prompt, system_prompt=system_prompt
                        )
                    )
                    started = True
                history(conversation_history)

            def response(assistant_message, usage, finish_reason, response_model=None, **kwargs):
                nonlocal response_count, refused
                try:
                    parts = translate.parts(assistant_message)
                    tokens = translate.usage(usage)
                except Exception as exc:
                    raise RecordingFailed(str(exc)) from exc
                report(
                    rec.step(
                        parts,
                        usage=tokens,
                        model_name=response_model or c.model.id,
                        finish_reasons=[finish_reason] if finish_reason else None,
                    )
                )
                response_count += 1
                refused |= finish_reason == "content_filter" or bool(
                    getattr(assistant_message, "refusal", None)
                )

            def result(tool_call_id, result, status=None, **kwargs):
                report(
                    rec.result(tool_call_id, translate.content(result), is_error=status == "error")
                )
                reported_results.add(tool_call_id)

            context = PluginContext(PluginManifest(name="avp-recorder"), get_plugin_manager())
            handles = [
                context.register_middleware("llm_request", request),
                context.register_hook("pre_api_request", before),
                context.register_hook("post_api_request", response),
                context.register_hook("post_tool_call", result),
            ]
            try:
                outcome = runtime.run_conversation(plan.prompt)
                history(outcome.get("messages", []))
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
        if result.get("interrupted"):
            await rec.stop("interrupted", result.get("final_response"))
        elif result.get("completed") and response_count:
            await rec.stop("refused" if refused else "converged", result.get("final_response"))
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
