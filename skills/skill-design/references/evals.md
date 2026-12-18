# Evals: trigger, behavior, performance

Three questions, three kinds of eval. Tests (`tests/`) ask whether the code works; evals ask whether the skill earns its place. Prefer a few evals that run the real agent over many unit tests that restate the code.

| Kind | Question | Runner | Cases |
|---|---|---|---|
| Trigger | Does the skill fire when it should, and stay quiet when it should not? | `scripts/trigger_eval.py`, `scripts/trigger_ab.py` | `evals/triggers.json` |
| Behavior | Once fired, does the agent do the right thing, better than without the skill? | `scripts/answer_run.py`, arms `without` and `skill` | a battery (`evals/battery/battery.json`) |
| Performance | Does the tool answer as well or better, for less (tokens, calls, seconds), than grep and plain reads? | `scripts/answer_run.py`, arms `without` and `with` | the same battery |

Every run is a paid model call on a pinned model. Print the count first (`--dry-run`), pilot one task at one trial, then run the rest in the background in the guarded form (`python3 ~/.claude/hooks/procguard.py --timeout 1800 -- python3 ...`).

## Choosing the next evaluation

Start with behavior. Include the intended result, a refusal or recovery case,
and a plausible wrong answer the grader must reject. For a tool, compare cost on
the same questions at equal or better correctness. For automatic routing, include
nearby skills that should win and explicit negatives. A named invocation alone
cannot establish that a description routes correctly.

The offline coverage report checks inputs. Passing it gives no evidence about
model behavior. The trigger runner refuses empty, repeated and malformed cases,
invalid counts and probes that end without a decision. If an A/B result flips,
confirm it with repeated trials before changing the description.

## Trigger

The eval convention in `SKILL.md` holds the rules: probes run `claude -p` with the skill as installed, scored at the commit point; at least 3 total cases including both polarities; a changed description is A/B tested with `trigger_ab.py`, never re-scored alone. A skill with `disable-model-invocation: true` may keep intent examples. Test it by explicit invocation and skip automatic probes. For adjacent skills, try the same natural request as a positive for its intended owner and a negative for its neighbor.

## Behavior

A behavior eval is a baseline run without the skill, then the same tasks with it. Write the battery before the skill's prose is polished: if the `without` arm already gets the tasks right, the skill is not needed for them.

- A battery is JSON: a `corpus` folder of invented stand-in files (or a real repo pinned at a commit, `{"git", "ref", "exclude"}` or `{"git", "ref", "history": true}`, kept outside the published tree), the `tool` (a script, with optional `name`, `aliases`, `skills`, `state_env` and `setup`), the tool's stated `purposes`, and `tasks`, each with a `question`, the `purpose` it measures (or `control: true` for one plain grep answers, reported apart), a `key` and the `evidence` that confirms it. `answer_eval.py check-tasks` lints it (several batteries at once) and `answer_eval.py oracle` proves every task answerable before any model call.
- `answer_run.py BATTERY --arms without,skill` runs each task in a fresh copy of the corpus. `without` has file reads only; `skill` adds the installed skills and the tool on PATH. A `without` trial that touches the tool is `contaminated` and left out.
- Read the result as the difference between arms: correct answers gained, and the calls and bytes it took. `evals/evals.json` files hold behavior cases in the skill-creator plugin's shape; a case worth running becomes a battery task.

For a prose skill, use a fresh session for each arm. Give both the same synthetic
input and permissions. Use a direct request for the baseline and explicitly
invoke the skill for the comparison. Score the saved answer, file diff and tool
trace against each expectation. Mark missing fixtures or observations unscored.
For a kit, repeat a representative task with the skill alone and with its peers
installed. An extra setup step, unrelated write or forced handoff is a regression.

## Performance

For prose tasks, record elapsed time, tool calls and available token counts per
paired case. Include the size of the result when brevity matters. Compare costs
on pairs meeting the same correctness criteria. Report failures and unmeasured
costs separately. A shorter description alone proves no improvement in routing.

For a scripted tool, the same runner, arms `without` and `with` (`with` gives the tool and its `card.md`, no skills). It scores correctness and cost per task: pass@k, tokens, tool calls, bytes read and seconds. A tool that is not more correct, or not cheaper at the same correctness, than the `without` arm is not earning its place. `answer_eval.py verdict --passlines FILE RECORDS...` applies that rule per purpose and tool arm, on the tasks both arms ran: pass when at least as correct as `without` and either `gain_points` more correct or `cost_cut_pct` fewer tokens or tool calls, with tool adoption reported separately against `chosen_pct`. Each paired task has
equal weight across retries. Missing measurements and zero baselines give no
savings credit for that metric. A run with no eligible trials fails.
 `--require PURPOSE` and `--require-all` exit 1 on a fail. The pass lines are the user's, set before the run. Save each run's record (`--out`) under the state folder and compare records across versions; the numbers, not the test count, say whether a change made things better or worse.
