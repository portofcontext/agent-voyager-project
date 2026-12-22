# Changelog

## Unreleased

### Release preparation

- Claude Code adapter 0.2.7 runs Claude Code 2.1.352, which assumes a 1M
  context window for models it does not recognize. The earlier pin assumed
  200k, so runs on newer models compacted early and failed.

- CLI 0.8.4 adds released Antigravity adapter 0.0.2. Installation builds locally
  and verifies the pinned Google runtime archive. Image publication excludes
  adapters marked for local builds; historical Gemini artifacts remain intact.

- CLI 0.8.2 includes the released Hermes image and Claude Code 0.2.6 patch.
  Image builds exclude versions
  already pinned in the catalog, even when registry lookups fail.

- Release SDK Python 0.1.0b4 and TypeScript 0.1.0-beta.4 with multi-child
  recording, Claude Code 0.2.6 with the empty-argument streaming fix, and
  Hermes 0.0.1 with its required SDK version.

- SDKs, adapters, and the CLI install from GitHub release packages outside the
  checkout. TypeScript development uses npm workspaces; built-in Dockerfiles
  install pinned released packages without a source archive.
- CLI updates install the SDK artifact declared by the release manifest.

### Fixed

- The README lists Hermes and the released Antigravity install name.

- Release manifests exclude uv's output-directory marker, which the asset
  upload does not include.

- Antigravity records empty tool arguments when the native transcript omits
  the empty object. Release validation covers direct Gemini API credentials,
  authenticated HTTP MCP, and cancellation during tool execution.

- Harbor consumer checks and the ATIF example share a dependency file that
  pins OpenTelemetry API to the version compatible with the viewer's FastAPI
  telemetry calls.

- Antigravity selects commissioned model IDs through a private custom-model
  alias, avoiding native thinking-preset aliases that refused real Gemini
  models. Live Gemini 3.8 Flash validation through a Vertex AI credential
  proxy covers file reads, MCP tools, structured output, and recorded usage.

- Antigravity records the native platform-specific command description, pins
  GitHub Release 1.5.24 with checksum verification, and loads commissioned
  hooks and MCP servers explicitly with ambient inheritance disabled. Native
  CI covers Linux and macOS.

- Hermes isolates MCP server toolsets from built-in names, preserves complete
  compaction responses, and saves original MCP structured results and images.
  Its captured tool catalog includes Nous Research's MIT attribution.

- Hermes preserves parsed tool-result JSON alongside the original text,
  including MCP `structuredContent` exposed by the runtime.

- Hermes profiles keep model and MCP environment credentials as references,
  resolving their values only in the runtime.

- Pydantic AI preserves reported zero token usage and cost, while responses
  with missing usage remain unknown.

- Claude records parent calls before applying early tool results and subagent
  events, and avoids double-counting aggregate and per-response child usage.

- Both SDK run plans preserve an explicitly empty system prompt.

- Claude accepts a streamed tool call with no arguments, which previously
  ended the run with a JSON decoding error.

### Added

- Replace the Gemini CLI source adapter with a native Antigravity CLI
  adapter, including ATIF recording, MCP, skills, structured output, and native
  integration checks. The old built-in entry is removed; Antigravity installs from released
  packages through a local image build. See the [review notes](docs/adapters/antigravity-migration.md).
- A Hermes Agent adapter configures the native runtime and records model
  responses, tool results, parallel delegated tasks, compaction, and usage as
  ATIF trajectories. Anthropic, OpenAI, and OpenRouter use native clients;
  schema-constrained final answers are validated before success.
- Both SDK Recorders support multiple subagent invocations from one tool
  call, including child system prompts, failure references, and combined usage.

- Trajectories record the configuration the runtime used in ATIF fields and
  typed `extra.avp` objects. Referenced skill directories and image files are
  saved beside the trajectory, preserving text and binary files byte for byte.
- A Harbor integration example uses saved ATIF runs directly for training
  extraction and the job viewer.

- `avp update` installs the newest CLI release, and `avp agent update`
  reinstalls the built-in agents whose versions the CLI changed.

- `avp hello-world` runs an example eval on three built-in agents against a
  mock model, with no credential.

- `avp eval share` publishes an eval at a public URL on agentvoyagerproject.com
  that lasts 30 days, and `avp eval unshare` takes it down.

