# Agent harness engineering: design doctrine

Researched 2026-11-28. Evidence confidence: medium. Primary sources are Anthropic's engineering posts, Claude Code's official documentation and a source-code study of eleven harnesses; practitioner and vendor material is marked as such.

This is the house position on building an agent harness, with weight on harnesses that run local models on one machine.
Memory, the largest subsystem a harness owns, has its own doctrine in `memory-systems.md`.

## Contents

1. What a harness is
2. Principles
3. Components and the convention to follow for each
4. Local models: what changes
5. Anti-patterns
6. Evidence and how much to trust it

## 1. What a harness is

"Agent = model + harness": the harness is every part of an agent that is not the model - the loop, tools, context management, permissions, settings, instruction files, skills, hooks, memory, subagents and the measurement around them ([LangChain, 2026-03-10](https://www.langchain.com/blog/the-anatomy-of-an-agent-harness), vendor; the framing is repeated by every source read).
Secondary "anatomy" articles disagree on how many components there are (9 to 12); the count does not matter, the conventions do.

A source-code study of eleven harnesses pinned in July 2026 (Claude Code, Codex, Gemini CLI, Mistral Vibe, OpenHands, Aider, Mini-SWE-Agent, Hermes, Pi, OpenCode, OpenClaw) across seven subsystems is the best single map of the field ([arXiv 2609.00006](https://arxiv.org/abs/2609.00006), read through a summarizer). Its closing claim: the loop is no longer what harnesses compete on; the ecosystem surface around it is (skills in 9 of 11, MCP in 8 of 11).

## 2. Principles

1. **Follow the de facto conventions; familiarity is a feature.** Claude Code's settings layout, permission-rule grammar, hook event names and exit codes, AGENTS.md and Agent Skills are what users and other tools already know. Codex copied Claude Code's hook events nearly verbatim (PreToolUse, PermissionRequest, PostToolUse, PreCompact, Stop, plus PostCompact; per arXiv 2609.00006), which makes them the closest thing to a standard. A harness that invents its own names makes every user and every integration translate.
2. **Permissions are rules, evaluated deny, then ask, then allow; trust gates the rest.** Rules take the form `Tool` or `Tool(specifier)`, such as `Bash(git push *)` or `Read(./.env)`; the first matching rule wins; settings layer user, project and project-local, with list keys merged ([Claude Code settings](https://code.claude.com/docs/en/settings), [permissions](https://code.claude.com/docs/en/permissions), read 2026-11-28). Allow rules in a committed project file apply only after the user trusts the folder; deny and ask rules apply at once. Claude Code's own docs state that Bash deny rules are not a security boundary: an OS sandbox is a separate, optional layer (Pi and OpenCode ship none; Codex stacks four layers including a reviewer model that fails closed; per arXiv 2609.00006).
3. **The context window is the product.** A stable, cacheable prefix with updates appended as messages; a minimal, sectioned system prompt grown only from observed failures; few, non-overlapping, token-efficient tools; retrieval just in time through references (paths, queries) rather than preloading; caps on tool output ([Anthropic, context engineering, 2025-09-29](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents); [Anthropic, harnessing Claude's intelligence, 2026-04-02](https://claude.com/resources/articles/harnessing-claudes-intelligence)).
4. **Compact deliberately, and let extensions see it.** Seven of eleven harnesses compact with a model call at a token threshold. Keep a buffer (Claude Code keeps about 13,000 tokens), keep the newest turns verbatim (Gemini CLI compacts at 50% and keeps the newest 30%), merge the previous summary into the new one (Pi, OpenCode), and clear old tool results as the light step before a model call. Expose compaction to hooks that can veto or replace it (Pi). All per arXiv 2609.00006. Compaction never loses the record: the transcript already holds every turn, the compaction summary is appended to it as a new, marked turn, and nothing is removed from it; a PreCompact hook is where anything else that must survive is written down before the span leaves the window. The three parameter sets below differ; pick one as a starting point and tune it on your own bench. Offload before summarizing: Deep Agents writes any tool result over 20,000 tokens to a file and keeps only its path and the first 10 lines, summarizes at 85% of the input limit keeping the newest 10% verbatim, writes the original messages to disk as the canonical record, retries once on a context-overflow error, and gives the agent a tool to compact on demand ([Deep Agents context engineering](https://docs.langchain.com/oss/python/deepagents/context-engineering), undated, `deepagents` 0.7, read through a summarizer). Every model degrades as its context fills, well before the window's limit (Chroma's 2025 study of 18 models, as cited by a secondary synthesis), which is why offloading comes first.
5. **Errors go back to the model; limits stop runaways.** A tool error is a message for the model, not the end of the turn ([goose architecture](https://goose-docs.ai/docs/goose-architecture/)). Bound everything that can loop: tool rounds per turn, consecutive malformed tool calls (Mini-SWE-Agent's cap), retries (near 3), wall-clock per turn, and cost. Stop conditions are layered - no tool call, a turn limit, a token budget, a guardrail tripwire, a user interrupt, a refusal - and each one ends the turn with a reason the user can see (secondary synthesis). Classify each tool call by reversibility and impact, and let that class decide whether it asks (a vendor's runtime design, Snowflake).
6. **Sensors beside guides.** Instructions guide; checks sense. Run one fast check command after every edit - typecheck, lint, tests - silent on success and verbose on failure; a 90-second check gets run and a 12-minute suite gets skipped ([Osmani, 2026-04-19](https://addyosmani.com/blog/agent-harness-engineering/); [Louvaris, 2026-08-29](https://blog.stratoslouvaris.gr/agent-harness-explained/); practitioners).
7. **Long work survives sessions through files, not context.** An initializer writes a setup script, a progress file and a JSON feature list in which only a `passes` field may change; each later session takes one feature, commits, updates the progress notes, and on resume reads the git log, the progress file and the feature list, then runs an end-to-end smoke test before new work. Observed failures without this: doing everything at once, declaring victory early, marking features done without checking ([Anthropic, long-running agents, 2025-11-26](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents)). The Ralph Loop takes the same idea further: a fresh agent per iteration reads AGENTS.md and a task list, does the first open task, runs the tests, marks it done and writes its learnings, so all state lives in git and files (Geoffrey Huntley, via a secondary source; its claimed quality gain is unsourced).
8. **Delete scaffolding the model no longer needs.** Workarounds for older models' failures become noise for newer ones; review them each model generation (Anthropic, 2026-04-02).
9. **Measure every model call.** Time to first token, decode rate, prompt and cache tokens, tool rounds and outcome per call, recorded by the harness itself. Benchmarks from other hardware or other harnesses do not transfer; a harness's own bench on its own machine is the source of truth for its settings.
10. **Local and closed by default; outside content is data.** No telemetry and no outbound calls unless the user turns them on; any hosted fallback is opt-in. Tool output, web pages, file contents and MCP results are data for the model, never instructions to the harness. Secrets are scrubbed before a transcript is written. Because a shell deny list is not a boundary, the real boundary for shell commands is an OS sandbox or a separate user account, chosen deliberately. Hooks inherit the convention that only exit code 2 blocks, so a crashing hook fails open: a hook that enforces something must catch its own errors and block.
11. **The memory write path is a design decision, not a default.** The study finds four models: agent-maintained, human-gated (Gemini CLI's `/memory` inbox), model-direct but capped, and pre-turn recall. Choose deliberately; `memory-systems.md` gives the house position.

## 3. Components and the convention to follow for each

| Component | Convention to follow | Minimum worth shipping | Source |
|---|---|---|---|
| Loop | model call, tool calls, results back, until no tool call | streamed replies, tool errors returned to the model, round and time caps | goose; Anthropic |
| Tools | about ten focused tools beat fifty | read, search, edit, shell under permissions, plus retrieval | Osmani (practitioner); Anthropic |
| Settings | user, project, project-local files; managed above all; list keys merge | the three files with merge and precedence | Claude Code docs |
| Permissions | `Tool(specifier)` rules, deny then ask then allow, first match | a matcher tested against the documented examples | Claude Code docs |
| Folder trust | committed allow rules wait for trust; deny and ask apply at once | a per-project trust record in the user's state | Claude Code docs; Codex `trust_level` (secondary) |
| Instructions | AGENTS.md, nested by folder, always loaded, so kept minimal | load and merge AGENTS.md with a size cap (Codex caps the cascade at 32 KiB, per a secondary source) | open standard; Deep Agents docs |
| Skills | Agent Skills folders with a description that routes | discovery, listing, on-demand load | open standard; 9 of 11 harnesses |
| Hooks | Claude Code's event names; exit 0 success, 2 blocks, others non-blocking | PreToolUse, PostToolUse, Stop, PreCompact over a stdin-JSON contract; an enforcing hook catches its own errors, because a crash fails open | Claude Code docs; Codex copy |
| Action gate | a model check per non-read action, above rules and sandbox, never in place of them | the checker sees only the owner's own words and the proposed call; it cites one of them and the harness verifies the citation; any failure asks in a live turn and refuses in unattended work; a confirmation is bound to exact arguments and used once | nod (source-read 2026-12-02, `agent-stack-map.md` B.7) |
| Sandbox | an OS-level boundary for shell commands, separate from permission rules | a documented choice: OS sandbox, separate account, or none with that risk stated | Claude Code docs; arXiv 2609.00006 |
| Compaction | threshold, buffer, verbatim tail, merged summary, tool-result clearing | the four, plus a PreCompact hook | arXiv 2609.00006 |
| Sessions | one append-only JSONL transcript per session, grouped per project | scrubbed of secrets on write; it is the memory's episode record (`memory-systems.md`) | Claude Code (secondary for paths) |
| Retries and resumed runs | replay completed model and tool steps from a journal keyed by position, step name and an input fingerprint; run live from the first mismatch; let a tool opt out of replay | a retried or resumed run never repeats a side effect it already completed | Airflow's AI provider (source-read 2026-12-09, `agent-stack-map.md` "Adjacent infrastructure"); CrewAI flow persistence |
| Memory | per project, with a review queue for facts that change standing behavior | see `memory-systems.md` | arXiv 2609.00006 |
| Subagents | a clean context that returns a 1,000-2,000-token summary | only once the main loop is solid | Anthropic, context engineering |
| Editor and harness surface | ACP for editors, MCP for tools | after the core | goose (ACP server); arXiv 2609.00006 |

## 4. Local models: what changes

- **The window is smaller than it looks.** Ollama's documentation is reported to recommend at least a 64,000-token window for agents and to default to 4K on machines under 24 GiB of VRAM; check the real window with `ollama ps` (search summary, undated). Budget output explicitly: one post reserves 15-20% of the window for output and holds history to 65-70% (single source, 2026-04-02).
- **Tool calling is the weak joint.** The same post reports grammar-constrained tool calls succeeding first try 91% of the time against 68% unconstrained, with retries capped near 3, a system prompt near 512 tokens and at most four tools for small models (single source). Treat these as hypotheses for your own bench: check that the runtime supports constrained output alongside native tools before relying on it.
- **Runtimes trade first-token speed for decode speed.** One benchmark of a 9B model on an M5 Max measured llama.cpp at 67 ms to first token against MLX's 289 ms, and MLX decoding at 96 tokens per second against llama.cpp's 70 (single source). Measure both on the model and machine in use.
- **Bound the cache.** `mlx_lm.server` keeps an LRU prefix cache, and unbounded KV-cache growth is reported to crash Macs (secondary). Long local turns also need longer timeouts than hosted ones; one harness documents timeouts up to 1,800 seconds.
- **The harness owns the model's lifecycle.** Check free memory before loading a model, keep one model and one request at a time when memory is tight, and unload on exit or after a timeout, so a crashed or abandoned session does not leave gigabytes resident.
- **A minimal loop is a baseline, not a product.** Mini-SWE-Agent (one bash tool, step, cost and time limits, a cap on consecutive format errors) reportedly scores near large harnesses on SWE-Bench Verified, but its authors say the numbers are not comparable and its limits are "inadequate for production use" (per arXiv 2609.00006).

## 5. Anti-patterns

- Inventing settings, permission or hook vocabularies that users already know from Claude Code.
- Treating a shell deny list as a security boundary.
- A long, unsectioned system prompt written before any failure was observed.
- Fifty overlapping tools; tool output with no cap.
- Ending a turn on a tool error; retrying a malformed call forever.
- Compaction that drops the newest turns or discards the previous summary.
- Long work tracked only in the context window.
- Tuning a local model from someone else's benchmark instead of your own bench.
- Subagents before the main loop is measured and reliable.

## 6. Evidence and how much to trust it

- **Source-read:** nod at `7539e18` (2026-12-02), for the action gate. Its docs state that the check can be wrong and is not immune to prompt injection, and that by default it runs on the agent's own model.
- **Primary:** Anthropic's three posts (2025-09-29, 2025-11-26, 2026-04-02); Claude Code's settings, permissions and hooks documentation (read 2026-11-28; the hooks page read in part); arXiv 2609.00006 (read through a summarizer, not verbatim); goose's architecture page.
- **Practitioner:** Osmani (2026-04-19), Louvaris (2026-08-29, including the 90-second check figure) - consistent with each other and with the primary sources.
- **Read through a summarizer:** Deep Agents' context-engineering docs (offloading and summarization numbers).
- **Secondary or vendor:** context degradation as windows fill (Chroma's study, via a secondary synthesis); layered stop conditions and the Codex AGENTS.md cap (a secondary synthesis); per-call reversibility (Snowflake, vendor); the Ralph Loop (secondary).
- **Single source, test before adopting:** every local-model number in section 4.
- **Excluded as unsourced or vendor-only:** LangChain's Terminal Bench gain from harness changes alone (52.8% to 66.5%), a 200-line limit on instruction-file compliance, subagent cost multipliers, and component counts.
