"""The selected coding tools captured from the pinned native runtime."""

import json
import platform
from importlib.metadata import version
from importlib.resources import files

from avp.descriptor import AgentDescriptor, ModelPattern, Tool

NAME = "avp-antigravity-cli"
RUNTIME_VERSION = "1.5.24"
MODEL_ALIAS = "avp-commissioned-model"


def describe() -> AgentDescriptor:
    tools = json.loads(files("avp_antigravity_cli").joinpath("tools.json").read_text())
    # The pinned native runtime renders this description for the host OS.
    system, shell = ("mac", "zsh") if platform.system() == "Darwin" else ("linux", "bash")
    for tool in tools:
        if tool["name"] == "run_command":
            tool["description"] = tool["description"].replace(
                "Operating System: mac. Shell: zsh.",
                f"Operating System: {system}. Shell: {shell}.",
            )
    return AgentDescriptor(
        avp_version="0.1",
        agent_name=NAME,
        agent_version=version(NAME),
        supported_models=[ModelPattern(provider="google", id="*")],
        tools=[Tool.model_validate(t) for t in tools],
    )
