# Gemini CLI to Antigravity CLI migration

Status: blocked, draft implementation follow-up. The Gemini CLI adapter stays
available until Antigravity can produce the response data required by the
[Trajectory rules](../../spec/v0.1/trajectory.md#4-rules-for-agents).

## Interfaces inspected

On 2026-12-02, the official installer served Antigravity CLI **1.5.22**.
Its macOS arm64 payload was downloaded and verified against the installer's
SHA-512 manifest before inspecting `--help`. It offers `--output-format
stream-json`, `--settings`, `--json-schema`, and a log-file override. It does
not advertise an export of complete model responses.

The [headless CLI documentation](https://antigravity.google/docs/cli/headless/)
describes `init`, `step_update`, and `result` events. A tool step contains its
name, parameters, and output or error. The documented event does not identify
the model response that requested it. Usage can appear on execution steps,
including checkpoints, while the final result contains aggregate usage.

The official Python SDK **0.1.24**, at
[`97c5c53d0741c601ea8c2401497cad3b5ee8dc98`](https://github.com/google-antigravity/antigravity-sdk-python/tree/97c5c53d0741c601ea8c2401497cad3b5ee8dc98),
was also inspected. Its [changelog](https://github.com/google-antigravity/antigravity-sdk-python/blob/97c5c53d0741c601ea8c2401497cad3b5ee8dc98/google/antigravity/CHANGELOG.md)
explains why step usage was deprecated: a model invocation can produce several
execution steps. Its
[local harness protocol](https://github.com/google-antigravity/antigravity-sdk-python/blob/97c5c53d0741c601ea8c2401497cad3b5ee8dc98/google/antigravity/proto/localharness.proto)
separates `StepUpdate` from cumulative `UsageUpdate` events. Those events have
trajectory identity but no shared model-response identity. The SDK's tools
can have call IDs; that alone does not associate them with a model response.

These interfaces do not establish a reliable response grouping for AVP.
Inferring one response per tool step would overcount responses and misattribute
usage. Assigning a turn's aggregate usage to its final text step would lose
per-response data. Event arrival order is not a documented response boundary.
This is a limitation of the interfaces inspected, not a claim about every
internal Antigravity interface.

## Required integration evidence

Before replacing Gemini, demonstrate a native export or observer API that:

- Identifies each completed main model response, with all its text, reasoning,
  and tool calls grouped together.
- Associates that response's usage with it, retaining absent values as unknown.
- Correlates tool results and child-agent invocations with their originating
  calls, including parallel calls, errors, and cancellation.
- Exposes the effective tool catalog and Commission configuration before the
  first model call, or allows a run to refuse unsupported settings.

A local scripted provider test should emit a response containing two tool
calls, then a final text response. Verify that it produces two ATIF agent
steps, two matched results, and the exact input/output token totals. Include
a checkpoint and a delegated call to establish their accounting boundaries.

No Antigravity real-model check was performed: a conforming recorder has not
been established, and this environment has no Gemini API credential.

## Replacement scope once unblocked

Implement the adapter over the pinned `agy` runtime, configure it from the SDK
run plan, and add translation and native subprocess tests. Replace
`agents/avp-gemini-cli`, its npm workspace, Make targets, adapter trace checks,
and documentation together. Update release automation and the built-in
catalog only when the replacement package and image have been released, as
required by the [release guide](../releases/README.md).

Keep the migration in its own PR. There is no wire-contract change proposed,
and no compatibility alias is needed for v0.1.