- Built-in agents install from published images pinned by digest, when the CLI
  pins one. `avp agent install NAME --build` builds from the pinned source. The
  Agent images workflow publishes them for amd64 and arm64, and
  `make agent-images` records their digests.

- Built-in agent installation by name, with packaged Dockerfiles and verified
  source pins. `avp agent list --builtin` lists the available versions.

- GitHub beta releases for the Python SDK, TypeScript SDK, and CLI, with
  artifact checksums and clean-install verification before publication.

- Commission creation, validation with all errors and warnings, and a named
  library shared by `avp run` and evaluations. Runs and evals validate tasks
  before launch and check agent settings against a fresh Descriptor.

- A standalone CLI on the rebuilt v0.1 SDK, with sandboxed runs, evaluations,
  conformance commands, image installation, and vault credentials. The previous
  CLI is retained separately until the legacy cleanup.

- TypeScript endpoint helpers match Python's provider URL and API-key
  authentication lookup, with offline snapshots and optional cache refreshes.
- A TypeScript SDK in `avp-sdk/typescript`, following the Python reference for
  the rebuilt v0.1 specs. It uses generated wire types, the shared SDK cases,
  and the single price snapshot, bundled in its npm package.

### Changed

- Breaking: native ATIF-v1.8 replaces AVP's trajectory event stream in both SDKs,
  all eight adapters, and the CLI. File output writes one completed `trajectory.json`
  atomically; stdout emits the same document when it has no referenced files.
  Python uses pinned Harbor models, and TypeScript derives its wire types from them. The legacy event
  schema, exporter, CloudEvents wrapper, and AVP-specific OpenTelemetry
  converter are removed. Existing NDJSON runs require an older SDK to read.
- Traces use standard ATIF messages, tool calls, observations, reasoning, usage,
  and child trajectories, with AVP extensions for run outcomes and execution
  metadata. SDK output readers recover the final answer or a distinct typed
  result. CLI evaluation and sharing read ATIF, derive partial
  usage without counting children twice, and preserve unknown values.

- Agents install the published SDK betas and build from their own directories.

- Single runs and evaluations replace stored `run_id` and `supervisor` values
  at dispatch. Repeating a task creates distinct runs while preserving
  `thread_id`, `tags`, and `meta`.

- OpenCode uses the rebuilt TypeScript SDK, a standalone locked project, and
  a sandbox image. Native responses, tools, and child sessions feed the Recorder;
  a native plugin records the assembled system prompt and applies complete
  Commission prompt replacement. Legacy installer and release files are removed.

- Gemini CLI uses the rebuilt TypeScript SDK in a standalone locked project
  and sandbox image, with native sessions, tools, skills, and subagent usage.
  Legacy installer and release files are removed.

- Pi uses the rebuilt TypeScript SDK, its own locked project, and a Node 24
  sandbox image. Native responses and tools use the Recorder; inline skills
  use Pi's native loader. Legacy installer and release files are removed.

- Both SDK command lines include `avp_version` in their ping replies,
  matching the new CLI's image installation check.
- Deep Agents uses the rebuilt SDK in a standalone locked project with a
  sandbox image. Native model, tool, and subagent events use the Recorder;
  legacy installer and release files are removed.
- Pydantic AI installs as a sandbox image and no longer registers with the
  legacy wheel installer or conformance entrypoint.
- Claude uses the rebuilt Python SDK, a locked standalone project, and a
  sandbox image. Native responses, tools, and subagents report through the
  Recorder; the legacy wrapper and installer files are removed.
- avp-openai-agents uses the rebuilt SDK in a standalone locked project with a sandbox
  image and installed command. Legacy installer and release files are removed.

- Codex uses the rebuilt Python SDK in its own locked project, with an installed
  `avp-codex-cli`, a sandbox Dockerfile, proxy credentials, and native events
  translated through the Recorder. Its legacy registration and release files
  are removed. Its container uses Python 3.14.
- SDK prices, endpoints, and endpoint refresh rules are stored once in
  `avp-sdk/data/`. Python and TypeScript package builds bundle the
  shared files through relative links. Package checks cover the full data
  inventory, and all SDKs use shared endpoint translation cases.
