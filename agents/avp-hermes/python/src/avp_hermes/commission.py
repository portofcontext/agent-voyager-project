"""Translate a Commission into a private Hermes profile."""

import json
import os
from pathlib import Path

from avp.commission import Commission, EnvSecret, McpServerStdio, ProxySecret
from avp.utils.run_plan import RunPlan
from avp_hermes.descriptor import PROVIDERS


def secret(value):
    if isinstance(value, ProxySecret):
        return "avp-proxy-stand-in"
    if isinstance(value, EnvSecret):
        try:
            return os.environ[value.env]
        except KeyError:
            raise ValueError(f"Missing credential environment variable: {value.env}") from None
    return value


def referenced_environment(c: Commission) -> set[str]:
    secrets = [c.model.credential]
    for server in c.mcp_servers or []:
        values = server.env if isinstance(server, McpServerStdio) else server.headers
        secrets.extend((values or {}).values())
    return {value.env for value in secrets if isinstance(value, EnvSecret)}


def refusal(c: Commission, plan: RunPlan) -> str | None:
    if referenced_environment(c) & {
        "HERMES_HOME",
        "HERMES_ENABLE_PROJECT_PLUGINS",
        "HERMES_SINGLE_QUERY_SESSION",
        "HERMES_YOLO_MODE",
    }:
        return "A credential reference conflicts with Hermes runtime configuration"
    if c.model.provider not in PROVIDERS:
        return "Hermes supports OpenAI and OpenRouter chat-completions providers"
    if c.output_schema is not None:
        return "Hermes does not expose native final structured output"
    if c.skills and "skill_view" in plan.turned_off.tools:
        return "Commissioned skills require Hermes's skill_view tool"
    return None


def profile(c: Commission, home: Path) -> dict:
    servers = {}
    for s in c.mcp_servers or []:
        if isinstance(s, McpServerStdio):
            entry = {
                "command": s.command[0],
                "args": s.command[1:],
                "env": {k: secret(v) for k, v in (s.env or {}).items()},
            }
        else:
            entry = {
                "url": s.url,
                "transport": "streamable-http",
                "headers": {
                    k: secret(v)
                    for k, v in (s.headers or {}).items()
                    if not isinstance(v, ProxySecret)
                },
            }
        servers[s.id] = {**entry, "lazy": False}
    config = {
        "model": {"streaming": False},
        "compression": {"enabled": False},
        "memory": {"memory_enabled": False, "user_profile_enabled": False},
        "agent": {"skip_memory": True},
        "terminal": {"backend": "local", "cwd": str(Path.cwd())},
        "tools": {"tool_search": {"enabled": "off"}},
        "mcp_servers": servers,
        "plugins": {"enabled": []},
    }
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.yaml").write_text(json.dumps(config))
    for skill in c.skills or []:
        for name, body in skill.files.items():
            path = home / "skills" / skill.name / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)
    credential = c.model.credential
    api_key = (
        secret(credential)
        if credential is not None
        else os.environ.get(
            "OPENAI_API_KEY" if c.model.provider == "openai" else "OPENROUTER_API_KEY"
        )
    )
    if not api_key:
        raise ValueError("Hermes requires a model credential")
    return {
        "model": c.model.id,
        "base_url": c.model.base_url or PROVIDERS[c.model.provider],
        "api_key": api_key,
        "provider": "custom",
        "api_mode": "chat_completions",
        "quiet_mode": True,
        "save_trajectories": False,
        "skip_context_files": True,
        "skip_memory": True,
        "skip_background_review": True,
        "load_soul_identity": False,
        "cwd": str(Path.cwd()),
    }
