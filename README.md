<div align="center">
  <img src="assets/logo.svg" alt="AVP Logo" height="202">
  <h1>Agent Voyager Project (AVP)</h1>
</div>

> **Status:** Draft v0.1

AVP is an open standard for describing, running, and observing AI agents.
A supervisor can inspect an agent, give it a task, and read what happened using
the same contracts across different runtimes.

Before a run, the supervisor reads the **Agent Descriptor** to see what an
agent comes with: its system prompt, supported models, tools, skills, subagents,
and MCP servers. It can choose an agent and configure the task without knowing
the runtime's internals.

The supervisor sends one JSON **Commission** with the task, model, and resources.
The agent records a native **ATIF trajectory** of model responses, tool calls,
usage, cost, and outcome, with the configuration the run used. Referenced skill
and image files are saved beside the trajectory.
See the [ATIF guide](avp-sdk/docs/atif.md) for existing viewers and training-data tools.

```text
Supervisor ◀── Descriptor ─── Agent
Supervisor ─── Commission ──▶ Agent
Supervisor ◀── Trajectory ─── Agent
```

See the [spec overview](spec/v0.1/README.md) for the three contracts and how
they fit together.

For the CLI, an agent is a container image. Its entrypoint answers `ping`,
`describe`, and `run`. The image packages the runtime, its dependencies, and
built-in tools; the task, workspace, and credentials arrive at run time.
The same CLI can inspect, run, and evaluate each image while the runtime owns
its model calls, tools, and loop. See [how agents are installed and
run](avp-cli/COMMANDS.md#how-an-agent-is-installed-and-run).

## Try it

Install the CLI. Requires [uv](https://docs.astral.sh/uv/) and a running
container engine with a Docker API, such as Docker or podman:

```sh
uv tool install \
  --with https://github.com/portofcontext/agent-voyager-project/releases/download/sdk-python-v0.1.0b4/agent_voyager_project-0.1.0b4-py3-none-any.whl \
  https://github.com/portofcontext/agent-voyager-project/releases/download/cli-v0.8.4/avp_cli-0.8.4-py3-none-any.whl
avp hello-world
```

`avp hello-world` runs an example eval on three agents. LLM calls are mocked,
so it needs no API key and costs nothing. `avp eval share` publishes it to a
public URL.

## Run an agent

Install a few agents and save a provider key in the vault. The vault command
prompts for your key:

```sh
avp agent install pydantic-ai
avp agent install claude-code
avp agent install pi
avp vault set anthropic
```

Inspect an agent's Descriptor before configuring its Commission:

```sh
avp agent describe claude-code
```

Save this as `task.json`:

```json
{
  "avp_version": "0.1",
  "model": {
    "provider": "anthropic",
    "id": "claude-haiku-4-5",
    "credential": {"proxy": "anthropic"}
  },
  "prompt": "Say hello."
}
```

Run the same Commission on each runtime:

```sh
avp run --agent pydantic-ai --commission task.json
avp run --agent claude-code --commission task.json
avp run --agent pi --commission task.json
```

Each run happens in an OpenSandbox sandbox, and the CLI prints the Trajectory's
location. See the [command guide](avp-cli/COMMANDS.md) for credentials,
networking and volumes, and the [eval guide](avp-cli/docs/eval.md) for comparisons.

## Agents and SDKs

List the built-in agents and install one by name:

```sh
avp agent list --builtin
avp agent install codex
```

| Runtime | Install name | Adapter |
|---|---|---|
| Claude Agent SDK | `claude-code` | [avp-claude-agent-sdk](agents/avp-claude-agent-sdk/python/) |
| OpenAI Agents SDK | `openai-agents` | [avp-openai-agents](agents/avp-openai-agents/python/) |
| Codex | `codex` | [avp-codex](agents/avp-codex/python/) |
| Pi | `pi` | [avp-pi](agents/avp-pi/typescript/) |
| Antigravity CLI | `antigravity-cli` | [avp-antigravity-cli](agents/avp-antigravity-cli/python/) |
| Hermes | `hermes` | [avp-hermes](agents/avp-hermes/python/) |
| LangChain Deep Agents | `deep-agents` | [avp-deep-agents](agents/avp-deep-agents/python/) |
| Pydantic AI | `pydantic-ai` | [avp-pydantic-ai](agents/avp-pydantic-ai/python/) |
| OpenCode | `opencode` | [avp-opencode](agents/avp-opencode/typescript/) |

To integrate another runtime, start with the [SDK guide](avp-sdk/README.md),
[integration patterns](PATTERNS.md), and an adapter above.

SDKs: [Python](avp-sdk/python/) and [TypeScript](avp-sdk/typescript/).
Specs: [Commission](spec/v0.1/commission.md),
[Agent Descriptor](spec/v0.1/agent-descriptor.md), and [Trajectory](spec/v0.1/trajectory.md).
The CLI's `avp conformance` checks agents against the spec's rules.

## Develop

Each SDK, CLI, and adapter is a separate package. Python projects have their
own lockfiles; TypeScript packages share the root npm workspace lockfile.
Install [uv](https://docs.astral.sh/uv/) and Node.js 24, then run these commands
from the repository root:

```sh
make sync
make check
```

`make check` makes no paid model calls; CLI sandbox tests run when a container
engine is available.
See the [contributor guide](AGENTS.md), [AVP skill](SKILL.md), or `make help`.

Built by [Port of Context](https://pctx.ai).
