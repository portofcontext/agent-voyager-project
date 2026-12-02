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


def config_value(value):
    """Serialize credential references without resolving their values."""
    if isinstance(value, EnvSecret):
        if value.env not in os.environ:
            raise ValueError(f"Missing credential environment variable: {value.env}")
        return "${env:" + value.env + "}"
    if isinstance(value, ProxySecret):
        return "avp-proxy-stand-in"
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
        return "Hermes supports Anthropic, OpenAI, and OpenRouter providers"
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
                "env": {k: config_value(v) for k, v in (s.env or {}).items()},
            }
        else:
            entry = {
                "url": s.url,
                "transport": "streamable-http",
                "headers": {
                    k: config_value(v)
                    for k, v in (s.headers or {}).items()
                    if not isinstance(v, ProxySecret)
                },
            }
        servers[s.id] = {**entry, "lazy": False}
    config = {
        "model": {"streaming": False},
        "compression": {"enabled": True},
        "delegation": {"gateway_mode": "inline"},
        "memory": {"memory_enabled": False, "user_profile_enabled": False},
        "agent": {"skip_memory": True},
        "terminal": {"backend": "local", "cwd": str(Path.cwd())},
        "tools": {"tool_search": {"enabled": "off"}},
        "mcp_servers": servers,
        "plugins": {"enabled": [], "hook_callback_timeout": 0},
    }
    home.mkdir(parents=True, exist_ok=True)
    for skill in c.skills or []:
        for name, body in skill.files.items():
            path = home / "skills" / skill.name / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)
    credential = c.model.credential
    default_env = {
        "openai": "OPENAI_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
    }[c.model.provider]
    api_key = secret(credential) if credential is not None else os.environ.get(default_env)
    if not api_key:
        raise ValueError("Hermes requires a model credential")
    provider = "anthropic" if c.model.provider == "anthropic" else "custom"
    api_mode = "anthropic_messages" if c.model.provider == "anthropic" else "chat_completions"
    base_url = c.model.base_url or PROVIDERS[c.model.provider]
    # Hermes's auxiliary resolver can re-read profile credentials instead of the
    # main client's explicit key. Pin the complete route, including proxy stand-ins.
    config["auxiliary"] = {
        "compression": {
            "provider": provider,
            "api_mode": api_mode,
            "model": c.model.id,
            "base_url": base_url,
            "api_key": (
                config_value(credential) if credential is not None else "${env:" + default_env + "}"
            ),
            "fallback_chain": [],
        }
    }
    (home / "config.yaml").write_text(json.dumps(config))
    return {
        "model": c.model.id,
        "base_url": base_url,
        "api_key": api_key,
        "provider": provider,
        "api_mode": api_mode,
        "quiet_mode": True,
        "save_trajectories": False,
        "skip_context_files": True,
        "skip_memory": True,
        "skip_background_review": True,
        "load_soul_identity": False,
        "cwd": str(Path.cwd()),
    }