- The SDK's `avp.utils.base_urls` is now `avp.utils.endpoints`. Each provider's
  entry adds where its API key goes (header and prefix), from the AI SDK package
  models.dev names for it, so a supervisor can set up a credential proxy.
- The Commission spec says a Model's `proxy` credential is the key alone, which
  the proxy adds the way the provider's API expects.

### Removed

- Temporary planning files. Release checks are tracked in the release PR;
  future proposals have moved to the internal ticketing board.

- Legacy SDK bindings, CLI, conformance harness, root uv workspace, and Python
  agent template and scaffolder. Checks now run each maintained project in its
  own environment. Schema and provider-data generation stay in `scripts/`,
  which also holds skill packaging.
- Legacy publication and fresh-install workflows, which depended on the retired
  agent catalog and release manifests. Beta publication is tracked in #116.
  The legacy nightly price job is removed; `make sdk-data` refreshes both SDKs'
  shared prices and endpoints before publishing.

- Goose's Rust adapter and the Rust SDK, including legacy Rust bindings,
  scaffolding, generation, packaging, and CI jobs. Goose integration is deferred
  until its Python GDK is available.

### Fixed

- The OpenSandbox service key uses the system credential store or
  `OPENSANDBOX_SERVER_API_KEY`, and stays out of the TOML config.
- Check workflows use read-only repository permissions. The Codex test server
  requires TLS 1.2 or newer.

- SDK packaging checks install the TypeScript archive with a fresh npm cache,
  so clean CI runners do not depend on cached registry metadata.

- LLM judges accept models across providers, saved AVP credentials, and custom
  endpoints. Judge models are now explicit `origin/model` slugs; output token
  budgets are configurable. Missing saved credentials fail before agent runs begin.

## 0.5.0 (2026-10-22)

### Added

- `avp run` and `avp eval run` accept `--runtime local` to run installed agents
  without Docker or additional OS isolation. Runs keep fresh SDK state, saved
  workspaces and trajectories, process group cleanup, and an explicit runtime
  in their run manifest. Container-only environment settings are rejected.
- A reproducible onboarding experiment compares repository, prompt, CLI docs,
  and skill inputs on the same install-and-evaluate task, with separate trial
  workspaces and checks of the saved child artifacts.

### Fixed

- Local execution inherits the caller's environment, with explicit launch and
  manifest overrides, instead of dropping settings through a fixed allowlist.
- OpenCode preserves caller OpenTelemetry settings in native subprocesses.
- Claude materializes nested inline skill references before starting the SDK.
- Codex honors the launcher's native sandbox configuration instead of forcing
  a nested workspace sandbox inside containers.
- Codex records native client-side tool search instead of failing before MCP
  tool execution on models that use deferred discovery.
- Evaluation Commissions report the installed CLI's supervisor version. Codex
  runtime version checks use installed SDK metadata, with a drift check against
  the captured tool definitions.

## 0.4.0 (2026-10-21)

### Fixed

- Pydantic AI 0.0.3 crashed on its first model call (`Cannot instantiate
  typing.Union`) once the Anthropic SDK 2.0 came out, because a sandbox image
  resolved the newest dependencies the agent allowed. Python agent releases
  now ship a hash-checked `requirements.txt` exported from the workspace lock,
  and both the host install and the sandbox image install exactly those
  versions, so an upstream release can't change an agent after it ships.
  Pydantic AI also caps `anthropic<2`.
- The codex agent couldn't be installed: avp-cli 0.3.0 pinned
  `agent-codex-v0.0.2`, which was never released. `make release-cli` now cuts
  and waits on any agent release the CLI pins before tagging the CLI.

### Changed

- Every agent release carries an `avp-release.json` describing how the agent
  installs and runs: its artifacts, setup steps, environment, and pins such as
  the Node runtime or the Claude Code CLI version. Each agent declares these in
  its own package file, and the CLI follows the manifest instead of holding
  per-agent install code. The CLI's only per-agent data is which release to
  install, in `agents.json`, kept equal to each package version by `make pins`.
- An agent release is published only after its artifacts run in a sandbox
  image against a stub model, so a release that installs but can't run never
  ships. `make build-agents` and `make smoke-agents` run the same check
  locally.
- Local builds install from a directory laid out like a release:
  `avp agent install <name> --as <name>-dev --from dist/agents/<name>`. This
  replaces `--binary`, `--wheel`, and `--package`.
