"""The fixed tool surface of the pinned Hermes runtime."""

import json
from importlib.metadata import version
from importlib.resources import files

from avp.descriptor import AgentDescriptor, ModelPattern, Subagent, Tool

AGENT_NAME = "avp-hermes"
RUNTIME_REVISION = "a6d60eda2aa6d0bf59189a79647ca8e35600a141"
TOOL_NAMES = (
    "terminal",
    "process_manage",
    "read_file",
    "write_file",
    "patch",
    "search_files",
    "todo_list",
    "skills_list",
    "skill_view",
    "skill_manage",
    "delegate_task",
)
PROVIDERS = {
    "anthropic": "https://api.anthropic.com",
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}


def describe() -> AgentDescriptor:
    return AgentDescriptor(
        avp_version="0.1",
        agent_name=AGENT_NAME,
        agent_version=version(AGENT_NAME),
        supported_models=[ModelPattern(provider=p, id="*") for p in PROVIDERS],
        subagents=[
            Subagent(
                name="hermes",
                description="Native Hermes delegated task.",
                tools=[
                    Tool.model_validate(t)
                    for t in json.loads(files(__package__).joinpath("tools.json").read_text())
                    if t["name"] != "delegate_task"
                ],
            )
        ],
        tools=[
            Tool.model_validate(t)
            for t in json.loads(files(__package__).joinpath("tools.json").read_text())
        ],
    )
