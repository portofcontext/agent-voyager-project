# Antigravity CLI adapter

Draft replacement for the Gemini CLI adapter, using native Antigravity CLI
**1.5.22**. Antigravity owns model calls, tools, and the agent loop. This package
configures a private profile and translates its transcript, stream events, and
lifecycle hooks through the AVP Recorder.

This is a review draft, not a released built-in image. See the
[review notes](../../../docs/adapters/antigravity-migration.md) for outstanding
runtime questions and the release handoff.

## Development

From the repository root:

```sh
uv sync --locked --project agents/avp-antigravity-cli/python
python3 agents/avp-antigravity-cli/python/install-runtime.py /tmp/avp-antigravity-runtime
export AVP_ANTIGRAVITY_CLI=/tmp/avp-antigravity-runtime/antigravity
uv run --project agents/avp-antigravity-cli/python avp-antigravity-cli describe
make antigravity-cli-check
```

The downloader verifies the pinned official archive's SHA-512. It supports
Linux amd64/arm64 and macOS arm64. Alternatively, install the same native
version yourself and expose `agy` on PATH. The adapter disables auto-update
for its child process and refuses other versions. The native binary is a
separate Google distribution; this adapter's Apache license does not license it.

Run from the task workspace using the installed `avp-antigravity-cli` command:

```sh
avp-antigravity-cli run --commission /absolute/path/commission.json --out trajectory.json
```

A Commission uses provider `google`, a Gemini model ID, and an environment
credential reference, for example `"credential": {"env": "GEMINI_API_KEY"}`.
Set that variable in the launch environment. `base_url` and proxy credentials
are supported. The adapter does not use the user's interactive Google login.

## Supported behavior

The default tool set is `read_file`, `write_file`, `edit_file`, `run_command`,
and `manage_task`. Commissioned MCP servers and skills are configured in the
private profile. MCP tool definitions include the native `toolSummary` field;
the recorded catalog also includes the runtime's MCP resource helpers.
Structured output uses the native `finish` tool and final `structured_output`
value, followed by JSON Schema validation.

Each native planner response becomes one ATIF response, preserving grouped
tool calls, reasoning, per-response usage, and tool errors. Missing usage stays
unknown. Cached input tokens are included in the ATIF prompt total. Hooks
supply native call IDs; calls rejected before hooks receive IDs derived from
the conversation and result-step index.

## Current limits

- Explicit `system_prompt` replacement is refused. The assembled native system
  prompt is not exposed by the interfaces used here and is not recorded.
- A Commission that disables `manage_task`, including `enabled_tools: []`, is
  refused: native 1.5.22 still offers that tool despite the custom-agent list.
- Delegation, browser/vision tools, and persistent memory are not enabled.
  Compaction responses and interrupted-run recovery need further native coverage.
- MCP observations preserve the native rendered text. The hooks and transcript
  used here do not expose the original MCP `structuredContent` or image blocks.
- Workspaces with discovered executable agent customizations are refused;
  ordinary workspace instructions can still affect the native prompt.
- Native HTTP MCP authentication, live Google calls, and sandbox conformance
  remain unvalidated. Stdio MCP is covered by the native fixture suite.

## Verification

The normal check uses recorded native-shaped fixtures and skips the opt-in
runtime suite. Run the real binary against a local Gemini endpoint, without
provider credentials or charges:

```sh
AVP_TEST_ANTIGRAVITY=1 uv run --project agents/avp-antigravity-cli/python \
  pytest -q agents/avp-antigravity-cli/python/tests
```

Use isolated temporary workspaces outside a repository containing `.agents`
customizations. Tests compare recorded tool definitions with the actual native
model request and exercise grouped calls, errors, tool filtering, skills, MCP,
and schema-constrained output. CI runs this suite separately on Linux.

For live validation, supply a Google credential in the launch environment and
run a Commission in a disposable workspace that reads a known file, calls a
fixture MCP tool, and returns a schema-constrained result. Inspect the resulting
ATIF trajectory before marking the draft ready for merge. The local fixtures
do not establish real-provider conformance.
