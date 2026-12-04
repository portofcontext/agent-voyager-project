# Antigravity CLI migration

This replaces Gemini CLI with native Antigravity CLI 1.5.24. The adapter
configures the native runtime and records ATIF trajectories. See the
[adapter README](../../agents/avp-antigravity-cli/python/README.md) for setup
and the supported subset.

## Upstream feedback and implementation

[pierpaolo28 confirmed these interface limits](https://github.com/portofcontext/agent-voyager-project/pull/129#issuecomment-7417563495).

- **Response events:** `transcript_full.jsonl` is an undocumented local log.
  `stream-json` lacks the detail needed for complete ATIF recording. This
  adapter retains the transcript reader under an exact runtime pin and native
  regression tests. Evaluate [ACP](https://antigravity.google/docs/cli/acp/)
  or the [Python SDK](https://github.com/Google-Antigravity/antigravity-sdk-python)
  for a supported event interface before extending coverage to compaction or
  child conversations.
- **Configuration:** No CLI interface dumps rendered prompts or effective tool
  schemas. `excludeDefaultComponents: true` removes default components but
  still XML-wraps prompt sections, so exact `system_prompt` replacement remains
  refused. The custom agent sets `inheritCustomizations: false` and
  `inheritMcp: false`. Its recording hooks and commissioned MCP servers live
  in an explicitly loaded private plugin; disabling inheritance also disables
  profile-level hooks. Executable workspace customizations remain refused.
- **Tool exclusion:** `manage_task` cannot be hidden through flags or custom
  agents. A `PreToolUse` hook can deny execution, as the adapter already does
  for uncommissioned calls. Commissions disabling `manage_task` remain refused
  because the runtime still offers it to the model.
- **MCP:** Hooks expose flat result/error strings, not original structured
  results or content blocks. The CLI cannot dump live schemas. The adapter
  retains its separate native discovery session and cache reads, compares
  schemas before invocation, and records the rendered results. Native tests
  compare recorded tool definitions with those actually offered to the model.
- **Distribution:** The downloader pins the official
  [GitHub Release](https://github.com/google-antigravity/antigravity-cli/releases/tag/1.5.24)
  and its published SHA-256 digests. Auto-update remains disabled. Upstream
  recommends fetching at build time rather than bundling the binary into
  redistributed images; deployment packaging must follow that guidance and
  the [Google terms](https://antigravity.google/terms). The Python package does
  not contain the native binary.

## Validation and distribution

Native CI covers Linux and macOS, including platform-specific tool descriptions,
ambient-rule exclusion, grouped calls, errors, commissioned skills, stdio MCP,
and structured output. The fixture endpoint makes no paid model calls.

Live Gemini 3.8 Flash validation passed through a local Vertex AI credential
proxy using a short-lived `gcloud` token. The run verified file reads, stdio MCP,
structured output, and token totals against the provider responses. It also
exposed a native model-preset alias collision; the adapter now uses a private
custom-model selector to preserve the commissioned API model ID.

Direct Gemini API-key validation also passed with a temporary restricted key,
revoked after the run. Native tests cover HTTP MCP authentication, rejected
credentials, and cancellation during a tool call. Sandbox checks exposed an
empty-argument transcript omission, now normalized to an empty object.
The `prompts-first` conformance case remains unsupported because exact system
prompt replacement is unavailable. Delegation, browser/vision, persistent
memory, compaction, and recovery of interrupted model streams remain outside
the validated subset.

Adapter 0.0.1 is distributed as a Python package without the native binary.
CLI 0.8.3 installs it with a local Docker build that fetches the pinned Google
archive and verifies its checksum. Image publication is disabled for this
adapter in the catalog. Historical Gemini packages and images remain available
for older CLI releases; the current source and catalog use Antigravity.
Follow the [release guide](../releases/README.md) for later versions.
