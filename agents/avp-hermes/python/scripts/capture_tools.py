"""Refresh the Descriptor catalog from the pinned Hermes source environment."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from avp_hermes.descriptor import TOOL_NAMES


def main() -> None:
    with TemporaryDirectory(prefix="avp-hermes-catalog-") as directory:
        os.environ["HERMES_HOME"] = directory
        os.environ["HERMES_ENABLE_PROJECT_PLUGINS"] = "0"
        Path(directory, "config.yaml").write_text(
            json.dumps({"tools": {"tool_search": {"enabled": "off"}}})
        )
        from tools.schemas import get_tool_definitions  # ty: ignore[import-not-found]

        definitions = get_tool_definitions(
            enabled_toolsets=["terminal", "file", "todo", "skills", "delegation"], quiet_mode=True
        )
        tools = [
            {
                "name": t["function"]["name"],
                "description": t["function"].get("description"),
                "inputSchema": t["function"]["parameters"],
            }
            for t in definitions
            if t["function"]["name"] in TOOL_NAMES
        ]
        assert {t["name"] for t in tools} == set(TOOL_NAMES)
        target = Path(__file__).resolve().parents[1] / "src/avp_hermes/tools.json"
        target.write_text(json.dumps(tools, indent=2) + "\n")


if __name__ == "__main__":
    main()
