# Antigravity CLI replacement review

This draft replaces the Gemini CLI source adapter with a Python adapter over
native Antigravity CLI 1.5.22. It includes runtime configuration, ATIF recording,
unit and native integration tests, build and release registration, and removal
of the old npm workspace and built-in Gemini image entry. The new image is a
release follow-up, so this branch is not ready for a CLI release.

The [adapter README](../../agents/avp-antigravity-cli/python/README.md) contains
setup, supported behavior, and current limits.

## Native integration

The adapter launches the CLI in [headless mode](https://antigravity.google/docs/cli/headless/)
with a private profile and [lifecycle hooks](https://antigravity.google/docs/hooks/).
It combines `transcript_full.jsonl` planner records, stream usage and duration
updates, and hook call IDs. Native test fixtures verify that multiple calls
from one planner response remain one ATIF response. There is no established
ATIF-format blocker; the open questions are about native interface guarantees.

MCP discovery runs a separate native session whose pre-invocation hook stops it
before any model request. The real session reconnects and checks the discovered
schemas. The adapter records the schemas actually offered to the model,
including the added `toolSummary` field. Structured output is taken from the
native result envelope after the `finish` tool completes and validated against
the Commission's schema.

## Feedback requested from the Antigravity team

1. **Stable response events.** Is the full JSONL transcript a supported public
   interface? Can stream events expose the grouped response, native call IDs,
   per-response usage, and raw tool results directly, including interrupted
   responses, compaction, and child conversations?
2. **Effective configuration.** Can we read the assembled system prompt and
   effective tool schemas, and replace the system prompt exactly? Can an
   invocation disable workspace customization discovery without modifying the
   workspace? The draft refuses explicit system-prompt replacement.
3. **Tool exclusion.** Native 1.5.22 still offers `manage_task` with an empty
   custom-agent tool list. Permission denial blocks execution but does not hide
   its schema. What is the supported way to exclude it? The adapter currently
   refuses Commissions that turn it off.
4. **MCP fidelity and discovery.** Can hooks expose the original MCP result,
   including `structuredContent`, content blocks, and `isError`, plus the final
   wrapped tool schema? Is there a supported connection/catalog API that avoids
   a separate discovery session and reading the native MCP cache?
5. **Distribution.** What pinned download and container redistribution process
   should an external adapter use for the native CLI? The draft downloads
   official archives with recorded checksums; it does not vendor the binary.

These questions are based on tests against the pinned runtime, not claims that
Antigravity lacks the features altogether. Delegation, browser tools, memory,
and compaction need additional integration work before this adapter can offer
those capabilities.

## Before merge and release

Complete live Google validation, HTTP MCP/authentication and sandbox checks,
and native interruption/compaction coverage. Resolve the interface and
configuration gaps above or agree on the supported subset explicitly.

Then follow the [release guide](../releases/README.md): publish the adapter
against the already-released Python SDK, add a built-in Dockerfile that installs
those released packages and the pinned runtime, publish amd64/arm64 images,
and pin their digests in the CLI catalog. Only then release the CLI replacement.
No unreleased package is referenced by a CLI Dockerfile in this draft.