- `avp agent install --all` replaces any built-in install that isn't at the
  release this CLI pins.

### Upgrading

- Agents installed by an earlier avp-cli can't run with this one, since their
  installs have no release manifest. `avp agent list` says so; run
  `avp agent install --all` to reinstall them at the new releases
  (goose 0.2.2, claude-code 0.2.1, codex 0.0.2, openai-agents 0.0.3, pi 0.1.1,
  gemini-cli 0.1.1, deep-agents 0.1.1, pydantic-ai 0.0.4, opencode 0.1.2).

## 0.3.1 (2026-10-21)

### Fixed

- Pydantic AI could not connect to an MCP server whose `tools/list` is larger
  than 1 MiB, such as a gateway with hundreds of tools: MCP SDK 2 caps one
  SSE event at 1 MiB and FastMCP doesn't expose the setting. The adapter
  raises the cap to 64 MiB. Released as `agent-pydantic-ai-v0.0.3`.
- OpenCode refused models newer than the catalog its pinned binary bundles
  (`claude-haiku-5-5: not in OpenCode's model catalog`). The adapter now
  declares the Commission's model in the provider config, so it runs on the
  provider's SDK; unknown providers are still refused. Released as
  `agent-opencode-v0.1.1`.
- A grader timeout or API error in the `llm-judge` scorer ended the whole
  eval. It now fails that one cell, with the error in the board's failures.

## 0.3.0 (2026-10-21)

### Added

- MCP servers that use OAuth. `avp env secret login <handle> --url <mcp-url>`
  signs in through the browser and stores the login under a vault handle that
  a Commission references in `auth`. The broker refreshes the access token
  near expiry or after a 401, so long evals keep running and the token never
  enters the sandbox. `avp env secret list` marks OAuth handles and
  `avp env secret delete` removes them.
- `avp run --commission <id>` runs a library Commission once, with the task
  filling its `{input}`, so a single question can use the Commission's MCP
  servers, skills, and model without writing an eval.
- `avp agent install --all` installs every built-in agent at the versions
  this CLI pins, skips ones already installed, and reports failures without
  stopping. It is the install step in every quickstart.
- `avp agent install <name> --manifest <path>` installs your own agent by
  name. Built-in names are reserved, and the manifest must have a `container`
  block.
- `avp agent list` shows where each agent came from (an avp release, a
  manifest, or a local build), and eval run manifests record it per agent.

### Changed

- A local build of a built-in agent now installs under its own name
  (`avp agent install claude-code --as claude-code-dev --wheel ...`), and its
  artifacts are copied into the sandbox image. Before, `--wheel`, `--binary`,
  and `--package` installs replaced the built-in name while sandboxed runs
  still downloaded the release, so evals never ran the local build. Boards
  label a local build by its own name.
- The CLI no longer runs agents from a source checkout. `--agent` resolves
  installed agents and manifest paths only; `make build-agents` prints the
  `--as <name>-dev` installs.
- A built-in agent installs at the version this CLI pins instead of the
  newest release, and the sandbox image uses the installed version.
  `AVP_AGENT_REPO` now applies to sandbox images as well as host installs.

### Fixed

- Codex runs recorded every model call as taking 0 ms, so evals showed no
  time for Codex. The adapter now times each response from the request that
  produced it. Released as `agent-codex-v0.0.2`.

## 0.2.2 (2026-10-20)

### Added

- Pydantic AI adapter, installable with `avp agent install pydantic-ai` and
  released as `agent-pydantic-ai-v<version>`. It runs OpenAI, Anthropic, and
  Google models with tools from the Commission's MCP servers.
- `avp eval view` browses a finished eval in the terminal: a leaderboard of
  agents by tasks, then the selected run's orders, vessel (tools, subagents,
  and skills with their details), and log.
- Shared evals carry each run's vessel, orders, question, expected answer, and
  verdict, so the page shows what the agent could use and what it was asked.
  Runs recorded before this release are filled in from their trajectories at
  share time. Share links are now `/eval/<id>`; `/r/<id>` links redirect.
- `avp-conformance describe` fails when a declared tool has no description or
  an `inputSchema` that is not an object schema. Freeform tools may omit the
  schema. The agent template declares both for its `echo` tool.

