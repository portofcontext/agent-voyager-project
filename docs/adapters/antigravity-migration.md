# Antigravity CLI replacement review

This draft replaces Gemini CLI with native Antigravity CLI 1.5.22. The adapter
records ATIF trajectories using transcripts, stream events, and lifecycle
hooks. See the [adapter README](../../agents/avp-antigravity-cli/python/README.md)
for setup and current limits.

## Questions for the Antigravity team

1. **Response events:** Is `transcript_full.jsonl` a supported interface? Can
   stream events expose complete responses, call IDs, usage, and tool results,
   including interruptions, compaction, and child conversations?
2. **Configuration:** Can we read and exactly replace the system prompt, inspect
   effective tool schemas, and disable workspace customization discovery?
3. **Tool exclusion:** How can we hide `manage_task`? Version 1.5.22 still offers
   it with an empty custom-agent tool list. The adapter currently refuses
   Commissions that disable it.
4. **MCP:** Can hooks expose original results, including `structuredContent`,
   content blocks, and `isError`? Can we discover connections and wrapped tool
   schemas without a separate session and native cache reads?
5. **Distribution:** What pinned downloads and container redistribution process
   should external adapters use?

## Before merge and release

- Resolve these questions or agree on the supported subset. Delegation,
  browser tools, memory, and compaction still need integration work.
- Validate live Google calls, HTTP MCP/authentication, sandbox behavior, and
  interrupted runs.
- Follow the [release guide](../releases/README.md): publish the adapter, build
  and pin its native CLI images, then release the CLI replacement.
