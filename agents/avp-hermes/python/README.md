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
The adapter is not yet a released CLI built-in image.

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

## Configuration and recording

Each run starts a fresh worker process with a private Hermes profile. The
adapter exposes Hermes's file, terminal, process, todo, and skill tools.
Commission allowlists select their native registry entries. Commissioned MCP
servers connect through Hermes before the first model call; their actual tool
names, schemas, and ownership are recorded. Skills and support files go into
the private profile and load through `skill_view`.

OpenAI and OpenRouter use the native Chat Completions client, with the
Commission's model, endpoint, and environment credential or proxy stand-in.
An explicit system prompt, including an empty string, replaces the native
prompt through Hermes's request middleware. Otherwise the Recorder captures
the assembled native prompt before the first request.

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

- Structured final output is refused before starting the runtime. Models that
  Hermes switches to a different API mode also stop before inference.
- Delegation, browser tools, vision, persistent memory, background review,
  and compaction are not enabled by this adapter.
- The native tool catalog is captured from the pinned runtime. The active
  session's schemas are recorded separately. Run `scripts/capture_tools.py`
  with the Hermes environment when updating the runtime.
- MCP results are Hermes's native text representation. Original MCP
  structured content and binary response content are not exposed here.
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
