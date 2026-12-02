"""Translate Hermes lifecycle hooks, including concurrent delegated sessions."""

import json
from contextvars import ContextVar
from threading import RLock
from types import SimpleNamespace
from typing import Any

from avp.descriptor import Tool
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
            content = translate.content(result)
            try:
                body = json.loads(content)
            except (ValueError, TypeError):
                body = None
            failed = status in {"error", "blocked", "cancelled"} or (
                isinstance(body, dict) and bool(body.get("error"))
            )
            self.report(self.rec.result(tool_call_id, content, is_error=failed))
            self.results.add(tool_call_id)

    def auxiliary_before(self, model, aux_task, **kwargs):
        if model != self.c.model.id or aux_task != "compression":
            raise RecordingFailed("Hermes attempted an unconfigured auxiliary model call")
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
        if error is not None:
            return  # A failed HTTP attempt is not a model response; Hermes owns retries.
        if not response or "assistant_message" not in response:
            raise RecordingFailed("Hermes omitted the completed compression response")
        message = response["assistant_message"]
        self.response(
            SimpleNamespace(**message),
            usage,
            finish_reason,
            response_model,
            auxiliary=True,
            **kwargs,
        )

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
