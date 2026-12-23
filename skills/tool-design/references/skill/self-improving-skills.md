# Self-improving skills

How a skill learns from its own use without pulling the session off its task or looping.

## Contents

- The pattern
- The one-way rule
- What a feedback pass may change
- Wiring it into a skill
- Failure modes

## The pattern

Some skills hold a standard: rules, a checker, a template. Other work applies that standard to a target: a program built to a convention, a document written to a template, a skill written to a profile. Each time the standard is applied and then checked, the check shows where the standard itself fell short:

- a problem the standard's rules should have prevented;
- a problem its checker passed or never looked at;
- a check that flags something that does not matter to the target's users;
- a rule that, followed as written, steered the target the wrong way;
- a question the checker keeps needing that its brief never asks.

A self-improving skill captures those findings and turns them into a sharper standard, so the next target starts from a better one. Two roles meet here, and one skill can hold both:

- **the standard-holder**, whose rules and checks are being applied;
- **the checker**, the run that reads the target cold and surfaces what went wrong.

Each improves the other: the checker's findings sharpen the standard, and a standard that names its own known gaps tells the checker where to look.

## The one-way rule

The session's job during a run is the target. Feedback into the standard is a separate, final step, and it flows one way:

1. **During the run, note only.** While checking and fixing the target, write down each finding that points at the standard. Change nothing in the standard-holder.
2. **Finish the target first.** Its fixes, and the one re-check the checker's own procedure allows (if it allows one), are done before any feedback is applied.
3. **One feedback pass, at the end.** Apply the notes once, in the same patch as the target's fixes.
4. **The pass reopens nothing.** It does not reopen the target, does not re-run the checker on the target, and does not run the checker on the standard-holder it just changed. A finding the pass cannot settle goes in the report, not into another round.

The same rule keeps any closeout from looping: a step that fixes what a review found does not trigger the review again.

When a standard-holder also requires a cold read of every change to itself, the feedback pass is the exception that keeps the rule from looping: the change is named in the report and gets its cold read the next time that skill is the target, never inside the run that made it.

## What a feedback pass may change

- Add or sharpen a rule, stated generally, with an invented example rather than the target's names.
- Add a check, with a test that fails on the case the target exposed and passes on a correct one.
- Remove or soften a check that only produced noise, and say why.
- Add a question to the checker's brief.

It does not change the target's behavior, rewrite the standard's structure, or carry the target's vocabulary into the standard. A lesson arrives with its project's names attached; keep the principle and drop the names.

## Wiring it into a skill

- **The standard-holder** names its checker as a final step of its own procedure, and states the one-way rule there: note while working, apply once at the end.
- **The checker** has a final step that delivers feedback to whatever standard the target follows, with the same rule. Its brief asks the reader what the standard's checks missed or over-flagged, so the findings arrive already sorted.
- **Both** say in their report what changed in the standard, which rule or check, and whether the standard was applied to the target at all. A target that never used the standard is a finding about adoption, not about the rules.
- **Neither** names the other in a way that breaks when one is absent: where the partner skill is not installed, the step says so and is skipped, and the report says it was not run.

## Failure modes

- **Rabbit hole.** The session starts patching the standard mid-run and the target is left half-fixed. The note-only rule prevents it.
- **Loop.** A change to the standard triggers a re-check, which finds more, which changes the standard again. The single final pass prevents it.
- **Overfitting.** The standard absorbs one target's specifics and starts steering unrelated targets. Generalize every rule and example before writing it.
- **Silent drift.** Feedback is applied but never reported, so nobody can tell why a rule changed. The report line prevents it.
- **Stale coupling.** A standard-holder names specific active targets or partner skills in its general rules; they get renamed or retired and the rule goes stale. Keep pairings in the skills that use them, and keep this pattern free of names.
