"""The selected coding tools captured from the pinned native runtime."""

import json
from importlib.metadata import version
from importlib.resources import files

from avp.descriptor import AgentDescriptor, ModelPattern, Tool

NAME = "avp-antigravity-cli"
RUNTIME_VERSION = "1.5.22"


def describe() -> AgentDescriptor:
    return AgentDescriptor(
        avp_version="0.1",
        agent_name=NAME,
        agent_version=version(NAME),
        supported_models=[ModelPattern(provider="google", id="*")],
        tools=[
            Tool.model_validate(t)
            for t in json.loads(files("avp_antigravity_cli").joinpath("tools.json").read_text())
        ],
    )
