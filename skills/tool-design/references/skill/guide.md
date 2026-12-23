# Skill mode guide

Read the [shared tooling standard](../../../../lib/standards/tooling.md),
including [T11 on purpose and radius](../../../../lib/standards/tooling.md#t11-purpose-and-radius).
Preserve existing names, commands, flags, output formats and evals unless the
user approves a breaking change.

## Keep the common path short

Start with one real request and the smallest useful result. Show when to stop.
Make extra review, setup and integrations conditional on the task. Keep safety
checks where the relevant action occurs. For related skills, name the shared
input or output and test one ordinary request with the other skills absent.
Require a peer only when it provides an essential capability, and state what to
do if it is missing.

## Choose the work

- **New skill or description change.** Read [profile.md](profile.md). Write
  positive and negative cases in `evals/triggers.json` before polishing the
  description. Include nearby requests that belong to another skill.
- **Body edit.** Keep the steps, commands, results and safety decisions the
  operator needs. Put supporting detail in `references/`. Give each repeat a
  limit and an exit (T3).
- **Command, rule or subagent.** Read [authoring.md](authoring.md). Give
  advisory agents an explicit read-only `tools:` allowlist.
- **Audit.** Read [audit.md](audit.md). Check the public interface against real
  callers.
- **Executable code.** Follow
  [verification.md](verification.md#testing-executable-skills),
  [cross-os.md](cross-os.md) and [process-lifecycle.md](process-lifecycle.md).
  Read [test-speed.md](test-speed.md) for slow suites.

## Handed worker assignment

When a worker subagent is assigned a bounded skill change:

1. Stay strictly inside the assigned files. Report out-of-scope issues instead
   of editing outside the assignment.
2. Do not load other tooling reference folders unless the assignment explicitly
   covers a hook or CLI script.
3. Run the affected mechanical checks and unit tests before returning, and
   report exact commands, exit codes and results.

## Verify and finish

Run [completion.md](completion.md) once before shipping a new or edited skill
or command. For subagents and rules, run steps 2 and 3 plus their own tests.
Reuse checks for unchanged work. Report unresolved failures and skipped checks.

```sh
skill=<name>
python3 skills/tool-design/scripts/check_descriptions.py "skills/$skill/SKILL.md"
python3 skills/tool-design/scripts/check_spawns.py "skills/$skill"
python3 skills/tool-design/scripts/check_portable.py "skills/$skill/scripts"
python3 skills/tool-design/scripts/check_eval_coverage.py
python3 tests/run_all.py --only "skills/$skill/tests"
```

Use [evals.md](evals.md) for paired behavior and performance trials. Follow
[verification.md](verification.md#trigger-evaluation) for a new model-invocable
skill or changed description (paid trials require user approval). Use
[self-improving-skills.md](self-improving-skills.md) for one-way standard
updates after the target is complete.
