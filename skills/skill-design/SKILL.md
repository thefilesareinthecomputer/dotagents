---
name: skill-design
description: >-
  Authors and audits skills, commands, subagents, hooks and rules for Claude Code and the open Agent
  Skills format. Use to create or edit a skill, diagnose missed or unwanted triggers, check
  frontmatter, design evaluations or choose the right extension type. Proofreading prose alone and
  publishing a finished skill are separate tasks.
---

# Skill design

Use the [shared tooling standard](../../lib/standards/tooling.md), including [T11 on purpose and radius](../../lib/standards/tooling.md#t11-purpose-and-radius) for behavior common to all tools.
Preserve existing names, commands, flags, output formats and evals unless the user approves a breaking change.

## Keep the common path short

Start with one real request and the smallest useful result. Show when to stop. Make
extra review, setup and integrations conditional on the task. Keep safety checks
where the relevant action occurs. For related skills, name the shared input or
output and test one ordinary request with the other skills absent. Require a peer
only when it provides an essential capability. State what to do if it is missing.

## Choose the work

- **New skill or description change.** Read the [format and routing profile](references/profile.md).
  Write positive and negative cases before polishing the description. Include nearby requests that belong to another skill.
- **Body edit.** Keep the steps, commands, results and safety decisions the operator needs.
  Put supporting detail in one level of references. Give each repeat a limit and an exit (T3).
- **Command, rule or subagent.** Use the [placement and permissions guide](references/authoring.md).
  Give advisory agents an explicit read-only tool list.
- **Audit.** Use the [audit checklist](references/audit.md). Check the public interface against real callers.
- **Executable code.** Follow [test guidance](references/verification.md#testing-executable-skills),
  [portability](references/cross-os.md) and [process lifecycle](references/process-lifecycle.md).
  Use [test timing guidance](references/test-speed.md) for slow suites. Use [CLI design](../cli-design/SKILL.md)
  for flags and [hook design](../hook-design/SKILL.md) for hooks. Never invoke a hook without a payload.

## Verify and finish

Run the [completion gate](references/completion.md) once before shipping a new or edited skill or command.
For a tracked build, do this at closeout. For subagents, hooks and rules, use steps 2 and 3 plus their own tests.
Reuse checks for unchanged work. Give the push reviewer the evidence. Report unresolved failures and skipped checks.

Run the applicable checks from the repo root. This example checks a change to the CLI probe. Substitute the target skill and changed scripts.

```sh
skill=cli-design
python3 skills/skill-design/scripts/check_descriptions.py "skills/$skill/SKILL.md"
python3 skills/skill-design/scripts/check_spawns.py "skills/$skill"
python3 skills/skill-design/scripts/check_portable.py "skills/$skill/scripts/cli_probe.py"
python3 skills/skill-design/scripts/check_eval_coverage.py
python3 tests/run_all.py --only "skills/$skill/tests"
```

A failed check names what needs attention. Follow the retry limit in its gate step.
The coverage report checks files. Use [paired behavior and performance trials](references/evals.md)
to measure whether a skill improves results. Follow the [trigger procedure](references/verification.md#trigger-evaluation)
for a new model-invocable skill or a changed description. Body-only edits skip trigger probes.
Use [one-way feedback](references/self-improving-skills.md) after the target is complete.
