# avp-hermes

An AVP adapter for Nous Research's Hermes Agent v0.23.6, pinned to
`a6d60eda2aa6d0bf59189a79647ca8e35600a141`. Hermes owns model calls, tool execution,
and the conversation loop. Native lifecycle hooks report responses and tool
results to the AVP Recorder.

## Install and develop

Python 3.14 is required. Hermes intentionally does not distribute a pip wheel:
use its [source installation](https://hermes-agent.nousresearch.com/docs/getting-started/installation).
Install this adapter into that runtime's environment. `ping` and `describe`
work in an SDK-only environment; `run` also requires the pinned Hermes source.
The worker verifies its Git revision before importing the runtime; the source
checkout must not contain a `.env` file.
Install the released image with `avp agent install hermes`. It includes the
pinned native source and released adapter and SDK packages.

From the AVP repository root, prepare a separate native test environment:

```sh
git clone --depth 1 --branch v0.23.6 https://github.com/NousResearch/hermes-agent.git /tmp/avp-hermes-runtime
uv venv --python 3.14 /tmp/avp-hermes-runtime/.venv
uv --no-config pip install --python /tmp/avp-hermes-runtime/.venv/bin/python \
  --overrides agents/avp-hermes/python/runtime-overrides.txt \
  -e /tmp/avp-hermes-runtime -e avp-sdk/python -e agents/avp-hermes/python \
  'mcp>=1.28,<2'
/tmp/avp-hermes-runtime/.venv/bin/avp-hermes-cli ping
/tmp/avp-hermes-runtime/.venv/bin/avp-hermes-cli describe
/tmp/avp-hermes-runtime/.venv/bin/avp-hermes-cli run \
  --commission commission.json --out trajectory.json
```

The override file matches Hermes's own release overrides. In particular,
`browser-harness` still pins an older Pillow. Keep Hermes in its own environment.
For a published adapter, install its released wheel and SDK version there
instead of the two local editable packages.

The adapter code uses Apache 2.0. Its captured Hermes tool catalog retains
Nous Research's MIT license and attribution in `NOTICE`.

## Configuration and recording

Each run starts a fresh worker process with a private Hermes profile. The
adapter exposes Hermes's file, terminal, process, todo, and skill tools.
Commission allowlists select their native registry entries. Commissioned MCP
servers connect through Hermes before the first model call; their actual tool
names, schemas, and ownership are recorded. Skills and support files go into
the private profile and load through `skill_view`.
MCP servers use their explicit native toolset names, so a server named `file`
does not enable Hermes's built-in file tools.

Anthropic uses the native Messages client. OpenAI and OpenRouter use the native
Chat Completions client, with the
Commission's model, endpoint, and environment credential or proxy stand-in.
An explicit system prompt, including an empty string, replaces the native
prompt through Hermes's request middleware. Otherwise the Recorder captures
the assembled native prompt before the first request.

`output_schema` configures the native request's JSON schema format, using
`response_format` for Chat Completions and `output_config` for Anthropic.
The adapter parses the final answer and validates it with JSON Schema Draft
2020-12. Malformed JSON and schema mismatches retain the returned output and
end with `output_invalid`. The provider must support the requested schema.

Hermes's `delegate_task` can launch parallel children. The adapter records
each child's prompt, effective tools, responses, results, and stop reason in
its own trajectory, referenced by the original delegation call. Children
inherit the selected model and native tool restrictions. `enabled_subagents`
controls the built-in `hermes` subagent; disabling it also hides delegation.
The native inline mode joins children before returning their tool result.

Native context compaction stays enabled. Its auxiliary model uses the
Commission's explicit model route and credentials. Auxiliary lifecycle hooks
record summary responses and their usage; session rotation preserves child
ownership. The adapter captures full auxiliary responses before the public
observer payload shortens them. For Anthropic, it also observes the native stream
callback through the pinned SDK accumulator, preserving cache buckets that
Hermes's auxiliary compatibility response otherwise drops.
The trajectory retains the earlier responses even when Hermes removes them
from the model's active context.

Each `post_api_request` is one recorded model response. The adapter preserves
native tool-call IDs, text, reasoning, and per-response usage. Hermes's
normalized prompt count includes cache reads and writes; output includes
reasoning. Missing usage stays unknown. Tool hooks record results; history
also supplies results for calls rejected before execution. Recording failures
stop the run instead of being swallowed by Hermes's observer dispatch.

The launcher owns OS isolation, workspace provisioning, and network access.
The worker receives the launcher's environment. It does not use the user's
Hermes profile, and project plugin and context-file discovery are disabled.

## Limits

- Models that Hermes switches to a different API mode stop before inference.
- Browser tools, vision, persistent memory, and background review are not
  enabled by this adapter.
- The native tool catalog is captured from the pinned runtime. The active
  session's schemas are recorded separately. Run `scripts/capture_tools.py`
  with the Hermes environment when updating the runtime.
- Tool results retain Hermes's rendered text and parsed JSON when available.
  Original MCP `structuredContent` and images are captured before rendering.
  PNG, JPEG, GIF, and WebP images are saved beside the trajectory, including
  embedded image resources. Other binary media are not saved as assets.
- Hermes can fetch provider metadata during startup. Network confinement
  and whether those provider hosts are allowed remain launcher decisions.
- Native integrations are tested in separate processes. Parent cancellation
  requests native interruption, then terminates the worker process group if
  it does not exit within the grace period.

## Verification

```sh
make hermes-check
AVP_TEST_HERMES=1 \
  AVP_HERMES_TEST_PYTHON=/tmp/avp-hermes-runtime/.venv/bin/python \
  uv run --project agents/avp-hermes/python pytest agents/avp-hermes/python/tests/test_native.py
make check
```

Native tests use a local scripted model and MCP fixture, with no API credits.
For a real-model check, supply a Commission with an environment credential,
a supported model such as `openai/gpt-4.1-mini`, and a prompt that reads a
fixture file. Run the command above from that fixture's directory and inspect
the saved trajectory for the tool result, final response, and usage.
With an AVP CLI development image installed, a model credential of
`{"proxy":"anthropic"}` uses the CLI's `anthropic` vault entry. A live check
can ask `delegate_task` to send two children to read the fixture and return a
schema-constrained result; verify the child references and combined usage.
