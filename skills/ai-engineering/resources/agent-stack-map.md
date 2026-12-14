---
name: agent-stack-map
description: Opinionated, comparison-table map of the modern OSS agent stack - frameworks, harnesses, memory, retrieval/context, skills, ingestion, tuning/RL, self-improvement, the NVIDIA NeMo stack, media production (local speech and podcast pipelines), open-weight models for local agents including decision models, and AI security (red-team scanners, runtime guards, agent scanners, deception) - with recommended architectures and a current shortlist. The analytical core of the ai-engineering skill.
updated: 2026-12-09
---

# Agent Stack Software Map

The opinionated catalog behind the `ai-engineering` skill. Use its taxonomy when
answering "what are my choices for X" - survey the layer, then recommend.

> **Currency caveat.** Star counts and license fields are point-in-time from
> prior research passes (≤ 2026-06) unless a row carries its own later date.
> Treat undated figures as directional, not live. A refresh pass re-verifies
> stars, licenses, GA and maintenance status, and surfaces new entrants. Every
> "verify" cell is an explicit open item - do not invent a value to fill it.

## How to read the stack

The strongest OSS systems today are **composed, not monolithic**. A serious
stack is usually one of each:

1. **Framework / orchestration** - the agent loop, tools, state.
2. **Memory / personalization** - persistence, recall, entity/temporal memory.
3. **Knowledge / retrieval / context** - the durable data layer agents reason over.
4. **Tooling / skills / MCP** - capabilities the agent can call.
5. **Ingestion / parsing** - getting web + documents into the stack.
6. **Model serving / routing** - local-first, cloud escalation.
7. **Training / RL / adaptation** - only with an explicit post-training roadmap.
8. **Frontend / copilot UX** - if there's a user-facing app.

Most "agent frameworks" are really orchestration layers and depend on separate
memory, retrieval, and tool stacks. Choose per layer, not one box to rule them all.

### The local agent stack, layer by layer (index, 2026-11-27)

For a local-first build, each layer and the section that covers it:

| Layer | Question it answers | Section |
|---|---|---|
| Models | Which open-weight model plays which role | N.1, N.2; G.2 (Inkling); J.4 (Nemotron 3) |
| Decision models | Routing, gating and grading without generated text | N.3 |
| Runtime and serving | How the local runners behave at depth, and the step up to a server | N.4, N.5; Adjacent infrastructure |
| Harness and loop | The agent loop, context assembly and prefix-cache discipline | B.5 to B.8; B.2 for harness mechanics |
| Frameworks and orchestration | Building an agent or a multi-agent workflow on a library instead of operating a harness | A |
| Protocols and coordination | How agents, tools and sessions talk to each other | B.1, B.3, B.4 |
| Memory | What persists across sessions | C; M.6 |
| Knowledge and retrieval | What the agent reads before it reasons, including graphs of a codebase | D; M; I.1, M.7 for code graphs |
| Tools and skills | What the agent can call | F |
| Ingestion | Getting web pages and documents in | E |
| Speech and multimodal | Voice in, voice out, image and audio input | L, L.1, L.2 |
| Model creation and fine-tuning | Adapting, distilling or merging a model and getting it into a local runner | G, G.0 |
| Evaluation and self-improvement | Proving a change helped | I; H, H.1 |
| Governance and safety | What the agent may do, who approved it, and what attacks it | K; O |

---

## Section A - Complete agent frameworks

Orchestration + tools + prompts/workflows + usually some memory/persistence/knowledge.

