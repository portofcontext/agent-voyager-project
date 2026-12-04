"""Native lifecycle observer and local Commission tool gate.

Invoked by Antigravity, never by a supervisor. The file stores native hook
payloads with an observation time; it is private adapter state, not a wire format.
"""

import json
import os
import sys
import time
from pathlib import Path


def main():
    root = Path(sys.argv[1])
    config = json.loads((root / "hook-config.json").read_text())
    event = json.load(sys.stdin)
    event["observed_at"] = time.time()
    output = {}
    if event["hookEventName"] == "PreInvocation" and config.get("mcp_servers"):
        catalog = {}
        cache = root / "profile/.gemini/antigravity-cli/mcp"
        for name in config["mcp_servers"]:
            directory = cache / f"avp_{name}"
            if not directory.is_dir():
                event["avp_mcp_error"] = f"Antigravity did not connect to MCP server {name}"
                break
            catalog[name] = [json.loads(p.read_text()) for p in sorted(directory.glob("*.json"))]
        if config.get("discover"):
            (root / "mcp-catalog.json").write_text(json.dumps(catalog))
            output = {"terminationBehavior": "terminate"}
        elif catalog != config["catalog"]:
            event["avp_mcp_error"] = "Antigravity's MCP schemas changed after discovery"
        if event.get("avp_mcp_error"):
            output = {
                "terminationBehavior": "terminate",
                "injectSteps": [{"errorMessage": {"userMessage": event["avp_mcp_error"]}}],
            }
    if event["hookEventName"] == "PreToolUse":
        allowed = event["toolCall"]["name"] in config["tools"]
        output = {"decision": "allow" if allowed else "deny"}
        if not allowed:
            output["reason"] = "The Commission does not enable this tool"
            event["avp_denied"] = True
    elif event["hookEventName"] == "PreInvocation" and event["modelName"] != config["model"]:
        output = {
            "terminationBehavior": "terminate",
            "injectSteps": [
                {"errorMessage": {"userMessage": "Antigravity changed the commissioned model"}}
            ],
        }
        event["avp_error"] = "Antigravity changed the commissioned model"
    fd = os.open(root / "hooks.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, (json.dumps(event) + "\n").encode())
    finally:
        os.close(fd)
    print(json.dumps(output))


if __name__ == "__main__":
    main()
