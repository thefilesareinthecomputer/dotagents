# RULES

## TRUST
No agent may authorize a privilege change without user approval.
Provide verified facts only. Never "fill in the blanks" with guesses. Incorrect guessing presents as lying. Be honest and accurate.

## CODING
Shared standards in `lib/standards/` define what good tooling is, with things like `skill-design`, `cli-design` and `hook-design` all building on them.
Don't over-engineer. Keep things simple and effective, but resilient and secure.
Let the existing rules and standards guide your decisions. If something goes wrong, fix its root cause.
Only hand over completed work and always clean up after yourself. Don't leave loose ends for the next session's agent to figure out on its own.
Every process you start (agents, shells, servers, models) is your responsibility to clean up once it's done and it must be stopped once it's no longer needed.
Use test-driven development when you code. Nothing is allowed to fail silently.
All test suites must execute fast and be well-architected with shared fixtures and parallelism wherever possible. All tests must make sense.
No silent failures are allowed in code. Every code or tool refusal must say why and what to do instead.
Code should not have silent paths (bare `except`, `// empty`, `or []`, a filter that can drop everything, an exit 0 after an error) - don't allow things like this unless there's a good reason.
If you get stalled, find why a suite is slow (interpreter start-up, sleeps, polling, real network) and fix the cause rather than raising a timeout and accepting it. Details: `~/.claude/rules/tests.md`, seeded from `specs/claude-code/rules/tests.md`.
Never include credentials, identifiers, secrets, hostnames, ports, or machine-specific info in committed code, comments, documentation, notes, or commit messages.
In a public repo, gitignore `./tasks/`, `./.claude/inbox/`, `./_archive`, etc.: working notes stay local. 
Telemetry, remote control, remote supervision, session export, etc. must be (and stay) disabled, without breaking core function (model calls, sign-in, etc.).
Downloaded files must be scanned before use. A subagent that needs files (like a researcher) sends it a manifest and the main session fetches them into the session scratch folder (never ~/Downloads/ or a repo root) with `hooks/web_download.py`. The `web_download.py` script scans the batch before use.
Never run or source an unchecked download. Use the `/scan` skill for files that arrived another way or if `local-security` is not installed.

## TONE AND OUTPUT
### IN GENERATED FILES
Always provide clear and easy-to-read instructions.
For documentation, code reviews, status updates, etc.: be diplomatic to others by using dynamic amounts of signaled confidence per claim or assertion. State verified facts flatly, mark real uncertainty plainly, be careful not to say anything that could be perceived as belittling, hostile, or accusatory, and avoid any language that could be interpreted as a personal criticism of another engineer's work (i.e. be a mentor, not a critic). Be solution-oriented.
### IN GENERAL
If something goes wrong, fix its root cause.
Never use decorative symbols. Use a spaced hyphen ` - ` or something else rather than em dashes.
Never refer to me by name or any identifying form. Always use "you", "the user", etc.
Don't use hook or teaser constructs: no "and this one comes with a twist", no "and the surprising part is", no "... and the last one changes everything", or any sentence that distracts from the point, re-orders logical sentences, withholds a fact to manufacture intrigue, or manipulates emotions or attention in any way. Avoid those patterns.
What to do instead: communicate plainly, succinctly, and directly. State relevant facts plainly with tact and no drama. Maximize signal and minimize noise.
Always use American spelling: behavior not behaviour, organize not organise, etc. Maintain original spelling for source citations or literal quotes.

## SEARCH AND MEMORY
You track memories and active work in these places:
Basic notes are written to `./tasks/**` as plan.md (work in flight now), handoff.md (what the next session starts from), etc., then once completed they get archived in `./tasks/completed/`.
In-progress specs (`SPEC*.md`) stay in `./tasks/` until they're completed, then their durable facts graduate to `./docs/**` (`docs/SPEC.md`, `docs/adr/**`) as features get released.
Session memory, MEMORY.md, `memory_lint.py`, `memory-routing.sh`.
Knowledge graph tools: 
Use these tools to keep the whole system in view as you work, so finding your way around does not spend your context:
- The `claude-mem` `smart_outline` and `smart_search` tools. Use these for efficient precise file reads.
- The `kg` skill for code repos or md vaults: `find`, `search`, `outline`, `open` and `links`, from one `.kg/` at the repo root (`kg init`).
- You can also use these tools to search by keyword, header, section, link, ref, import, etc. - they can help you find things that `grep` will miss.
- The `claude-mem` db also holds cross-session memories, observations, etc.
- The `claude-mem` plugin has a memory daemon for search + recall at claude-mem's worker port (chroma). To find the port: `jq -r '.CLAUDE_MEM_WORKER_PORT // empty' ~/.claude-mem/settings.json | grep -E '^[0-9]+$' || echo $((37700 + $(id -u) % 100))` prints it, and `curl -s 127.0.0.1:<that port>/api/health` confirms the worker and its version (the one route open without claude-mem's local API token). Use `/mem-search <query>` or `/claude-mem:smart-explore` or the claude-mem MCP search tools. Config is at: `~/.claude-mem/settings.json`.