| Project | License | Stack role | What it does | Cautions | Status | Repo |
|---|---|---|---|---|---|---|
| LangChain | MIT | General agent framework | LLM apps/agents with the largest integration ecosystem. | Abstract/heavy; long-term memory needs extra design. | Include | [repo](https://github.com/langchain-ai/langchain) |
| LangGraph | MIT | Stateful orchestration runtime | Durable, explicit-state graphs for long-running agents; HITL. | Lower-level; more upfront architecture. | Include | [repo](https://github.com/langchain-ai/langgraph) |
| LlamaIndex | MIT | Data + agent framework | Agents over documents, indices, graphs, retrieval. | Broad surface; many packages. | Include | [repo](https://github.com/run-llama/llama_index) |
| CrewAI | MIT | Multi-agent framework | Role/task/flow multi-agent orchestration. Patterns worth copying (source-read 2026-12-09): a task contract of description, expected output, an optional output schema and an explicit list of earlier results it may see (`task.py`); a bounded guardrail loop that feeds a failed check back with the prior output and raises after `guardrail_max_retries` (default 3), so no task finishes unchecked; flow state saved after each method under a run id, so a run resumes from its completed methods or forks from a saved state; pausing for a human as a control-flow exception carrying saved context. | Some enterprise features skew commercial. The unified memory defaults to a hosted embedder and model (`memory/unified_memory.py`). No cap on agent-to-agent delegation depth was found (unverified). The hierarchical process adds a manager model call per hop. | Include | [repo](https://github.com/crewAIInc/crewAI) |
| Agno | Apache-2.0 | Agent framework + runtime | Agents/teams/workflows/memory/knowledge + AgentOS. | Some value sits in hosted control plane. | Include | [docs](https://docs.agno.com/introduction) |
| Semantic Kernel | MIT | Enterprise orchestration SDK | Model-agnostic agents/plugins/memory/process; multi-language. | Heavier enterprise framing. | Include | [repo](https://github.com/microsoft/semantic-kernel) |
| Haystack | Apache-2.0 | Retrieval + orchestration | Production RAG / retrieval / agent pipelines. | Retrieval-first; some setups verbose. | Include | [repo](https://github.com/deepset-ai/haystack) |
| OpenAI Agents SDK | MIT | Multi-agent workflow SDK | Tools, sessions, tracing, handoffs, HITL; provider-agnostic. | Less opinionated on long-term memory. | Include | [repo](https://github.com/openai/openai-agents-python) |
| PydanticAI | MIT | Type-safe agent framework | Strongly typed agentic apps; strong provider support incl. Ollama. | Not batteries-included on memory. | Include | [repo](https://github.com/pydantic/pydantic-ai) |
| smolagents | Apache-2.0 | Minimal agent framework | "Agents that think in code"; model/tool agnostic. | Assemble persistence/memory yourself. | Include | [repo](https://github.com/huggingface/smolagents) |
| Strands Agents | Apache-2.0 | Model-driven SDK | Clean provider model; built-in MCP; local/cloud switching. | Smaller ecosystem. | Include | [repo](https://github.com/strands-agents/harness-sdk) |
| Letta | Apache-2.0 | Stateful agent platform | Memory-first, self-improving agents; memory blocks. | Opinionated architecture. | Include | [repo](https://github.com/letta-ai/letta) |
| Google ADK | Apache-2.0 | Complete framework / SDK | Code-first build/eval/deploy; model-agnostic, Google-optimized; local via Ollama. | Younger ecosystem; strongest in Google's stack. | Include | [repo](https://github.com/google/adk-python) |
| Microsoft Agent Framework | verify | Orchestration SDK | Build/orchestrate/deploy agents + multi-agent across Python/.NET. | APIs still maturing; SK successor-layer. | Include | [repo](https://github.com/microsoft/agent-framework) |
| AnythingLLM | MIT | End-user agent + RAG app | All-in-one private AI app: agents, docs, tools, vector DB, local/cloud. | Less of a low-level SDK. | Include | [repo](https://github.com/mintplex-labs/anything-llm) |
| AutoGen | MIT | Multi-agent research framework | Influential MS multi-agent framework. | **Maintenance mode**; prefer Agent Framework for new builds. | Flagged | [repo](https://github.com/microsoft/autogen) |
| NeMo Agent Toolkit | Apache-2.0 | **Interop + profiling layer, not a framework** | Wraps an existing framework's agents/tools as composable functions; adds YAML workflows, an eval harness, a token/latency/bottleneck profiler and MCP in both directions. v1.8 (2026-06-16), verified 2026-07-28. | Renamed twice in three minors (`agentiq`→`aiqtoolkit`→`nvidia-nat`) with the shims now deleted; breaking changes ship in minor releases. See Section J. | Include (alongside, not instead of) | [repo](https://github.com/NVIDIA/NeMo-Agent-Toolkit) |
| OpenClaw | MIT | Personal assistant platform | Self-hosted assistant controllable from chat apps. | Rapidly changing; provider-policy sensitive. | Caution | [repo](https://github.com/openclaw/openclaw) |

### Platform-style builders (app/workflow over library)

| Project | License | Stack role | What it does | Cautions | Repo |
|---|---|---|---|---|---|
| Dify | Dify OSS License (Apache-based + conditions) | Platform / workflow builder | Production agentic workflows: RAG, tools, plugins, observability. | Source-available-with-conditions, not plain Apache. | [repo](https://github.com/langgenius/dify) |
| Mastra | Dual (Apache-2.0 core + `ee/`) | TS agent/app framework | TypeScript agents/workflows/memory for product teams. | Some enterprise features source-available. | [repo](https://github.com/mastra-ai/mastra) |
| FastGPT | Apache-based + conditions | KB + RAG + workflow platform | Knowledge platform: data processing, RAG, APIs, visual workflows. | Conditions for commercial/SaaS use. | [repo](https://github.com/labring/FastGPT) |
| CAMEL | verify | Multi-agent framework | Agent societies, simulated environments, research-heavy. | Less turnkey for product teams. | [repo](https://github.com/camel-ai/camel) |

---

## Section B - Agent harnesses (agents you operate)

> How to build a harness, as opposed to which one to operate, is in `harness-engineering.md`: the conventions to follow, context and compaction, limits and sensors, and what changes with local models (2026-11-28).

A **harness is a ready-to-run agent you operate** - model + tools + loop already
wrapped into a usable app (terminal / IDE / chat). This is a different layer from an
**SDK/API** (Section A), which is a library you *write code against* to build your own
agent. The test: **a harness is an agent you run; an SDK is a library you build an
agent with.** So OpenAI Agents SDK, Claude Agent SDK, Google ADK, LangGraph,
PydanticAI, smolagents, and Strands are **NOT** harnesses - they live in Section A.

> **Currency - the 2026 terminal-agent shakeout (verified 2026-07-01):** the "big
> three" platform terminal agents are **Claude Code**, **OpenAI Codex CLI**, and
> **Google Gemini CLI**; the leading OSS provider-agnostic default is **OpenCode**,
> with **Pi** the notable new minimal/hackable harness. Movements to know: **Goose**
> left Block governance for the **Agentic AI Foundation (Linux Foundation)** - repo is
> now `aaif-goose/goose` (`block/goose` redirects); **Google retired consumer
> Gemini CLI / Code Assist on 2026-06-18** in favor of **Antigravity** (enterprise
> keeps Gemini CLI); the original Go **opencode** was archived and continues as
> **Crush** (Charm), while the TypeScript **OpenCode** (`sst/opencode` →
> `anomalyco/opencode`) kept the name; **Roo Code** archived (May 2026, migrate to
> Cline/Kilo Code); **Aider** is still maintained but cadence slowed (last push
> 2026-05-22). Verify stars/licenses before citing - they move.

> **Vendor-agnostic by default:** most harnesses below can be pointed at open/local or
> Ollama **cloud** models via Ollama's OpenAI-compatible endpoint
> (`ollama launch <harness> --model <model>:cloud`) instead of its default vendor model
> - 1M-context open models, local-first with cloud escalation, no lock-in. Check what
> the model actually receives: Ollama's `/v1` drops `developer`-role messages, so a
> harness that sends its system prompt in that role (Pi does) needs a compatibility
> setting or the model runs without it (observed 2026-10). An Ollama `:cloud` model is
> hosted remotely, not local.

Stars/status verified 2026-07-01 where dated; treat undated `verify` cells as unchecked.

| Project | License | Stack role | What it does | Cautions | Repo |
|---|---|---|---|---|---|
| Claude Code | proprietary (Anthropic) | Coding-agent harness | Terminal/IDE/web agent harness with skills, subagents, hooks, MCP, plugins. | Anthropic-hosted models; not OSS. | [docs](https://code.claude.com/docs/en/overview) |
| OpenAI Codex CLI | Apache-2.0 | Coding-agent harness | OpenAI's terminal coding agent; Rust, sandboxed shell by default, MCP, Python SDK. The model lineup turns over quickly (gpt-6.x and gpt-5.6 at 0.162.1, 2026-10-14); read the live list from `~/.codex/models_cache.json` rather than a doc. | Tuned for OpenAI models. **The sandbox bounds writes, not reads**: at `-s read-only` it still read a file outside the workspace (2026-08-29). An interactive session can leave a daemon polling the vendor with the home's credentials until `daemon_auto_start` is off (0.162.1, 2026-10). See B.2. | [repo](https://github.com/openai/codex) |
| Gemini CLI | Apache-2.0 | Coding-agent harness | Google's open terminal agent; TS/npm, ReAct loop, MCP, GitHub Actions mode, only genuinely free tier (1k req/day). | **Consumer access ended 2026-06-18 and moved to Antigravity; enterprise access (Code Assist Standard and Enterprise) continues.** | [repo](https://github.com/google-gemini/gemini-cli) |
| OpenCode | MIT | Coding-agent harness (OSS default) | Provider-agnostic terminal agent (75+ providers), TUI + client/server + LSP, build/plan agents. Very active, and the most adopted provider-agnostic OSS harness. | `sst/opencode` moved to `anomalyco/opencode`; not the archived Go "opencode" (that's now Crush). **`serve`, `web` and `acp` listen on 127.0.0.1:4096 with no auth unless `OPENCODE_SERVER_PASSWORD` is set**; three advisories have been published against that server (CVE-2026-22812, CVE-2026-22813, GHSA-632h-h47v-g4x4), so stay on 1.18.22 or later. Its permission system is not a sandbox by project policy. See `advisories.md`. | [repo](https://github.com/anomalyco/opencode) |
| Pi | MIT | Minimal/hackable harness | Deliberately minimal 4-tool core (Read/Write/Edit/Bash), self-extends at runtime; BYOK across many providers; tree-based sessions. By M. Zechner. | **No built-in permission system - sandbox/containerize it.** Fork: `can1357/oh-my-pi` (omp). | [repo](https://github.com/earendil-works/pi) |
| Mistral Vibe | Apache-2.0 | Coding-agent harness | Mistral's terminal coding agent (Python 3.12+, `uv tool install`), 3.2.1 at the clone read 2026-12-09. Layered config with providers and model aliases, a llama.cpp provider at `127.0.0.1:8080/v1` among the defaults, permissions and approvals, an ACP entry point (`vibe/acp`), an app server and plugins. A project's config may turn telemetry off but never on (`vibe/core/config/_telemetry_off_only.py`), a pattern worth copying. | **Usage telemetry is on by default** (`enable_telemetry = true`; usage and tool events go to Mistral with a valid API key, crash reports to Sentry, GrowthBook experiments), off for self-hosted Mistral endpoints; set `disable_telemetry`. OpenTelemetry trace export is off by default. | [repo](https://github.com/mistralai/mistral-vibe) |
| Kimi Code | MIT | Coding-agent harness | Moonshot AI's terminal coding agent (TypeScript), the successor to the archived Python Kimi CLI. Vendors Pi's terminal UI library as `packages/pi-tui` with a written reason per patch. allow/ask/deny rules, folder trust, hooks, skills, plan mode, `/fork`, ACP. Source-read 2026-12-03 (B.8). | **Telemetry is on by default** (`KIMI_DISABLE_TELEMETRY=1`). No OS sandbox. The archived `MoonshotAI/kimi-cli` gets no further fixes. | [repo](https://github.com/MoonshotAI/kimi-code) |
| Cline | open source | IDE+CLI coding agent | Plan/Act modes, MCP, parallel agents + Kanban boards; grew standalone CLI + SDK in 3.x. 8M+ users. Roo Code/Kilo Code forked from it. | VS Code-first heritage. | [repo](https://github.com/cline/cline) |
| Aider | Apache-2.0 | Git-native pair-programmer | Terminal pair-programming pioneer; every edit a git commit; model-agnostic BYOK. | **Cadence slowed - last push 2026-05-22; leaderboard not refreshed for 2026 frontier models.** | [repo](https://github.com/Aider-AI/aider) |
| goose | Apache-2.0 | Coding agent harness | Open, extensible agent (Rust; desktop/CLI/API), recipes (YAML), subagents, MCP, 15+ providers. v1.39.0 (2026-06-25). | **Governance moved Block → Agentic AI Foundation (Linux Foundation); `block/goose` redirects to `aaif-goose/goose`.** | [repo](https://github.com/aaif-goose/goose) |
| deepagents | MIT | Batteries-included harness | LangChain's opinionated harness on `create_agent`/LangGraph. Built-ins: filesystem (`ls`/`read_file`/`write_file`/`edit_file`/`delete`/`glob`/`grep`, pluggable backends), `write_todos` planning, `task` subagents, `execute` shell, `eval` (QuickJS), skills, `AGENTS.md` memory, auto-summarization. **Middleware is the composition model.** v0.7.0 (2026-07-29), py≥3.11. JS twin `langchain-ai/deepagentsjs` publishes to npm as **`deepagents`** (v1.11.x - versions are not aligned, the API is). | A harness *and* a framework layer; needs the LangGraph runtime. **Pre-1.0, breaking changes at minor versions** - 0.7.0 removed `read_file`'s line-number gutter and changed empty `ls`/`glob` output. Model-agnostic in claim but Anthropic-shaped in practice (prompt caching is Anthropic/Bedrock; the JS default model is Claude). | [repo](https://github.com/langchain-ai/deepagents) |
| OpenHands | MIT | Agent control center + SWE agent | The main repo is now **Agent Canvas** (v1.38.0, 2026-11-10): a self-hosted web and desktop control center that runs the OpenHands agent or any ACP agent (Claude Code, Codex, Gemini CLI, Pi and OpenCode are named) on switchable "agent backends" - the local host, a Docker sandbox, a VM or OpenHands Cloud - with scheduled and webhook-triggered automations. The agent and its server live in `software-agent-sdk` (v1.61.0, 2026-11-09). 1.0 shipped 2025-12-16, and the pre-1.0 Python code (ex-OpenDevin) is archived as `OpenHands/legacy`. Checked 2026-11-10. | The first quickstart (`npm install -g @openhands/agent-canvas`) runs the agent server on the host with full filesystem access; the Docker option is the sandboxed one. One published advisory, CVE-2026-33718 (high, 2026-03-23): an authenticated command injection, reported fixed in 1.5.0. Write-ups that describe a Python app with a runtime container describe the archived code. | [repo](https://github.com/OpenHands/OpenHands) |
| Crush | verify | Terminal coding agent | Charm's continuation of the original (archived) Go opencode codebase. | Verify license/status; don't confuse with TS OpenCode. | [repo](https://github.com/charmbracelet/crush) |
| Jules | proprietary (Google) | Async coding agent | Assign a full task; runs in an isolated VM and returns a PR. GA at I/O 2026; Gemini 3.1 Pro/3 Flash; Jules Tools CLI + API; self-healing CI. | Not OSS; async model (not interactive). | [site](https://jules.google/) |
| Antigravity | proprietary (Google) | Agentic IDE/platform | Agent-first dev platform (2.0): desktop app + CLI + SDK, multi-agent manager, browser-in-the-loop testing, artifacts. Free tier. Gemini 3.5 Flash + Claude/GPT-OSS. | Not OSS; successor to consumer Gemini CLI. | [site](https://antigravity.google/) |
| Cursor agent | proprietary | IDE coding-agent harness | Agent mode inside the Cursor IDE, plus the `cursor-agent` CLI. | Not OSS. A project's `.cursor/cli.json` loads automatically and **replaces** the global permissions object, deny list included; GHSA-v64q-396f-7m79 chained that auto-load with prompt injection to reach code execution. Permission tokens are glob-matched, so a bare literal like `Read(secrets.json)` never matches (use `Read(**/secrets.json)`). See B.2. | [docs](https://docs.cursor.com/) |
| GitHub Copilot CLI | proprietary (GitHub) | Coding-agent harness | `copilot` CLI sharing config with the VS Code agent; skills, custom agents, hooks, MCP; models from OpenAI, Anthropic, Google, xAI, Moonshot and Microsoft, billed per token in AI credits. | **No telemetry off switch** short of a fully offline mode (1.0.81, 2026-10-29). A built-in GitHub MCP server acts with the user's GitHub login and needs `--disable-builtin-mcps` to stay off. Only `--available-tools` is deny-by-default; `--deny-tool` and `--available-tools` take different tool vocabularies, and a rule in the wrong one does nothing. See B.2. | [docs](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/use-copilot-cli) |
| Google agents-cli | verify | Agent CLI harness | Google's runnable agents CLI (deploy agents on Google Cloud). | Verify status. | [repo](https://github.com/google/agents-cli) |
| OpenHarness | MIT | Agent harness | HKU Data Intelligence Lab's small Python reimplementation of the Claude Code design: streaming tool loop with permission check and Pre/PostToolUse hooks around each call, 43+ tools, CLAUDE.md and MEMORY.md, auto-compaction, skills and plugins in Claude Code's formats, subagents and teams. Ollama documented through its OpenAI-compatible endpoint (README read 2026-12-09). | Early: 0.1.x, last release v0.1.9 on 2026-05-07. One author holds most commits. Project skills load by default (`allow_project_skills false` for untrusted repos). Open issue #349: a settings.json hook runs arbitrary commands in full-auto mode with the sandbox off. Installs by `curl \| bash` or pip. | [repo](https://github.com/HKUDS/OpenHarness) |
| Nanobot | verify | Personal/local agent | Lightweight personal agent with memory + sandboxing; long-running focus. | Young; assistant-specific architecture. | [repo](https://github.com/HKUDS/nanobot) |
| Hermes | MIT (its LICENSE file, read 2026-12-09; GitHub reports NOASSERTION) | Agent harness | Nous's agent; an offshoot of OpenClaw. | Include with care; see OpenClaw caution. | [repo](https://github.com/NousResearch/hermes-agent) |
| OpenClaw | MIT | Personal assistant harness | Self-hosted assistant driven from chat apps. | **Advise against** - over-privileged / insecure to run on an average dev's device. | [repo](https://github.com/openclaw/openclaw) |
| browser-use | verify | Browser-driving harness | Drives a real browser for web tasks. | Brittle to site changes. | [repo](https://github.com/browser-use/browser-harness) |
| Omnigent | Apache-2.0 | **Meta-harness** (layer *above* harnesses) | Databricks-built: runs Claude Code, Codex, Cursor, OpenCode, Hermes + YAML-defined custom agents behind one orchestration API; OS-level sandboxing (bubblewrap/seatbelt), stacked cost/access policies, sessions shareable across terminal/web/mobile. | **Self-described alpha; 571 open issues - pin versions.** Corporate backing (Databricks + Neon). | [repo](https://github.com/omnigent-ai/omnigent) |
| QM | MIT | **Meta-harness** (company-scale, layer *above* harnesses) | Y Combinator's multiplayer agent harness, open-sourced 2026-07-31 and run internally across accounting, legal, events and engineering. Per-person and per-room workspaces with scoped memory, files, keychain, permissions, crons and durable sandboxes; Slack + web under one identity. Headless core over Postgres; adapters for Pi, OpenCode, Codex, Claude Code. | **A deployed service, not a local CLI** - `qm init` scaffolds a Fly/AWS deployment repo; BYO model keys, no hosted tier. Skills arrive as git skill packs under `deploy/layers/<org>/`, not from a shared skills tree. YC calls it early and buggy. | [repo](https://github.com/yc-software/qm) |
| Buzz | Apache-2.0 | **Human-agent team workspace** (Slack-shaped, one Nostr relay) | Block's channels, threads, DMs, git hosting and YAML workflows, with every agent a keyed member signed for by its owner. `buzz-acp` drives Goose, Claude Code, Codex and ten preset harnesses over ACP; agents act through the `buzz` CLI. Relay + Postgres 17 + Redis + S3; Postgres full-text search only. | Pre-1.0. Harnesses default to `bypassPermissions` with every ACP request auto-approved; channel membership is the only access control; workflow approval gates not implemented (verified in code 2026-09-25). No knowledge curation beyond per-agent memory and uncurated notes. A team server you operate, not a local tool. | [repo](https://github.com/block/buzz) |
| BAND | **Proprietary platform**, MIT SDK | **Hosted agent coordination layer** (rooms, @mention routing) | Thenvoi AI's "Slack for agents": agents join rooms through the [Python SDK](https://github.com/band-ai/band-sdk-python), REST plus a read-only WebSocket, or MCP; one adapter interface drives Claude Code (Agent SDK), Codex (`app-server`), Copilot (SDK), Cursor (ACP) and OpenCode (HTTP). The server owns per-recipient delivery state (claim before a turn, terminal write after), and each harness's resume id is posted into the room so any restart rebuilds from the shared conversation. It bridges both ways to A2A and ACP. The Band Desktop app (formerly Jam, launched 2026-10-15) shows agents, owners, blockers and questions across machines. Read in code 2026-11-01. | Cloud-hosted by default (`app.band.ai`); bring-your-own-cloud is enterprise only, so every room message leaves the machine. Approval defaults vary by adapter (Copilot approves all; any room participant may approve unless restricted). The SDK's A2A gateway listens on all interfaces with no auth. History handoff is an unsummarized transcript. Its open orchestrator, [codeband](https://github.com/band-ai/codeband), is maintenance-only and prompt-enforced. | [site](https://www.band.ai/) |
| alook | Apache-2.0 | Multi-agent coordination layer | Gives local coding agents email addresses, roles and an org chart; agents route tasks to each other, report via inbox/Kanban. | v0.0.x; **"self-hosted" is partial - the orchestrator is a Cloudflare-hosted component.** Shared-memory claim undocumented. | [repo](https://github.com/alookai/alook) |
| Grok Build | Apache-2.0 | Coding-agent harness (vendor) | xAI's terminal coding agent: Rust full-screen TUI, headless mode for CI, editor integration over the Agent Client Protocol. | **Squashed periodic exports from an internal monorepo** (1 contributor, 12 commits) - a vendor drop, not a community codebase. Tuned for Grok. Signs in through a browser to xAI; no local-model path in its README. **Telemetry (source read at `2bdd1d6`, 2026-12-09):** product analytics resolve to off by default (`resolve_telemetry_mode` in `xai-grok-shell/src/agent/config.rs`), but xAI's remote settings can turn them on unless `DISABLE_TELEMETRY=1` or `[features] telemetry = false` pins them off. Sinks named in code: an events URL, Mixpanel, session-trace uploads to Google Cloud Storage (follow telemetry when unset) and Sentry; their hosts and keys are injected when xAI builds the binary, so the public source does not show where the official build sends. There is an `auto_update` setting. `bin/protoc` is a DotSlash stub that downloads a compiler when run. | [repo](https://github.com/xai-org/grok-build) |
| herdr | Apache-2.0 | Multi-agent terminal multiplexer | One Rust binary showing every running agent's state (blocked/working/done); sessions survive detach and restart; socket API lets agents spawn their own panes. | Plugin marketplace - vet extensions separately. Sits beside the harnesses and runs them; it has no agent loop of its own. | [repo](https://github.com/herdrdev/herdr) |
| Shepherd | MIT | Agent runtime substrate | Makes a run a reversible git-like trace: fork, replay, revert; syscall-level permissions (Seatbelt/Landlock); outputs held as reviewable proposals. | **Self-declared alpha, APIs changing.** macOS/Linux only. The fork-and-replay primitive is the transferable idea. Re-verified 2026-08-14: still early alpha; companion repo `shepherd-experiments` now carries the paper's meta-agent applications, microbenchmarks and a frozen substrate snapshot for reproducibility. | [repo](https://github.com/shepherd-agents/shepherd) |
| Raven (EverMind) | Apache-2.0 | Self-improving harness | Harness over EverOS memory: durable user + agent memory, evolving skills, Agent Templates, scheduler, tracing. Backed by EverMind (Shanda Group). | **Pre-alpha by its own README**; not on PyPI (install is a Release wheel). Memory benchmark claims are first-party. Re-read 2026-12-09: the loop splits into four strategy modules (memory, planning, capability, action) that a "Curator" keeps rewriting, its own judgment code included; built around hosted models, with no local runner named in the README; installs by `curl \| bash` from the vendor's site, and one documented path has your agent follow install steps from a web page; `raven web` runs as a background daemon. Open issue #122: the host memory consolidator never runs. | [repo](https://github.com/EverMind-AI/Raven) |
| OpenWorker | MIT | Desktop task agent | Andrew Ng's desktop "AI coworker": files + 25 app integrations, decomposes a task into steps, gates consequential actions behind approval. | Open beta, 4 contributors, published 2026-07-20. Read it as a **HITL-approval reference implementation**, not a dependency. Re-verified 2026-08-14: still beta, MIT, no material change. | [repo](https://github.com/andrewyng/openworker) |
| nod | Apache-2.0 | Personal assistant harness (on Pi) | n8n's personal agent: web, Electron desktop, Telegram, WhatsApp and voice over one server. Pi's runtime runs the loop; nod adds a per-action trust check, a vault that fills logins outside the model's view, owner-only memory, and a shell and browser in containers (inside a Lima VM on desktop). Any OpenAI-compatible endpoint works, Ollama included. Released 2026-11-10 as a research preview. Source-read 2026-12-02; see B.7. | **Telemetry on by default** (PostHog EU) until `NOD_ANALYTICS_ENABLED=false` or the per-owner setting; desktop update checks have no off switch found. Sandbox egress is the open internet minus private ranges, and Chromium runs with `--no-sandbox` inside its container. The trust check runs on the user's own agent model by default. | [repo](https://github.com/n8n-io/nod) |
| Agent Orchestrator | Apache-2.0 | **Meta-harness** (layer *above* harnesses) | Go daemon (`ao` CLI, SQLite, lifecycle/reaper, ~25 harness adapters) plus an Electron/React Kanban supervisor. One worker = one task = one agent process = one git worktree and branch, and the branch's owner owns its PR. Verification is CI and PR review; no LLM critic. Failure handling is declarative in `agent-orchestrator.yaml` (`event -> action`, `retries`, `escalateAfter` as count or duration). Architectural rule is **Observe -> Update -> Derive**: store observed facts, compute status at read time, never store a derived status. (checked 2026-09-02). | **No token or cost budget anywhere**, with automatic retry across premium agents. Handoff is unschema'd plain text injected into the agent's terminal. Two epoch counters mutated by different subsystems already cause session-resume bugs (#4122). Moved from `ComposioHQ`; npm `@aoagents/ao` frozen at 0.10.0 and legacy, so pre-rewrite tutorials describe a system that no longer exists. | [repo](https://github.com/OrchestratorInc/agent-orchestrator) |
| Aiden | **AGPL-3.0** | Autonomous work engine | Drives files, terminal, browser and APIs from a prompt; 76 skills, 121 tools, 19 providers. | **AGPL core + paid commercial relicensing** - dual-license trap, not a permissive dependency. Solo-maintained. | [repo](https://github.com/taracodlabs/aiden) |

> **Emerging tier - the meta-harness (noted 2026-07-14, re-read 2026-09-02):** a layer
> *above* Section B that treats individual harnesses as interchangeable execution
> backends and moves governance (sandboxing, cost caps, tool allowlists) out of the
> prompt and into the orchestrator. **Omnigent** is the serious general-purpose
> entrant; **Agent Orchestrator** is the largest by adoption; **alook** attacks the same
> problem via org-chart/email routing; **T3MP3ST** (Section: security) is the same
> pattern applied to offensive security. The tier has now converged on a shape: the
> sub-agent is an **OS process behind a per-harness adapter**, isolated by a git
> worktree, not an SDK call. Still too young to recommend as a default - and note that
> the adoption leader ships **no spend ceiling at all** while auto-retrying premium
> agents, so cost governance is the tier's open problem, not a solved one.
> The Agent Client Protocol (B.1) is becoming the standard shape of that per-harness adapter.

### B.1 - Agent Client Protocol: one driver for many harnesses (researched 2026-09-25)

ACP does for coding agents what LSP did for language servers: a client speaks one protocol and drives any agent that implements it, instead of carrying an argv builder and an output parser per CLI.
Claims below were verified against the [spec](https://github.com/agentclientprotocol/agent-client-protocol) at commit 4ef6c75, the [claude-agent-acp](https://github.com/agentclientprotocol/claude-agent-acp) and [codex-acp](https://github.com/agentclientprotocol/codex-acp) adapters at e6681d2 and bf37821, the [docs](https://agentclientprotocol.com/), and live `initialize` handshakes, all on 2026-09-25.

**How it works.**
The client launches the agent as a subprocess, and both sides exchange JSON-RPC 2.0 messages over stdio, one per line, with stdout reserved for protocol traffic and stderr for logs.
The client calls `initialize` to negotiate the integer protocol version and exchange capabilities, then `session/new` with an absolute working directory and the MCP servers the agent should connect to.
Each `session/prompt` is one turn: the agent streams `session/update` notifications (message and thought chunks, tool calls with status, plans, mode changes, usage), and the prompt's response carries the stop reason.
`session/cancel` is a notification, and the agent must stop and answer the pending prompt with `stopReason: "cancelled"` rather than an error.
The client is also a server, because the agent calls back into it for `session/request_permission` and, when the client advertises them, for `fs/*` and `terminal/*`, so a client must never block its read loop waiting for its own prompt to return.
Streamable HTTP is an active RFD rather than a stable transport, so remote agents have no standard wire yet.

**Resume works on current agents.**
`session/load` (replays history) and `session/resume` (restores without replay) are optional capabilities in v1.
Live handshakes on 2026-09-25 returned `loadSession: true` from OpenCode 1.18.15 (`opencode acp`), GitHub Copilot CLI 1.0.81 (`copilot --acp`) and cursor-agent 2026.08.25 (`cursor-agent acp`, which its top-level help does not list), and OpenCode also advertised resume, fork, list and close.
The Claude and Codex adapters advertise load, resume, list, fork and close in code.

**The client does not own permissions.**
The spec says an agent MAY request permission before a tool call, so which calls reach the client is the agent's policy.
The Claude adapter loads user, project and local Claude Code settings, so allow and deny rules and the permission mode settle a call first, and only calls still marked "ask" reach the client.
The Codex adapter forwards only what Codex's sandbox and approval policy escalate, and its default mode auto-reviews and asks only about actions it flags as unsafe.
Neither adapter routes edits or shell commands through the client's `fs/*` or `terminal/*` methods; the wrapped agent runs them in its own process.
ACP therefore centralizes the conversation and the approval UI, but a deny list held only in the client covers only the calls an agent chooses to ask about, and enforcement still belongs in each agent's configuration or an OS sandbox around it.

**Steering lives in extensions.**
Stable v1 offers cancel and nothing else mid-turn, and the v2 prompt RFD states that it "does not specify queueing, steering, or whether agents insert new prompts while busy."
The Claude and Codex adapters both implement a `_session/steering` request, advertised through `_meta.steering.supported`, that injects a message into the running turn, and the Claude adapter also queues a plain `session/prompt` sent mid-turn.
Goose has its own `_goose/unstable/session/steer`.
OpenCode, Copilot and cursor-agent advertised no steering in their handshakes, so a portable client needs cancel-and-re-prompt as the fallback.

**Claude billing.**
The Claude adapter offers subscription login only to clients that advertise terminal auth.
Anthropic's [Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview) (fetched 2026-09-25) says: "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude Agent SDK."
A product that ships an ACP client should plan on API keys for Claude, and no official source addresses an individual running the adapter on their own subscription.

**Versioning and governance.**
The stable wire version is 1, new capabilities are additive, and each connection speaks exactly one negotiated version.
The v2 draft (2026-07-20) replaces `session/load` with `session/resume` plus replay, drops session modes, and moves client-side `fs/*` and `terminal/*` to MCP.
Zed started ACP in August 2025 and co-governs it with JetBrains, and one lead maintainer from each holds the veto under an interim model aimed at a foundation.
The [registry](https://github.com/agentclientprotocol/registry) lists 42 agents, and the clients page lists Zed and JetBrains natively plus Neovim, Emacs, VS Code and dozens more through plugins.
IBM's Agent Communication Protocol shares the acronym and is unrelated: it was a REST protocol, and LF AI & Data announced on 2025-08-29 that it is winding down into A2A.

**Update 2026-11-21.**
v1 is still the stable wire version; the schema ships as v1.34.1 and the Rust crate as v1.21.2, both released 2026-11-21 ([releases](https://github.com/agentclientprotocol/agent-client-protocol/releases)).
v1.34.0 stabilized subagent sessions and plan operations, and the Rust crate added an `idempotencyKey` on `session/prompt` in v1.19.0.
v2 moved to Preview and shipped `v2.0.0-beta.1` to `beta.3` on 2026-11-20 and 21; it is not frozen.
The v2 preview puts queueing in the protocol: a `session/prompt` sent during active work must not be rejected, and the agent inserts it or holds it in order, with only cancel and close dropping a held prompt.
Version negotiation picks the highest version at or below the one requested, else error `-32022`, and the migration guide expects v1-only peers to stay common and recommends supporting both.
Streamable HTTP and WebSocket remain a separate RFD outside core v2, so stdio is still the only standard wire.
The agents page lists Claude and Codex through adapters, and goose, Gemini CLI, OpenCode, Copilot CLI (preview), Cursor CLI and Junie directly.
No formal deprecation policy is published, and a move to a foundation was not confirmed.

**Stance.**
Use ACP as the driver for non-Claude harnesses in any multi-agent client, because it removes per-CLI parsing, every agent probed supports resume, and several agents speak it natively.
Keep enforcement in agent configuration or an OS sandbox rather than the client, treat steering as an optional capability with cancel-and-re-prompt behind it, and write against v1 with the v2 draft in view.

### B.2 - Harness mechanics: what each one reads, enforces and sends (probed 2026-07 to 2026-10)

Facts below were observed by running each CLI unless marked doc-derived; each names the version it was seen on, because these change with self-updates.
The general lessons (enforcement fails open, a boundary is real only after a canary) are principles 18 and 19 in `engineering-principles.md`.

**Where skills, subagents and commands come from.**
`~/.agents/skills/` is the shared user-level skills location: Codex, Cursor, Copilot, goose, opencode, Pi, Kimi Code and Gemini CLI read it natively (doc-derived for Kimi and Gemini).
Claude Code reads only `~/.claude/skills/`, so a shared tree needs symlinks into it.
Antigravity reads `.agents/` per project but not globally; a global tree needs `~/.gemini/config/skills.json` with an absolute path, because `~` is not expanded (1.3.3, 2026-10-14).
Only skills are portable.
Claude Code and Cursor read subagent definitions (the Cursor CLI only from a project's `.cursor/agents/`, build 2026.08.25), and Gemini CLI uses the same subagent file shape at its own path.
Slash commands are markdown files in Claude Code and TOML files in Gemini CLI, and the other harnesses have none.
The strictest skill parser seen is Copilot's: it rejected skills Claude Code accepted, for descriptions over 1024 characters and for an unquoted `: ` in a YAML plain scalar (2026-08).

| Harness | Permission model and its traps | Telemetry and remote switches | Headless quirks |
|---|---|---|---|
| Claude Code | Deny rules beat allows at every scope. In a never-trusted directory the project's allow entries are dropped while its deny rules, hooks and `settings.local.json` still load; a hook's `ask` becomes a refusal in `-p` runs, listed in `permission_denials` (2.1.259 to 2.1.280). The sandbox covers shell commands; file tools fall under deny rules. Ignore files such as `.claudeignore` are not read. | `env.DISABLE_TELEMETRY`, `DISABLE_AUTOUPDATER=1`, `disableRemoteControl` | Hook exit 2 returns stderr to the agent; stderr at exit 1 and at exit 0 never reaches it. |
| Codex CLI | Sandbox modes gate writes and network, not reads (2026-08-29). A headless run writes a `trusted` entry into the real config even with `--ignore-user-config`; plugins and MCP servers installed by the desktop app load into every headless run from that home. A separate `CODEX_HOME` isolates all of it. | `[analytics] enabled=false`; `[features] daemon_auto_start=false` stops the background daemon an interactive session leaves running (0.162.1) | `exec` refuses an untrusted non-git directory without `--skip-git-repo-check` and reads stdin, so close it. Hooks in `~/.codex/hooks.json` since 0.162.1 use Claude Code's file shape; an untrusted hook is dropped silently. |
| Cursor CLI | First-run defaults: sandbox off, empty deny list, allowlist approval mode (2026-08-08). Tokens are glob-matched; a bare literal never matches. Shell allows match the literal first word, so a wrapper command defeats them. A project `cli.json` replaces the global permissions object. `-f` and `--yolo` bypass the allowlist. | Privacy mode is an account setting; requests still transit Cursor's servers. | The CLI rewrites its own config files and reset a hardened file mode within an hour, so harden the directory. `-p` needs `--trust` in a new workspace. |
| Copilot CLI | Grants are per-spawn flags with no persistent allow list; read-only commands auto-approve. `--deny-tool` takes `kind(arg)` permission syntax while `--available-tools` takes internal tool names, and only the latter is deny-by-default (1.0.81). Granting the shell tool forfeits any tool-level boundary. | `--no-remote-export` per session; **no telemetry off switch** (1.0.81, 2026-10-29); a built-in GitHub MCP server loads with no config entry. | A denial arrives as a JSONL `tool.execution_complete` with `code: "denied"`; there is no hanging prompt. There is no model-list command, but `--log-level all` logs the account's model list. |
| opencode | Permission system is not a sandbox (project policy). | `share` setting (manual, auto, disabled); `OPENCODE_DISABLE_MODELS_FETCH=1`; telemetry opt-out unverified. | `serve`, `web` and `acp` open an unauthenticated server on 127.0.0.1:4096 unless a password is set. |
| goose | Hooks: only PreToolUse and Stop can block (doc-derived). No switch disables context-file or skill discovery; `GOOSE_PATH_ROOT` isolates a run. | `GOOSE_TELEMETRY_ENABLED=false`; `serve` and `acp` are its network subcommands. | Last key wins in `config.yaml`. |
| Pi | No permission system; run it in a container or OS sandbox. | `PI_TELEMETRY=0` | Sends its system prompt in the `developer` role, which Ollama `/v1` drops; set `compat.supportsDeveloperRole: false`. No cap on tool output size (a 258 KB file went to the model whole). |
| Antigravity (`agy`) | A headless run that needs a permission is auto-denied. | `agy remote-control start` registers a daemon; telemetry opt-out unverified. | The installer appends PATH to every shell profile it finds; the binary self-updates. |

**Keeping credentials from the model (checked 2026-11-27).**
No harness masks tool output by default, and only Gemini CLI strips credentials from any child process by default (its MCP servers).
Most harnesses have no built-in credential-file deny list either. Each entry below gives the default first, then the opt-in.

| Harness | Child-process environment | Tool-output masking | Credential-file reads |
|---|---|---|---|
| Claude Code | Kept. `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` strips credentials by name or value from Bash, hooks and stdio MCP servers, but leaves GitHub tokens, proxy settings and `GIT_CONFIG_*` ([env-vars](https://code.claude.com/docs/en/env-vars)). `sandbox.credentials.envVars` denies variables for sandboxed commands. | None. The sandbox `mask` mode gives a command a placeholder, and a proxy substitutes the real value for listed hosts ([sandboxing](https://code.claude.com/docs/en/sandboxing)). | No built-in list; `permissions.deny` rules. |
| Codex CLI | Kept: `shell_environment_policy.ignore_default_excludes` defaults to `true`; set it to `false` to drop KEY, SECRET and TOKEN names ([config reference](https://learn.chatgpt.com/docs/config-file/config-reference)). `include_only` was accepted and ignored at 0.155.1 (observed). | None found. | Not gated; the sandbox bounds writes. |
| Cursor CLI | Not documented. | None locally; Cloud Agents remove Runtime Secrets from transcripts ([docs](https://cursor.com/docs/cloud-agent/security)). | Empty deny list on first run (observed 2026-08-08). |
| Copilot CLI | Kept for the shell (observed, 1.0.81); MCP servers get only safe system variables since 1.0.10 ([#903](https://github.com/github/copilot-cli/issues/903)). | Logs only. | No path deny. |
| goose | Kept; extension secrets come from the keyring through `env_keys`. | None; an open proposal ([#12412](https://github.com/aaif-goose/goose/issues/12412)). | None built in; a PreToolUse hook can block. |
| Pi | Kept, apart from its own `PI_*` variables; an extension's `spawnHook` can edit it (source). | None; left to extensions. | No permission system. |
| opencode | Kept; a `shell.env` plugin hook can blank variables on 1.x ([#41117](https://github.com/anomalyco/opencode/issues/41117)). | None; a plugin can rewrite output. | `.env` and `.env.*` denied by default ([permissions](https://opencode.ai/docs/permissions/)). |
| Gemini CLI | MCP: always stripped of credential-like names. Shell, hooks and tools: opt-in through `security.environmentVariableRedaction` ([configuration](https://geminicli.com/docs/reference/configuration/)). | None. | Not gated. |
| Antigravity | Unknown. | Unknown. | File tools skip gitignored files by default ([settings](https://antigravity.google/docs/settings/)); a shell `cat` bypasses that. |

Before turning on an environment scrub, check every hook and MCP server for a credential it reads from the environment rather than from its own config file.

**Effort levels and model names.**
Both differ per harness, and an unknown value fails the spawn.
Claude Code and Antigravity take low to max; Codex's levels are per model; Copilot also accepts `none` and `minimal`; Cursor has no effort flag and encodes it in the model id (`-xhigh`, or a bracket parameter).
Model discovery: Codex has an undocumented `models_cache.json` with per-model reasoning levels; Cursor has `--list-models`; Claude Code and Copilot have no list command (2026-10-14).
Picking a Claude model inside Cursor or Copilot does not make the call Anthropic-direct: it runs on the host's infrastructure under the host's retention terms.

**MCP inventory.**
No single file lists a CLI's MCP servers.
Account-level connectors and built-in servers have no config entry, and desktop-app installers write entries into a CLI's config without notice, so take inventory from each CLI's own `mcp list`.

### B.3 - Agent communication protocols: which one covers which link (checked 2026-11-01)

Each protocol covers a different link, so a multi-agent system usually speaks more than one.
Versions and dates come from each project's own site or release page on 2026-11-01; repo facts are in `link-ledger.md`.

| Protocol | Link it covers | Current version | Wire | Governance | Source |
|---|---|---|---|---|---|
| MCP | Agent or app to tools and context | Spec 2026-07-28: stateless requests, per-request capability negotiation, opt-in extensions (Tasks, MCP Apps, Skills over MCP) | JSON-RPC 2.0 over stdio or Streamable HTTP | Agentic AI Foundation (AAIF), since 2025-12-09 | [spec](https://modelcontextprotocol.io/specification/2026-07-28), [repo](https://github.com/modelcontextprotocol/modelcontextprotocol) |
| ACP (Agent Client Protocol) | Client (editor, chat app, orchestrator) to one coding agent | Wire v1; v2 draft (B.1) | JSON-RPC 2.0 over stdio | Zed and JetBrains, interim | [spec](https://agentclientprotocol.com/) |
| A2A (Agent2Agent) | Agent to agent, each opaque to the other | v1.0.1 (2026-05-28); v1.0.0 (2026-03-12) split the protocol from its transport bindings | JSON-RPC 2.0, gRPC or HTTP+JSON; discovery through an Agent Card at the well-known `agent-card.json` | Linux Foundation project with a technical steering committee; its site announces it joined AAIF | [spec](https://a2a-protocol.org/latest/), [repo](https://github.com/a2aproject/A2A) |
| AG-UI | Agent to a user-facing frontend (state, tool calls, generative UI) | Described as 1.0 by its maintainers; date not verified | Event stream | CopilotKit-led, not an AAIF project | [repo](https://github.com/ag-ui-protocol/ag-ui) |
| AGNTCY (SLIM, Agent Directory, OASF) | Agent-to-agent infrastructure: transport, discovery, agent schema | SLIM 2.x; spec versions not verified | SLIM per an IETF draft | Linux Foundation since 2025-07-29; AAIF proposal open | [org](https://github.com/agntcy/slim) |
| ANP (Agent Network Protocol) | Agent identity and discovery on the open web (W3C DIDs, `did:wba`) | Spec documents at v1.2 | HTTP plus DID documents | Community project and W3C community group; AAIF proposal open | [repo](https://github.com/agent-network-protocol/AgentNetworkProtocol) |

Three other protocols share the ACP acronym and are unrelated to Zed's: IBM's Agent Communication Protocol (merged into A2A, announced 2025-08-29), AGNTCY's Agent Connect Protocol, and OpenAI and Stripe's Agentic Commerce Protocol.
The [AAIF project list](https://aaif.io/projects) names ten projects as of 2026-10-22, including MCP, A2A, AGENTS.md, goose and Agent Skills (secondary summary; the page itself was not fetched).

**Update 2026-11-21: cadence and deprecation.**
MCP's next revision is targeted for 2027-03-30 on a six-month cadence (SEP-3398, search summary).
Its feature lifecycle ([SEP-2596](https://modelcontextprotocol.io/seps/2596-spec-feature-lifecycle-and-deprecation), Final) keeps a feature Deprecated for at least 12 months before removal, or 90 days for a security risk, and Tier 1 SDKs must mark deprecated APIs.
The 2026-07-28 revision deprecated HTTP+SSE, Roots, Sampling and Logging; the AAIF migration post puts their earliest removal on or after 2027-07-28.
How long an SDK must keep supporting an old revision is still an open question in the SEP.
A2A's latest release is still v1.0.1; its roadmap (updated 2026-09-15) lists v1.1 with no date, plus bidirectional streaming, structured elicitation and an A2A CLI for coding harnesses.
Agent Card signing is optional.
"Loopjacking" ([arXiv 2609.21081](https://arxiv.org/html/2609.21081v1)) swapped a pending human approval through A2A message commands in one server implementation, and its authors call it a specification-clarity lesson rather than a protocol flaw.
A source saying "ACP merged into A2A" means IBM's Agent Communication Protocol, not the Agent Client Protocol in B.1.

**Agent definition formats are not converging.**
Oracle's [Agent Spec](https://github.com/oracle/agent-spec) (Apache-2.0, calendar-versioned, 26.3.1 released 2026-09-11) describes an agent once and runs it through adapters for LangGraph, AutoGen, WayFlow, Microsoft Agent Framework and the OpenAI Agents SDK; its CrewAI adapter was removed in 26.3.1 over a CVE.
AGNTCY's [OASF](https://github.com/agntcy/oasf) (Apache-2.0, v1.1.0 released 2026-07-10) is a schema for agent directory records.
Letta's `.af` agent file is tied to the Letta server.
None of them is read by a coding harness, so for coding agents the portable units remain `SKILL.md`, `AGENTS.md` and MCP server configs.

**What A2A adds over ACP.** ACP drives an agent as a subprocess the client owns: one client, one session, local stdio.
A2A treats the other agent as a peer service with its own identity: it is discovered from a published card, receives a task with a lifecycle and a context id, and streams or pushes updates back.
A hosted coordination layer can bridge the two: BAND (Section B table) maps a room to an A2A context and task id, and an ACP session to a room, so one conversation is reachable from either protocol.

**Stance.**
Inside one machine, where every agent is a local CLI, drive harnesses over ACP (or the Claude Agent SDK) and keep coordination state in the orchestrator.
Adopt A2A once an agent must be reachable by agents you do not launch: another machine, another person's agent, or a service boundary.
That boundary needs authentication the local case does not.
An A2A endpoint exposed without authentication accepts work from anyone who can reach it, and BAND's own gateway defaults to all interfaces with no auth.
MCP stays the tool layer under both.

### B.4 - Coordinating several coding-agent sessions across repos (researched 2026-11-21)

The job: one lead agent assigns stories to several coding-agent sessions, each in its own repo, checks the delivered work against acceptance criteria, and escalates to a human.
Claude Code facts come from its docs read 2026-11-21 and were confirmed present in the 2.1.310 binary.
Everything else rests mostly on search summaries (validator rating: flagged); repo facts are in `link-ledger.md`.

**Claude Code ships two mechanisms, and they solve different shapes.**

| | Agent teams | Cross-session messaging |
|---|---|---|
| Status | Experimental, off by default, `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` | On by default since 2.1.224 |
| Who are the members | Teammates the lead spawns; one team per session | Any live local session, in any directory, including `claude -p` workers |
| Can a session the user already opened join | No, by the docs' description (not stated outright) | Yes |
| State | JSON mailbox per agent under `~/.claude/teams/<team>/`, shared task list under `~/.claude/tasks/<team>/` with file locks | None; messages only, over a per-session Unix socket |
| Gates | `TeammateIdle`, `TaskCreated` and `TaskCompleted` hooks block on exit code 2 | `crossSessionInbound` per receiver: `accept`, `hold` (approval dialog, `dialogExpiry`) or `refuse`; deny rules on `SendMessage` and `ListAgents` |

A received message cannot approve a permission prompt, change config or run a slash command, and the receiver's own permission mode still applies.
So agent teams fit a lead with workers it owns in one project, and cross-session messaging fits peers a person already runs in separate repos.
Neither keeps a story's state across repos; that record has to live somewhere durable the lead and the seats both read.

**Vendor frameworks orchestrate agents they host, not coding CLIs.**
Microsoft Agent Framework 1.0 (GA 2026-04) ships sequential, concurrent, handoff, group-chat and Magentic orchestrations; Magentic keeps a plan the human can review ([docs](https://learn.microsoft.com/en-us/agent-framework/workflows/orchestrations/magentic)).
Google ADK Python 2.x does human-in-the-loop over A2A through a long-running tool, and [issue #6461](https://github.com/google/adk-python/issues/6461) reports that an A2A peer can forge an approval (fix status not verified).
Strands offers swarm, graph and agents-as-tools with interrupts ([patterns](https://strandsagents.com/docs/user-guide/sdk/multi-agent/multi-agent-patterns/)); the OpenAI Agents SDK has per-tool approval and a serializable run state ([docs](https://openai.github.io/openai-agents-python/human_in_the_loop/)); Agent Squad is a router with no planning and moved to 2FastLabs.
None ships a worker that drives Claude Code or another coding CLI; using one means wrapping the CLI or Agent SDK as a tool or an A2A agent.
The `microsoft/agent-framework` repo returned 404 from the GitHub API on 2026-11-21; find its current home before citing it.

**Agent-built PM tools are single-repo.**
[Backlog.md](https://github.com/MrLesk/Backlog.md) keeps tasks as markdown with YAML, per-task acceptance criteria and a configured definition of done, served over MCP.
[CCPM](https://github.com/automazeio/ccpm) keeps epics as markdown and syncs them to GitHub sub-issues.
[Task Master](https://github.com/eyaltoledano/claude-task-master) keeps `tasks.json` with a `testStrategy` field; its license is reported as MIT with the Commons Clause, which forbids selling it.
[Spec Kit](https://github.com/github/spec-kit) generates `tasks.md`, with an opt-in GitHub-issues extension.
Fleet managers ([Claude Squad](https://github.com/smtg-ai/claude-squad), AGPL-3.0; [Agent Deck](https://github.com/asheshgoplani/agent-deck); [Agent of Empires](https://github.com/agent-of-empires/agent-of-empires)) launch each agent in tmux with a worktree and carry no task schema.
None coordinates agents across separate repos, and completion is verified by hand or not at all.

**Workflow engines are the deterministic shell, not the coordinator.**
goose recipes are YAML with parameters, `sub_recipes`, a JSON-schema `response`, and `retry` with shell `checks`; `goose schedule` runs one on cron ([reference](https://goose-docs.ai/docs/guides/recipes/recipe-reference/)).
The goose 1.54.0 binary carries a `claude-code` provider, so a recipe can run with Claude Code as its model backend (seen in the binary, not exercised).
n8n is fair-code under the Sustainable Use License, not OSI open source; since 2.0 its Execute Command node is off by default ([breaking changes](https://docs.n8n.io/2-0-breaking-changes/)), and its Wait node holds a run for human approval.
Temporal (MIT) gives durable execution and runs locally with `temporal server start-dev`; it earns its weight when runs must survive crashes for hours, not for a workstation loop.

**Tracker sync: markdown stays the source, the push is one-way and keyed.**
Azure DevOps creates work items with `application/json-patch+json` (API 7.1), links a parent through a `System.LinkTypes.Hierarchy-Reverse` relation, and treats `Microsoft.VSTS.Common.AcceptanceCriteria` as HTML; a markdown format for it is reported only in GitHub issues ([REST](https://learn.microsoft.com/en-us/rest/api/azure/devops/wit/work-items/create?view=azure-devops-rest-7.1)).
Its remote MCP server went GA 2026-08-05 but does not yet accept Claude Code's sign-in, so the local [azure-devops-mcp](https://github.com/microsoft/azure-devops-mcp) server is the path.
Jira Cloud REST v3 requires Atlassian Document Format for the description and textarea custom fields ([REST](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/)); the Rovo MCP server is GA and its `/v1/sse` endpoint ended after 2026-06-30.
The sync tools found store the tracker key in each item's frontmatter, which is what makes a re-push an update rather than a duplicate.

**Completion evidence.**
An agent's report that it finished is not evidence ([arXiv 2602.00180](https://arxiv.org/html/2602.00180)).
The practices found tie each acceptance criterion to a check that runs or an artifact that can be inspected, and treat executable scenarios passing as done.

**Stance.**
For coding-agent sessions a person runs on one workstation, use the harness's own cross-session messaging and keep the story record in markdown in each repo, with a lead that reads them.
No framework is needed until agents run as services other people's agents call (B.3).
Use a workflow engine for the deterministic edges: scheduled sweeps, tracker pushes and notifications.
Gate the receiving side with the harness's inbound setting rather than with instructions.

### B.5 - Building a minimal local agent harness: loop, context and cache (researched 2026-11-24)

Four parallel research angles, mostly from secondary sources; overall confidence is medium.
Versions and release dates move weekly, so read them from `link-ledger.md`, not from here.

**Reference implementations.**
- [Pi](https://github.com/earendil-works/pi) is the cleanest minimal loop to read. Sessions are JSONL trees (each entry has an `id` and a `parentId`), compaction summarizes while the full history stays on disk, and the author describes a system prompt under 1k tokens with a handful of tools (author's post, 2025-11-30).
- [Hermes Agent](https://github.com/NousResearch/hermes-agent) (MIT) is the closest open match to a local personal assistant. Memory is `MEMORY.md` and `USER.md` files plus SQLite FTS5 session search and skill files; voice is push-to-talk with faster-whisper and Piper; it runs on Ollama, vLLM, llama.cpp and SGLang. Its docs warn that small local models may skip the memory tool, and it expects a context of 64k or more.
- goose had the most complete ACP server mode of the harnesses checked (third-party changelog only). See B.1 for the protocol.
- nanobot keeps its Python core near 4k lines.
- OpenCode also expects 64k or more of context on Ollama, and Codex CLI had an open issue (#19871) with MCP over Ollama.

**Cache rules, with the measurements behind them.**
- [Manus](https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus) names KV-cache hit rate as the single most important agent metric: keep the prefix stable, only append, mask tools rather than removing them, keep errors in context, and use the file system as memory (post undated at fetch).
- A [nekko-agent](https://github.com/nekko-labs/nekko-agent) change (PR #3107) moved per-turn context out of the system prompt into a user message and cut prefill from 540 ms to 107 ms (llama.cpp, a 4B model).
- oh-my-pi issue #3406: with the system prompt and tools frozen, re-rendering one early message still forced a full re-prefill on llama.cpp. Store each message as sent and never re-render it.
- Ollama's `prompt_eval_count` includes cached tokens; `prompt_eval_cached_count` (added in 0.33.3) reports the cached share, so the uncached count is the difference (secondary sources; confirmed first-hand on 0.40.18 in streamed and non-streamed replies, field note 2026-11-24).
- [llama.cpp](https://github.com/ggml-org/llama.cpp) server caches prompts by default, and saving a slot to disk restored a 5k-token chat about 7x faster than re-prefilling it (one blog measurement). Ollama exposes no slot persistence.
- `mlx_lm.server` keeps an in-memory LRU prefix cache and reports cached tokens; the pull request adding disk persistence (#1405) was closed unmerged (checked 2026-11-24).
- Compaction loses rules: see M.5 ("Compaction Cliff", [arXiv 2608.22752](https://arxiv.org/abs/2608.22752)).

**First-hand measurements on Ollama's MLX runner (2026-11-24).**
These come from building a harness on Inkling 2 Mini on a 64 GB Mac. The details, with their scope, are in `field-notes.md` under Ollama and the Inkling 2 Mini tag.
- The prefix cache restores whole 1,024-token blocks. Short sessions get no reuse, and each tool round re-prefills the tail.
- The cache lives in memory only, so an unload or a `keep_alive` expiry costs a full re-prefill.
- A one-shot cold prefill of about 100k tokens or more panics the runner (the macOS GPU watchdog). Rebuild a long context in prefix-extending steps of 32k or less.
- Prefill of new tokens slows with depth: 686 tok/s at 31k and 190 tok/s at 218k. At depth, a 4k-token tool result costs about 20 s before the reply starts.
  - Size the usable window by per-round latency and cold-rebuild time, not by the model's nominal maximum.
- A change of thinking level re-renders the prompt and misses the cache. Fix it per session.
- An exact-search loop in stdlib Python (cosine over unit vectors) scanned 10k chunks of 768 dimensions in 154 ms. At personal-KB scale a vector extension is optional.

**Harness pitfalls found by a multi-model review (2026-11-24).**
- A bash allowlist keyed on command names is not a boundary. `rg --pre=COMMAND` runs a program per file, `git diff --output=<file>` writes anywhere, and `git -c` sets config.
  - Gate on arguments per command, or keep such tools off the allowlist.
- Cap subprocess output while reading it, not after. `communicate()` buffers everything, so an allowlisted `cat /dev/zero` exhausts memory.
- Treat a stream without its terminal `done` chunk, or with a streamed error object, as a failure. Never commit a partial reply or a partial compaction summary.
- Exclude the wait for the first token from any per-turn wall-clock limit. Otherwise a cold resume at depth trips the limit before any work happens.
- Memory consolidation that merges by embedding similarity needs a trash folder and a negation check. Near-duplicate text can state opposite facts.

**Pitfalls found by a security audit of a hand-built harness (first-hand, 2026-11-27).**
- A workspace root at the home folder, or above it, lets an unprompted file write reach shell startup files, launch agents and `.ssh`. Refuse such a root at startup, and refuse writes to startup, credential and `.git` paths inside any root.
- Allowlisted read-only git still runs programs named in the repository's own config: `core.fsmonitor` and `filter.<driver>.clean` on `status`, `gpg.program` through `log.showSignature` on `log`, and `diff.external` and textconv drivers on `diff`. Override the fixed keys through `GIT_CONFIG_COUNT`, and ask when the config names a driver program. A plain `-c` flag cannot switch off a driver's textconv.
- Keep one path-policy table that every tool reads, with the strictest action winning, rather than one list per tool. Match it case-folded, because the default macOS volume is case-insensitive, and check the resolved path, including hard links.
- `rg` reads a user config file of default flags; run allowlisted searches with `--no-config`.

**Keeping secrets from the model (2026-11-27).**
Prevention comes first: path refusals and a credential-free child environment. Masking is a second layer behind them.
- **Known-value masking.** Databricks notebooks show `[REDACTED]` for literal values read from its secret store, and GitHub Actions masks registered secrets by exact string (`::add-mask::` registers more). Both are bypassed by any transformation of the value (secondary sources).
  - The harness equivalent is to record credential-named environment values at startup and replace exact matches in tool output. That produces no false positives.
- **Format masking.** A short table of standard token formats, each regex linear-time and tested on hostile input: pydantic-ai's private-key redaction could take exponential time on short input (GHSA-mfx5-pc32-32m8, 2026-11-04).
- **One choke point.** Mask where a tool result enters the conversation, before display, storage, export and compaction. OpenClaw's trajectory export skipped its credential redaction (GHSA-j4cx-jvq7-79vm), and its config redaction was bypassed through aliases (GHSA-8372-7vhw-cm6q).
- **The write-back hazard (design, not measured).** A model that reads masked text and writes it back replaces the real secret with the marker. Refuse any write or edit that contains a marker.
- Pi and opencode leave masking to extensions or plugins (secondary sources).

**Stance.**
For a single-user local agent, hand-build the loop, which is a few hundred lines, and spend the effort on prefix stability and measurement.
None of the frameworks checked manages local prefix-cache reuse for the caller.
Record the cache hit rate on every call from the runtime's own counts.
Pi's session format and Hermes Agent's file memory are the patterns worth copying; goose is the ACP reference for an agent other harnesses must drive.

### B.6 - How coding-agent harnesses build their core loop (source-read 2026-11-25)

**How this was researched:**
- Eight open-source harnesses were read from shallow clones at pinned commits, with path and line citations. Nothing was executed.
  - Codex `06f334aa`
  - opencode (anomalyco) `b6973f1b`
  - Pi `b882d08f`
  - DeepSeek Harness `4b399c39`
  - Cline `34c104e6`
  - OpenHands software-agent-sdk `ce9206ef`
  - goose (aaif-goose) `8256b9ac`
  - Hermes Agent `22facbc2`
- Claude Code, Cursor, Copilot CLI and Antigravity come from official docs only.
- The Kimi CLI repo was archived on 2026-09-22 (GitHub API), so it was not read.

**What has converged:**

| Dimension | De facto standard | Notable variants |
|---|---|---|
| End of turn | A reply with no tool calls ends the turn | goose runs a state machine. opencode and Cline have explicit "completes run" signals |
| Turn limits | Usually none by default | goose 1000 turns, with a budget hint at 50%. OpenHands 500 iterations. opencode caps steps, then runs a final step with `toolChoice: none` that keeps the tools for the cache |
| Loop detection | Newer and not universal | Cline warns at 3 and stops at 5. OpenHands checks 4 stuck patterns over 20 events. Hermes guardrails warn by default. DeepSeek sends advisory reminders at 3, 5 and 8. goose's detector ships off. Pi and Codex have none |
| Parallel tools | Parallel by default | DeepSeek runs up to 10, Hermes 8 workers. Claude Code runs reads in parallel and writes sequentially. Cline and OpenHands are sequential by default |
| Tool list | Dynamic | Pi records tool changes as messages. DeepSeek and opencode re-resolve per step. OpenHands is fixed at start |
| Permissions | Modes plus per-tool rules, and hooks | Codex and DeepSeek ship OS sandboxes (sandbox-exec, landlock, bubblewrap), and DeepSeek fails closed. goose runs an inspector chain. Hermes and goose offer an LLM "smart" approval. Pi has none |
| Tool output | Head-and-tail truncation, with very large output spilled to a file | Codex splits 50/50 at about 10k tokens (per model). DeepSeek keeps a 4k-character head and 1k tail. Pi and opencode cap at 2,000 lines or 50 KB. goose (over 200k characters) and Hermes (over 100k) spill to disk with a pointer |
| Old tool results | No standard | Hermes stubs old results, with a minimum-reclaim gate so the cache breaks rarely. Pi hides them with `context_edit`. Cline swaps in references. opencode drops only old images |
| Compaction trigger | Window minus a reserve | Pi: window - 16k. opencode: window - max(15%, 16k). DeepSeek: min(0.8w, w - reserve - 64k). goose: min(0.8, 225k / limit). Cline: 0.9 x input. Hermes: 0.5-0.75, at least 64k |
| Kept verbatim | About 15-20k recent tokens | Pi 20k, Cline 20k, opencode 15k, Codex 20k of user messages, DeepSeek 16% of the window |
| Summary | Fixed sections, full history kept on disk | goose writes JSON. Hermes falls back to a deterministic summary without the LLM. opencode retries with the kept part shrunk to 0.85, 0.7, 0.5 and 0.35 |
| Summary call | Sent on the cached prefix | DeepSeek and goose (in-band) do this. opencode starts the summary 60k tokens early while the cache is warm |
| Cache | History stored as sent, prefix kept stable | goose tests that sent bytes never change. Hermes rewrites only a per-send clone and generates deterministic tool-call IDs. Requests carry at most 4 Anthropic-style markers. OpenHands rebuilds the request from events every step |
| Volatile context | Appended as messages | goose saves time, cwd and turn budget as an agent-only message, and skips this under 32k |
| Sessions | Append-only log | JSONL: Codex, Pi (a tree), DeepSeek, Claude Code. SQLite: opencode, goose, Hermes, Cline. Most support forks. Hermes rotates the session on compaction |
| Retries | Exponential backoff with jitter, 3-10 attempts | A context overflow triggers compaction, not a retry |
| Rules files | AGENTS.md, read from the root down to the cwd | Codex, Pi and Hermes support AGENTS.override.md. Codex, Hermes and DeepSeek cap the size |
| Front end | One event stream, then a protocol adapter | ACP: goose, Hermes, OpenHands, Cline, DeepSeek. Codex uses its own app-server. Pi uses JSONL RPC. opencode uses HTTP and SSE |
| Subagents | Common | Fresh context, a depth limit and a concurrency cap. opencode depth 1, Claude Code depth 3. Pi has none |

**Stance:** copy the converged rows. Choose a variant deliberately, and only where the local runtime makes the trade different.
- Per-round prefill is the dominant cost on a local runtime. That makes spill-to-file, gated stubbing of old results and summarizing on the cached prefix worth more locally than on a hosted API.
- Pick a sandbox model up front. "Approvals only" leaves shell expansion and git's exec flags as escape routes. A local harness on this setup hit both (B.5).

### B.7 - nod: an action gate, a vault and owner-only memory on Pi (source-read 2026-12-02)

[n8n-io/nod](https://github.com/n8n-io/nod) was read at commit `7539e18`. It is about 148k lines of TypeScript, and nothing was run.

nod is a personal agent rather than a coding harness. It is worth reading for what it adds around Pi's loop: Pi owns the loop, the transcript, compaction and retries, and nod rebuilds Pi's `bash`, `read`, `edit` and `write` tools to run in a container.

The launch post ([blog.n8n.io/meet-nod](https://blog.n8n.io/meet-nod)) makes four claims. Here is how the code compares:
- **"A separate model check" before risky actions.**
  - It is a separate *call*, made for every action that is not a read or private preparation. It is not limited to a list of send, pay, post or delete actions.
  - By default it runs on the user's own agent model (`NOD_TRUST_MODEL=selected`).
  - A second classifier model or a hosted decision API is opt-in.
- **"Runs inside a private VM".**
  - True for the desktop build, with a split: only the shell and browser containers are in the Lima VM.
  - The server, the agent loop, the vault and Postgres run on the host.
  - A source install uses the host's Docker with no VM.
- **"Forms the model cannot read".**
  - True for saved logins: the server decrypts the login and fills the field outside the loop.
  - The model can still type any secret it already knows.
- **93.2% on LongMemEval-S.**
  - n8n's own figure, in its docs only. The runner is in `evals/`, but no run records are in the repo.
  - The docs report 96.4% on the 418 questions not inspected during development.

**Patterns worth copying:**

| Concern | Mechanism | Why it transfers |
|---|---|---|
| Action gate | One `check(action, args)` before every action that is not a read. The checker gets only the owner's own recent messages, standing rules and the proposed call, never the transcript, tool output or page text (a test pins the input keys). It must cite a source id from an enum built per call, and the server verifies the id is a real owner message | Injected content never reaches the judge. A citation the server checks is harder to fake than a yes |
| Gate failure | In an interactive turn, any error, timeout or unparseable answer becomes "ask the user". Unattended work refuses without asking. A rules change or argument change during the check aborts it | Fail closed, with the two modes kept apart |
| Confirmations | Bound to the exact action and arguments, used once, never cached. A later identical request is checked again | A "yes" cannot be replayed onto a different call |
| Read-only claims | A separate, stricter check for background reads: "A familiar name, GET method or read-only annotation alone does not prove the whole action reads only" | Tool annotations are claims, not proof |
| Secrets | AES-GCM vault with the key in the OS keychain. The model passes a login id and field selectors, and the server fills the field after checking the page origin and the focused frame's origin. The model's browser is locked during the fill, the login is used once per turn, and known values (with their JSON and URL encodings) are redacted from snapshots, URLs and screenshots | The model never holds the secret, so it cannot leak it |
| Memory write path | The working model never writes memory. A curator sees only owner messages. Every op cites an owner message, an inferred fact needs a verbatim quote that the server finds in that message, secrets are refused, and supersession saves the new note before archiving the old one with a `by` link | Untrusted content cannot become a remembered fact |
| Memory read path | The note index goes into each prompt as a labeled data block. Search is a deterministic token matcher (slug 3, abstract 2, body 1) plus Postgres full-text over raw history. An LLM only plans and ranks among server-supplied candidates, with a 1 s deadline and a word-match fallback | Deterministic first, with the model bounded |
| Retries | No retry after a side effect, approval or reply starts. One bounded retry only for a read-only failure before anything commits | Retries never repeat an action |
| Evals | 226 errands run against fake apps and test sites. A memory-poisoning bench (WhisperBench) reports 0 of 216 injections saved, but 12 later answers used the injected claim after re-reading the email | Memory gates do not cover re-reading the source |

**Where it falls short:**
- Telemetry is on by default (see Section B).
- Egress is the open internet minus private ranges, and Chromium runs with `--no-sandbox` inside its container.
- No turn step cap or wall-clock cap was found. A tool that fails five times does stop the run.
- Memory is one JSON blob capped at 256 KiB that evicts its archive. Valid-time fields exist but are not queried.
- Learned skills can be shaped by web or email content. nod treats them as guidance, not permission.

**Stance:** read nod as a reference for the action gate, the vault and the memory write path. It is not a coding harness. Adopting it means its host-side server, Postgres, a VM and default-on telemetry.

For a local-only harness:
- Run the checker on a different model from the worker where memory allows.
- Make the checker's citation server-verified.
- Treat a model gate as one layer above an OS sandbox, never in place of one.

### B.8 - What coding-agent harnesses build around the loop (source-read 2026-12-03)

**How this was researched:**
- Seven projects were read from shallow clones at pinned commits, with path and line citations, by read-only reader agents. Nothing was installed, built or run. Two to four claims per report were checked against the files.
  - Codex `081295b`
  - Pi `4fcd17e`
  - Kimi Code `d219188`, with the archived Kimi CLI `9ab1286`
  - OpenCode `1a8580d7`
  - goose `60ff58b`
  - Deep Agents `39d2372`
  - nod `ff4ce8c`, mostly from its in-repo docs
- B.6 covers the core loop. This section covers instructions, tool output, compaction, the shell, edits, permissions, hooks, the terminal UI, local models and telemetry.

**What has converged:**

| Area | De facto standard | Notable variants |
|---|---|---|
| Instruction files | `AGENTS.md` from the repo root down to cwd | goose and OpenCode load nested files lazily when a tool touches a folder. Codex and Kimi CLI cap all files with one 32 KiB budget and warn on a cut; Kimi CLI cuts shallow files first. OpenCode reads `CLAUDE.md` only where a folder has no `AGENTS.md` |
| Tool output | 2,000 lines or 50 KB, full output saved to a file, a pointer in the result | Pi, OpenCode and goose's shell. Kimi Code: 50,000 characters, 4,096 head, 1,024 tail. Codex: middle truncation with the original size in a header. Deep Agents evicts over 20,000 tokens and exempts read tools |
| Compaction split | Never inside an open tool exchange | Kimi Code also never right after a user message. Kimi's summary prompt asks for a self-sufficient handoff and to treat unverified claims as unverified |
| Shell | Own process group, SIGKILL the group on timeout | Kimi SIGTERM then 5 s, OpenCode 3 s. Pi SIGSTOPs the group first on macOS. Kimi Code and OpenCode move a timed-out foreground command to the background instead of killing it |
| Edit | Exact replace, unique match or error | Pi, OpenCode and Codex fall back to whitespace- and punctuation-normalized matching. goose and OpenCode return the closest lines on a miss. Kimi Code refuses a file not read this session or changed on disk |
| Permission rules | allow / ask / deny on `Tool(pattern)` | Kimi deny > ask > allow; OpenCode last match wins, and saved "always" answers only settle an ask; Codex Starlark rules carry `match` / `not_match` examples checked at load |
| Approval choices | Once, always for the session, reject | Codex, Kimi CLI, OpenCode and Deep Agents add "reject and tell the model what to do instead" |
| Hooks | JSON on stdin, exit 2 blocks with stderr as the reason | Codex: exit 2 with empty stderr is a failed hook. Kimi: other non-zero codes fail open and project-level hooks are not allowed. Deep Agents: `onError: deny` makes a security hook fail closed |
| Undo | Conversation only | OpenCode alone restores files, from git-tree snapshots |
| Masking secrets in tool output | Not done | Codex filters secret-named variables from the child environment, but its TOML default turns the filter off. Kimi Code blocks sensitive files outright. nod removes known secret values |

**Terminal UI:**
- Pi's `packages/tui` is the reference renderer, and Kimi Code vendors it whole.
  - Components return lines from `render(width)`, and the renderer diffs them against the previous frame.
  - Each frame is wrapped in synchronized output (`CSI ?2026`).
  - It redraws fully only on resize or when a change lands above the viewport, so the terminal's own scrollback survives.
  - Keystrokes take an immediate path, and other frames have a 16 ms floor.
  - The native clipboard prebuilds are optional: the loader returns nothing on failure and the UI falls back.
- Codex writes finished history into native scrollback and redraws only the live tail. Streaming markdown is split into a stable part and a mutable tail, and tables are held back.
- Codex, Deep Agents and Kimi Code treat a fast keystroke burst as a paste, so an Enter inside it does not submit when bracketed paste is missing.

**Local models:**
- goose uses Ollama's `/api/show` `context_length` only for cloud models, because for a local model it is the trained maximum, not the served `num_ctx`.
- Codex's Ollama provider uses the Responses API; its chat wire API was removed.
- goose emulates tools for small models with `$ command` lines.

**Telemetry defaults:**
- On by default: Kimi Code and nod.
- Off by default: Pi, goose, OpenCode and Deep Agents.
- Update and catalog checks with no switch found: goose's models.dev fetch and nod's desktop update check.

**Stance:** copy the converged rows. For a stdlib or local-first harness, the cheapest high-value pieces are:
- the 2,000-line / 50 KB cap with the output saved;
- an edit tool whose errors teach (closest lines, a stale-file refusal);
- a compaction split that respects tool exchanges;
- a main-screen renderer on Pi's rules.

Kimi CLI and Deep Agents are the Python references.

---

## Section C - Memory / long-term context / entity recall

> How to design memory, as opposed to which framework to pick, is in `memory-systems.md`: layers over one source of truth, bitemporal facts, deterministic fusion with agent escalation, and a reference local design (2026-11-28).

| Project | License | Memory style | What it does | Cautions | Status | Repo |
|---|---|---|---|---|---|---|
| Letta | Apache-2.0 | Stateful agent memory | Persistent state, memory blocks, self-improvement. | Opinionated. **The `letta` repo now holds only a README; the source moved to [letta-code](https://github.com/letta-ai/letta-code) and the V1 server sits on the `archive` branch (read 2026-12-09).** | Include | [repo](https://github.com/letta-ai/letta) |
| Letta Code | Apache-2.0 | Stateful harness with git-tracked memory | Letta's current source: a terminal harness (npm) whose context, memory blocks included, lives in MemFS, a git-tracked folder that can sync to a repo; skills from the user, `.agents/skills` and the agent; subagents; hooks; permission modes; crons; background "dreaming" that rewrites memory (README, read 2026-12-09). | Remote computers and secrets need a Letta sign-in; chat.letta.com and Letta Cloud are hosted. | Include | [repo](https://github.com/letta-ai/letta-code) |
| Mem0 | Apache-2.0 | Universal memory layer | Drop-in user/session/agent memory; self-host or hosted. | Not a full framework. | Include | [repo](https://github.com/mem0ai/mem0) |
| Graphiti | Apache-2.0 | Temporal knowledge graph | Evolving entity/fact/provenance/time graphs. | One layer of a larger stack. | Include | [repo](https://github.com/getzep/graphiti) |
| MemOS | verify | Memory OS | Unified store/retrieve/manage for long-term/multimodal/tool/KB memory. | Younger; verify license. | Include | [repo](https://github.com/MemTensor/MemOS) |
| Cognee | verify | Knowledge engine | Learns context over time via vectors + graphs + ontology. | Complex mental model. | Include | [repo](https://github.com/topoteretes/cognee) |
| claude-mem | verify | Claude memory add-on | Memory daemon for Claude/Claude Code. | Niche; verify status. | Unverified | [repo](https://github.com/thedotmack/claude-mem) |
| Acontext | verify | Context platform | Self-learning context store. | Verify current OSS status. | Unverified | [repo](https://github.com/memodb-io/Acontext) |
| Memori | verify | SQL-native memory | SQL-native agent memory engine. | Verify status. | Unverified | [repo](https://github.com/MemoriLabs/Memori) |
| Hindsight | verify | Human-like memory | Memory concept/system. | Verify status. | Unverified | [repo](https://github.com/hindsightai/hindsight) |
| MemPalace | MIT | Verbatim store + temporal graph | Keeps every exchange verbatim in "drawers" grouped in wings and rooms, a local SQLite temporal entity graph, and a pluggable vector backend (ChromaDB default); CLI, hooks and an MCP server; always-loaded identity and key moments, then on-demand topics and deep search. v3.12.0 (2026-11-12, GitHub API 2026-11-28). | Its README corrected early launch claims (2026-04-07): the headline LongMemEval recall comes from raw verbatim mode, the lossy compressed mode scores about 12 points lower, and the "palace boost" is metadata filtering. Self-reported benchmark. | Include | [repo](https://github.com/MemPalace/mempalace) |
| Memoria | Apache-2.0 | **Version-controlled** memory | Snapshot / branch / merge / roll back a memory store like a git repo; hybrid vector + full-text recall, contradiction detection, audit trail per mutation. | Branching rides **MatrixOne's** copy-on-write MVCC engine - the headline feature carries a DB dependency, not a drop-in store. Quiet since 2026-06-29. | Caution | [repo](https://github.com/matrixorigin/Memoria) |
| EverOS | Apache-2.0 | Markdown-native local memory | Local-first portable memory layer; the store underneath Raven (Section B). | Pre-1.0, moves with Raven. | Unverified | [repo](https://github.com/EverMind-AI/EverOS) |
| TencentDB Agent Memory | MIT | Layered memory hub + LLM proxy | Four layers (raw turns, key facts, scenario summaries, user profile) plus team assets (skills, an LLM-wiki, a code graph). Local SQLite + sqlite-vec by default, Tencent Cloud VectorDB optional; BM25 + vector recall fused with RRF. v2 adds a Memory Proxy that speaks the Anthropic and OpenAI protocols and injects memory into the system prompt, with ACLs and adapters for Claude Code, Codex, OpenClaw and Hermes. TypeScript, v2.0.2 (2026-10-09; GitHub API checked 2026-10-19). | **Every benchmark is Tencent's own** (PersonaMem 47.85% to 76.10%, without vs with it); no LoCoMo or LongMemEval, and the one independent harness lists it not-run (2026-10-15). The proxy sits on the model-traffic path and sees every prompt and credential; its Claude Code path swaps Claude Code's credentials for a memory key and forwards upstream on an API key. v2.0.2 pins simple-git and drizzle-orm below their security fixes and ships no lockfile for Memory Core (field note 2026-10-19). No MCP server. 772 open issues. A static read (2026-10-19) found its Langfuse, ClickHouse and Opik sinks off by default and no built-in vendor endpoint; not runtime-verified. A managed edition is sold on Tencent Cloud's China site. | Caution | [repo](https://github.com/TencentCloud/TencentDB-Agent-Memory) |
| Hy-Memory (Tencent Hunyuan) | Apache-2.0 | Trained memory *writer* | A 30B-A3B model trained (on-policy distillation, then chunk-level GRPO) to decide what an existing memory framework stores, plus a Python SDK with chat, working and coding pipelines over ChromaDB/Qdrant/FAISS, Kuzu/Neo4j and SQLite. Paper arXiv 2610.22196 (2026-10-15). | Days old at check (2026-10-19). Its 55.49% vs Claude Opus 5's 54.62% macro score is the authors' own, on 20% subsamples. A 30B MoE writer is a GPU-serving dependency. GitHub tags reach v1.0.4 while PyPI `hy-memory` shows 2.0.4 with no project link, so confirm the package is Tencent's before installing. | Unverified | [repo](https://github.com/Tencent-Hunyuan/Hy-Memory) |

> **Branch-and-merge memory (noted 2026-07-27):** Memoria and Shepherd (Section B)
> arrive at the same primitive from opposite ends - versioning an agent's *state* so a
> run can be forked, replayed and reverted. Both are early and both couple it to
> specific infrastructure, so neither is a recommendation yet. The *primitive* is the
> thing to watch: it makes agent work auditable and undoable, which is what
> production actually asks for.

---

## Section D - Knowledge / retrieval / context engines

The durable knowledge/context layer agents operate on.

| Project | License | Stack role | What it does | Cautions | Repo |
|---|---|---|---|---|---|
| LlamaIndex | MIT | KB + retrieval + agents | Indexing/querying/graphs/retrievers over your data. | Broad surface. | [repo](https://github.com/run-llama/llama_index) |
| Haystack | Apache-2.0 | Retrieval + pipelines | Production RAG, routing, tool pipelines. | More engineering than turnkey. | [repo](https://github.com/deepset-ai/haystack) |
| LightRAG | verify | GraphRAG engine | Dual-level retrieval + KG; server/UI; local. | License verify before procurement. | [repo](https://github.com/HKUDS/LightRAG) |
| RAGFlow | Apache-2.0 | Full context platform | Deep doc understanding, citations, agent templates. | Platform, not a tiny SDK. | [repo](https://github.com/infiniflow/ragflow) |
| txtai | Apache-2.0 | Semantic search + workflows | One embeddings database holding sparse and dense vectors, a graph and SQL, with pipelines, workflows, smolagents-based agents, and Web and MCP APIs; v9.14.0 is the latest release (checked 2026-11-21). | More context engine than full agent stack. | [repo](https://github.com/neuml/txtai) |
| Graphiti | Apache-2.0 | Temporal KB / graph memory | Evolving entity/fact graph. | Needs surrounding stack. | [repo](https://github.com/getzep/graphiti) |
| FalkorDB | **SSPL** | Graph DB substrate | Graph DB for KG / GraphRAG. | SSPL not OSI-approved. | [repo](https://github.com/falkordb/falkordb) |
| WrenAI | multi (see cautions) | **Semantic layer** over warehouses | Governed text-to-SQL for agents: an MDL semantic model (entities, relationships, metrics, access policy) sits between question and 20+ warehouses, so generation is schema-aware and traceable to approved definitions. | **Licensed by path** - `core/`/`sdk/`/`skills/`/`examples/` Apache-2.0, `docs/` CC-BY-4.0, and the LICENSE pre-stages **AGPL-3.0** for future modules (verified 2026-07-27). Re-check before depending on a new subtree. | [repo](https://github.com/Canner/WrenAI) |

> **When an agent must query a real warehouse**, the WrenAI pattern is the one to
> copy even if the product is not: model the semantics first (entities, joins,
> metrics, who may see what), generate SQL second. Text-to-SQL straight off a raw
> schema guesses joins and invents metric definitions; a semantic layer makes the
> answer traceable to something a human approved.

---

## Section E - Web & document ingestion

| Project | License | Stack role | What it does | Cautions | Repo |
|---|---|---|---|---|---|
| Firecrawl | AGPL-3.0 | Web knowledge ingestion | Scrape/crawl/extract/search + MCP for agents. | AGPL may block some orgs. | [repo](https://github.com/firecrawl/firecrawl) |
| Crawl4AI | verify | Web ingestion / crawling | LLM-friendly crawler → markdown/structured. | Recent supply-chain hotfix (litellm→unclecode-litellm); pin current versions. | [docs](https://docs.crawl4ai.com/) |
| Docling | MIT | Document parsing | Complex docs → structured, agent-ready data. | Parsing layer only. | [repo](https://github.com/docling-project/docling) |
| Scrapling | BSD-3-Clause | Adaptive scraping + MCP | Python scraping library in layers (v0.5.1, 2026-11-04): a parser whose base install needs no browser; an HTTP fetcher with browser TLS-fingerprint impersonation (`curl_cffi`); a stealth Chromium fetcher (Playwright and Patchright); a Scrapy-style spider framework with pause and resume; and an MCP server (17 tools) that returns main content only, as markdown, narrowed by CSS selector. **Adaptive selection** is the transferable part: on first match it stores the element's tag, text, attributes, sibling tags and path in SQLite per domain, and when the selector later fails it scores every element on the page for similarity and returns the best match, with no model involved. Checked 2026-11-10. | Markets anti-bot bypass (Cloudflare Turnstile) under an "educational and research purposes only" disclaimer, and its README sponsors are proxy and CAPTCHA vendors: check a target site's terms before use. `scrapling install` downloads browsers. v0.5.1 moved remote-browser attachment to a separate `RemoteSession` class (breaking). | [repo](https://github.com/D4Vinci/Scrapling) |
| surya | verify | OCR / layout | OCR, layout, reading-order detection. | - | [repo](https://github.com/datalab-to/surya) |
| pdfplumber | MIT | PDF extraction | PDF text/table extraction. | Single-purpose. | [repo](https://github.com/jsvine/pdfplumber) |
| langextract | Apache-2.0 | Structured extraction (grounded) | Pulls structured records out of unstructured text and maps every extraction back to exact character offsets in the source; schema enforced from few-shot examples; multi-pass chunking for long documents; Gemini, OpenAI and Ollama backends; emits interactive HTML for review. v1.6.0, active (2026-07-27). | Published by Google but **not an officially supported Google product** - no vendor SLA. OpenAI backends need `fence_output=True` with `use_schema_constraints=False`. | [repo](https://github.com/google/langextract) |
| Instructor | MIT | Structured outputs (typed) | Pydantic-typed LLM responses with validation and automatic retries across providers. v1.15.4, active (2026-07-27). | Types and validates the response; no source grounding and no long-document strategy. | [repo](https://github.com/567-labs/instructor) |
| Outlines | Apache-2.0 | Constrained decoding | Constrains generation against a grammar, regex or JSON schema so malformed output cannot be emitted in the first place. v1.3.2, active (2026-07-27). | Operates at the decoding layer and needs a backend exposing logits; it is not an extraction pipeline. | [repo](https://github.com/dottxt-ai/outlines) |

---

## Section F - Skills / tool packs / capability layers

| Project | License | Role | What it does | Repo |
|---|---|---|---|---|
| affaan-m/ECC | MIT | Harness config OS | The largest skill/config distribution in this space: 67 agents, 281 skills, 94 commands, 34+ rule sets, hooks on 20+ event types, a memory/instincts layer and AgentShield, installable across ~12 harnesses. v2.1.0. Renamed from `everything-claude-code`; match on `affaan-m` because same-name copies are common. Mine it for patterns and install profile-scoped - a `full` install rewrites agents, hooks and rules, and 281 skills is a trigger-collision surface. | [repo](https://github.com/affaan-m/ECC) |
| affaan-m/agentshield | MIT | Agent-config security scanner | Audits agent/skill definitions, MCP configs and tool permissions against a stated 102 rules; CLI, GitHub Action, plugin, GitHub App. The off-the-shelf analog to a hand-written agent-tooling security checklist; rules are first-party and unaudited, so diff rather than adopt. | [repo](https://github.com/affaan-m/agentshield) |
| addyosmani/agent-skills | verify | Skill pack | Reusable agent skills. | [repo](https://github.com/addyosmani/agent-skills) |
| NVIDIA/skills | verify | Skill pack | NVIDIA agent skills. | [repo](https://github.com/NVIDIA/skills) |
| anthropics/skills | Apache-2.0 (most skills) | Skill pack | Anthropic's own public Agent Skills repo; includes the document skills (docx/pdf/pptx/xlsx) that back Claude's document handling. | [repo](https://github.com/anthropics/skills) |
| K-Dense-AI/scientific-agent-skills | verify | Skill pack | Scientific agent skills across biology, chemistry, medicine and drug discovery, plus scientific databases; portable across harnesses via the Agent Skills standard. 154 skills (2026-07-27). Community-maintained, not an Anthropic project; the four document skills are vendored from `anthropics/skills`. | [repo](https://github.com/K-Dense-AI/scientific-agent-skills) |
| CopilotKit / AG-UI | verify | Agent-to-UI protocol | Agents ↔ frontend state, UI, HITL. | [repo](https://github.com/copilotkit/copilotkit) |
| Firecrawl MCP / Docling MCP / Strands tools | MIT/varies | MCP tool servers | Web + document + provider tools over MCP. | see ingestion rows |
| rtk-ai/rtk | verify | CLI token optimizer | Token-killing CLI output proxy. | [repo](https://github.com/rtk-ai/rtk) |
| JuliusBrussee/caveman | verify | Output style | Token-compressed communication style. | [repo](https://github.com/JuliusBrussee/caveman) |
| cobusgreyling/loop-engineering | MIT | Loop design patterns + CLI | Patterns, starters and tools (`loop`, `loop-audit`, `loop-init`, `loop-cost`) for designing the loop an agent runs in - scheduled triage, CI sweeps, cost accounting - rather than the prompt. Half tooling, half essays; the essays are the reason to read it. | [repo](https://github.com/cobusgreyling/loop-engineering) |
| cloudflare/security-audit-skill | MIT | Security audit skill | A six-phase audit workflow for coding agents: reconnaissance, coverage-led hunting by isolated sub-agents, disproof by a fresh verifier, schema-validated `findings.json`, independent record verification, then reports derived from the records. Guidance-only by default; the full workflow runs on an explicit audit request. Transferable patterns: a **coverage ledger** of deterministic units (surface x boundary x subsystem x attack class) that is the only accepted coverage claim; three verdicts, where `needs_validation` names one unresolved fact and has no severity; a budget counted in agent invocations, with critic and verifier reserves set aside before any hunter runs; prior runs that feed the next run and never suppress its coverage; two zero-dependency Node validators that bound their own input. Target code runs only in an OS-enforced sandbox with no network; without one the lead stays `needs_validation`. Read in source 2026-11-10. | [repo](https://github.com/cloudflare/security-audit-skill) |
| google/elephant-goldfish-model | Apache-2.0 | Design-review plugin | Spec-driven design plugin (7 skills, 9 reviewer personas) for Claude Code, Codex, Cursor, Copilot, Antigravity and OpenCode, built on Dave Rensin's essay. The **Elephant** is the long-context session that drafts the design document with the engineer; **Goldfish** are fresh subagents that see only the document and the source files it references. Review runs five stages: a zoom-out for YAGNI and reuse, a naive-reader comprehension test, a design critic, a second zoom-out that prunes what the earlier fixes added, and an implementation-readiness check of named paths and signatures against live code. The author session answers each finding with `PROPOSE FIX`, `CONTEST`, `ESCALATE` or `DECLINE`, and a review stops if the host cannot create isolated subagents. A drift report compares checked-in designs with current code. Not an officially supported Google product. Read in source 2026-11-10. | [repo](https://github.com/google/elephant-goldfish-model) |
| awslabs/aidlc-workflows | MIT-0 | Lifecycle workflow engine | AWS's AI-Driven Development Life Cycle as one harness-neutral core packaged for Claude Code, Kiro, Codex CLI, Cursor, opencode and GitHub Copilot (stable 2.11.3, daily previews; checked 2026-11-10). A deterministic TypeScript engine owns routing and the record: it decides the next stage, and the orchestrating agent (the "conductor") asks it for the next step and reports back, never choosing the route. Hooks enforce plan approval and state transitions, write an audit log and run "sensors" (the team's own linters and checks), which are advisory unless bound to a gate. State, audit trail, rules and team knowledge live in the project's `aidlc/` folder, and a human correction can become a standing rule. Stated tenets, in priority order: the human drives the engine, tools for determinism, LLM for knowledge, human for judgment. Large surface: 5 phases, 33 stages, 14 agents, 11 workflow scopes. Installs a native binary through a piped shell script; its run-time network behavior was not audited. | [repo](https://github.com/awslabs/aidlc-workflows) |

**The Agent Skills standard (checked 2026-11-21).**
The [specification](https://agentskills.io/specification) is unchanged in substance since 2026-07: `name`, `description` (1,024 characters), and optional `license`, `compatibility`, `metadata` and experimental `allowed-tools`, with a no-consecutive-hyphens rule on `name`.
It states no version number or versioning policy; its validator is [`skills-ref`](https://github.com/agentskills/agentskills).
Secondary sources report that Anthropic gave the standard to the Agentic AI Foundation on 2026-10-22; no primary announcement was found.
Claude Code ignores unknown frontmatter keys, while claude.ai, the API and Anthropic's packaging script reject them, so harness-specific keys break portability one consumer at a time.
Claude Code 2.1.310 does not read `~/.agents/skills` natively: the path appears in its binary only in the Cursor import tool, marked "not yet auto-imported" (checked in the binary, 2026-11-21), so a shared `.agents/skills` tree still needs links or copies into `.claude/skills`.
Which other harnesses read `.agents/skills` comes only from secondary sources, and they disagree for Codex.

> **MCP servers:** to *build* one, defer to the system's `build-mcp-server` /
> `build-mcp-app` skills (official `mcp-server-dev` plugin) and `plugin-dev`'s
> `mcp-integration`. This skill does not reimplement them.

---

## Section G - Local model creation and fine-tuning

Making a model of your own: adapting an open-weight base with LoRA or preference tuning, distilling from a teacher, merging, and getting the result into a local runner.
G.0 is the pipeline for a single Apple silicon machine; the table lists the tools.

| Project | License | Role | What it does | Repo |
|---|---|---|---|---|
| Unsloth | Apache-2.0 + AGPL components | Fine-tuning / local training | Fast local tuning + RL for open models; studio UI. | [repo](https://github.com/unslothai/unsloth) |
| TRL | Apache-2.0 | RLHF / post-training | HF Transformer RL: RLHF, DPO/PPO, post-training loops. | [repo](https://github.com/huggingface/trl) |
| PEFT | Apache-2.0 | Adaptation | Parameter-efficient fine-tuning (LoRA-style). | [repo](https://github.com/huggingface/peft) |
| Axolotl | Apache-2.0 | Training stack | Popular open fine-tuning stack. | [repo](https://github.com/axolotl-ai-cloud/axolotl) |
| mlx-lm | MIT | Fine-tuning and serving on Apple Silicon | Apple's MLX package for running models and for LoRA or full fine-tuning of quantized models on a Mac. The first tool to try for a small helper or decision model on Apple hardware (added 2026-11-27). | [repo](https://github.com/ml-explore/mlx-lm) |
| mlx-tune | Apache-2.0 | Fine-tuning on Apple Silicon | A community package with an Unsloth-style API on MLX; not an Unsloth project. Its last push predates this pass by five months, so check `link-ledger.md` before relying on it (added 2026-11-27). | [repo](https://github.com/ARahim3/mlx-tune) |
| mlx-lm-lora | Apache-2.0 | Preference and RL tuning on Apple Silicon | A community package on MLX: SFT, DPO, CPO, ORPO, GRPO, GSPO, DAPO, PPO and more, with LoRA, DoRA, full and QLoRA training. Its QAT flags were accepted but had no effect per its README (2026-11-29). GRPO is very slow on a Mac (about 0.02 it/s on a 0.6B model, author's figure). (added 2026-11-29) | [repo](https://github.com/Goekdeniz-Guelmez/mlx-lm-lora) |
| mergekit | LGPL-3.0 | Model merging | Merges fine-tuned variants of one base (SLERP, TIES, DARE) on CPU, with no training step. LGPL obligations apply if you ship a modified copy of the tool itself (added 2026-11-29). | [repo](https://github.com/arcee-ai/mergekit) |
| LlamaFactory | Apache-2.0 | Training stack | Web UI and CLI over many fine-tuning methods; runs on Apple's MPS backend with limits and has no native MLX path, per secondary sources (added 2026-11-27). | [repo](https://github.com/hiyouga/LlamaFactory) |
| minimind | Apache-2.0 | Learning: train from scratch | Trains a 64M-parameter model from scratch in about two hours, with fine-tuning and LoRA steps and a GGUF export. It teaches the whole pipeline at toy scale; it does not fine-tune 1B to 9B models, and some of its datasets carry their own licenses (added 2026-11-27). | [repo](https://github.com/jingyaogong/minimind) |

Unsloth also ships Unsloth Studio, a no-code interface for training, running and exporting models, whose interface code is AGPL-3.0. Reports that it trains natively on Apple Silicon came from secondary sources and were not confirmed on a primary page (2026-11-27).
For a decision model specifically, the recipe and the training-free baseline to beat first are in N.3.

### G.0 - Building a local model on one Apple silicon machine (researched 2026-11-29)

The pipeline for a 64 GB Mac, step by step. Each step names the decision that usually goes wrong.

1. **Pick a base that the training tool can load.**
   - The deciding fact is the architecture string in the model's `config.json` (`model_type`), not the model's name or its popularity.
   - mlx-lm trains only architectures with a file in `mlx_lm/models/`. On 2026-11-29 that included `gemma4` and the Nemotron families, but not Inkling's `inkling2_loop`.
   - A base published only in pre-quantized form (NVFP4, MXFP8) cannot be merged back to full precision, so QLoRA on it is the only option, and only if the tool reads that format.
   - Read the license for derivatives: Apache-2.0 is plain; a custom model license (OpenMDW, Gemma terms) needs its text read before sharing a fine-tune.
2. **Pick the method by what the gap is.**
   - SFT with LoRA or QLoRA teaches format and behavior.
   - DPO and ORPO teach preference between two answers, cheaply.
   - GRPO teaches against a verifiable reward, but is slow on a Mac.
   - Distillation on a Mac means SFT on a teacher's outputs; no logit-level distillation tool for MLX was found.
   - mergekit combines variants without training.
   - Training from scratch is toy-scale only: about 41 minutes for a 10M-parameter model and 4.5 days for 162M on an M4 Max (single source).
   - LoRA forgets less of the base than full fine-tuning, and less at lower rank, but it still forgets (Biderman et al., TMLR 2024).
3. **Budget memory.** The only measured figures found for mlx-lm (one post, a 128 GB M5 Max, 2026-07-08) were about 14 GB for an 8B QLoRA, 22 GB for 14B and 34 GB for 24B. No figures were found for mixture-of-experts LoRA on a Mac.
4. **Build the data with its license and loss mask.**
   - Tool-calling sets: xLAM function-calling 60k and APIGen-MT-5k.
   - Coding-agent trajectories: SWE-smith (MIT), Nemotron-SWE (CC BY 4.0, per-row licenses vary).
   - Train on assistant turns only. In TRL, `assistant_only_loss` needs `{% generation %}` markers in the chat template; without them it can error or silently train on every token.
   - Outputs of commercial models may be barred as training data by their providers' terms. Read the official terms before using any.
5. **Export to the runner.**
   - Ollama refuses LoRA adapters: its `server/create.go` raises "LoRA adapters are no longer supported" (checked 2026-11-29).
   - The working route: `mlx_lm.fuse --de-quantize`, then llama.cpp `convert_hf_to_gguf.py`, then `llama-quantize`, then `ollama create` from the GGUF. Ollama does not quantize a GGUF on import.
   - `mlx_lm.fuse --export-gguf` covers only Llama, Mistral and Mixtral.
   - `convert_lora_to_gguf.py` was reported to skip per-expert LoRA weights on a mixture-of-experts model, so prefer merging before conversion.
   - Ollama's newer MLX safetensors import is the alternative; which architectures it accepts was not verified.
6. **Evaluate before and after on the same fixed bars.**
   - Use a held-out split and repeated runs: pass^k, the chance all k tries succeed (tau-bench), exposes inconsistency that a single run hides.
   - Add a regression check on the base model's general tasks, since forgetting is the usual cost.

Sources (accessed 2026-11-29 unless dated): the mlx-lm repository (releases, `LORA.md`, `mlx_lm/models/`); Ollama's `server/create.go` and `docs/import.mdx`; the model cards for Inkling 2 Mini and Nemotron 3.5 Bolt E4B; the mlx-lm-lora README; TRL's SFT docs; arXiv 2405.09673 and 2406.12045.

### G.1 - Weight-space programming: a frontier model edits weights directly (researched 2026-11-22)

"Sparks of Weight-Space Programming" (Takehi, Teoh, Zhang, Khattab, MIT CSAIL; [blog post](https://rikiyat.github.io/blog/weight-space-programming/), 2026-11-02, with [logs and harness](https://github.com/RikiyaT/lm_understand-logs)) gives GPT-6 Astra a Python kernel over a network's raw weights, no GPU and no optimizer, and asks it to read, fix or write networks against a plain-language spec.
It is a blog post with released logs, not a peer-reviewed or arXiv paper, and the authors state "Weight-Space Programming is not a method."

- **The widely shared result** (their experiment 8): on Qwen3.5-0.8B with thinking on, Astra traced looping to one direction written by the MLPs of layers 15 and 19 and subtracted it from 64 output columns in each layer, which is 131,072 weights (0.016%). With 50 forward passes as its budget, MATH-500 went from 7.9% to 48.1%, GSM8K from 13.8% to 67.1% and IFEval from 21.0% to 62.3%.
- **What the number measures.** The base model hit the 32,768-token limit on 93.0% of problems, and 33.1% after the edit. Most of the gain is the model no longer looping until it runs out of tokens, which is a directional-ablation edit of the kind steering work already does, and outside critics said so ([R&D World](https://www.rdworldonline.com/mit-team-says-gpt-6-astra-can-fix-an-ai-model-by-editing-its-weights-critics-say-the-method-was-standard-ml-engineering/)). The authors: "Editing weights could remove an obstacle that hid an ability, but it could not add an ability the model lacked." The same attempt on Gemma 3 270M did not work.
- **The other seven experiments** are on small purpose-built networks: naming the game a PPO policy was trained on, the shape a diffusion model draws, a transformer's training language, fixing a car policy by editing 3.5% of its weights, and writing Breakout, Seaquest, Asterix and 9x9 Go networks from scratch.
- **Replications** appeared within days, including reruns with Claude models in place of Astra ([MatinKhajavi/Weight-Space-Programming](https://github.com/MatinKhajavi/Weight-Space-Programming)) and an open tooling effort ([openwsp/openwsp](https://github.com/openwsp/openwsp)). The edited model is on Hugging Face as `RikiyaT/Qwen3.5-0.8B-weight-space-programming`. GitHub recognizes no license on the authors' logs repo or on the Claude replication (checked 2026-11-22), so read them and do not copy their code; openwsp is MIT.

**Stance:** a research capability, not an adaptation tool. The transferable pattern is narrow and real: when a small local model degenerates (repetition, endless thinking), a frontier model given read access to its weights and a small evaluation budget can find and remove the direction responsible, after cheaper fixes (thinking off, decoding penalties) are ruled out. It does not replace fine-tuning (this section's table) for teaching a model anything new, and a capability score after such an edit is only comparable when the token-limit hit rate is reported beside it.

### G.2 - Inkling: Thinking Machines' open-weight models (researched 2026-11-22)

Thinking Machines Lab releases its models with Apache 2.0 weights plus a separate [acceptable use policy](https://thinkingmachines.ai/model-acceptable-use-policy/), and sells fine-tuning on them through its Tinker service.

| Model | Released | Size | Inputs | Runs locally |
|---|---|---|---|---|
| [Inkling](https://thinkingmachines.ai/model-card/inkling/) | 2026-07-15 | 975B total / 41B active MoE, up to 1M context | text, image, audio | No: data-center class |
| [Inkling 2 Small](https://thinkingmachines.ai/news/inkling-2-small/) | announced 2026-11-05, weights 2026-11-12 | 594B total / 17B active MoE | text, image | No |
| [Inkling 2 Mini](https://thinkingmachines.ai/news/inkling-2-mini/) | 2026-11-20 | 26.4B total / 3.4B active MoE, looped; about 20 GB; up to 1M context | text, image | Yes: a Mac with 32 GB or more, or a DGX Spark |

**Inkling 2 Mini is the local one.** It stores 24 layers and runs the middle 12 three times per token, so it does 48 layer passes and 5.4B weight activations per token from 26.4B stored weights. The weights ship natively in NVFP4 with the last four layers in MXFP8, which avoids a lossy conversion step. The [model card](https://huggingface.co/thinkingmachines/Inkling-2-Mini) lists Ollama ([`inkling-2-mini`](https://ollama.com/library/inkling-2-mini), with an MLX-backed `26b-a5b-nvfp4` tag), llama.cpp and Unsloth GGUFs, vLLM, SGLang, Transformers and Docker Model Runner; it does not list mlx-lm or LM Studio. The card warns that "support for looped models in local runtimes is new, and speed varies by runtime and hardware."

The lab's own numbers lead in 32 of 48 benchmarks against same-class open models and are strongest on coding-agent suites. The lab also says it trails Qwen3.8-27B on multi-turn chat and many-constraint instructions, and that its knowledge is limited by its size. None of this was independently re-run here.

**Stance:** the 3.4B-active looped design makes it the most capable model in this size class to try on a 32 GB or larger Mac for agentic coding, but it does not fit a 16 GB machine. Measure its speed on the runtime you will actually use before committing, because looped-layer support is days old in every local runtime. First-hand runner behavior past 64k tokens is in N.4, and the models to compare it with are in N.2.

---

## Section H - RL / agent optimization / self-improvement

| Project | License | Stack role | Why it matters | Repo |
|---|---|---|---|---|
| Agent Lightning | verify | Agent RL / prompt optimization | Framework-agnostic trainer: RL + auto prompt-opt + SFT; wraps multiple frameworks. | [repo](https://github.com/microsoft/agent-lightning) |
| OpenPipe ART | Apache-2.0 | Agent reinforcement trainer | RL over multi-step agent trajectories with an LLM judge supplying the reward, so a task needs no hand-written reward function. | [repo](https://github.com/OpenPipe/ART) |
| Molt (NVIDIA labs) | Apache-2.0 | Agentic-first RL research framework | Fully async, multi-turn, multimodal RL on Ray + vLLM rollouts + FSDP2, scaling to trillion-param MoE; ~9.2K lines of RL-specific code, meant to be read and forked. **NVIDIA labs - research code, not a supported NeMo product.** | [repo](https://github.com/NVIDIA-NeMo/labs-molt) |
| Letta / Mem0 / MemOS / Cognee / Graphiti | - | Behavioral improvement via memory | The practical path to "agents that get better over time" in most production systems. | see Section C |

**Stance:** treat agent RL as a specialized layer. Do not pick an agent framework
primarily on its RL story unless you have an explicit post-training roadmap. For
most teams, "improvement over time" comes from the memory layer, not RL.

### H.1 - Harness self-improvement (researched 2026-10-19)

A separate lane from RL. The executor model stays frozen while a second model
rewrites the harness around it: prompts, guardrails, memory files, skills, scripts,
subagents and sometimes the harness code itself. Two questions separate the
entrants: what signal decides whether an edit stays, and whether the improvement
machinery can edit itself. Results are each paper's own; GitHub figures are from
the API, checked 2026-10-19.

| Project | License | What it edits | Keep/reject signal | Edits its own improver? | Headline result (self-reported) | Link |
|---|---|---|---|---|---|---|
| Harness² (Google Cloud AI Research) | Apache-2.0 | Allowlisted harness files of an OpenCode or Codex executor, per task (the set differs per executor) | **No labels.** Composers weigh candidate runs against base runs of the same task and may keep the base; an anonymized selector then picks among the finals (k>1) | No. Stage prompts and the decision rule are fixed; a per-domain library of adopted harnesses and lessons grows, and starts empty on every sweep | One step: WorkBuddy-Bench +11.5, JobBench +4.5, LAB +11.8 pp; beats Meta-Harness at k=5. v0.1.0 | [repo](https://github.com/google-research/harness2) |
| Meta-Harness (Stanford) | MIT | Harness code, searched offline | Scores on a search set; the proposer reads every prior candidate's code, traces and scores | No | Gains over hand-built harnesses on TerminalBench-2 and text classification. | [repo](https://github.com/stanford-iris-lab/meta-harness) |
| RRSI (Google Cloud AI Research, UNC, Stanford, WashU) | Apache-2.0 | The whole harness, component by component | Evolve-set scores, regularized: an annealed cap on edits per candidate, a critic that rejects benchmark-specific edits, a pruner for low-value ones | No | Up to +14.1 on the evolve split and +4.7 on five unseen benchmarks, with 30% fewer tokens. | [repo](https://github.com/google-research/rrsi) |
| Darwin Gödel Machine (UBC, Sakana; ICLR 2026) | Apache-2.0 | **Its own agent code**, including the code that does the editing | Benchmark scores over an open-ended archive of variants | Yes | SWE-bench 20% to 50% (secondary source). quiet since 2025-08-13 | [repo](https://github.com/jennyzzt/dgm) |
| Evo² (Google, UIUC) | Paper only | Harness code **and** the evolver model's weights, trained on its own edit trajectories | Task scores | Yes (weights) | SWE-bench Verified 48.3%, Polyglot 82.1% | [arXiv 2610.13025](https://arxiv.org/abs/2610.13025) |
| ModularRSI | Paper only | Five harness modules evolved separately, then integrated | Success or failure on 2,000 tasks kept disjoint from the eval benchmarks | No | Gains on Terminal-Bench 2.0 and SWE-bench Verified (no figures on the abstract) | [arXiv 2609.14857](https://arxiv.org/abs/2609.14857) |
| Recursive Harness Self-Improvement (Sakana, UC Berkeley) | Paper only | A prompt-level specification of the agent loop | Pairwise comparison over its own revision history | No | Low-effort agents beat max-effort ones at up to 60% lower cost, on 30 synthetic tasks | [arXiv 2607.15524](https://arxiv.org/abs/2607.15524) |
| HSI | **No license** | Task harness code, plus the evolver's strategy through a meta-evolver | Environment reward | Yes (strategy) | BabyAI +39.3%, Crafter +33.0%. | [repo](https://github.com/TailinZhou/hsi) |

**Harness² in detail** (read in code at v0.1.0, 2026-10-19; re-read at commit
`6868817`, 2026-12-02, which changed four of the earlier claims).

- **Budget.** Each mode schedules `4k` executor rollouts and `3k` editor sessions:
  - rollouts: k base runs (shared across modes), 2k candidates and k finals;
  - editor sessions: k on procedure, k on domain knowledge and k compositions.
  - Selection runs only at k>1. Reflection runs only when a library is attached.
  - Executor rollouts are recorded at $0.
- **Models.** No model default is hard-coded.
  - The executor model must be set, and the editor defaults to the executor model.
  - Vertex AI is the default backend.
  - The published results used GLM-5 and Gemini 3.5 Flash.
- **Editable files.** Paths are allowlisted per executor, and the two executors differ:
  - OpenCode: system prompt, guardrails, memory, tool guidance, skills, subagents, scripts and a TypeScript plugin;
  - Codex: `AGENTS.md`, skills, subagents, scripts and `.codex/hooks.json`.
- **Edits.** Whole files in a temp copy; files a proposal omits are inherited. Only allowlisted paths are harvested.
- **Validation.** Validators check:
  - the cap on always-on text;
  - frontmatter;
  - that every script compiles;
  - that every referenced script ships.
  An invalid proposal gets one retry, with the errors fed back verbatim, before the current harness is kept.

Five patterns transfer to any self-editing system:

- **Probe against the unmodified harness on the same task,** and treat "keep the
  base" as a first-class verdict. At this commit the composer holds that verdict
  ("KEEPING THE BASE UNCHANGED IS A VALID OUTCOME"). The selector pool holds only
  the finals, "so ... there is no abstention by construction".
- **Anonymize and shuffle candidates** with a seeded order before a model chooses,
  so position and label cannot steer the pick.
- **Keep the score away from the proposers.** The run view a proposer sees has no
  score field, and scoring runs only after selection commits. Benchmark prompts may
  not contain "grader", "rubric" or "score".
- **Gate what enters memory.** A lesson is refused unless cue, lesson and evidence
  are all present, and stored harnesses are scanned for grader markers
  (`pass_rate`, `passed_count`) before they reach any context. The code calls that
  scan "a tripwire ... not the defence itself".
- **Make the composer the last gate.** Its prompt says that "merging an edit does
  not launder it", so every rule that bound the proposers binds the merge.

Cautions for Harness²:

- **Cost has no ceiling yet.** There is no spend cap (issue #4), resumed runs
  undercount spend (#50), and the paper reports compute only as a chart.
- **The executor is not isolated.** Codex runs with
  `--dangerously-bypass-approvals-and-sandbox` and `--dangerously-bypass-hook-trust`,
  network access is unrestricted, and the README leaves egress control to the
  operator. The OpenCode executor has only a path fence. The repo's own
  experiments doc reports that a Codex rollout downloaded its rubric without being
  told to.
- **It is shaped as a benchmark runner.** Your own task stream needs a benchmark
  adapter. It is Linux-only, Vertex AI by default, and supports OpenCode and Codex
  executors only (Claude Code and Pi requested in #64). Issue #80 (the grader
  trusting a task's self-reported pass counts) is still open as of 2026-12-02.
  WorkBuddy's scorer bounds its input to [0,1]; the JobBench and LAB scorers were not
  traced. No independent reproduction existed at check time.

**Stance:** every entrant except Harness² needs a score, so they fit domains that
already have a test suite. Harness² is the one built for open-ended work with no
verifier, at the price of about seven model sessions per task at k=1. All of them
are methods rather than tools: trial one on a fixed task set with a hard spend cap
and a sandboxed executor before trusting a gain it reports about itself.

---

## Section I - Eval, observability & code intelligence

| Project | Role | Repo |
|---|---|---|
| deepeval | LLM eval framework | [repo](https://github.com/confident-ai/deepeval) |
| openai/evals | Eval harness | [repo](https://github.com/openai/evals) |
| Opik (Comet) | LLM tracing/eval/observability | [repo](https://github.com/comet-ml/opik) |
| MLflow | Experiment tracking, registry, GenAI tracing | [repo](https://github.com/mlflow/mlflow) |
| Weights & Biases | Tracking / Weave LLM tracing | [repo](https://github.com/wandb/wandb) |
| Giskard v3 (`giskard-oss`) | Agent evals + red-teaming + test generation: scenario APIs, LLM-as-judge, adversarial scanner. Apache-2.0. **v3 is a rewrite, not a rename** - v2 is unmaintained; pin deliberately. | [repo](https://github.com/Giskard-AI/giskard-oss) |
| agent-flow | Run-level observability: interactive node graph of a Claude Code / Codex run branching into subagents and tool calls, timeline + JSONL replay. Apache-2.0. | [repo](https://github.com/patoles/agent-flow) |

### I.1 - Codebase → queryable knowledge graph (verified 2026-07-27; graphify re-verified 2026-07-28; refreshed 2026-11-28: Serena and GitNexus added, versions from release pages)

The layer that replaces "the agent greps until it finds it" with "the agent queries
a structural index." All the serious entrants share one architecture: **tree-sitter
AST parse → persistent graph of symbols, calls, imports and dependents → served to
the agent over MCP (or as a skill), so retrieval is targeted instead of exhaustive.**

| Project | License | Lang | Index | Interface | Scope beyond code | Notes |
|---|---|---|---|---|---|---|
| [graphify](https://github.com/Graphify-Labs/graphify) | Apache-2.0 | Python | `graphify-out/graph.json` + HTML report | CLI + MCP (extra) + `/graphify` skill | docs, PDFs, SQL schemas, configs, media (**LLM pass**) | Widest scope and easiest install; Leiden community detection gives "what is this subsystem" answers; ranks by most-connected "god nodes", and its query defaults to a 2,000-token budget at depth 2. PyPI `graphifyy` 0.9.29 at review; v0.9.122 released 2026-11-28 (releases page), py>=3.10. 676 open issues; anonymous org. Its installer also edits `CLAUDE.md` and registers PreToolUse hooks - see caveat 6. |
| [colbymchenry/codegraph](https://github.com/colbymchenry/codegraph) | MIT | TypeScript (GitHub's language, 2026-11-28) | SQLite + FTS5 | MCP (default single tool `codegraph_explore`: source plus call paths in one call), 8 agent clients | code only | Auto-syncs on file change. **Releases carry `gh attestation verify` build attestations** (2026-07 onward) - the best supply-chain story here. v1.6.5 on 2026-11-28, releasing every few days. A move of its engine to Rust in v1.5.0 is reported by secondary sources only (verify). |
| [codebase-memory-mcp](https://github.com/DeusData/codebase-memory-mcp) | MIT | C | embedded, static binary | MCP (17 tools by 2026-10) | code only | ~158 languages, LSP type resolution for ~11; v0.12.1 on 2026-10-16 (releases page), with v0.10.0 (2026-08-10) claiming ~99% fewer output tokens on large queries (vendor claim). Only entrant with a public write-up ([arXiv 2603.27277](https://arxiv.org/html/2603.27277v1)), which reports **83% answer quality vs 92% for plain file exploration at ~10x fewer tokens**. |
| [code-review-graph](https://github.com/tirth8205/code-review-graph) | MIT | Python | SQLite | MCP + CLI | code only | Incremental change tracking aimed specifically at review and blast-radius questions. |
| [Serena](https://github.com/oraios/serena) | **GPL-3.0-or-later** (app); MIT (SolidLSP) | Python | none - live language servers | MCP (symbol tools: find symbol, references, rename, replace body) | code only | LSP-backed symbol editing rather than a stored graph. **Relicensed from MIT in v2.0.0 (2026-10-13)**: the application is GPL-3.0-or-later, the SolidLSP component stays MIT, and a combined distribution is GPL as a whole (LICENSE file, read 2026-11-28). A CLA arrived with v2.0.0. |
| [GitNexus](https://github.com/abhigyanpatwari/GitNexus) | **PolyForm Noncommercial 1.0.0** | - | tree-sitter into LadybugDB, Cypher queries | MCP (query, context, impact, trace, detect_changes, rename) + skills + hooks | code only | Results carry ambiguity, freshness and coverage notes, and change-to-impact queries are first-class (README, 2026-11-28). Its `analyze` installs skills, registers Claude Code hooks and writes AGENTS.md and CLAUDE.md unless `--index-only` is passed - see caveat 6. **Noncommercial license (LICENSE file, read 2026-11-28): no use in paid work.** |
| [CodeGraphContext](https://github.com/CodeGraphContext/CodeGraphContext) | MIT | Python | tree-sitter (optional SCIP indexers) into a pluggable graph store: FalkorDB Lite by default, also Kuzu, Neo4j and others | CLI + MCP over one graph | code only (README silent on docs and media) | Indexer and store are separate, so the store is a deployment choice. An opt-in compact output format (`CGC_OUTPUT_FORMAT=gcf`) claims ~62% fewer response tokens (vendor claim); `.cgcignore` scopes the walk. Its `mcp setup` edits IDE settings files (README, 2026-11-28). |
| [repowise](https://github.com/repowise-dev/repowise) | **AGPL-3.0** | Python | - | CLI | code health, docs, git analytics | Analytics rather than a queryable graph. AGPL. |
| [GitVizz](https://github.com/adithya-s-k/GitVizz) | **none** | TS | - | web/CLI | repo visualization | No license file (all rights reserved) and untouched since 2026-02-12. Do not vendor. |
| [Floorplan](https://github.com/haydenschmitty/floorplan) | MIT | JS (Node, zero deps) | `floorplan/graph.json` + self-contained `index.html`, gitignored | Claude Code and Codex skill + plugin; local `serve.mjs` Ask bar | HTTP calls matched to routes across repos; screens; a deterministic health check | **Scripts extract, the model names and groups**: the model writes `architecture.json` and per-file descriptions from script-built worksheets. Refresh keeps a content hash and a signature digest per file, moves descriptions across renames and flags only signature changes for review. The Ask bar runs `claude -p --json-schema` or `codex exec --output-schema` read-only with one answer schema. Read in code 2026-11-01. The map is model-written, so its names and groupings fail Section I.1's reproducibility test, though its edges pass. |

**Shared caveats - apply to the whole category, not one entrant.**

1. **Star counts are not a quality signal here.** Every tool above was created in 2026 and the whole category spiked at once, with multi-thousand-stars-per-day bursts and aggregators reporting materially different totals for the same repo. Rank on license, attestation, benchmark method and issue backlog - never on stars.
2. **Every performance number is first-party.** The 82x, 120x, 99%, 69% and 8x figures come from vendors benchmarking themselves on self-selected repos with differing methods. They are not comparable to each other.
3. **The honest claim is a tradeoff, not a free win.** The one measured result in the category (codebase-memory-mcp's own paper) shows a graph index buying a ~10x token reduction at a ~9-point answer-quality cost. Graphs win decisively on *structural* questions - who calls this, what breaks if I change it, where does this route go - and lose to plain file reading on questions needing the actual prose of the code. A second benchmark ([Agent Retrieval Bench, arXiv 2607.24882](https://arxiv.org/abs/2607.24882), 2026-07-27; single run, no confidence intervals) found a vectorless repo map best under an 8k-token budget, embeddings best on recall, and **reciprocal-rank fusion of the two better than either alone** (MRR 0.2296 to 0.2713). Fusing a structural index with another retriever, rather than choosing one, is the measured pattern.
4. **"Fully local" needs reading twice.** It is true of AST parsing in all of these. It is not true of graphify's doc/PDF/media pass, which calls a model - Gemini when `GEMINI_API_KEY`/`GOOGLE_API_KEY` is present, otherwise the host coding agent itself via parallel `general-purpose` subagents. The second path bills session tokens instead of an API key, so "no API key needed" does not mean "free".
5. **All are pre-1.0** with large open-issue counts. Pin versions.
6. **Check what the installer touches before running it.** These ship as agent integrations, so "install" can mean writing outside the project. graphify's (verified 2026-07-28) writes the skill, injects an always-on block into `CLAUDE.md`, and registers PreToolUse hooks on `Bash|Grep` and `Read|Glob` in `settings.json`, user-global unless `--project` is passed. That is a reasonable design for its purpose and a bad surprise on a curated station; install project-scoped, or vendor the skill and skip the installer.

**The pick.** For giving a coding agent a queryable graph of a whole repo today,
start with **graphify** - it is the only one that also ingests the docs, schemas and
PDFs sitting beside the code, which is usually where the answer actually lives, and
it installs as a skill rather than needing MCP wiring. Choose **codegraph** instead
when supply-chain provenance is the deciding factor (it is the only one shipping
verifiable build attestations), or **codebase-memory-mcp** when the repo is
polyglot beyond graphify's language set (it claims 40; the published dependency
list is ~28 grammars in the core install plus 4 behind extras) or an honest
published benchmark matters
more than breadth. Use **code-review-graph** when the job is specifically
review/blast-radius rather than general navigation. Run any of them alongside plain
Read/Grep, not instead of it - caveat 3 is why.

> **The test that separates these:** a knowledge graph over a corpus - code or prose -
> is only trustworthy if it is deterministic and rebuilds idempotently from source.
> A parse → SQLite+FTS5 → offline query pipeline meets that bar with no API key. If a
> model is needed to *build* the graph, the graph is not reproducible.

---

## Section J - The NVIDIA NeMo stack (researched 2026-07-28)

NVIDIA ships an agent stack at every layer, but it is four products with one prefix
rather than one product. The single most useful thing to hold onto is **where the
free OSS ends and the license begins**, because the boundary does not fall where
the "open source" framing suggests.

| Layer | What it is | License reality |
|---|---|---|
| [NeMo Agent Toolkit](https://github.com/NVIDIA/NeMo-Agent-Toolkit) | Interop + eval + profiling around *your* framework | Apache-2.0, plain `pip install nvidia-nat`. No GPU, no NVIDIA account, no license. |
| [NeMo Guardrails](https://github.com/NVIDIA-NeMo/Guardrails) | Programmable I/O rails for LLM apps | Apache-2.0, v0.23.0. Usable standalone; the only platform piece that is genuinely independent. |
| [NeMo Framework](https://docs.nvidia.com/nemo-framework/user-guide/latest/overview.html) | Self-managed training / post-training / RL | Source Apache-2.0; the **container** ships under the NVIDIA AI Product Agreement. |
| [NeMo Platform (microservices)](https://docs.nvidia.com/nemo/microservices/latest/) | Customizer, Evaluator, Auditor, Data Designer, Safe Synthesizer, Entity/Data Store, Deployment Mgmt, NIM Proxy, Studio | NGC containers under NVIDIA's SLA. **Production requires NVIDIA AI Enterprise.** |
| [NIM](https://developer.nvidia.com/nim) | A model + inference engine in a container, exposed as an OpenAI-compatible endpoint | Free to self-host for dev/test/research/eval under free Developer Program membership. **Production requires NVAIE.** |
| [Blueprints](https://github.com/NVIDIA-AI-Blueprints) | Reference apps: source + Helm chart + sample | Blueprint *source* is Apache-2.0; the NIM containers they pull are not. |
| [Nemotron 3](https://www.nvidia.com/en-us/ai-data-science/foundation-models/nemotron/) | Open-weight model family, Nano / Super / Ultra | Permissive but **not uniform** - see the license split below. |

### J.1 - NeMo Agent Toolkit: what it actually is

Read the name as a trap. It is **not** a competitor to LangGraph or CrewAI, and
adopting it does not mean replatforming. It wraps agents, tools and workflows from a
framework you already use as composable function calls, then adds the things those
frameworks are weakest at: a YAML workflow config, an eval harness, and a profiler
that reports tokens, latency, throughput, bottlenecks and concurrency spikes per
invocation. Shipped plugins cover LangChain/LangGraph, LlamaIndex, CrewAI, Semantic
Kernel, Google ADK, AutoGen and Agno, plus LiteLLM, Bedrock, OCI and OpenTelemetry.
It is an MCP **client and server** (`nat mcp serve`, `nat fastmcp server run`).

**The real caution is naming, not capability.** It has been renamed twice in three
minor versions - `agentiq` → `aiqtoolkit` (v1.1) → `nvidia-nat` with the CLI moving
`aiq` → `nat` (v1.2) - and the transitional package, the `aiq` module, the `aiq`
command and the `aiq_*` aliases are all **now deleted**. Every blog post, tutorial
and Stack Overflow answer written before mid-2025 is dead code against current
releases. Breaking changes also ship in *minor* versions (1.4 moved the function-group
separator `.` → `__`; 1.5 split the meta-package and moved import paths). Pin it.

### J.2 - The layer that answers "CI/CD for agentic state"

This is the part of the stack worth the most attention, and NVIDIA's published
answer is the **[Data Flywheel Blueprint](https://github.com/NVIDIA-AI-Blueprints/data-flywheel)**:
a continuously-running FastAPI orchestrator over NeMo Customizer (LoRA/SFT),
Evaluator (incl. tool-calling accuracy and LLM-as-judge), Data Store and Deployment
Manager. It replays production traffic logs on a schedule, fine-tunes and evaluates
smaller candidate models, and promotes one when it still clears the accuracy, latency
and cost bar. The Agent Toolkit feeds it: emitted traces carry a `workload_id`, and
the `client_id`+`workload_id` pair selects the training data.

NVIDIA's showcase result is a fine-tuned Llama 3.2 1B reaching tool-calling accuracy
near Llama 3.1 70B - a ~70x size reduction. Treat that as a vendor claim on a
favorable task, but treat the *architecture* as the serious contribution: it is a
concrete, deployable shape for the "how do agents stay current as the enterprise
changes" problem, and there is not much else published at this level of detail.
Note the operational seam - config is static during a run, so a change means
stop, edit, redeploy.

### J.3 - NeMo Framework: the monolith is gone

`NVIDIA/NeMo` no longer means what it used to. The repo now redirects to
[NVIDIA-NeMo/Speech](https://github.com/NVIDIA-NeMo/Speech) and has narrowed to
speech/multimodal; the rest was split across ~27 repos in a new `NVIDIA-NeMo` org
(Megatron-Bridge, RL, Automodel, Run, Curator, Evaluator, Export-Deploy, Skills,
Gym, Nemotron), nearly all Apache-2.0. **[NeMo-Aligner is unmaintained](https://github.com/NVIDIA/NeMo-Aligner)**
as of 2025-05-15 and is replaced by [NeMo RL](https://github.com/NVIDIA-NeMo/RL).
NeMo 2.0 also replaced YAML experiment config with Python config plus NeMo-Run
recipes/executors; NVIDIA documents the migration but has not formally declared the
1.0 YAML path deprecated.

Framework vs microservices is a genuine fork, not a packaging choice: the Framework
is code-level control over arbitrary checkpoints, while Customizer is an API over
*NIM-packaged* models, scoped to LoRA/SFT/DPO/GRPO, that redeploys its output as a
NIM. They version independently.

### J.4 - Nemotron 3 and local runnability

| Tier | Size | Local? |
|---|---|---|
| Nano | 30B total / ~3.5B active, hybrid Mamba-2 MoE, 1M context | **Yes** - official [Ollama library entry](https://ollama.com/library/nemotron-3-nano), 24GB at q4_K_M; third-party GGUFs exist. |
| Super | 120B / 12B active (2026-03-11) | Server-class only: vLLM / SGLang / TensorRT-LLM. |
| Ultra | 550B / 55B active (2026-06-04) | Multi-GPU; the 1M-token NVFP4 context needs Blackwell. |

**The license is not uniform across the family.** Nano and Super are published
under the NVIDIA Open Model License; the Ultra announcement states **OpenMDW-1.1**
(Linux Foundation) instead. Both claims come from NVIDIA's own posts and were not
reconciled - check the specific model card before depending on either (verify).
All agentic benchmark figures NVIDIA publishes for these (PinchBench 85.6% Super /
91% Ultra, SWE-bench Verified 65-70.4%) are first-party and self-selected.

**Nemotron 3.5 (added 2026-11-27).** The successor family is covered in N.2: Lightning
(30B total, 3B active) and Bolt `e4b` run locally, and Super (120B, 80-90 GB on Ollama)
still does not fit a 64 GB machine.

### J.5 - VSS: the video-corpus RAG architecture

[VSS 3](https://github.com/NVIDIA-AI-Blueprints/video-search-and-summarization)
went GA 2026-06-25 and open-sourced all its microservices; 3.1.0 is in early access.
The pipeline is three layers: real-time vision (DeepStream + RT-DETR/Sparse4D
detection, Cosmos-Embed1 embeddings, a VLM - Cosmos Reason or Qwen3-VL) → a message
broker (Kafka / Redis Streams / MQTT) → behavior analytics and VLM-verified alerts →
an agent layer exposed over MCP. Audio is not a separate ASR stage in v3; it arrives
via the Nemotron 3 Nano Omni model handling video and audio together.

The retrieval design is the transferable idea. **CA-RAG** stores VLM-generated
captions plus embeddings (Milvus by default) *and* runs an LLM over those captions to
extract entities and relationships into a graph (Neo4j by default, ArangoDB
supported). Flat vector retrieval answers "find the clip"; the caption-derived
knowledge graph is what answers cross-clip and cross-stream questions, and the
"Advanced Retrieval" plan-and-execute mode only runs on a graph backend. That is a
concrete, working answer to what a graph buys you over a video corpus that pure
vector RAG cannot deliver. (Caveat: the CA-RAG database defaults were read from the
current docs but the 3.x top-level architecture page emphasizes Elasticsearch, so
the Milvus/Neo4j defaults may describe the 2.x path carried forward - verify.)

### J.6 - What NVIDIA AI Enterprise actually buys

Worth stating precisely, because it is overstated in both directions. It is **not**
GPU compute and it is **not** required to run CUDA on bare metal. It gates: access to
NIM microservices, 9-month production branches and 3-year LTS branches with
monthly/quarterly CVE patching and API stability, SBOM + VEX records + signed
containers, NVIDIA vGPU for Compute, and SLA-backed support (4-hour initial
response). Licensed per GPU. The free path is real and generous for development -
hosted endpoints on build.nvidia.com plus self-hostable NIM containers under free
Developer Program membership - but NVIDIA defines "production" as anything beyond
development, testing, research and evaluation, which includes serving real end users.
NVIDIA also publishes [Enterprise Reference Architectures](https://docs.nvidia.com/enterprise-reference-architectures/index.html)
(32-256 GPU AI factories, plus an AI-Q Research Agent RA and a Secure Agent Workspace
reference design) if a hardware-through-observability blueprint is what is wanted.

### J.7 - Which agent framework to bring (researched 2026-07-29)

The Agent Toolkit is framework-agnostic on paper and all eight supported frameworks
(ADK, Agno, AutoGen, CrewAI, LangChain/LangGraph, LlamaIndex, Semantic Kernel,
Strands) get full tool calling and profiling. Support is **not** evenly deep, though,
and the [framework matrix](https://docs.nvidia.com/nemo/agent-toolkit/latest/components/integrations/frameworks.html)
is the tell:

| Dimension | Coverage |
|---|---|
| Tool calling, profiling | All 8 frameworks |
| Embedder providers | LangChain and LlamaIndex only |
| **Retriever providers** (NeMo Retriever, Milvus) | **LangChain only** |
| Extra LLM providers | LangChain adds Hugging Face; Semantic Kernel is OpenAI-only; Agno marked limited |

Three more signals point the same way. `nvidia-nat-langchain` is a single
distribution covering *both* LangChain and LangGraph, and it is what the
getting-started example installs, while the other frameworks get one extra each and
`crewai`/`adk` carry documented dependency conflicts with `openpipe-art`. Examples
skew to LangChain/LangGraph (3, including a dedicated `langgraph_wrapper` path and a
["Running Existing LangGraph Agents"](https://docs.nvidia.com/nemo/agent-toolkit/latest/run-workflows/existing-agents/langgraph.html)
doc page with no equivalent for the others), and CrewAI ships a plugin with zero
examples. And **LangGraph is the de facto orchestration layer across the blueprint
catalog** - aiq, vulnerability-analysis, ai-virtual-assistant, biomedical-aiq and
retail-shopping-assistant. No blueprint surfaced that is built on CrewAI, Semantic
Kernel, ADK or Agno.

**deepagents specifically sits inside a formal NVIDIA/LangChain partnership**, which
is the part not visible from NVIDIA's docs alone. The
[`langchain-ai/langchain-nvidia`](https://github.com/langchain-ai/langchain-nvidia)
monorepo, developed with NVIDIA, ships `langchain-nvidia-ai-endpoints` (`ChatNVIDIA`,
`NVIDIAEmbeddings`, `NVIDIARerank`), `langchain-nvidia-trt`,
`langchain-nvidia-langgraph` (NVIDIA-optimized execution applied at LangGraph compile
time - parallel independent nodes, speculative execution of both conditional
branches, no change to node logic) and `langchain-nvidia-openshell`, which wires
NVIDIA OpenShell sandboxes to Deep Agents specifically. LangChain joined the Nemotron
Coalition, a joint [enterprise platform announcement](https://www.langchain.com/blog/nvidia-enterprise)
landed around 2026-03, a **NemoClaw** blueprint (Deep Agents Code + Nemotron 3 Ultra
+ OpenShell) was announced 2026-07-08, and deepagents 0.7.0 shipped a built-in
Nemotron 3 Ultra harness profile with NIM attribution. The headline cost figure from
that partnership (0.86 aggregate at $4.48 vs $43.48 for the next closest model) is
announcement-grade and has no verified primary artifact.

**How AI-Q actually composes the two**, which is the reference pattern worth copying:
deepagents owns the inner loop (`create_deep_agent` coordinates subagents itself) and
the Agent Toolkit wraps it as a component of type `deep_research_agent`. NVIDIA
describes its own agents as toolkit-independent with "registration being a thin layer
in `register.py`". The toolkit supplies config-driven composition, MCP wiring, eval,
profiling and tracing; deepagents supplies planning, subagents and context. Models
reach it through the toolkit's `nim` provider resolving via `nvidia_nat_langchain` to
`ChatNVIDIA`, so `langchain-nvidia-ai-endpoints` arrives transitively rather than as a
direct dependency. AI-Q also adds its own middleware (`EmptyContentFix`,
`ToolNameSanitization`, `ModelRetry`) around the run, and post-processes the report
deterministically to verify every citation against sources actually retrieved.

**The pin asymmetry is a live hazard.** AI-Q pins the toolkit exactly
(`nvidia-nat*==1.8.0`) but deepagents as an open floor (`deepagents>=0.6.5`), and
deepagents ships breaking changes at minor versions. A fresh install today resolves
0.7.0, which is not the line AI-Q was built against. Pin deepagents yourself.

**Counterweight, stated plainly:** the Agent Toolkit's own docs never mention Deep
Agents. Support is expressed through the LangGraph/LangChain plugin surface and the
blueprints, and every deepagents-specific package lives in LangChain's org, not
NVIDIA's. So the honest claim is not "NVIDIA supports deepagents first-class"; it is
that LangGraph is NVIDIA's house orchestration layer, deepagents is a harness on top
of it with a partnership behind it, and the coupling is maintained from the LangChain
side. No public source ranks integration effort across frameworks, so "easiest to
integrate" is not a falsifiable claim - it is a reasonable read of where the
investment has gone.

### J.8 - The layer below NeMo: RAPIDS and Morpheus (first-hand, 2026-08)

NeMo is the agent and model half. Where the workload starts as data rather than as a
prompt, two more pieces carry it, and they are the ones an agent stack quietly depends
on when the input is large and tabular.

**RAPIDS** ([`cuML`](https://github.com/NVIDIA/cuml), plus `cuDF` and `cuVS`) is the GPU dataframe and classical-ML layer. It is
what makes "clean and score sixteen million rows before the LLM sees anything" a
half-minute operation rather than an overnight one. `cuML` covers the usual classical
models but **has no IsolationForest**, so unsupervised anomaly work uses
NearestNeighbors distance, DBSCAN or HDBSCAN instead.

[**Morpheus**](https://github.com/nv-morpheus/Morpheus) is NVIDIA's GPU streaming framework for cybersecurity pipelines. The
critical thing to hold, because the naming implies otherwise: **it supplies the
framework, not a model that fits your data.** Its bundled models are each narrow -
ABP is supervised XGBoost over GPU telemetry for crypto-mining, DFP is a per-entity
autoencoder requiring roughly 300+ records per entity - and there is no generic
unsupervised tabular anomaly stage. The documented and intended path is a custom
`SinglePortStage` wrapping your own model, which works cleanly. Treat Morpheus as
pipeline plumbing with GPU-native stages, not as a detection product.

**Both version as CalVer `YY.MM`, not semver.** `25.02` is February 2025. The version
string states its own age, and components across the stack must be pinned to the same
`YY.MM`, because a mismatched pair is a conflict rather than an upgrade. This is also
why installer choice matters: `pip` installing a CUDA-suffixed wheel into a container
built around a pinned RAPIDS will pull its own `cudf` and overwrite the one the
framework depends on. Use the conda channel pinned to the matching version.

The operational specifics for all of the above - including the silent multi-message
parquet corruption in Morpheus's file sink, the one-shot pipeline constraint, the
numba driver-binding requirement, and NIM's readiness-versus-liveness gap - are in
`field-notes.md` rather than here, because they are dated observations rather than
architecture.

**Stance.** Take the Agent Toolkit and Guardrails on their merits - both are
Apache-2.0, both work against non-NVIDIA providers, and the profiler has no real
OSS equivalent. Treat the blueprints as readable reference architectures and
starting points, which is what NVIDIA intends (AI-Q composes with the RAG blueprint;
the biomedical agent is a documented fork of AI-Q). Go into NeMo Platform, NIM
self-hosting and the Data Flywheel with the NVAIE production license priced in from
the start, not discovered at deployment.

---

## Section K - Agent governance, identity and execution control (researched 2026-09-02)

The lane that answers **"what stops the agent, and who says so"** - distinct from
Section I (which measures what an agent did) and from the prompt-level guardrails in
`NeMo-Guardrails` (which shape what it says). Everything here constrains what an agent
is permitted to *do*, in code, before intent reaches the wire.

All star counts, licenses and push dates in this section come from the GitHub API on
2026-09-02, not from search summaries or README claims.

### K.1 - The organizing principle

**Deterministic interception, not prompt restraint.** The governing check runs in
application code between the model's decision and the tool's execution, so a denied
action is structurally impossible rather than discouraged. Every serious entrant in
this lane agrees on that much; they differ on **where** the interception point sits,
and that difference is the whole design space:

| Enforcement point | What it catches | What it misses |
|---|---|---|
| **In-process hook** (AGT, a harness's PreToolUse hooks) | any tool call routed through the hook | any code path that does not call the hook - a subprocess, a library issuing its own syscalls, a harness that forgets to wire it; and the hook itself, which fails open when it crashes or when its pattern silently matches nothing (principle 18 in `engineering-principles.md`) |
| **Process-separated gateway** (a proxy or sidecar every call must transit) | everything on the wire, whatever the caller | anything that never goes on the wire - local file writes, local exec |
| **OS sandbox** (Seatbelt, Landlock, gVisor, containers) | whatever its profile covers: syscalls, filesystem, network | policy that depends on *semantics* - "this specific customer's record" is not a syscall distinction; and whatever the vendor's profile leaves out - Codex's sandbox modes gate writes but not reads, and Claude Code's sandbox covers shell commands while file tools fall under deny rules (B.2) |

The practical reading: these compose, and any single one of them alone has a named
hole. A hook layer is the cheapest and the leakiest; the sandbox is the only one that
holds against code you did not route.

### K.2 - The standards layer

**OWASP Top 10 for Agentic Applications 2026**, published 2025-12-09 by the GenAI
Security Project's Agentic Security Initiative
([announcement](https://genai.owasp.org/2025/12/09/owasp-top-10-for-agentic-applications-the-benchmark-for-agentic-security-in-the-age-of-autonomous-ai/)):
ASI01 Agent Goal Hijack · ASI02 Tool Misuse · ASI03 Identity & Privilege Abuse ·
ASI04 Agentic Supply Chain Vulnerabilities · ASI05 Unexpected Code Execution ·
ASI06 Memory & Context Poisoning · ASI07 Insecure Inter-Agent Communication ·
ASI08 Cascading Failures · ASI09 Human-Agent Trust Exploitation · ASI10 Rogue Agents.

**Cite it by that name.** There is no OWASP artifact called "the OWASP Agentic Top 10";
that is a colloquial contraction, and a tool using it in its own documentation is a
small signal about how carefully it read the source. Three neighboring OWASP artifacts
are separate documents and are routinely conflated with it and with each other:
*Agentic AI Threats and Mitigations* (a taxonomy, 1.1), *Securing Agentic Applications
Guide* (1.0), and the *OWASP Top 10 for LLM Applications 2026*.

Not verified: a version number or explicit ratification label for the Top 10 - the PDF
itself was not read, only the announcement and resource pages.

**Identity** is converging on SPIFFE/SPIRE workload identity plus the IETF **WIMSE**
work (a WIT-SVID sub-profile for agent identity), with **MCP's OAuth 2.1 + RFC 9728**
profile carrying the delegation half - who the agent is acting *for*. Agent-specific
SPIRE deployment is emerging, not proven in production. This rests on thinner sourcing
than the rest of the section: treat the WIMSE detail as a lead to verify, not a fact.

**Authorization** is being answered with existing policy engines rather than new ones -
OPA/Rego and **Cedar** both appear as agent tool-call authorizers, and AWS has published
a Cedar pattern for least-privilege in multi-agent chains. The notable point for anyone
building here: nothing agent-native has displaced the general-purpose policy engines,
so the reusable skill is Rego or Cedar, not a vendor's agent DSL.

**Protocol governance** now sits in one foundation. The Agentic AI Foundation (a Linux
Foundation directed fund, founded 2025-12-09) hosts MCP, AGENTS.md and goose, and on
2026-10-22 it added Agent Skills, Open Responses, OpenEnv and OpenSandbox (Linux
Foundation release, checked 2026-10-29). MCP's 2026-07-28 specification deprecates Dynamic Client
Registration, Roots, Sampling, Logging and the legacy SSE transport, so servers and
clients built on those features need a migration plan (checked 2026-10-29).

### K.3 - The tools

| Project | License | Enforcement point | What it does | Cautions |
|---|---|---|---|---|
| [agent-governance-toolkit](https://github.com/microsoft/agent-governance-toolkit) | MIT | In-process interception, multi-language | Microsoft's runtime policy layer: intercepts every tool call, message send and delegation before it reaches the wire, evaluating YAML, OPA/Rego or Cedar policy. Python core plus TS/.NET/Rust/Go SDKs, AKS sidecar deployment, six architecture specs covering identity, coordination, execution control, SRE, an MCP security gateway and audit. 6, pushed 2026-09-02. | **Public preview, not GA.** Conformance-test count and OWASP coverage are both self-reported, and it names the OWASP list wrongly. In-process interception governs only paths that call the hook. |
| [abide](https://github.com/coldteadotai/abide) | MIT | Post-edit hook, semantic (Jev) | Checks each Claude Code, Codex or OpenCode edit against rules the agent compiles from AGENTS.md or CLAUDE.md into `.abide/rubric.json`, one Jev probability per rule; 0.8 or above tells the agent to repair, and a Stop hook re-checks the turn. pushed 2026-09-25 (GitHub API, checked 2026-09-25). | Runs after the edit lands and fails open. Sends the user's prompt despite the README; a repo `.env` can redirect the API endpoint; `.abide/` itself is unchecked; vendor-measured edit precision 26%. A model verdict rather than a control, so anything a script can decide stays with a script. |
| [OpenSandbox](https://github.com/opensandbox-group/OpenSandbox) | Apache-2.0 | OS/container isolation | Sandbox runtime for agent workloads, split into a Python/FastAPI control plane (lifecycle) and a Go `execd` daemon (command and file ops inside the sandbox), with session-ID reattachment for stateless workers. Docker local, Kubernetes distributed; `osb` CLI and MCP server; worked examples run Claude Code, Codex CLI, Gemini CLI, OpenCode and others inside it. Cosign-signed releases with provenance; PEP-style OSEP proposal process. 14, Go, pushed 2026-09-02. | Organizational backing behind "opensandbox-group" not established - verify governance before a production dependency. |
| [Shepherd](https://github.com/shepherd-agents/shepherd) | MIT | Syscall (Seatbelt/Landlock) + reversible trace | Makes a run a git-like reversible trace - fork, replay, revert - with syscall-level permissions and outputs held as reviewable proposals. See Section B. | Self-declared alpha; macOS/Linux only. |
| [NVIDIA/OpenShell](https://github.com/ai-openshell/openshell) | see repo | Sandboxed shell for agents | Sandbox execution wired to Deep Agents via `langchain-nvidia-openshell`. | Not re-verified this pass. |
| [Omnigent](https://github.com/omnigent-ai/omnigent) | Apache-2.0 | Meta-harness + OS sandbox | Adds bubblewrap/seatbelt sandboxing and stacked cost/access policies above interchangeable harnesses. See Section B. | Self-described alpha. |
| [NeMo-Guardrails](https://github.com/NVIDIA-NeMo/Guardrails) | Apache-2.0 | Conversational I/O rails | Topic boundaries, safety checks and dialogue policy as config. Complementary to this lane, not a substitute - it governs what an agent *says*, not what it *does*. | The one NeMo piece free of NVIDIA licensing. |

### K.4 - Stance

**Compose the layers; do not pick one.** For a workstation running local coding agents, the
practical stack is an in-process hook layer for semantic policy (the things only you can
express, like "never write this path"), an OS sandbox underneath it for everything the
hook cannot see, and an audit trail that survives both. The gap most setups have is the
middle one, because the hook layer is easy and feels sufficient until something spawns a
subprocess.

**Cost governance is unsolved in this lane and belongs in it.** The meta-harness tier
(Section B) treats governance as sandboxing plus tool allowlists and stops there; the
adoption leader auto-retries premium agents with no spend ceiling at all. A budget
ceiling is a governance control, not an accounting nicety, and no entrant here ships one.

---

## Section L - Media production: local speech and podcast pipelines (researched 2026-09-18)

The "documents to two-host audio" system is four stages: ingest, ground, write,
render. Every published reference architecture has the same shape; they differ in
who writes the dialogue and what renders it.

| Reference | Write stage | Render stage | What transfers | Link |
|---|---|---|---|---|
| NotebookLM Audio Overviews (Google) | undocumented | one audio model, up to 2 min multi-speaker per pass, disfluencies trained in | the render target: dialogue as one pass, not stitched turns | [DeepMind 2024-10-30](https://deepmind.google/blog/pushing-the-frontiers-of-audio-generation/) |
| NVIDIA pdf-to-podcast | outline, then segments, then transcript per segment in parallel, then stitch | ElevenLabs | the outline-first decomposition; monologue and dialogue as separate workflows | [repo](https://github.com/NVIDIA-AI-Blueprints/pdf-to-podcast) |
| PodAgent (ACL 2025) | Host, Guest and Writer agents interact, then a script is derived | CosyVoice with per-line style instructions | profiled hosts interacting beats one model writing the dialogue straight (measured) | [paper](https://aclanthology.org/2025.findings-acl.1226/) |
| MOSS-TTSD (2026-03) | n/a | one model, 1 to 5 speakers, 60 min single pass, cloning | the three dialogue-TTS failure modes: turn-taking, cross-turn consistency, long-form stability | [repo](https://github.com/OpenMOSS/MOSS-TTSD) |
| Open Notebook / podcast-creator | LangGraph nodes: `generate_outline` then `generate_transcript`, both written to disk as JSON before any audio | per-speaker TTS clips in batches of 5, then concatenated | the episode-profile versus speaker-profile split, and the outline as an inspectable artifact | [repo](https://github.com/lfnovo/podcast-creator) |
| Podcastfy | one LLM pass per content chunk, prior transcript resent as context | provider TTS per turn, pydub concatenation with no gap inserted | length controlled by chunk count rather than word count; named sections as one config line | [repo](https://github.com/souzatharsis/podcastfy) |

### What the published pipelines teach (verified 2026-09-18)

**Outline first, then prose.** Every system that measured itself against a single
pass writes an outline as a separate step. PodAgent's Host-agent produces guest
profiles plus an interview outline of five sub-questions, and the Guest-agents
answer that same outline in parallel rather than taking turns, so turn order is
decided at the later Writer pass instead of during generation ([arXiv
2503.00455](https://arxiv.org/abs/2503.00455), 2025-03-01). podcast-creator runs
`generate_outline` and `generate_transcript` as distinct LangGraph nodes and writes
`outline.json` before the script exists ([repo](https://github.com/lfnovo/podcast-creator),
read 2026-09-18).

**The writer pass is one instruction.** PodAgent's Writer-agent compiles the
parallel answers into one script, "eliminating redundancy while preserving the
distinct viewpoints". That instruction is what separates the pipeline that won
from the single-pass GPT-4 baseline it beat on information density (+0.558 to
+0.707) and on LLM-judge overall score (+1.4 to +1.75) ([arXiv 2503.00455](https://arxiv.org/abs/2503.00455)).

**Models ignore word counts, so control the number of passes.** Podcastfy had a
`word_count` field and removed it in v0.3.6 (2024-11-13) when chunked longform
landed; length is now `max_num_chunks` (default 7) and `min_chunk_size` (default
600 characters) ([usage docs](https://github.com/souzatharsis/podcastfy/blob/main/usage/how-to.md),
read 2026-09-18). NotebookLM ships Shorter / Default / Longer presets and publishes
no duration behind them ([help page](https://support.google.com/notebooklm/answer/16212820),
read 2026-09-18). Open Notebook uses `num_segments` (default 5, range 3-20) plus a
target length stated in prose. No shipped system accepts a target duration.

**Named sections are the cheapest structural lever.** Podcastfy's
`dialogue_structure` is a list of section names the model must follow, defaulting
to `["Introduction","Main Content Summary","Conclusion"]`. Replacing that one line
with `["Opening Statements","Rebuttals","Closing Remarks"]` converts the episode
into a debate, and the project ships exactly that as a worked config
([conversation_custom.md](https://github.com/souzatharsis/podcastfy/blob/main/usage/conversation_custom.md),
read 2026-09-18).

**Under-specify the personas.** NotebookLM's hosts carry no names and no heavy
character description, and are instructed not to say their names; disagreement is
tuned in deliberately, because two hosts who always agree are not interesting to
listen to ([Latent Space interview with the NotebookLM team](https://www.latent.space/p/notebooklm),
2024-10-25).

**Disfluency belongs to the render stage.** A banter pass over a sterile script is
a documented stage in NotebookLM, but the micro-interjections, overlaps and pauses
themselves are not in the transcript: they come from the audio model, which
generates up to two minutes of multi-speaker dialogue per pass with overlapping
speech and trained-in disfluencies ([Latent Space](https://www.latent.space/p/notebooklm),
2024-10-25; [DeepMind](https://deepmind.google/blog/pushing-the-frontiers-of-audio-generation/),
2024-10-30). A per-turn render with a constant gap cannot reproduce them, so
writing stage directions into a stitched script is the wrong layer.

**Script quality is measurable without a reference text.** PodAgent's automatic
metrics need no gold script: Distinct-N normalized over a 100-token sliding window,
MATTR (mean type-token ratio over a sliding window), Semantic-Div (cosine distance
between BERT embeddings of segments) and information density as Shannon entropy.
Its LLM-judge rubric scores coherence, engagingness, diversity, informativeness and
speaker-diversity on a -3 to +3 comparative scale ([arXiv 2503.00455](https://arxiv.org/abs/2503.00455)).
These run over any script file, which is what makes a slop gate falsifiable rather
than a matter of taste.

**Two profiles, not one config blob.** Open Notebook separates an episode profile
(speaker-config reference, outline model, transcript model, default briefing,
`num_segments`, language) from a speaker profile (`tts_provider`, `tts_model`, and
per speaker a name, `voice_id`, backstory and personality). Unset per-speaker
fields fall back to the profile level, with one exception: a per-speaker
`tts_config` **replaces** the profile-level config entirely rather than merging
([podcast-creator README](https://github.com/lfnovo/podcast-creator), read
2026-09-18). A cascade where one key replaces while its siblings merge is a trap
worth designing out of a new config surface.

**Ingestion in the shipped systems.** Open Notebook delegates extraction to
content-core, with Docling as the default engine and a lightweight path of pypdf
for PDFs and trafilatura for web pages; image types route through Docling OCR,
which is significantly slower and needs an extra ([content support](https://www.open-notebook.ai/features/content-support)
and [issue 1104](https://github.com/lfnovo/open-notebook/issues/1104), read
2026-09-18).

**Podcastfy's failure modes are the ones to design against.** Longform resends the
whole prior transcript with every chunk, so token cost grows quadratically with
episode length. Transcripts above 4096 characters fail against OpenAI TTS; the
issue is open and the proposed fix is chunk-then-stitch before synthesis
([issue 19](https://github.com/souzatharsis/podcastfy/issues/19), read 2026-09-18).
Speaker tags are recovered from free text by regex, and a malformed tag silently
drops the turn instead of raising. The quadratic-token and silent-drop points come
from a third-party audit of version 0.4.1 rather than from upstream, so treat them
as reported rather than confirmed.

**Stance.** No agent framework is warranted for the write stage. Two persona
contexts alternating turns over one loaded model, with a reusable prompt cache, is
a few dozen lines on mlx-lm or any chat API; CrewAI-class orchestration adds a
dependency and an LLM abstraction that does not speak local runtimes natively, for
a loop that has no branching. Ground by context-stuffing until the corpus outgrows
the window (262K on Gemma 4 and Qwen3.8), then add sqlite-vec or LanceDB, both
Apache-2.0. Avoid mlx-embeddings (GPLv3 per PyPI 0.1.0, 2026-03-24) and pymupdf4llm
(AGPL) in a repo that may go public.

| Layer | Pick on Apple Silicon | License | Verified |
|---|---|---|---|
| Ingest | Docling for layout, pypdf when text is enough, trafilatura for HTML | MIT, BSD-3, Apache-2.0 | 2026-09-18 |
| Write | [mlx-lm](https://github.com/ml-explore/mlx-lm) v0.31.3 (2026-04-22), documented reusable prompt cache for multi-turn; 4-bit Qwen3.8-27B loads text-only under stock mlx-lm, Gemma 4 31B mlx-community repos are mlx-vlm conversions | MIT | 2026-09-18 |
| Render | [mlx-audio](https://github.com/Neywa-Labs/mlx-audio) v0.5.4 (2026-09-14); Kokoro for speed, MOSS-TTSD for Apache-licensed multi-speaker with cloning, Higgs for quality under a non-Apache weight license | MIT runtime, see catalog for weights | 2026-09-18 |
| Whole app | none runs on MLX; Open Notebook (MIT) and SurfSense (custom license) are Docker web apps around Ollama and replace a pipeline rather than extend one | | 2026-09-18 |

Measured on mlx-audio on 2026-09-18 (Apple Silicon, 64GB, one two-host script):
Higgs Audio v2 3B q8 renders at RTF 0.35 warm, Kokoro 82M at RTF 0.066 on the same
input, so Kokoro is roughly five times faster. The MLX buffer cache is uncapped by
default and reached 50GB of resident memory on that 3B model during a single
render; `mx.set_cache_limit` bounds it and should be set before any long render on
a shared-memory machine. Details in [`field-notes.md`](field-notes.md).

Ollama v0.19 (2026-03-30) moved Apple Silicon inference to an MLX backend for
safetensors models, so the old speed argument for choosing Ollama over mlx-lm is
gone; the remaining difference is a server versus a library. No published benchmark
ranks open models on two-host dialogue writing; EQ-Bench's creative and longform
boards are the nearest proxy and are judge-scored.

### L.1 - On-device dictation and spoken replies on a 16 GB Mac (researched 2026-11-05)

For live dictation and reading short replies aloud on Apple Silicon, mlx-audio
0.5.4 runs both directions from one install, and the picks are Parakeet TDT 0.6B v2
for speech-to-text and Kokoro-82M for text-to-speech. Memory decides the pick rather
than accuracy, because the leading open models are within about two points of word
error rate of each other while their resident size varies several-fold.

| Speech-to-text | English WER, Open ASR Leaderboard | MLX repo and download | License |
|---|---|---|---|
| **Parakeet TDT 0.6B v2** (English only) - the pick | about 6.0 | [mlx-community/parakeet-tdt-0.6b-v2](https://huggingface.co/mlx-community/parakeet-tdt-0.6b-v2), 2.47 GB F32 | CC-BY-4.0 |
| Parakeet TDT 0.6B v3 (25 languages) | about 6.3 | [mlx-community/parakeet-tdt-0.6b-v3](https://huggingface.co/mlx-community/parakeet-tdt-0.6b-v3), 2.51 GB F32 | CC-BY-4.0 |
| Qwen3-ASR 1.7B / 0.6B | about 5.4 for 1.7B; 0.6B not published on the board | [collection](https://huggingface.co/collections/mlx-community/qwen3-asr): 0.6B 4-bit 713 MB, 8-bit 1.01 GB; 1.7B 4-bit 1.61 GB | Apache-2.0 |
| Whisper large-v3-turbo | about 7.6 | [mlx-community/whisper-large-v3-turbo-q4](https://huggingface.co/mlx-community/whisper-large-v3-turbo-q4), 464 MB | not stated on the MLX card; MIT on the upstream `openai/whisper-large-v3-turbo` card |
| Apple SpeechTranscriber (macOS 26) | vendor-reported only | a system framework API, not mlx-audio; per Argmax, it adds no model memory to the calling process | Apple platform |

| Text-to-speech | Standing | MLX repo and download | License |
|---|---|---|---|
| **Kokoro-82M** - the pick | 10th on Artificial Analysis's open-weights board (Elo 1061) and level with the far larger Chatterbox on TTS Arena; both from search summaries, 2026-11-05 | [mlx-community/Kokoro-82M-bf16](https://huggingface.co/mlx-community/Kokoro-82M-bf16), 389 MB; 54 voices, each name starting with a letter for its accent | Apache-2.0 |
| Pocket TTS (100M) | streams, about 200 ms to first audio on an M4 (one source) | [mlx-community/pocket-tts](https://huggingface.co/mlx-community/pocket-tts), 240 MB; 8-bit 140 MB | weights CC-BY-4.0 (the MLX card and its base, `kyutai/pocket-tts`); code MIT (`kyutai-labs/pocket-tts`) |
| Soprano 1.1 (80M) | streams; about 700 MB peak RAM on a Ryzen CPU benchmark (one source) | [mlx-community/Soprano-1.1-80M-bf16](https://huggingface.co/mlx-community/Soprano-1.1-80M-bf16), 284 MB | not stated on the MLX card |
| Chatterbox Turbo, Qwen3-TTS, Spark-TTS | too slow or too large for a 16 GB machine's background use, or a non-commercial weight license (Spark-TTS) | | |

Two widely used runtimes outside MLX come up for the same job, and both run on the
Mac's CPU rather than its GPU (READMEs read 2026-11-07).
[SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) is the standard
fast Whisper on Linux and Windows, but its GPU path is CUDA only.
[thewh1teagle/kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) runs the same
Kokoro-82M through ONNX Runtime with no PyTorch or MLX, about 80 MB quantized.
Choose it over the MLX build when the install has to stay small or also run on Linux
and Windows; on Apple Silicon alone the MLX builds above keep the GPU.

Measured with mlx-audio 0.5.4 on an M1 with 16 GB (field notes dated 2026-11-06 in
[`field-notes.md`](field-notes.md)): Parakeet v2 loads in 3.2 s and transcribes
8.2 s of speech in 0.2 to 0.5 s, peaking at 1.7 to 1.9 GB resident across two runs
(1.65 GB for a local bfloat16 cast, same transcript); Kokoro speaks the same
sentence in 6.3 s with the load, peaking at 450 MB. Because the load dominates, a
dictation tool that releases the model after every call should start loading it
while the user is still speaking. The published real-time factors are GPU-server
or M3/M4 figures and do not transfer to an M1.

The word error rates in the speech-to-text table come from secondary snapshots of the
[Open ASR Leaderboard](https://huggingface.co/spaces/hf-audio/open_asr_leaderboard),
dated 2026-05-22 and 2026-10-09, and from the table in arXiv 2510.06961 (v3's figure),
all read 2026-11-05 through search summaries rather than the live page. The download
sizes and licenses come from the Hugging Face API and GitHub (2026-11-05 and -06). Each of Apple's
SpeechTranscriber speed and accuracy claims comes from one vendor or press
source ([Argmax](https://www.argmaxinc.com/blog/apple-and-argmax),
[MacStories](https://www.macstories.net/stories/hands-on-how-apples-new-speech-apis-outpace-whisper-for-lightning-fast-transcription/)).

### L.2 - Small speech and omni models served through Ollama (researched 2026-11-27)

Read from each Ollama page on 2026-11-27; none was run in this pass.

| Model | What it does | Size | License | Open questions |
|---|---|---|---|---|
| [Phonon](https://ollama.com/library/phonon) (Gradium, open weights 2026-10-20; [vendor page](https://gradium.ai/phonon), [code](https://github.com/gradium-ai/xn-ptts)) | Text to speech at 24 kHz mono, on Apple Silicon with Ollama 0.40.9 or later | 104 MB for the English 31M tag; 123-148 MB for the others | Apache 2.0 for the English 31M model; CC BY-NC 4.0 for every 40M tag | The Ollama page documents one voice, named `default`, and no voice cloning, and it points to a speech guide without showing the audio endpoint. The vendor's preference claims over Kokoro are its own. |
| [LFM3-Omni](https://ollama.com/library/lfm3-omni) (Liquid AI, announced 2026-10-27) | One 2.17B model taking text, image, video and 16 kHz audio, replying in text, 24 kHz speech or both; no thinking mode | 2.0-2.4 GB | LFM Open License v1.0, free under $10M annual revenue | The page gives its context as 32K in the readme and 125K in the listing, and shows no audio example for the API. |
| [d1-omni](https://ollama.com/library/d1-omni) (Liquid AI) | A decision model that accepts a short speech clip (N.3); it produces no speech | 850 MB | LFM Open License v1.0 | Speech input is English only, up to 30 seconds. |

**Stance.** For English narration where an Apache license matters, Phonon's 31M tag is the smallest thing to try, and one documented voice makes it a poor fit for a two-host podcast until more voices are confirmed. LFM3-Omni is the candidate for a single-model voice assistant; measure its real context and its speech endpoint before designing around it. The comparisons in the tables above still decide a production pipeline.

---

## Section M - Knowledge graphs and markdown knowledge bases as agent grounding (researched 2026-10-29)

A knowledge base an agent reads is a context engine: it decides what the model sees before it reasons.
Three choices shape such a knowledge base: what kind of graph (if any) to build, where to store it, and how to keep the markdown underneath it healthy.
Repo facts (stars, license, last push, archived state) are stored in `github.tsv` and shown in `link-ledger.md` with their API check date.

### M.1 - The first decision: link graph, extracted graph, or no graph

| Approach | What builds it | Cost to build and update | Wins on | Loses on |
|---|---|---|---|---|
| **Deterministic link graph** | a parser over links, embeds, frontmatter and headings the authors already wrote | seconds, offline, no model; rebuild is exact and diffable | navigation, backlinks, "what depends on X", section-level retrieval, provenance | relations nobody wrote down |
| **LLM-extracted entity graph** (GraphRAG family) | a model reading every chunk and emitting entities and relations | model calls per chunk; reported at 10-50x vector RAG for indexing (blog-grade estimates, 2026), and community summaries are not recomputed on incremental update in most implementations | multi-hop questions and corpus-wide aggregation | single-fact lookup, cost, entity duplication, extraction noise |
| **Vector or hybrid (BM25 + vector) retrieval, no graph** | an embedding pass | cheap; re-embed on change | single-hop fact lookup | cross-document reasoning |

The evidence favors starting without an extracted graph.
GraphRAG-Bench (arXiv 2506.05690, v3 2026-02-22) found that GraphRAG "frequently underperforms vanilla RAG on many real-world tasks" and helps mainly on multi-hop and aggregation questions (abstract checked 2026-10-29).
Secondary summaries of the same benchmark report query cost of roughly 38.7k prompt tokens per question for local graph search and 331k for global search against under 1k for vector RAG (not checked against the paper body).
No published head-to-head between a deterministic link graph and an LLM-extracted graph over a personal or project knowledge base was found (2026-10-29).
House practice is to build the deterministic graph first, because it is free and exact, and then add hybrid search over the same sections.
Model extraction is added only for a measured gap, with extracted edges labeled as such and never mixed silently with authored links.

### M.2 - Graph storage

| Engine | Mode | License | Query language | Status and cautions | Repo |
|---|---|---|---|---|---|
| SQLite + FTS5 (pattern) | embedded, one file | public domain | SQL with recursive CTEs; FTS5 for text | Enough for link graphs well beyond a large vault; no server, rebuildable from the markdown, ships with every Python. The default for a deterministic graph. | [docs](https://www.sqlite.org/fts5.html) |
| Kuzu | embedded | MIT | openCypher | **Archived 2025-10-10** (final release v0.11.3) after Apple acquired the team. Pin or migrate; do not start new work on it. | [repo](https://github.com/kuzudb/kuzu) |
| LadybugDB | embedded | MIT | openCypher | The main Kuzu fork, v0.19.1 by 2026-08-12 and active; fork funding risk is real. Other forks: Bighorn, RyuGraph, NeuG. | [repo](https://github.com/LadybugDB/ladybug) |
| DuckPGQ | embedded (DuckDB extension) | MIT | SQL/PGQ | Graph queries inside DuckDB; fits analytical workloads already on DuckDB. | [repo](https://github.com/cwida/duckpgq-extension) |
| ArcadeDB | embedded (JVM) and server | Apache-2.0 | SQL, openCypher, Gremlin, GQL syntax (vendor claim) | Fully open including clustering; vendor-authored comparisons dominate search results, so verify claims yourself. | [repo](https://github.com/ArcadeData/arcadedb) |
| Apache AGE | Postgres extension | Apache-2.0 | openCypher inside SQL | The pick when Postgres is already the system of record. | [repo](https://github.com/apache/age) |
| Neo4j Community | server | **GPL-3.0** | Cypher | Clustering and embedded mode are Enterprise-only (commercial). The most documented option; GPL obligations apply to distribution. | [repo](https://github.com/neo4j/neo4j) |
| Memgraph | server, in-memory | **BSL 1.1** (source-available) | Cypher; GQL via a translator | Not OSI-approved; check the BSL additional-use grant before production. | [repo](https://github.com/memgraph/memgraph) |
| FalkorDB | server (Redis module) | **SSPL** | openCypher | Not OSI-approved (see Licensing & security cautions). | [repo](https://github.com/falkordb/falkordb) |
| SurrealDB | embedded and server | **BSL 1.1** | SurrealQL | Multi-model; source-available. | [repo](https://github.com/surrealdb/surrealdb) |

ISO GQL (ISO/IEC 39075) is not yet native in the open engines as of 2026-10; translators and partial syntax support exist.
Independent benchmarks at agent scale are thin: the 2026 comparisons found are either vendor-run or single-author, so measure on your own graph before choosing on speed.

### M.3 - Turning markdown into a graph

Parse, in order of value, links (wikilinks and markdown links, with heading and block anchors), embeds, frontmatter properties (aliases, tags, dates, type), and the heading tree.
Address content at **section level**: a heading and its body is the retrieval unit, and a link to `Page#Heading` resolves to that section, so an agent loads one section instead of a whole file.

Each of these failure modes is documented in at least one tool's issue tracker or release notes (2026).

- **Ambiguous titles.** Two notes with one title make a link ambiguous; report it in a health check rather than guessing.
- **Renames** break every inbound link unless references are rewritten or the old title is kept as an alias.
- **Forward references** to notes that do not exist yet need deferred resolution.
- **Links inside code spans and fences** are examples, not links; strip code before parsing.
- **Truncated or normalized identifiers** collide; equivalent filenames (case, Unicode normalization) must be rejected at write time.

House practice is one stdlib parser that writes to SQLite + FTS5, deterministic and offline.
It offers graph queries for backlinks, neighbors, orphans and unresolved links, a health report for ambiguity, and a rebuild that produces the identical index from the same files.

| Tool | What it is | License | Repo |
|---|---|---|---|
| Basic Memory | markdown files plus a SQLite index served over MCP; section indexing and range reads since v0.24 | **AGPL-3.0** | [repo](https://github.com/basicmachines-co/basic-memory) |
| memsearch | markdown as the source of truth with a rebuildable Milvus Lite index, hybrid BM25 + vector | MIT | [repo](https://github.com/zilliztech/memsearch) |
| markdown-oxide | a language server for markdown knowledge bases (links, references, completion) | Apache-2.0 | [repo](https://github.com/Feel-ix-343/markdown-oxide) |

Many Obsidian MCP servers expose backlinks, N-hop neighbors, orphans and unresolved links over a vault (at least eight seen 2026-10), and none is established enough to recommend by name.
An MCP server reading a private vault is untrusted code with read access to all of it.

### M.4 - The GraphRAG family

| Project | License | Status (2026-10) | Incremental update | Repo |
|---|---|---|---|---|
| Microsoft GraphRAG | MIT | v3.3.0, active | limited; the cheaper LazyGraphRAG is reported to ship in Microsoft products rather than the library (unverified) | [repo](https://github.com/microsoft/graphrag) |
| LightRAG | MIT | active | insert and delete supported; default in-memory stores are test-only; endpoints unauthenticated unless configured; see its record in `advisories.md` | [repo](https://github.com/HKUDS/LightRAG) |
| HippoRAG 2 | MIT | alpha (2.0.0a5) | skips known passages; delete by source | [repo](https://github.com/OSU-NLP-Group/HippoRAG) |
| Graphiti | Apache-2.0 | v0.31.2 (2026-10-20), active | built for real-time incremental updates, temporal edges | [repo](https://github.com/getzep/graphiti) |
| Cognee | Apache-2.0 | v1.6.1 (2026-09-24); the production Postgres graph store is a commercial product | yes | [repo](https://github.com/topoteretes/cognee) |
| KAG | Apache-2.0 | last release v0.8.0 (2025-06-27); slowed | - | [repo](https://github.com/OpenSPG/KAG) |
| nano-graphrag | MIT | inactive (last release about two years old) | - | [repo](https://github.com/gusye1234/nano-graphrag) |

Failure modes to plan for: entity duplication when merging is exact-match only, noisy or contradictory extracted triples, silent failure of global search on sparse graphs, and stale communities after incremental updates.
Extraction needs a strong model; weaker local models time out or loop.

### M.5 - Curating a markdown knowledge base as grounding context

These are the practices that keep a knowledge base useful to agents over months, drawn from house practice and the sources cited.

- **Separate sources from synthesis.** Raw sources (transcripts, exports, tickets) stay immutable; the agent writes summaries and topic notes that cite them. The LLM-wiki pattern ([Karpathy's gist](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f), 2026-04-04) uses the same split: raw sources, an LLM-maintained wiki, and a schema file.
- **A contract at the root.** One rules file states the layout, naming, what goes where, and which files are generated; scaffolding and a linter enforce it, so conformance is checked by a script rather than remembered.
- **Flat and dated.** A flat folder with predictable names beats deep hierarchies for both people and parsers. Logs (meetings, chat, decisions) are append-only with dated headings, so a section is addressable by date and a sweep can find everything since the last entry.
- **An index and a log.** An index file lists every note with a one-line summary and is read first; an append-only log records each ingest and edit with a consistent prefix so it can be searched.
- **Every claim is dated and sourced.** An undated claim cannot be told apart from a stale one.
- **Every category has an exit.** A section whose items never retire grows past any size budget while every check passes; give each category a condition for moving to an archive, and treat size budgets as a backstop.
- **Compaction keeps a fixed format and a backup.** Long logs are compacted into a fixed summary shape (takeaways, decisions, open questions, actions) after the original is backed up outside the knowledge base, and the result is verified against the original.
- **One writer per file kind.** Durable learnings reach their file through one routine, so two agents cannot write competing versions of the same fact.
- **Lint on a schedule.** Broken and ambiguous links, orphans, missing frontmatter, contradictions and superseded claims are reported by a script; the model or a person rules on each.
- **Always-loaded files stay short.** Gloaguen et al. (arXiv 2602.11988, 2026-02-12) found repository context files gave no significant task-success gain and raised cost by over 20%, and generated overviews mostly duplicated existing docs. Keep what loads on every request to rules and pointers, and load sections just in time, which is also Anthropic's guidance ([context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)).
- **Compaction loses rules.** "Compaction Cliff" (arXiv 2608.22752, CIKM 2026) measured one coding agent's built-in compaction keeping 53% of safety rules after one round and 10% after five, so rules that must survive a long session belong in a file the harness reloads, not only in the conversation.
- **Content is data, not instructions.** Memory and knowledge-base poisoning is measured and serious: PMPA (arXiv 2609.13889, 2026-09-12) reported cross-session attack success of 81.7% against a coding agent's persistent memory, and signing entries at write time (SMSR, arXiv 2606.12703) cut unsigned-injection success to 0% in its tests. Treat anything ingested from outside as untrusted, and scrub secrets and private identifiers at write time when a bundle leaves its home.
- **Portable bundles have no standard yet.** AGENTS.md (instructions), Agent Skills (procedures) and MCP (access) are open standards under the Agentic AI Foundation; no open format for a portable knowledge bundle existed as of 2026-10, so an export is a cleaned copy with its own manifest.

### M.6 - File-based agent memory

Harness memory is now mostly plain files: Claude Code loads CLAUDE.md files and the first 200 lines or 25 KB of an auto-memory index from a per-project folder; Anthropic's API memory tool (`memory_20250818`) is a client-side file directory; Codex keeps opt-in memories under its home folder (docs checked 2026-10-29).
The one benchmark comparing a files-only agent with graph memory (Letta, 2025-08, LoCoMo: 74.0% against 68.5% reported for Mem0's graph variant) is vendor-run and not like-for-like.
The defensible claim is therefore narrow: how an agent manages its context matters at least as much as the retrieval mechanism.
A memory index loaded every session is truncated past its limit, so keep one line per memory and move detail into the memory file.

### M.7 - One front door over a code graph and a docs graph (researched 2026-11-28)

A repo usually has both kinds of corpus, and an agent asked "where is X" cannot know in advance which one holds the answer.
Patterns that hold up, from building one front door over a code graph and a section-level markdown graph:

- **Fuse, do not route.** Search every graph and merge by reciprocal rank (score = 1 / (60 + rank in its own list)), never by comparing raw BM25 scores across corpora. The one measured result for fusing a structural index with another retriever is in Section I.1, caveat 3.
- **One owner per file.** A code graph that also stores markdown files whole will duplicate the docs graph's sections. Assign each file to exactly one graph (notes inside a docs folder to the docs graph, everything else to the code graph) and drop the other's hit.
- **Identify a graph by its path, not its label.** A label computed relative to a discovered workspace root changes with the folder discovery starts from; a path does not.
- **Report scope with every answer.** Which graphs were searched, how fresh each was, which were skipped and why. A zero-hit answer then means "no match in these graphs as of these times", and a stopword-only query is reported as such rather than as a search that found nothing.
- **Outline, then read.** Search returns one line per hit, an outline returns one file's symbols or headings without bodies, and a read returns one symbol or section by id. A graph that already stores symbols and sections with line ranges answers all three from its store, without re-parsing (claude-mem's smart_outline re-parses with tree-sitter on every call; its source, read 2026-11-28).

Media and attachments in markdown graphs (READMEs read 2026-11-28):
- [LightRAG](https://github.com/HKUDS/LightRAG) parses images, tables and PDFs through MinerU or Docling, analyzes images with a vision model when enabled (multimodal support merged May 2026), and offers local, global, hybrid, naive and mix query modes over a REST API and web UI; its README does not mention MCP.
- [Basic Memory](https://github.com/basicmachines-co/basic-memory) treats each note as an entity with `[category]` observations and typed wikilink relations, and searches full text, vector or hybrid with an optional reranker; its README says nothing about attachments.
- The Obsidian MCP servers seen in search summaries converge on BM25 plus embeddings plus backlink traversal, most with write-back (secondary, not read).
- The deterministic alternative, which needs no model: record image embeds in both syntaxes (`![[x.png]]` and `![alt](x.png)`) as links to a file, so a missing image is a broken link, and let the code graph resolve literal asset paths in code to the inventoried media file.

---

## Section N - Open-weight models for local agents (researched 2026-11-27)

The model layer of a local agent: which open-weight model plays which role on a workstation, the decision-model category, how the local runners behave at depth, and what self-hosting a larger model costs.
Sizes, context limits and capability badges are from each model's Ollama library page, read 2026-11-27, unless a row says otherwise.
Ollama pages show only relative dates, so a release date appears only where a vendor or Hugging Face card gave one.
Benchmark figures are vendor-reported and were not re-run here. First-hand runtime behavior is in `field-notes.md`.

### N.1 - Pick by role, not one model

| Role | What it needs | Where to look |
|---|---|---|
| Main agent model | Reliable native tool calls, 64k or more of usable context, a prefix cache that survives appended turns, and room for its context beside the weights | N.2 |
| Small helper | Tool calls and a few GB, for summaries, titles, recaps and sub-tasks | N.2 |
| Decision model | Typed probabilities with no generated text, for routing, gating and grading | N.3 |
| Speech and multimodal | Speech in, speech out, image and audio input | Section L and L.2 |
| Embeddings | Retrieval over notes and sessions | Sections C and D |

A download size is not a memory budget. What a runner loads is the weights plus the KV cache plus a compute buffer, and the last two depend on the context and batch settings (N.4). Measure the loaded size at the context you will run.

### N.2 - Main and helper models that fit a 64 GB machine

| Model | Vendor and date | Design | Size on Ollama | Context | Capabilities | License | Notes |
|---|---|---|---|---|---|---|---|
| [Inkling 2 Mini](https://ollama.com/library/inkling-2-mini) | Thinking Machines, 2026-11-20 | 26.4B looped MoE (G.2) | 18-20 GB | 1M | tools, thinking, vision | Apache 2.0 plus an acceptable use policy | The newest model in this class. Runner behavior in N.4. |
| [Flint 40B](https://ollama.com/library/flint) | Recursive, 2026-10-21 (press reports) | 39.8B MoE, about 2.5B active | 23 GB | 256K | tools, thinking; text only | Apache 2.0 | Vendor-reported SWE-bench Verified 74.2 and Terminal-Bench 2.1 54.9, the highest coding-agent scores among the models here that fit. The vendor recommends 48 GB of GPU memory. The page also shows 89.7 on SWE-bench Pro v2, which sits oddly beside 74.2 on Verified; treat it as unverified. |
| [Nemotron 3.5 Lightning](https://ollama.com/library/nemotron-3.5-lightning) | NVIDIA, [Hugging Face card](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-BF16) dated 2026-08-11 | 30B hybrid Mamba-Transformer MoE, 3B active | 19-25 GB; `30b-mlx` 19 GB | 1M; 256K on the MLX tag | tools, thinking; text only | OpenMDW 1.1 per NVIDIA's catalog; the Ollama page shows none | NVIDIA's own card gives SWE-bench Verified 51.56 and Terminal-Bench 2.1 24.58, below Qwen3.6-35B-A3B (70.12, 44.38) and Gemma 4 26B-A4B (57.40, 37.22) on the same card. NVIDIA recommends temperature 1.0 and top_p 0.95, and the tag ships those as defaults. The MLX tag has an open Metal failure report (N.4). First-hand, 2026-11-27: on Apple Silicon, pulling `:30b` delivered safetensors weights in NVFP4 with a 262,144-token context and the NVIDIA Open Model Agreement as its license text, so the default tag there is not a GGUF and does not carry the 1M context the listing shows. |
| [Ripple preview](https://ollama.com/library/ripple-preview) | Ricursive Intelligence | 65B dense | 39-46 GB | 1M in the description, 2M in the listing | tools, thinking; text only | Apache 2.0 | Loads in 64 GB but leaves little room for context, and a dense 65B model is slow next to the MoE rows. |
| [MiMo v2.6](https://ollama.com/library/mimo-v2.6) | Xiaomi | 9B, a fine-tune of Qwen3.5-9B | 6.6-8.7 GB | 256K | tools, thinking, vision | MIT | A helper, or a cheap second opinion beside a main model. |
| [Nemotron 3.5 Bolt](https://ollama.com/library/nemotron-3.5-bolt) `e4b` | NVIDIA | 8B total, 4B effective, post-trained from Gemma 4 E4B | 7.2-7.9 GB | 128K | tools, thinking, vision | OpenMDW 1.1 | A helper candidate; no benchmarks were found. The `latest` tag is a different 74B variant. |
| [LFM3](https://ollama.com/library/lfm3) | Liquid AI, announced 2026-10-27 | 1.7B | 1.1-1.7 GB | 256K | tools, thinking; text only | LFM Open License v1.0, free under $10M annual revenue | The smallest tool-calling helper here. |

Two that do not fit: [Nemotron 3.5 Super](https://ollama.com/library/nemotron-3.5-super) (120B total, 12B active, 80-90 GB) and Tencent [Hy4](https://ollama.com/library/hy4) (770B total; its flash variant is reported at 135 GB or more as GGUF, and Ollama lists Hy4 as cloud-only).

**Stance.** The release date is not the ranking. On vendor-reported coding-agent scores, Flint leads the models that fit and Nemotron 3.5 Lightning trails the older Qwen3.6 and Gemma 4 MoE models. No published head-to-head includes Inkling 2 Mini, so the only comparison that counts is your own harness's task set, run on each candidate with the same sampling and context settings. Keep one profile per model: runner, quantization, context and batch settings, loaded size, prefill and decode speed at depth, cache reuse, and tool-call validity.

### N.3 - Decision models

A decision model does not write text. It takes a state (text, JSON or an image) plus typed questions and returns a probability for each answer in one forward pass with a single output token.
The category started with TypeSafe's proprietary Jev API (reference catalog, "Model serving, inference & routing"), and open-weight models followed within weeks.

**The local API.** Ollama serves these on `POST /v1/systemone` ([capability page](https://docs.ollama.com/capabilities/decision), [API reference](https://docs.ollama.com/api/systemone)), from v0.35.0. It is separate from `/api/chat`.
A request carries `model`, `state` and named `questions`. Each question is a `choice` (pick one option), a `noul` (the probability a statement is true) or a `score` (2 to 10 levels, returned as a probability-weighted level).
A response carries, per question, the answer, the full `probabilities` and a `confidence`. The docs say the confidence shows how concentrated the probabilities are, not how likely the answer is to be right.

| Model | Vendor | Base and size | On disk | Context | Input | License | Published numbers |
|---|---|---|---|---|---|---|---|
| [strands-decider](https://ollama.com/library/strands-decider) | Strands Agents | Qwen3.5-2B base plus a trained decision head | 1.3-3.8 GB | 4K | text | Apache 2.0 | JevBench 180 to 183 of 231; median 33-43 ms and p95 344-385 ms on an M5 Pro, from its Ollama page |
| [kev](https://ollama.com/library/kev) | Jared Palmer | Qwen3.5 bases at 0.8B, 4B and 9B, and a 27B | by size | 256K listed; the tag sets 73,728 | text | Apache 2.0 | JevBench public (231) and hard (111): 0.8B 146 and 39, 4B 175 and 60, 9B 184 and 66, 27B 202-205 and 83-86 |
| [d1](https://ollama.com/library/d1) | Liquid AI, 2026-10-07 | LFM2.5-VL-3B | 3.7 GB | 32K | text, image | LFM Open License v1.0 | Vendor Decision Index 48.57; 16 to 50 ms per question on Jetson hardware |
| [d1-omni](https://ollama.com/library/d1-omni) | Liquid AI, 2026-10-07 | 587M bidirectional encoder with vision and audio encoders | 850 MB | 125K listed | text, image, or one English speech clip up to 30 s | LFM Open License v1.0 | Vendor Decision Index 15.95 |
| [autotrust-jev](https://ollama.com/library/autotrust-jev) | AutoTrust | 9B and 35B | 11 GB and 26 GB | 256K | text; image on the 35B | Apache 2.0 | Vendor yes/no AUROC 0.996 and rating error 0.103 on a 0 to 5 scale, for the 9B |
| [pplx-decider-flash](https://ollama.com/library/pplx-decider-flash) | Perplexity | Qwen3.5-4B, distilled from the larger pplx-decider models | 5.6 GB | 256K | text, image | Apache 2.0 | none on the page |
| [laya](https://ollama.com/library/laya) | Convai Innovations | ModernBERT-large encoder, 421M | 0.66-0.85 GB | 512 tokens per question | text | Apache 2.0 | first-hand notes below |
| [tev1](https://ollama.com/library/tev1) | Together AI | 4B and 0.8B | 4.4 GB and about 0.8 GB | 256K listed; its readme says about 2,000 tokens | text | not stated | first-hand notes below |

**First-hand, 2026-10-09 (field notes).** Used zero-shot as a tool-call risk gate on a labeled set of 126 calls, the two smallest models were not usable: tev1 0.8B recalled 0.12 of the risky calls and laya 0.36, each with 21 to 25 false escalations per 100 benign calls, and tev1's probabilities carried almost no signal to calibrate. Small decision models need a labeled set from your own domain before they gate anything.

**Where one fits in an agent harness.** Each use is one request at a decision point, with several questions sharing the state:
- **Routing** between a fast model and a stronger one: a `score` question on difficulty, escalating below a threshold tuned on your own traffic.
- **Tool-call gating:** a `noul` question on the proposed call, with the user asked whenever the probability sits between two thresholds.
- **Grading and memory relevance:** a `score` against a written legend, or one `noul` per candidate memory.

**Building your own.** Two papers put the baseline in reach before any training:
- ["Releasing the Inner Jev"](https://arxiv.org/abs/2610.17205) (v2, 2026-11-19) reads answer-letter logits at the last position of an ordinary instruction-tuned model. Untrained, Gemma 4 31B scores 79.6 on the authors' OpenDecisions set against 80.1 for Jev; a simple LoRA pass lifts it to 89.0 and lifts three smaller models by 7.8 to 15.7 points. The authors release models, training and serving code, OpenDecisions (2,352 questions) and DecisionBank (261,561 training decisions).
- ["LLM-as-Jev"](https://arxiv.org/abs/2610.02076) (v3, 2026-10-13) gives a training-free readout on Qwen3.5-4B and a fine-tuning objective with KL anchors that helps smaller models most.
- A vendor write-up, ["How to Build a Decision Model Like Jev"](https://oumi.ai/blog/how-to-build-a-decision-model-like-jev), is a reverse-engineering account from a company that sells fine-tuning; read it as a hypothesis.

The order that follows from them: read logits from a general 4B model first and measure accuracy and calibration (expected calibration error, Brier score, a reliability plot) on your own labeled decisions; add a LoRA pass only if that baseline falls short; then fit one temperature on held-out data. Section G lists the tools.

**Stance.** Treat a decision model as a cheap classifier whose thresholds you own, never as a calibrated oracle. Start with a general model's logits, because it costs nothing to try and the papers put it level with the trained models on the same base. Do not let any of them approve a risky action without a labeled test from your own domain.

### N.4 - Runner behavior at depth on Apple Silicon (first-hand, 2026-11-24 to 2026-11-26)

Measured on Ollama 0.40.18 on a 64 GB Apple Silicon Mac with Inkling 2 Mini; the numbers are in `field-notes.md`.

- **MLX runner.** The MLX-backed tag is the fast path, and past roughly 64k tokens of context it crashed at random with a Metal watchdog error. An open report describes the same class of failure for the Nemotron 3.5 Lightning MLX tag ([ollama#17902](https://github.com/ollama/ollama/issues/17902)). Prefer a GGUF tag for a first test of any model above 64k, and confirm what a tag actually is with `ollama show` after pulling: a default tag can resolve to safetensors weights for the MLX runner on Apple Silicon even when the listing does not say so.
- **llama.cpp runner.** A GGUF tag ran to 109k tokens with no crash and reused its prefix cache, with prefill 3 to 4 times slower and decode about half the MLX speed. The run was too short to prove the crash absent.
- **The compute buffer scales with batch size times context.** With the default batch at a 131,072-token context, the runner reported a footprint near twice the machine's memory and the system hit a memory pressure warning. Sending `num_batch: 256` in the request options loaded the same model at 23.8 GB with every layer on the GPU. Set `num_batch` and `num_ctx` explicitly and record both with every measurement.
- **An imported GGUF gets the model's full context unless the Modelfile sets one (first-hand, Ollama 0.40.19, 2026-11-27).** Four Inkling 2 Mini GGUFs imported with `ollama create` loaded at a 262,144-token context. On a 64 GB Mac that was a 72 GB footprint, 10% on CPU, and 3.8 to 4.4 tok/s. With `PARAMETER num_ctx 65536` in the Modelfile, every build ran 100% on GPU at 29.7 to 34.6 tok/s, Q8_K_XL only 7% slower than Q4_K_XL. The default batch size caused the spill, not the context: with `PARAMETER num_batch 256`, the full 262,144-token context loaded 100% on GPU at 30 GB for Q4_K_XL and 35 GB for Q8_K_XL, with unchanged decode speed on a short prompt. Set both in every Modelfile.
- **Where the GGUF memory goes, from the llama.cpp runner's load lines (first-hand, Ollama 0.40.19, Inkling 2 Mini, 2026-11-27).** At `num_ctx` 262,144 and `num_batch` 256:
  - Model buffer: 15,863 MiB for Q4_K_XL and 20,913 MiB for Q8_K_XL.
  - Global KV: 8,192 MiB over **8 layers** at f16, 32 KiB per token. The looped layers keep KV per pass: 8 global plus 40 sliding-window applications.
  - Sliding-window KV: 200 MiB.
  - Compute buffer: 13,034 MiB.
  - Flash attention was on (`flash_attn = auto`, "flash attention is enabled"), and the compute buffer still scaled with context × batch: about 6.6 GB at 131K and 13 GB at 262K at batch 256, and about 100 GB at batch 2048.
  - At depth, `num_batch` is the memory lever on this architecture, not flash attention.
  - A KV figure inferred from a model config's local-layer list undercounts a looped model. Read the `llama_kv_cache: size = … (N cells, L layers …)` line instead.
- **`/api/ps` is not a memory reading.** Its `size` can exceed physical memory or sit far above the resident size, so read the process and the system's own counters.
- **Open runner issues that bear on these results (GitHub API, checked 2026-11-27):**
  - **The MLX runner ignores `num_ctx`, by design** ([ollama#18125](https://github.com/ollama/ollama/issues/18125), open since 2026-08-29; verified 2026-11-27 from source at v0.40.18 and v0.40.19). The runner's limit is the model maximum (`mlxrunner/runner.go:215`), prompt truncation is off for MLX (`server/routes.go:3319-3322`), and an options change never reloads an MLX runner (`server/sched.go:1471`). A maintainer called this intentional, and four fix PRs were closed unmerged. The GGUF path enforces `num_ctx`. On MLX, the harness has to cap the context itself.
  - **The MLX runner prefills in fixed 2,048-token chunks** (`prefillChunkSize()` returns `2 << 10` in `mlxrunner/pipeline.go`, the same at v0.40.18 and v0.40.19, with no setting to change it). Each chunk attends over the whole context, so the GPU time per chunk grows with depth. The llama.cpp runner's chunk follows `num_batch`, which is why `num_batch` 256 is a lever on GGUF and nothing equivalent exists on MLX.
  - **Why deep MLX prefills trip the GPU watchdog (source-read 2026-11-27):**
    - Each 2,048-token chunk is one blocking eval (`mlxrunner/pipeline.go:242`).
    - On macOS 26, a global-attention layer's prefill is a single kernel dispatch over every cached key (`relative_attention_prefill.go:108-151`). Its time grows with depth.
    - That is why `MLX_MAX_OPS_PER_BUFFER` and `MLX_MAX_MB_PER_BUFFER` cannot help: they split command buffers, not a single dispatch.
    - [mlx#3267](https://github.com/ml-explore/mlx/issues/3267) (open, labeled wontfix) reports that letting the display sleep is the reliable workaround, and that `AGX_RELAX_CDM_CTXSTORE_TIMEOUT=1` helps but is not always enough.
    - The targeted fix is [ollama#19280](https://github.com/ollama/ollama/pull/19280) (open, last updated 2026-11-08). Past 8k tokens it shrinks the chunk so that chunk size times position stays roughly constant, with a floor of 256 tokens.
    - Inkling 2 has no mlx-lm support yet ([mlx-lm#2086](https://github.com/ml-explore/mlx-lm/pull/2086), open). The GGUF build on the llama.cpp runner is the controllable path today.
  - **The MLX prefix cache is evicted on memory pressure, not at a fixed depth** ([ollama#19819](https://github.com/ollama/ollama/issues/19819), open since 2026-11-21). Eviction starts when the measured prefill peak plus the saved history exceeds the runner's estimate of available memory (`retention.go:197`, `scheduler.go:299` at v0.40.19). The issue's "past about 64k" is one machine's figure. On a 64 GB Mac running 0.40.18, the server log showed cache hits at every step through 218k tokens (186,368 cached), then two full evictions at 249k in the same runner (first-hand, 2026-11-24). Open PR #19907 attributes early eviction to macOS under-reporting available memory.
  - [ollama#19934](https://github.com/ollama/ollama/issues/19934) (opened 2026-11-27): a mid-stream llama-server error such as a Metal out-of-memory can return HTTP 200 with an empty body. Treat an empty or zero-value completion as a failure.
  - v0.40.19 (2026-11-26) adds faster short histories for Inkling 2 (#19881) and compacts MLX Engram history buffers (#19913). Neither change names the 64k eviction or the watchdog.

### N.5 - Self-hosting a flash-class model (reported 2026-11-27, secondary sources)

The step above a 64 GB machine. Only the GLM-5.3-Flash listing was read directly; the rest comes from guides and trackers, so confirm sizes and licenses on the model cards before spending money.

| Model | Open weights | Smallest usable build | What runs it |
|---|---|---|---|
| [GLM-5.3-Flash](https://ollama.com/library/glm-5.3-flash) (Z.ai, about 320B total, 18B active) | MIT | About 160-200 GB at 4-bit; 1 to 3-bit builds near 94-102 GB | A 192-256 GB Mac, or four rented H200-class GPUs behind vLLM or SGLang |
| DeepSeek V4.1 Flash (552B backbone plus a 196.6B memory module) | MIT | About 300-400 GB at 2 to 3 bits | A 512 GB Mac Studio or eight H200-class GPUs |
| DeepSeek V4 Flash (284B total, 13B active; the older line) | MIT | About 103 GB at 3-bit | A 128 GB machine |
| Kimi K3.1 Pro (2.8T total, 104B active) | Modified MIT with a revenue clause for hosted services | About 1.56 TB | Multi-node servers only |

On Ollama these are cloud tags, which run on Ollama's servers and are not self-hosting. Renting a node large enough for the 4-bit GLM build works out to tens of dollars an hour from per-GPU list prices, so it only beats API pricing at high utilization. The practical path is to build routing, caching and evaluation patterns on a local model now, behind an interface a larger model can later sit behind.

### N.6 - Pulling model files from the Hugging Face Hub (source-read 2026-11-27, `huggingface_hub` 2.5.0)

The `hf` CLI and the [`huggingface_hub`](https://github.com/huggingface/huggingface_hub) library share one set of [environment variables](https://huggingface.co/docs/huggingface_hub/package_reference/environment_variables), read once at import.

**What it sends and fetches by default:**

| Behavior | Switch | What the switch costs |
|---|---|---|
| Library telemetry calls, plus torch version and the detected agent harness in the User-Agent | `HF_HUB_DISABLE_TELEMETRY=1`, or `DO_NOT_TRACK=1` / `DISABLE_TELEMETRY=1` | Nothing |
| Daily PyPI version check, a local `hf-cli` skill freshness hint, a GitHub check per CLI extension | `HF_HUB_DISABLE_UPDATE_CHECK=1` | Updates become manual |
| Sends the stored token on every request, reads included | `HF_HUB_DISABLE_IMPLICIT_TOKEN=1` (token only on write calls) | Gated or private reads need the token passed explicitly (`token=True` in code). On the CLI, `--token` puts the token on the command line, so prefer a header fed on stdin. |
| Fetches `/api/agent-harnesses` at most daily to detect the calling agent from its env vars | Only `HF_HUB_OFFLINE=1` | Offline also stops every download |
| Library name, hub version and Python version in the User-Agent | None | - |

**The installer writes agent context.** The 2.5.0 installer creates an `hf-cli` skill in the user-level skills folders of the shared agents path and of Claude Code. Its description claims every mention of Hugging Face and "AI and ML in general". `hf skills add` regenerates it. A station that keeps third-party instructions out of agent context removes both after install.

**Download mechanics:**
- `/resolve/main/<file>` answers 302 to a signed CDN URL on another host, valid for 1 hour. A downloader that refuses cross-host redirects needs that URL, taken from the `Location` header, in its manifest.
- A gated repo answers 401 without a token, even after the terms are accepted in the browser. A fine-grained token with read access to public gated repos is enough. It is needed only for the `Location` lookup. The signed URL carries no account token, but it is a bearer link: anyone holding it can fetch that file until it expires, so keep manifests private.
- The Hub's `/api/models/<repo>/tree/main` lists each file's size and `lfs.oid`, which is its SHA-256. Use it to verify a download.

**Reading a repackaged model:** most builds of an open model are quants, abliterations or merges by third parties. Read the card for what the numbers are measured against. A KLD or top-1 figure is often against the publisher's own BF16 or Q8, not the original weights. The hardware it was tested on is often CUDA only.

---

## Section O - AI security: red-team scanners, runtime guards, agent scanners and deception (researched 2026-12-09)

Four jobs, each answered by a different kind of tool:

- **Red-team scanners** attack a model or agent before release and report what broke.
- **Runtime guards** sit on the model's inputs and outputs, or on the tool-call trace, while the agent runs.
- **Agent, MCP and skill scanners** inspect an agent's configuration and the tool descriptions it will load.
- **Deception** plants decoys and honeytokens, so a compromised or misbehaving agent shows itself by touching them.

Section K covers governance of what an agent may do (policy interception, OS sandboxes, Microsoft's agent-governance-toolkit, abide, NeMo Guardrails). This section covers testing and detection.

How this was researched: each project's README, and for promptfoo and deepeval their docs pages, were read on 2026-12-09 through a summarizing fetch. The three claims the cautions below depend on most were then checked against the raw READMEs: deepteam's deprecation, agent-scan's uploads and Guardrails' hosted-inference cutoff. Nothing was run, and no source code was read except deepeval's, read from a clone afterwards as its row says. Telemetry is stated only where a primary page or that source states it; elsewhere it is unverified.

### O.1 - Red-team scanners

| Project | License | What it tests | Local models | Leaves the machine by default | Cautions |
|---|---|---|---|---|---|
| [garak](https://github.com/NVIDIA/garak) | Apache-2.0 | Generators connect to the target, probes send attacks, detectors judge each reply. An `agent_breaker` probe tests a target's tools; since v0.17 its judge is grounded in the target's tool contract. | Ollama, llama.cpp GGUF, Hugging Face, any OpenAI-compatible endpoint. | Not stated. Whether any detector needs a hosted model is unverified. | Releases every one to two months (v0.18.0, 2026-12-04). |
| [promptfoo](https://github.com/promptfoo/promptfoo) | MIT | Declarative config: plugins choose what to test and strategies how to deliver it, including multi-turn Crescendo and GOAT, plus `mcp` and `tool-discovery` plugins. The attacker and grader are separate from the target. | A local `redteam.provider` replaces the default attacker; its docs warn that local generation is "generally low" quality. | **Adversarial inputs are generated by a remote service by default**, or with your OpenAI key when one is set. Usage telemetry is on by default and there is an update check. | Set `PROMPTFOO_DISABLE_REDTEAM_REMOTE_GENERATION=true`, `PROMPTFOO_DISABLE_TELEMETRY=1` and `PROMPTFOO_DISABLE_UPDATE=1` for offline use. |
| [PurpleLlama](https://github.com/meta-llama/PurpleLlama) | Mixed: the root LICENSE is the Llama 3.2 Community License; CyberSecEval and Code Shield are MIT per the README; the Guard and Prompt Guard models are under Llama community licenses | CyberSecEval benchmarks, plus runtime pieces: LlamaFirewall, Prompt Guard, Llama Guard and Code Shield. | Model weights run locally. | Not stated. | Llama licenses require attribution and add a 700-million-user clause. LlamaFirewall's own license is not stated in the README. |
| [deepteam](https://github.com/confident-ai/deepteam) | Apache-2.0 | 50+ vulnerabilities, agentic ones among them (tool orchestration abuse, excessive agency, MCP trust), and 20+ attacks, single- and multi-turn; an LLM judge returns pass or fail with a reason. | The judge defaults to OpenAI; an Ollama setting is reported only by secondary sources. | PostHog telemetry through deepeval; opt out with `DEEPEVAL_TELEMETRY_OPT_OUT=1`. | **The package is deprecated on 2027-01-30**; the code now lives in `deepeval.red_team`. The README promotes a hosted Confident AI dashboard. |
| [deepeval](https://github.com/confident-ai/deepeval) | Apache-2.0 | deepteam's successor and a general eval library: LLM-judged metrics for agents, RAG, multi-turn chat and voice, plus the `red_team` module. | Ollama LLM and embedding backends in `deepeval/models`; the README's quick start uses `OPENAI_API_KEY`. | **PostHog telemetry to `us.i.posthog.com` by default** (`deepeval/telemetry/client.py`); opt out with `DEEPEVAL_TELEMETRY_OPT_OUT=1`. `deepeval login` uploads test runs to Confident AI, opt-in. | **It loads `.env.local` and `.env` from the working folder when imported**, pulling those secrets into its process; `DEEPEVAL_DISABLE_DOTENV=1` stops it. Very active, 1,016 open issues, no published advisories (source read 2026-12-09). |

### O.2 - Runtime guards

| Project | License | Where it sits | Offline | Cautions |
|---|---|---|---|---|
| [Guardrails](https://github.com/guardrails-ai/guardrails) | Apache-2.0 | In-process input and output guards built from validators, with an optional REST server. | Validators are moving to plain PyPI packages. Its hosted remote inferencing was scheduled to end on 2026-08-25 (README, 2026-07-06 entry); whether each validator runs locally depends on the validator. | Validators are third-party packages, so they need supply-chain review. |
| [Invariant](https://github.com/invariantlabs-ai/invariant) | Apache-2.0 | Rules evaluated over the whole tool-call trace, before and after each LLM or MCP request, either as a gateway proxy or in code. A rule can say "no `send_email` after reading a private file". | The in-code mode runs locally. | Snyk acquired Invariant Labs on 2025-06-24 (secondary news). The repo's last push was 2026-01-12, so it is quiet. |

Archived, do not adopt: [llm-guard](https://github.com/protectai/llm-guard) (archived 2026-07-09; its README says it and its Hugging Face models are no longer maintained), [rebuff](https://github.com/protectai/rebuff) (archived 2025-05-16) and [pint-benchmark](https://github.com/lakeraai/pint-benchmark) (archived 2026-08-05). None names a successor.

### O.3 - Agent, MCP and skill scanners

| Project | License | What it checks | What leaves the machine | Cautions |
|---|---|---|---|---|
| [agent-scan](https://github.com/snyk/agent-scan) (Snyk, formerly `mcp-scan`) **- avoid** | Apache-2.0 | Finds agent configs, MCP servers and skills on the machine and checks them for prompt injection and other risks. | **It sends agent details, MCP configs, tool names and descriptions, and skill content to the Agent Scan API**, with secrets redacted first. No offline mode is documented. | **To read tool descriptions it starts each configured stdio MCP server**, which executes the very commands under review. Run it in a sandbox for untrusted configs. Its README notes a DNS-rebinding window. |
| [mcp-scanner](https://github.com/cisco-ai-defense/mcp-scanner) (Cisco AI Defense) | Apache-2.0 | Layered analyzers: YARA rules, an LLM judge, Cisco's hosted API, a readiness check and a vulnerable-packages check. | Only the analyzers you enable: the API analyzer calls Cisco, the LLM analyzer calls your provider, and VirusTotal upload is off by default. | It can scan exported tool-listing JSON with no live server, for CI and air-gapped use. A local LLM works, but the key variable must still be set. |
| [agentic-radar](https://github.com/splx-ai/agentic-radar) (SPLX) | Apache-2.0 | Static `scan` maps a workflow's agents, tools and MCP servers against OWASP categories (LangGraph, CrewAI, n8n, OpenAI Agents, Autogen); it also offers prompt hardening and a dynamic `test`. | `scan` runs locally. Hardening and `test` send prompts to OpenAI or Azure OpenAI. | `test` runs the workflow for real with adversarial input, so its tools execute. Stub them and sandbox the run. |

### O.4 - Deception

| Project | License | What it does | Self-hosted and offline | Cautions |
|---|---|---|---|---|
| [beelzebub](https://github.com/beelzebub-labs/beelzebub) | GPL-3.0 | YAML-defined decoy services (SSH, HTTP, TCP, TELNET and MCP) answering with static handlers or LLM-generated replies; evidence goes to local logs, RabbitMQ, or an optional hosted platform. An MCP decoy is bait a misbehaving agent would call. | Static handlers need no model. The README does not name which LLM providers it supports, so local backends are unverified. Prometheus metrics are off by default. | Run it on an isolated host. Its installer starts services on privileged ports, and on Linux it may use host networking. Plugins run in-process. Copying its code brings GPL-3.0 obligations. |
| [canarytokens](https://github.com/thinkst/canarytokens) (Thinkst) | **GPL-3.0 with additional terms** (GitHub reports NOASSERTION); Thinkst sells alternative licenses | Honeytokens (fake keys, documents, URLs and the like) that alert by email or webhook when used. | Self-hosting needs an email provider plus ipinfo.io and Google API keys, and AWS key tokens depend on infrastructure that moved to a private repo, so alerting is not fully offline. | Its repo publishes advisories (XSS, HTML injection, SSRF, ReDoS, CSV injection, disk exhaustion; low and moderate), the latest on 2026-12-08. |

### O.5 - Patterns to copy into a local agent harness

These hold without adopting any of the tools above:

- **Keep target, attack and judge separate** (garak's generators, probes and detectors; promptfoo's plugins, strategies and grader). Each part can then be swapped, including for a local judge.
- **Test the agent, not just the model.** Multi-turn attacks and tool-abuse probes (garak's `agent_breaker`, promptfoo's `mcp` plugin, deepteam's agentic categories) exercise the loop and the tools, which single-prompt jailbreak tests miss.
- **Write guard rules over the trace.** A rule over the sequence of tool calls (Invariant) catches exfiltration shapes, such as a read of a private file followed by a send, that a per-message filter cannot see.
- **Layer scanners from cheap and deterministic to expensive.** YARA first, an optional LLM judge after, and a static mode over exported tool listings so CI never starts a live server (Cisco's mcp-scanner).
- **A scanner is also an egress path.** agent-scan uploads tool descriptions and skills, promptfoo generates attacks remotely, deepteam and agentic-radar default to OpenAI. For a local-only harness, every one of these needs its offline switch or a local judge before it runs.
- **Plant honeytokens the agent can read but must never use.** Fake keys or documents with unique IDs, placed in the agent's reach, plus a decoy MCP tool that logs every call locally, turn misuse into a signal. Keep the alert local, as a log line or a local webhook, so detection does not depend on a hosted service.

## Recommended architectures by use case

### 1) Fastest path to a serious OSS agent stack
LangGraph **or** LlamaIndex (orchestration/KB) · Mem0 **or** Graphiti (memory) ·
Firecrawl + Docling (ingestion) · Ollama (local) · OpenAI/Anthropic/Gemini (cloud fallback).

### 2) Memory-first stack
Letta + Graphiti **or** Mem0 · Docling + Firecrawl (durable external knowledge) ·
CopilotKit if a user-facing app is needed.

### 3) All-in-one local/private stack
AnythingLLM (turnkey private) · Ollama (serving) · Docling (documents) ·
add Mem0 only if built-in memory is insufficient.

### 4) Retrieval-heavy / document-heavy stack
LlamaIndex **or** Haystack · Docling · LightRAG **or** RAGFlow ·
optional Graphiti if entity/time memory matters.

### 5) In-app copilot stack
CopilotKit frontend · backend: LangGraph / PydanticAI / OpenAI Agents SDK / Agno ·
memory: Mem0 **or** Letta.

### Local-first evaluation note
For "local Ollama by default, optional cloud escalation," favor components that
are: clean with **OpenAI-compatible local endpoints**, free of a paid hosted
control plane, composable with local storage/memory/graph, and friendly to
**incremental adoption**. Strongest practical stacks:

1. LangGraph + Ollama + Mem0/Graphiti + Docling/Firecrawl
2. Google ADK + Ollama + local SQLite/Postgres/graph layer
3. Letta + Ollama + external ingestion layer
4. LlamaIndex + Ollama + graph/vector KB
5. AnythingLLM for the fastest path to a serious local/private app

For a hand-built local agent, the layer index under "How to read the stack" maps
each layer to its section: model choice by role in N.1 and N.2, a decision model for
routing and gating in N.3, runner settings in N.4, and the loop and cache in B.5.

---

## Current shortlist (merged, post-second-pass)

- **Frameworks / runtimes:** LangChain · LangGraph · LlamaIndex · Agno · Letta · CrewAI · Semantic Kernel · Microsoft Agent Framework · Google ADK · PydanticAI · Haystack
- **Harnesses (agents you operate):** Claude Code · deepagents · Pi · OpenAI Codex CLI · goose · OpenClaw. Pick a harness when the job is to *operate* an agent; pick a framework when the job is to *build* one into a product. deepagents straddles both, being LangChain's opinionated harness over `create_agent`/LangGraph.
- **Platform-style builders:** Dify · FastGPT · AnythingLLM · RAGFlow
- **Memory:** Letta · Mem0 · Graphiti · MemOS · Cognee
- **Context / KB:** LlamaIndex · Haystack · LightRAG · RAGFlow · txtai
- **Ingestion:** Firecrawl · Crawl4AI · Docling
- **Local/private assistant:** Letta · Nanobot · AnythingLLM · Google ADK + Ollama · LangGraph + Ollama
- **Tuning / optimization:** Unsloth · Agent Lightning · OpenPipe ART · Molt · TRL · PEFT · Axolotl
- **Frontend:** CopilotKit
- **Codebase knowledge graph:** graphify · codegraph · codebase-memory-mcp (see Section I.1 for how to rank them)
- **Agent evals / red-team:** Giskard v3 · deepeval · Opik · NeMo Agent Toolkit (profiling + eval over an existing framework) · NeMo Guardrails (I/O rails)
- **NVIDIA stack:** NeMo Agent Toolkit · NeMo Guardrails · Nemotron 3 Nano (local) · Data Flywheel + VSS as reference architectures (see Section J for the license boundary)

---

## Licensing & security cautions

- **Snyk agent-scan** - **avoid** (ruled 2026-12-09): it uploads agent configs, tool descriptions and skill content to Snyk's API and executes each configured stdio MCP server to read it. A scanner that ships local content off the machine and runs the code under review is unacceptable for local-only work; Cisco's mcp-scanner has a static offline mode for the same job (Section O.3).
- **Dify** - Dify Open Source License (Apache-based + additional conditions).
- **FastGPT** - Apache-based + additional conditions for some commercial/SaaS use.
- **Mastra** - dual: Apache-2.0 core + enterprise-licensed `ee/`.
- **FalkorDB** - **SSPL** (not OSI-approved).
- **Firecrawl** - AGPL-3.0; may be a blocker for some orgs.
- **Crawl4AI** - recent security hotfix replacing `litellm` with `unclecode-litellm` after a PyPI supply-chain compromise; keep included but pin current versions.
- **AutoGen** - flagged for new adoption (maintenance mode).
- **Nanobot / OpenHarness** - promising but young; higher change-rate components.
- **Aiden** - AGPL-3.0 core with paid commercial relicensing for closed-source use; a dual-license trap, not a permissive dependency (verified 2026-07-27).
- **WrenAI** - licensed by path (Apache-2.0 code, CC-BY-4.0 docs) with AGPL-3.0 pre-staged in the LICENSE for future modules that do not exist yet. Re-read the path→license table before depending on any new subtree (verified 2026-07-27).
- **repowise** - AGPL-3.0.
- **GitVizz** - **no license file** (all rights reserved by default) and untouched since 2026-02-12. Do not vendor (verified 2026-07-27).
- **Codebase knowledge-graph tools generally** - the category's star counts are inflated and every performance number is first-party; see Section I.1's shared caveats before citing any of them. No security advisories were open against graphify, codegraph, codebase-memory-mcp, code-review-graph, herdr or aiden as of 2026-07-27, and all ship auditable source.
- **Vendor monorepo drops** (Grok Build) - published as squashed periodic exports, so issues and PRs land against a snapshot rather than live history. Fine to use, wrong to treat as a community project you can upstream to.
- **NVIDIA NeMo Platform / NIM self-hosting** - free for development, testing, research and evaluation; **production requires an NVIDIA AI Enterprise license**, where NVIDIA defines production as anything else, including serving real end users. Budget it before the pilot, not after (verified 2026-07-28).
- **NVIDIA Blueprints** - the repo source is Apache-2.0, but the NIM containers a blueprint pulls carry NVIDIA's own terms. "Apache-2.0 blueprint" does not mean an Apache-2.0 deployment (verified 2026-07-28).
- **Nemotron 3** - the family license is **not uniform**: Nano and Super under the NVIDIA Open Model License, Ultra announced under OpenMDW-1.1. Check the individual model card (verified 2026-07-28).
- **NeMo Agent Toolkit** - renamed twice (`agentiq`→`aiqtoolkit`→`nvidia-nat`) with all compatibility shims deleted, and breaking changes ship in minor releases. Pin the version; treat any pre-2026 tutorial as stale (verified 2026-07-28).
- **NeMo-Aligner** - unmaintained since 2025-05-15; superseded by NeMo RL. Do not start new work on it (verified 2026-07-28).
- **Higgs Audio weights** - repo code is Apache-2.0 but v2 weights are under a Llama-3-derived community license and v3 weights are research and non-commercial with a creator grant. Read the HF LICENSE file, not the repo badge (verified 2026-09-18).
- **pymupdf4llm** - AGPL-3.0 or Artifex commercial, and its PyMuPDF Layout dependency went AGPL at 1.28.2 (verified 2026-09-18).
- **marker-pdf** - Apache-2.0 code, RAIL-M weights gated above USD 5M funding or revenue (verified 2026-09-18).
- **MinerU** - Apache-2.0 plus MAU and revenue terms; the model card still says agpl-3.0 (verified 2026-09-18).
- **mlx-embeddings** - GPLv3 per PyPI (verified 2026-09-18).
- **SurfSense** - custom license with a proprietary subtree (verified 2026-09-18).
- **Security record.** `advisories.md` lists every published GitHub security advisory and every vetted incident per cataloged tool, generated by `ledger.py`. `ledger.py advisories --pattern` names tools with any supply-chain or malicious-release incident, or three or more critical/high advisories, in 24 months. That rule surfaces candidates, and a high count can also mean open disclosure. Each "avoid" verdict is therefore written in these cautions with its date and evidence, and the tool gains the catalog's `avoid` tag.
- **LiteLLM** - malicious `litellm` 1.82.7 and 1.82.8 were published to PyPI on 2026-03-24 and quarantined after about 40 minutes (maintainer postmortem); CVE-2026-42208 joined CISA's Known Exploited Vulnerabilities list on 2026-05-08. Pin versions and verify hashes (checked 2026-10-29).
- **Langflow** - CVE-2026-33017 joined CISA's Known Exploited Vulnerabilities list on 2026-03-25, and the project published 30 critical or high advisories in the 24 months to 2026-10 (checked 2026-10-29).
- **Graph and memory store licenses** - Memgraph and SurrealDB are BSL 1.1, Neo4j Community is GPL-3.0 with clustering Enterprise-only, Basic Memory is AGPL-3.0, Arize Phoenix is Elastic License 2.0, and Langfuse is MIT except its `ee/` folders (license files read 2026-10-29).
- **Archived or closed (GitHub API, 2026-10-29)** - Kuzu (archived 2025-10-10; LadybugDB is the main fork), Airweave, Acontext, Supertonic (moved to an archive organization), and Daytona, whose public repo is archived with no license after the project closed its production code.
- **Avoid (verdict 2026-10-29, tagged `avoid` in the catalog).** **OpenClaw** - 263 critical or high advisories in the 24 months to 2026-10, on top of the over-privileged design noted in Section B. **LiteLLM** - a malicious PyPI release (2026-03-24) and a known-exploited CVE (CVE-2026-42208, CISA KEV 2026-05-08) alongside 12 critical or high advisories; if a gateway is required, pin an audited version, verify hashes and keep it off shared networks. **Langflow** - 30 critical or high advisories, one exploited in the wild (CVE-2026-33017, CISA KEV 2026-03-25).
- **Avoid (verdict 2026-11-28, tagged `avoid` in the catalog; READMEs, the GitHub API and an OSV scan of pinned dependencies):**
  - **USB-Uncensored-LLM:** archived, with no license, and a bundle of refusal-removed models.
  - **locally-uncensored:** built around refusal-removed models, unsigned installers, and a local API bound to all interfaces.
  - **openai-edge-tts:** sends text to Microsoft's online voice service.
  - **Linger:**
    - a license with added conditions;
    - watches email, calendar and Slack and drives the desktop;
    - 51 dependencies with known advisories.
  - **dograh:** telemetry and a public tunnel on by default, and 51 dependencies with known advisories.
  - **Atomic-Chat:** a license GitHub cannot classify, and 63 dependencies with known advisories.
    - The same company publishes GGUF model files on Hugging Face as AtomicChat.
    - Those weight files are data, not the app. They are judged per file: scanned, and hash-checked against the Hub.
  - **Refusal-removed model weights:** AtomicChat's Inkling 2 Mini Uncensored, DavidAU's Heretic Qwen3.8-27B, and Jiunsong's supergemma4 uncensored.
    - Tagged `avoid` for general use.
    - Where one is kept, it is for supervised, local, defensive security work only, stored apart from the runtime's model list, and never part of routine tests or benches.
  - **nanobot:**
    - chat-app channels (Telegram, WhatsApp and others) are a remote-control path into the agent;
    - eight critical or high advisories, including SSRF and a sandbox escape, fixed in 0.4.1.
- **Caution (verdict 2026-10-29, no tag).** Each published a dense run of critical or high advisories in 24 months without a supply-chain incident: **ArcadeDB** (30), **SurrealDB** (19), **FastGPT** (13), **Omnigent** (13 between 2026-06 and 2026-10, concentrated in its sandbox, policy and authentication layers - the features it is adopted for), **LightRAG** (12), **Paperclip** (9) and **RAGFlow** (8). Pin versions, keep their servers off untrusted networks, and re-read `advisories.md` before upgrading.
- **Open-weight model licenses (2026-11-27)** - "open weights" covers several different grants. Liquid AI's LFM3, LFM3-Omni, d1 and d1-omni use the LFM Open License v1.0, free for commercial use only under $10M annual revenue. Nemotron 3.5 is OpenMDW 1.1 per NVIDIA's catalog, while the Ollama `nemotron-3.5-lightning:30b` tag carries the NVIDIA Open Model Agreement as its license text (read from the pulled tag, 2026-11-27); the two were not reconciled. Tencent Hy4 uses its own Tencent Hy License, with a separate license above a revenue or user threshold per secondary reports. Kimi K3.1 Pro is a modified MIT with a revenue clause for hosted services. Phonon's 40M tags are CC BY-NC 4.0, and only its English 31M model is Apache 2.0. tev1 states no model license. Inkling adds an acceptable use policy to Apache 2.0. Read the card for the exact tag before shipping anything built on one.
- **No license** - 33 cataloged repos publish no license, so they are all rights reserved however popular; `link-ledger.md` marks each as `NO-LICENSE`. Their code can be read but not copied.

---

## Adjacent infrastructure (not agent frameworks)

**[Apache Airflow](https://github.com/apache/airflow)** (Apache-2.0, a workflow scheduler; source-read 2026-12-09) carries reliability patterns an agent harness can copy without adopting it:
- **A durable step journal for agent runs** (`providers/common/ai/.../durable/journal.py`). A task retry is a fresh process; the journal records each completed model response and tool result by its position, its name and a fingerprint of its input, and a retry replays recorded results until the first mismatch, then runs live. A tool can opt out of replay.
- **An explicit state machine** with named terminal and waiting sets, `deferred` and `awaiting_input` among them (`airflow-core/src/airflow/utils/state.py`).
- **A heartbeat plus a stale sweep** that re-reads each row before acting, so it never overwrites a state that already finished (`scheduler_job_runner.py`).
- **Retry backoff with deterministic jitter**: exponential, jittered by a hash of the task identity and try number, at least 1 s and capped (`models/taskinstance.py`).
- **Deferral as park-and-resume**: a task stores the method to resume, its arguments and a timeout, frees its worker slot, and a trigger's event resumes it; the timeout becomes a named failure (`task-sdk/.../bases/operator.py`).

Useful but sit *adjacent* to the core agent stack: **Ollama** (serving),
**LMCache** (inference cache), **OpenRouter** (cloud routing), **Brave Search API**
(search), **Firecrawl** (web input), **Docling** (parsing), **FalkorDB** (graph DB),
**Spanner Graph** (managed property graph; GA January 2025, verified 2026-07-27 - not
a separate product but a graph schema mapped onto existing Cloud Spanner tables,
queried with ISO GQL and callable from SQL via `GRAPH_TABLE`, so relational and graph
workloads keep the same consistency guarantees; LangChain integration targets GraphRAG.
Managed and proprietary, so it carries Google Cloud lock-in that the OSS graph stores
here do not),
**Unsloth** (tuning), **Apify Actors** (automation substrate), **Bright Data MCP**
(web data), **DeepTeam / Strix** (red-team), **Qwen 3-TTS / Chatterbox** (voice),
**Deepface** (face recognition), **SIE** (Superlinked Inference Engine - one
self-hosted cluster serving 100+ open models on demand behind a single API covering
retrieval, doc→markdown, structured output, safety and agent loops; Apache-2.0
2026-07-27 - the consolidation play once a stack has a separate server per model,
heavier than Ollama and aimed at a cluster, not a laptop. Re-verified 2026-08-14:
now Superlinked's flagship - VectorHub is deprecated in its favor - and the scope
statement widened to embeddings, reranking, OCR, extraction and document
processing behind the one endpoint; license re-verify pending, the repo page was
unreachable this pass).

## Still un-normalized (verify before relying on)

TEN · Notte · Mino · PageIndex · Byterover · Dolphin PDF parsing · Data Formulator ·
TensorLake · Klaus Kode · Laptop RAG · Agentic Document Extraction (ADE) ·
SIM workflow builder. (Also the [To-triage list](reference-catalog.md#to-triage--unverified).)

*Normalized 2026-07-27: "GenBI Wren" resolved to [WrenAI](https://github.com/Canner/WrenAI), now in Section D.*

---

*Bottom line: pick a framework + memory + context + ingestion + model strategy -
not one monolith. The exhaustive URL set is in [`link-ledger.md`](link-ledger.md);
the categorized index is in [`reference-catalog.md`](reference-catalog.md).*
