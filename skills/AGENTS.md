# Skills folder rules

Every skill in this folder follows the house profile in [tool-design](tool-design/SKILL.md) (skill mode).
The rules below earn restating here because they shape every file an agent reads.

**SKILL.md is an interface, not a workshop.**
The file surfaced to the agent carries only what an operator needs at the moment of use: what each command or step does, how to invoke it, how to interpret its output, and the safety rails it must know exist.
Everything else - fixtures, answer keys, design rationale, test corpora, benchmarks - lives in `tests/`, `references/`, or the spec that built the skill, where it costs nothing until deliberately opened.

**Slim is the law, and the budget is context.**
A SKILL.md is loaded on every use, so every line in it is a recurring tax on every session that touches the skill.
Keep the file as slim as it can be while still operating the skill; when a section grows, the fix is moving depth behind the interface, not compressing sentences.

**Descriptions are charged to every session, and they route.**
Claude Code includes model-invocable descriptions in context subject to its discovery budget. Manual skills with `disable-model-invocation: true` stay out of that listing. See [invocation and handoffs](tool-design/references/skill/profile.md#invocation-and-handoffs).
Keep each one as short as it can be while still routing reliably: lead with what the skill is, then the trigger situations, then the boundary lines that send neighboring requests elsewhere.
Nothing else belongs there, and overlap with a sibling's description is a routing defect - two skills claiming the same words confuse the agent worse than either being verbose.
Hard limits stay as they are: the open standard caps a description at 1024 characters, and this house aims at 950 and caps it at 1000.
After editing any skill's frontmatter, run `python3 skills/tool-design/scripts/check_descriptions.py`, which checks every description against the cap and the plain-scalar colon rule and exits 1 on a failure; given the path of an agent or command definition, it checks that file the same way; `copilot skill list` remains the strictest parser for anything else.

**Use code for deterministic operations, and the smallest fix for everything else.**
A repeatable operation (parsing, validating, file handling) lives in a small stdlib script with tests, which SKILL.md invokes and interprets.
A failure is fixed in the script, rule or setting that already owns the behavior.
A new hook, gate or wrapper is added only when the user asks for it, the harm is real, and the check can tell the failure from ordinary work.

**A skill is self-contained unless it declares the repo's lib/.**
Everything its scripts import lives inside its own folder or in the stdlib, and its tests run with `python3 -m unittest discover -s tests`.
That `python3` can be the 3.9 that stock macOS ships, so skill scripts follow the Python version rule in [`../lib/standards/tooling.md`](../lib/standards/tooling.md) (T7.2).
The outside dependencies allowed are another skill, referenced by name (its CLI, or its `scripts/` found as a sibling folder), and a module in [`../lib/`](../lib/AGENTS.md).
A skill that imports from `lib/` sets `metadata.ships: repo-lib` and a `compatibility` line naming the module, because it no longer ships on its own; `tests/test_repo_lib.py` holds the marker to the imports.
A skill that must read the repo itself, such as the seeder or the skill checkers, says so in its SKILL.md.

**A skill that starts processes or loads models owns their whole life.**
Agent CLIs, model runners, shells, servers and background work follow [`tool-design/references/skill/process-lifecycle.md`](tool-design/references/skill/process-lifecycle.md): they spawn through a byte-identical copy of `procguard.py`, have a time limit, stop as a whole process group on every exit path, and release models.
`tool-design/scripts/check_spawns.py` and the repo's `tests/test_spawn_lint.py` fail on a spawn that does not.

**Prose-only skills take the same discipline without the code.**
A skill with no executable surface - pure method, standard, or advisory text - is exempt from the script rule but not from the budget: it is exactly as verbose as its purpose requires and no more.

**Everything in this folder is published.** The skills tree ships byte-identical
to a public repo, so a skill never carries client or engagement identifiers,
live-project details, personal constants, credentials, or paths that name a
person or machine. Write every skill for an outside reader, because it has one;
anything project-specific belongs in that project's own repo, and anything
private to this repo belongs in `tasks/`, which is held back from publication.
The commit gate (the `sanitize` skill's `gate`) scans for exactly these, so a slip
is caught mechanically - but write as if the gate were not there.

**Systems of record stay behind the interface.**
Some skills carry one - the URL catalog and ledger in `ai-engineering`, the fixtures and answer keys in `kg`.
The skill's scripts read and maintain them; under normal operation the main agent never loads them into context once the skill is built.
If answering through the skill requires opening its system of record directly, the script layer is missing a query path - fix the skill rather than normalizing the read.