- `make test-fresh` and a weekly CI job run each released Python agent's
  tests on a fresh install of its wheels, with the newest dependencies they
  allow, the way a sandbox image installs them. The workspace lockfile hides
  upstream changes from the other checks.

### Fixed

- `avp eval run` no longer runs the eval with an agent missing. An agent
  whose sandbox image fails to build stops the eval with the build error
  (exit 1), and one that can't run here stops it before any run (exit 2).
  The partial board read as complete. `avp run` exits 1 on a failed build.
- The OpenAI Agents and Pydantic AI agents no longer crash listing MCP tools
  under MCP SDK 2, which renamed a tool's `inputSchema` to `input_schema`.
  Released as `agent-openai-agents-v0.0.2` and `agent-pydantic-ai-v0.0.2`.
- A rate-limited `avp eval share` says to try again in a few minutes instead
  of printing the site's raw error object.
- Claude Code and Codex declared their built-in tools by name only, so
  descriptors and `agent_started` carried no descriptions or input schemas.
  Claude's capability probe now records the definitions the CLI sends the
  model (from a local stand-in that refuses the request, so nothing is spent),
  including its subagent and skill descriptions.
  Codex ships the definitions its pinned CLI sends each verified model,
  regenerated with `scripts/capture_tools.py`.

## 0.2.1 (2026-10-19)

### Changed

- `avp eval share` replaces `avp eval view`. It uploads a finished eval to
  agentvoyagerproject.com after a confirmation (`--yes` to skip it) and prints
  a short `/r/<id>` link that unfurls in Slack and expires after 30 days.
  `avp eval unshare` takes a link down with the delete token the share saved.
  Links that carried the whole eval in the URL are retired: they were too long
  to paste into chat.
- `avp --version` prints the CLI version.

### Fixed

- `avp init --dir` creates the directory instead of crashing when it is missing.
- The `llm-judge` scorer takes the canonical `anthropic/<model>` slug (a bare id
  still works) and rejects other providers with a clear message; it passed the
  slug straight to the Anthropic API, which refused it.
- A sandbox server started from another `AVP_HOME` answered health checks but
  refused this home's key, so every sandbox failed with "invalid credentials".
  The CLI now reports the conflicting server instead of reusing it.

## 0.2.0 (2026-10-19)

These changes retain the v0.1 wire schemas.

### Added

- Shared Python, Rust, and TypeScript Recorders for trajectory ordering, spans, and accounting.
- Stock agent entrypoints, shared preflight checks, and Python/Rust adapter templates.
- OpenAI Agents SDK and Codex adapters, installable as `openai-agents` and `codex`.
- Pi coding agent adapter (TypeScript), installable with `avp agent install pi` and
  released as `agent-pi-v<version>`. The TypeScript binding gains the stock
  entrypoint and preflight checks, and the CLI a `node` agent kind (`--package`).
- Gemini CLI adapter (TypeScript), installable with `avp agent install gemini-cli`
  and released as `agent-gemini-cli-v<version>`. The CLI's vault broker routes
  `google` credentials with `x-goog-api-key` and sets `GEMINI_API_KEY`.
- LangChain Deep Agents adapter, installable with `avp agent install deep-agents` and
  released as `agent-deep-agents-v<version>`, with `AvpCallbackHandler`, a LangChain
  callback handler that records any LangChain or LangGraph run through the Recorder.
- OpenCode adapter (TypeScript, a hermetic `opencode serve` per run), installable
  with `avp agent install opencode` and released as `agent-opencode-v<version>`
  with one archive per platform.
- Conformance checks accounting on every trajectory (the cache split inside
  `input_tokens`, `unknown` costs of zero, `computed` costs matching the price
  table) and adds cases for invalid provider credentials, the Commission system
  prompt, inline skills, and SIGTERM. Cases can set `credentials: "invalid"` and
  an `interrupt`.
- `avp-conformance check` meters provider traffic (`--meter`, on by default):
  a local proxy per provider reads each response's usage, and a case fails
  when the trajectory omits billed tokens or the agent ignores the endpoint
  variables. A `describe` that calls a model fails too. With no subagent
  rollups, each billed response must also be one turn's usage, so usage on
  the wrong turn fails even when the totals match.
