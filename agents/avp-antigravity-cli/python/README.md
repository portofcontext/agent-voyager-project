# Antigravity CLI adapter

Replacement for the Gemini CLI adapter, using native Antigravity CLI
**1.5.24**. Antigravity owns model calls, tools, and the agent loop. This package
configures a private profile and translates its transcript, stream events, and
lifecycle hooks through the AVP Recorder.

Install the adapter through CLI 0.8.4 or later:

```sh
avp agent install antigravity-cli
```

The CLI builds locally from released adapter 0.0.2 and SDK packages, then
downloads and verifies the native runtime. AVP does not publish an image
containing Google's binary. See the
[migration notes](../../../docs/adapters/antigravity-migration.md) for the
confirmed runtime limits.

## Development

From the repository root:

```sh
uv sync --locked --project agents/avp-antigravity-cli/python
python3 agents/avp-antigravity-cli/python/install-runtime.py /tmp/avp-antigravity-runtime
export AVP_ANTIGRAVITY_CLI=/tmp/avp-antigravity-runtime/antigravity
uv run --project agents/avp-antigravity-cli/python avp-antigravity-cli describe
make antigravity-cli-check
```

The downloader verifies the pinned GitHub Release archive's SHA-256. It supports
Linux amd64/arm64 and macOS arm64. Alternatively, install the same native
version yourself and expose `agy` on PATH. The adapter disables auto-update
for its child process and refuses other versions. The native binary is a
separate Google distribution; this adapter's Apache license does not license it.
Fetch it from the pinned release during the deployment build, rather than
shipping a binary in the adapter package. See the migration notes for
upstream distribution guidance.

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
private profile through an explicitly loaded plugin. Ambient customization and
MCP inheritance are disabled. Native MCP tool names use the `mcp_avp_` prefix;
ATIF server IDs retain their commissioned names. MCP tool definitions include
the native `toolSummary` field; the recorded catalog also includes the runtime's
MCP resource helpers.
Structured output uses the native `finish` tool and final `structured_output`
value, followed by JSON Schema validation.

`transcript_full.jsonl` is an undocumented local log, not a stable runtime API.
The adapter is tied to the pinned runtime and verified against native fixtures.
Each supported planner response becomes one ATIF response, preserving grouped
tool calls, reasoning, per-response usage, and tool errors. Missing usage stays
unknown. Cached input tokens are included in the ATIF prompt total. Hooks
supply native call IDs; calls rejected before hooks receive IDs derived from
the conversation and result-step index.

## Current limits

- Explicit `system_prompt` replacement is refused. The assembled native system
  prompt is not exposed by the interfaces used here and is not recorded.
  `excludeDefaultComponents` still wraps prompt sections in XML, so it does
  not provide exact replacement.
- A Commission that disables `manage_task`, including `enabled_tools: []`, is
  refused: native 1.5.24 still offers that tool despite the custom-agent list.
  `PreToolUse` can deny execution but cannot hide it from the model.
- Delegation, browser/vision tools, and persistent memory are not enabled.
  Compaction responses and recovery of interrupted model streams need further
  native coverage. Cancellation during a tool call is covered.
- MCP observations preserve the native rendered text. The hooks and transcript
  used here do not expose the original MCP `structuredContent` or image blocks.
- Workspaces with discovered executable agent customizations are refused;
  ordinary workspace instructions can still affect the native prompt.
- Full sandbox conformance is not claimed: the `prompts-first` case requires
  exact system-prompt replacement, which the runtime cannot provide.

## Verification

A live Gemini 3.8 Flash smoke test passed through a local credential proxy to
Vertex AI using a short-lived `gcloud` token. It covered a file read, stdio MCP
echo and addition calls, schema-constrained output, and ATIF usage matching the
provider responses. A separate live run passed against the direct Gemini API using a temporary
restricted API key, covering the same file, MCP, and structured-output flow.
The key was revoked after validation. `gcloud auth login` alone does not supply
the `GEMINI_API_KEY` expected by the direct path.

Native fixtures also cover authenticated HTTP MCP, rejection of invalid MCP
credentials, cancellation during a tool call, and empty tool arguments.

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
and schema-constrained output. CI runs this suite separately on Linux and macOS.

For live validation, supply a Google credential in the launch environment and
run a Commission in a disposable workspace that reads a known file, calls a
fixture MCP tool, and returns a schema-constrained result. Inspect the resulting
ATIF trajectory before releasing the adapter. The local fixtures
do not establish real-provider conformance.
