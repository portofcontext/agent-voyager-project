"""Configure a fresh native CLI profile from a Commission."""

import json
import os
import shlex
import sys
from pathlib import Path

from avp.commission import Commission, EnvSecret, McpServerStdio, ProxySecret
from avp.utils.run_plan import RunPlan
from avp_antigravity_cli import hook
from avp_antigravity_cli.descriptor import MODEL_ALIAS


def refusal(c: Commission, plan: RunPlan) -> str | None:
    if c.model.provider != "google":
        return "Antigravity CLI currently supports the Google Gemini provider"
    if c.system_prompt is not None:
        return "The native CLI appends instructions to custom-agent prompts; exact system_prompt replacement is unavailable"
    if "manage_task" in plan.turned_off.tools:
        return "Antigravity CLI 1.5.24 always offers manage_task; this adapter cannot hide it"
    if c.skills and "read_file" in plan.turned_off.tools:
        return "Commissioned skills require the native read_file tool"
    # The launcher supplies the workspace. Refuse ambient executable
    # customizations rather than mutating the user's repository to hide them.
    for directory in (Path.cwd(), *Path.cwd().parents):
        for folder in (".agents", ".agent", "_agents", "_agent"):
            base = directory / folder
            if any(
                (base / name).exists()
                for name in (
                    "hooks.json",
                    "mcp_config.json",
                    "plugins",
                    "skills",
                    "agents",
                    "skills.json",
                    "agents.json",
                    "plugins.json",
                )
            ):
                return f"Uncommissioned Antigravity customizations exist in {base}"
        if (directory / ".git").exists():
            break
        if directory == Path.cwd() and not any((p / ".git").exists() for p in directory.parents):
            break
    return None


def configure(c: Commission, plan: RunPlan, root: Path) -> tuple[dict[str, str], Path]:
    credential = c.model.credential
    key = "avp-proxy-stand-in"
    if credential is None or isinstance(credential, EnvSecret):
        name = credential.env if isinstance(credential, EnvSecret) else "GEMINI_API_KEY"
        key = os.environ.get(name, "")
        if not key:
            raise ValueError(f"Missing credential environment variable: {name}")
    profile = root / "profile"
    config = profile / ".gemini" / "config"
    (config / "agents").mkdir(parents=True)
    # Load only this explicit plugin when ambient inheritance is disabled.
    # Profile-level hooks would otherwise be disabled along with workspace hooks.
    plugin = config / "plugins" / "avp"
    plugin.mkdir(parents=True)
    (plugin / "plugin.json").write_text(json.dumps({"name": "avp", "version": "0.0.1"}))
    servers = {}
    for server in c.mcp_servers or []:
        if isinstance(server, McpServerStdio):
            entry = {
                "command": server.command[0],
                "args": server.command[1:],
                "env": {k: resolve(v) for k, v in (server.env or {}).items()},
            }
        else:
            entry = {
                "serverUrl": server.url,
                "headers": {
                    k: resolve(v)
                    for k, v in (server.headers or {}).items()
                    if not isinstance(v, ProxySecret)
                },
            }
        servers[server.id] = {**entry, "timeoutSeconds": 10}
    (plugin / "mcp_config.json").write_text(json.dumps({"mcpServers": servers}))
    enabled = [t["function"]["name"] for t in plan.agent.tool_definitions or []]
    if c.output_schema is not None:
        enabled.append("finish")
    agent = {
        "name": "avp",
        "description": "Commissioned coding agent",
        "mainAgent": True,
        "subagent": False,
        "inheritCustomizations": False,
        "inheritMcp": False,
        "plugins": [str(plugin)],
        "tools": enabled,
    }
    skills = []
    for skill in c.skills or []:
        directory = profile / ".gemini" / "antigravity-cli" / "skills" / skill.name
        for name, body in skill.files.items():
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)
        skills.append(str(directory))
    agent["skills"] = skills
    # JSON is valid YAML frontmatter; it avoids interpreting skill/model text.
    (config / "agents" / "avp.md").write_text(
        "---\n" + json.dumps(agent) + "\n---\nComplete the user's task using the available tools.\n"
    )
    (root / "hook-config.json").write_text(
        json.dumps(
            {
                "tools": enabled,
                "model": c.model.id,
                "mcp_servers": list(servers),
                "discover": bool(servers),
            }
        )
    )
    command = shlex.join([sys.executable, str(Path(hook.__file__).resolve()), str(root)])
    handler = {"type": "command", "command": command, "timeout": 10}
    hooks = {
        name: (
            [{"matcher": "*", "hooks": [handler]}]
            if name in {"PreToolUse", "PostToolUse"}
            else [handler]
        )
        for name in (
            "SessionStart",
            "PreInvocation",
            "PostInvocation",
            "PreToolUse",
            "PostToolUse",
            "Stop",
        )
    }
    (plugin / "hooks.json").write_text(json.dumps({"avp": hooks}))
    settings = {
        "modelProvider": "gemini",
        # Built-in model IDs can resolve to native thinking presets before custom
        # model lookup. A private alias preserves the exact commissioned API ID.
        "customModelsConfig": {"customModels": {MODEL_ALIAS: {"modelName": c.model.id}}},
        "artifactReviewPolicy": "always-proceed",
        "allowNonWorkspaceAccess": True,
        "agentMode": "accept-edits",
        "permissions": {"deny": [f"{name}(*)" for name in plan.turned_off.tools]},
    }
    settings_file = root / "settings.json"
    settings_file.write_text(json.dumps(settings))
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("AGY_", "ANTIGRAVITY_", "GEMINI_", "GOOGLE_"))
    }
    # Only the child process receives this private home. The caller's shell
    # and user profile are never changed.
    env.update(
        HOME=str(profile),
        GEMINI_API_KEY=key,
        GOOGLE_GEMINI_BASE_URL=c.model.base_url or "https://generativelanguage.googleapis.com",
        AGY_CLI_DISABLE_AUTO_UPDATE="true",
        AGY_CLI_MODEL_API_MAX_RETRIES="0",
    )
    return env, settings_file


def resolve(value):
    if isinstance(value, EnvSecret):
        if value.env not in os.environ:
            raise ValueError(f"Missing credential environment variable: {value.env}")
        return os.environ[value.env]
    return value
