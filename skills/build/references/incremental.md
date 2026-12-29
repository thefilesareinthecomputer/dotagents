# Slicing and scope

Adapted from agent-skills' `incremental-implementation`, `planning-and-task-breakdown`, `code-review-and-quality` and `code-simplification` (MIT, `LICENSE-agent-skills.md`).

## Sizing a slice

A slice is **one behavior a caller would notice**: a command that now refuses a bad input, a report that gains a section, an endpoint that answers. It is usually several functions and their tests, not one function.

- **Small to medium work is one to three slices.** A one-line fix or a single small feature is one slice; its gates are the build's gates.
- **Split by behavior, never by size.** Two behaviors a caller would notice separately are two slices; one behavior that takes a few hundred lines is still one.
- **Too small:** a slice that a caller could not tell apart from the next one (a helper, then the function that uses it, then its flag). Merge them.
- **Too big:** a slice whose acceptance command cannot be written before the code, or that holds two behaviors that could fail separately. Split it. A title that joins two behaviors with "and" is two slices.

## Choosing the order

- **Vertical:** each slice is one complete path through the stack, so each one leaves something that works end to end.
- **Contract first:** when two sides are built against each other, the contract (types, schema, interface) is the first slice, then each side, then the slice that joins them.
- **Risk first:** the most uncertain piece goes first, so a failure shows before the rest is built on it.

## Rules inside a slice

- **Verify current code first.** Before coding a slice, check live code and git on the active branch so you improve, extend, or simplify what already exists instead of duplicating it or building against stale assumptions.
- **Simplest thing first.** No abstraction before its third use; three plain lines beat a premature helper.
- **Scope.** Touch only what the slice needs. Adjacent cleanups, import tidying, extra features and modernized syntax are not part of it. Something worth fixing outside the slice is one backlog line.
- **One kind of change per slice.** A refactor and a feature are two slices, and two commits.
- **Always green.** `close` reruns every earlier slice's command, except a `--real` one, which runs again at `final`; a slice that breaks one is fixed before it closes.
- **Safe defaults.** New behavior is off or conservative until a slice turns it on.
- **Revertable.** Each slice's commits can be reverted alone; do not delete and replace the same thing in one commit.
- **Decompose, then add.** A slice that would grow a file already past about 1000 lines first moves part of it out in a `--keeps` slice.
- **Dependencies.** A new one is the user's call; the stdlib and what the repo already uses come first. An upgrade is one package per slice, its changelog read for behavior changes and its lockfile diff committed with it.

## A `--keeps` slice that simplifies

Its command passes before and after, so "behavior kept" is a measurement. What earns removal: speculative abstraction, indirection with one caller, options nobody passes, defensive branches for states that cannot occur, and duplication a name would explain better than a helper. What does not: code that is only unfamiliar, formatting you would have chosen differently, and anything outside the slice. Unrelated dead code you notice is one backlog line, not a deletion.

Before removing anything, know what calls it and why it was written (`git log -L`, the commit that added it); code you cannot explain stays. The slice's existing tests pass unchanged: a simplification that needs a test edited changed behavior and is not a `--keeps` slice. Error handling is never removed as cleanup. Match the neighboring code's conventions, not your own taste. Fewer lines is not the measure: inlining a helper that named a concept, or moving logic to another place while a reader still holds as many concepts, is not simpler, and a result harder to read than the start is reverted. A mechanical change over about 500 lines is made by a script (`sed`, a codemod), not by hand.

## Warning signs

- Code written for long without a test run.
- Unrelated changes in one slice, or "while I'm here" edits.
- Large uncommitted changes piling up.
- A status line ("done", "fixed") written before the slice's acceptance command passed.