- Tool-call conformance: cases for dependent rounds, parallel calls, and a
  tool that fails with an `isError` result or a protocol error
  (`Avptest_Fail` in the MCP fixture). A case's `tool_calls` judges each
  call's own result, and every trajectory is checked for tool pairing: each
  call invoked once under the turn that made it, returned once with its own
  id, and none left open in a converged run. PATTERNS.md gains the rules for
  translating native events.

### Changed

- Onboarding starts with the official AVP skill, updated for current CLI and adapter workflows.

- Managed launches use fresh home, workspace, and SDK state directories. Direct
  library calls inherit their caller's context.
- Goose uses v1.53.0 and requires Rust 1.94.1 or newer. Its old `events`,
  `provider_tap`, and `runstate` modules are removed; the emitter API has changed.
- Rust bindings preserve extension fields in an `extra` map.
- Claude no longer emits `claude_agent_sdk.chunks_merged` metadata.
- The trajectory spec defines `avp.cost.source` and requires SIGINT / SIGTERM to
  end the run with `agent_stopped(interrupted)`. The Python and TypeScript stock
  entrypoints cancel the run on those signals and exit 130.

### Fixed

- Skill archives preserve spec paths and include the referenced schemas and examples.

- Invalid Recorder reports fail visibly without corrupting valid state.
- Model-response boundaries, tool pairing, per-response usage, and cost accounting.
- Claude enforces `enabled_builtin_subagents` (as `Agent(<name>)` deny rules),
  `enabled_builtin_mcp_servers`, and an empty `enabled_builtin_skills`, which
  it had ignored; inline skills no longer hide the built-in ones. Preflight
  checks every Claude allow-list, not only tools.
- Provider endpoints follow one convention: `<PROVIDER>_HOST` is the root that
  stands in for the provider's origin and `<PROVIDER>_BASE_URL` adds the API's
  version path (`OPENAI_BASE_URL` ends in `/v1`). The CLI set both to the same
  value, and its broker dropped the version path, so vault-credentialed OpenAI
  and OpenRouter runs requested the wrong URL. Google runs now get endpoint
  variables, including `GOOGLE_GEMINI_BASE_URL`.
- Pi and Codex ignored the launcher's endpoint variables, so their traffic
  bypassed the credential broker. Pi now moves its catalog endpoint under
  `<ORIGIN>_HOST`, and Codex reads `OPENAI_BASE_URL`.
- Claude and Goose no longer generate session titles, model calls outside the
  loop the trajectory never recorded. Claude names its CLI session after the
  run; Goose turns session naming off.
- Claude turns recorded the `message_start` placeholder as `output_tokens`
  (typically 1). Each turn now carries its response's final `message_delta`
  usage.
- Subagent rollups carry the child's final usage. Claude's came from the task
  notification, taken before the child's last response completed, and its
  result text was the task description; both now come from the `Agent` tool
  result. Goose's had no usage; it now reads the child session's totals. A
  Goose subagent launched in the background (`delegate` with `async`) closed
  at launch with no result; its frame now closes when `load` returns the
  result, or as `abandoned` at stop, after which the run no longer reports
  `converged`.
- Claude and Goose split a response with several tool calls into one turn
  per call, because both runtimes run a tool as soon as its call streams in;
  the extra turns repeated the response's usage. Results are now held until
  the response completes, so it is one turn with all its calls.
- OpenAI Agents recorded an MCP result flagged `isError` as a success, with
  its content as a JSON string of SDK items. It is now `is_error: true` with
  text blocks.
- Claude's capability probe no longer calls the model. It sent its probe prompt
  to the CLI's default model on every run, spend the trajectory never recorded.
- Goose provider failures, cached-token double counting, and session-naming usage.
- Claude's `input_tokens` now include cache reads and writes, and a failed API call
  (for example an invalid key) is reported as `error_occurred` rather than as a
  model turn.
- OpenAI Agents treats an exhausted balance as `rate_limit` and closes the run
  instead of crashing. Goose and Pi stop as `interrupted` on SIGINT / SIGTERM.
- Conformance now verifies a managed MCP tool round trip, reports capability skips,
  and updates native provider routing with model overrides.
- CI covers stacked PRs, every Python package, Rust/TypeScript bindings, and native
  Codex tests on Linux and macOS.
