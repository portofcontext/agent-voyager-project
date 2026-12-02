"""Translate Hermes lifecycle hooks, including concurrent delegated sessions."""

import json
from contextlib import contextmanager
from contextvars import ContextVar
from threading import RLock
from types import SimpleNamespace
from typing import Any

from avp.descriptor import Tool
from avp.recorder import Text
from avp.trajectory import Agent, AgentAvpExtra, AgentExtra, AgentModel, tool_definitions
from avp_hermes import translate


class RecordingFailed(BaseException):
    """Stop instead of letting Hermes's fail-open observers drop a report."""


def prompt_text(value):
    return "\n".join(block["text"] for block in value) if isinstance(value, list) else value


class Observer:
    def __init__(self, rec, report, commission, plan, offered, owners, runtime):
        self.rec, self.report, self.c, self.plan = rec, report, commission, plan
        self.offered, self.owners = offered, owners
        self.runtime = runtime
        self.started = False
        self.response_count = 0
        self.refused = False
        self.results = set()
        self.sessions = {}
        self.tasks = {}
        self.children = {}
        self.requests = {}
        self.active_call: ContextVar[str | None] = ContextVar("avp_hermes_call", default=None)
        self.aux_request: ContextVar[str | None] = ContextVar("avp_hermes_aux", default=None)
        self.aux_messages = {}
        self.aux_responses = {}
        self.mcp_results = {}
        self.lock = RLock()

    def scope(self, session_id="", task_id="", **kwargs):
        return self.sessions.get(session_id) or self.tasks.get(task_id)

    def request(self, request: dict[str, Any], session_id="", platform="", **kwargs):
        if request.get("model") != self.c.model.id:
            raise RecordingFailed("Hermes attempted a different model")
        self.requests[session_id] = request
        if platform != "subagent":
            if self.c.system_prompt is not None:
                if self.c.model.provider == "anthropic":
                    request = {**request, "system": self.c.system_prompt}
                else:
                    request = {
                        **request,
                        "messages": [
                            {"role": "system", "content": self.c.system_prompt},
                            *(
                                m
                                for m in request["messages"]
                                if m["role"] not in ("system", "developer")
                            ),
                        ],
                    }
            if self.c.output_schema is not None:
                if self.c.model.provider == "anthropic":
                    request = {
                        **request,
                        "output_config": {
                            **request.get("output_config", {}),
                            "format": {"type": "json_schema", "schema": self.c.output_schema},
                        },
                    }
                else:
                    request = {
                        **request,
                        "response_format": {
                            "type": "json_schema",
                            "json_schema": {
                                "name": "avp_output",
                                "schema": self.c.output_schema,
                                "strict": False,
                            },
                        },
                    }
        return {"request": request}

    def tool_execution(self, next_call, tool_call_id, **kwargs):
        token = self.active_call.set(tool_call_id)
        try:
            return next_call()
        finally:
            self.active_call.reset(token)

    def child_start(self, child_session_id, child_subagent_id, child_goal, **kwargs):
        call_id = self.active_call.get()
        if not call_id:
            raise RecordingFailed("Hermes started a child without a native delegation call ID")
        self.sessions[child_session_id] = child_subagent_id
        self.children[child_subagent_id] = {
            "call_id": call_id,
            "prompt": child_goal,
            "started": False,
        }

    def start_child(self, invocation, session_id, prompt=None, system_prompt=None):
        child = self.children[invocation]
        if child["started"]:
            return
        tools = []
        for definition in self.requests.get(session_id, {}).get("tools", []):
            tool = definition.get("function", definition)
            tools.append(
                Tool(
                    name=tool["name"],
                    description=tool.get("description"),
                    inputSchema=tool.get(
                        "parameters", tool.get("input_schema", {"type": "object"})
                    ),
                    mcp_server_id=self.owners.get(tool["name"]),
                )
            )
        definitions, details = tool_definitions(tools)
        agent = Agent(
            name="hermes",
            version="unknown",
            model_name=self.c.model.id,
            tool_definitions=definitions or None,
            extra=AgentExtra(
                avp=AgentAvpExtra(
                    model=AgentModel(
                        provider=self.c.model.provider, base_url=self.c.model.base_url
                    ),
                    tools=details or None,
                    mcp_servers=self.plan.agent.extra.avp.mcp_servers,
                    skills=self.plan.agent.extra.avp.skills,
                )
            ),
        )
        self.report(
            self.rec.subagent_started(
                child["call_id"],
                "hermes",
                prompt or child["prompt"],
                invocation_id=invocation,
                agent=agent,
                system_prompt=system_prompt,
            )
        )
        child["started"] = True

    def child_stop(self, child_session_id, child_status, **kwargs):
        invocation = self.sessions[child_session_id]
        with self.lock:
            self.start_child(invocation, child_session_id)
            self.report(
                self.rec.subagent_stopped(
                    invocation,
                    {
                        "completed": "converged",
                        "interrupted": "interrupted",
                        "failed": "error",
                    }.get(child_status, "error"),
                )
            )

    def history(self, messages):
        for message in messages:
            call_id = message.get("tool_call_id")
            if message.get("role") == "tool" and call_id not in self.results:
                self.result(call_id, message.get("content", ""))

    def before(
        self,
        system_prompt,
        conversation_history,
        session_id="",
        task_id="",
        user_message=None,
        **kwargs,
    ):
        with self.lock:
            invocation = self.scope(session_id, task_id)
            if invocation:
                self.tasks[task_id] = invocation
                self.start_child(invocation, session_id, user_message, prompt_text(system_prompt))
            elif not self.started:
                self.report(
                    self.rec.start(
                        self.plan.connected(self.offered),
                        self.plan.prompt,
                        system_prompt=prompt_text(system_prompt),
                    )
                )
                self.started = True
            self.history(conversation_history)

    def response(
        self,
        assistant_message,
        usage,
        finish_reason,
        response_model=None,
        auxiliary=False,
        **kwargs,
    ):
        try:
            parts, tokens = translate.parts(assistant_message), translate.usage(usage)
        except Exception as exc:
            raise RecordingFailed(str(exc)) from exc
        self.report(
            self.rec.step(
                parts,
                usage=tokens,
                model_name=response_model or self.c.model.id,
                finish_reasons=[finish_reason] if finish_reason else None,
                subagent=self.scope(**kwargs),
            )
        )
        if not auxiliary and not self.scope(**kwargs):
            self.response_count += 1
            self.refused |= finish_reason == "content_filter" or bool(
                getattr(assistant_message, "refusal", None)
            )

    def result(self, tool_call_id, result, status=None, **kwargs):
        with self.lock:
            if tool_call_id in self.results:
                return
            payload = (
                result.get("text_summary", result)
                if isinstance(result, dict) and result.get("_multimodal")
                else result
            )
            content = translate.content(payload)
            try:
                body = json.loads(content)
            except (ValueError, TypeError):
                body = None
            failed = status in {"error", "blocked", "cancelled"} or (
                isinstance(body, dict) and bool(body.get("error"))
            )
            # Hermes may retain MCP structuredContent inside its JSON wrapper.
            # Otherwise preserve the parsed runtime result alongside the original text.
            structured = body.get("structuredContent", body) if isinstance(body, dict) else body
            native_structured, images = self.mcp_results.pop(tool_call_id, (None, []))
            if native_structured is not None:
                structured = native_structured
            recorded = [Text(text=content), *images] if images else content
            self.report(
                self.rec.result(
                    tool_call_id, recorded, is_error=failed, structured_content=structured
                )
            )
            self.results.add(tool_call_id)

    def auxiliary_before(self, model, aux_task, **kwargs):
        if model != self.c.model.id or aux_task != "compression":
            raise RecordingFailed("Hermes attempted an unconfigured auxiliary model call")
        self.aux_request.set(kwargs["api_request_id"])
        if not self.started:
            system_prompt = self.c.system_prompt
            if system_prompt is None:
                system_prompt = self.runtime._cached_system_prompt
            self.before(system_prompt, [])

    def auxiliary_after(
        self,
        response=None,
        error=None,
        usage=None,
        finish_reason=None,
        response_model=None,
        **kwargs,
    ):
        snapshot = self.aux_messages.pop(kwargs.get("api_request_id"), None)
        native_response = self.aux_responses.pop(kwargs.get("api_request_id"), None)
        if error is not None:
            return  # A failed HTTP attempt is not a model response; Hermes owns retries.
        if snapshot is not None:
            from agent.transports import get_transport  # ty: ignore[import-not-found]

            normalized = get_transport("anthropic_messages").normalize_response(snapshot)
            self.response(
                SimpleNamespace(
                    content=normalized.content,
                    tool_calls=normalized.tool_calls,
                    reasoning=normalized.reasoning,
                ),
                self.runtime._usage_summary_for_api_request_hook(snapshot),
                normalized.finish_reason,
                snapshot.model,
                auxiliary=True,
                **kwargs,
            )
            return
        if self.c.model.provider == "anthropic":
            raise RecordingFailed("Hermes omitted the native Anthropic compression events")
        if native_response is None:
            raise RecordingFailed("Hermes omitted the completed compression response")
        native, normalized = native_response
        from agent import auxiliary_hooks  # ty: ignore[import-not-found]

        message, finish_reason, usage = normalized or (
            *auxiliary_hooks._first_choice_message(native),
            auxiliary_hooks._usage_summary(native),
        )
        if isinstance(message, dict):
            message = SimpleNamespace(**message)
        self.response(
            message,
            usage,
            finish_reason,
            auxiliary_hooks._field(native, "model"),
            auxiliary=True,
            **kwargs,
        )

    @contextmanager
    def native_auxiliary_events(self):
        """Observe the pinned native stream callback without changing its execution.

        Preserve full responses before the public hook sanitizes them. Anthropic's
        auxiliary facade also drops cache buckets; its SDK stream retains them.
        Keep native callbacks and return values intact, restoring them after the run.
        """
        from agent import auxiliary_client, auxiliary_hooks  # ty: ignore[import-not-found]

        original = auxiliary_client._anthropic_aux_stream_event_hook
        original_finish = auxiliary_hooks.finish_aux_call_hooks

        def finish(hooks, response=None, error=None, *, normalized=None):
            if (
                hooks is not None
                and hooks.base.get("aux_task") == "compression"
                and response is not None
                and error is None
            ):
                self.aux_responses[hooks.base["api_request_id"]] = (response, normalized)
            return original_finish(hooks, response, error, normalized=normalized)

        def factory():
            from anthropic.lib.streaming._messages import accumulate_event

            native_callback = original()
            request_id = self.aux_request.get()
            if not request_id:
                raise RecordingFailed("Anthropic compression stream has no native request ID")

            def observe(event):
                native_callback(event)
                try:
                    self.aux_messages[request_id] = accumulate_event(
                        event=event.model_copy(deep=True),
                        current_snapshot=self.aux_messages.get(request_id),
                    )
                except Exception as exc:
                    raise RecordingFailed(str(exc)) from exc

            return observe

        auxiliary_hooks.finish_aux_call_hooks = finish
        if self.c.model.provider == "anthropic":
            auxiliary_client._anthropic_aux_stream_event_hook = factory
        try:
            yield
        finally:
            auxiliary_client._anthropic_aux_stream_event_hook = original
            auxiliary_hooks.finish_aux_call_hooks = original_finish

    @contextmanager
    def native_mcp_events(self):
        """Retain MCP images and structured data before Hermes renders the model view."""
        from tools.mcp import handlers  # ty: ignore[import-not-found]
        from tools.mcp.common import mcp_field  # ty: ignore[import-not-found]

        original = handlers._render_call_tool_result

        def render(result, *args, **kwargs):
            rendered = original(result, *args, **kwargs)
            call_id = self.active_call.get()
            if call_id:
                with self.lock:
                    self.mcp_results[call_id] = (
                        mcp_field(result, "structured_content", "structuredContent"),
                        translate.mcp_images(result, self.rec),
                    )
            return rendered

        handlers._render_call_tool_result = render
        try:
            yield
        finally:
            handlers._render_call_tool_result = original

    def compacted(self, session_id, old_session_id="", **kwargs):
        if old_session_id in self.sessions:
            self.sessions[session_id] = self.sessions[old_session_id]

    def register(self, context):
        return [
            context.register_middleware("llm_request", self.request),
            context.register_middleware("tool_execution", self.tool_execution),
            *(
                context.register_hook(name, callback)
                for name, callback in (
                    ("pre_api_request", self.before),
                    ("post_api_request", self.response),
                    ("post_tool_call", self.result),
                    ("subagent_start", self.child_start),
                    ("subagent_stop", self.child_stop),
                    ("pre_auxiliary_call", self.auxiliary_before),
                    ("post_auxiliary_call", self.auxiliary_after),
                    ("post_compaction", self.compacted),
                )
            ),
        ]
