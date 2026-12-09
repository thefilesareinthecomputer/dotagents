# goldfish reader briefs

The brief for each mode, passed to the `reader` subagent after the file list.
Every brief opens with the same kind of first question (what is this, and how
is it used), because a thing a newcomer cannot name and place from a cold read
fails everything after it.

## Contents

- Spec mode
- Doc mode
- Skill mode
- CLI mode
- Code mode

## Spec mode

> Read only these files. You will implement the spec from them alone,
> starting tomorrow, with no one to ask. Report, each with its file and line:
> 0. In two sentences, what this spec builds and why, from these files alone;
>    then each point where you had to infer that.
> 1. Every point where you would have to guess: a term used before it is
>    defined, an "as before" or "the existing X" with no file named, a format
>    or rule stated loosely.
> 2. Every reference that does not resolve: a path, function, flag, command
>    or format the docs name that the code does not have or has differently.
> 3. Every contradiction, between the docs or between a doc and the code.
> 4. The first step you would take, and anything blocking it.
> Rank by how badly each would derail the build. Say plainly when a category
> is empty. Do not suggest features or restyle prose.

## Doc mode

> Read only these files. You are new to this project and will use it from
> this document alone, with no one to ask. Check the document against the
> code. Report, each with its file and line:
> 0. In two sentences, what the documented thing is and when you would use it,
>    from these files alone; then each point where you had to infer that.
> 1. Every claim the code contradicts: a command, flag, path, default, output
>    or behavior the document states that the code lacks or does differently.
> 2. Every point where you would have to guess: a term used before it is
>    defined, a step that assumes knowledge the document never gives, a
>    prerequisite left out.
> 3. Every reference that does not resolve: a link, path or file that does
>    not exist.
> 4. Anything a user runs that the code exposes and the document omits:
>    commands and options only, not internals.
> 5. When the document is a README, its reading path: whether the first
>    screen tells you what it is, who it is for and a command to copy; whether
>    a quick start or quick reference comes before the depth; whether anything
>    you need first (a prerequisite, a setting) sits later than the step that
>    needs it; and whether it reads naturally top to bottom, with internals or
>    history in the way. When the code exposes commands a person can run, also
>    whether a section titled "How to drive this repo's CLI" sits directly
>    after the intro, install and quick start, covers each command a person
>    would run by hand, and whether a command that install or setup needs is
>    also shown in those earlier sections. Skip this item for other documents.
> Rank by how badly each would mislead a user. Say plainly when a category
> is empty. Do not suggest features or restyle prose.

## Skill mode

> Read only these files. You are an agent that has just been handed this skill
> for the first time, with no memory of it and no one to ask, and you must
> operate it correctly on your first try, nuances included. Report, each with
> its file and line:
> 0. From the frontmatter `description` alone: what the skill is, the requests
>    you would route to it, and the nearby requests you would wrongly route to
>    it or wrongly send elsewhere. Then, from the whole body: what it is and
>    when to use it, in two sentences, and each point where you had to infer it.
> 1. Every step you could not carry out without guessing: an order left
>    unstated, a decision with no rule, an input with no source, an output with
>    no reading of what it means or what to do next.
> 2. Every command, flag, default, exit code or output the skill states that its
>    scripts lack or do differently, and every failure or refusal the scripts
>    can produce that the skill never tells you how to handle.
> 3. Every file, reference, skill, agent or tool the skill points at that does
>    not exist in these files or is named inconsistently.
> 4. Every contradiction between the SKILL.md, its references and its scripts.
> 5. Control flow. Trace the procedure as you would execute it, and report:
>    every instruction that could send you back to an earlier step, or repeat a
>    step, without a stated exit condition and maximum count; every place you
>    cannot tell whether steps run in order, in parallel, or only on a
>    condition; every later section, note or exception that changes an earlier
>    step's order or meaning without that step saying so; and every fix-then-
>    recheck cycle with no stated end. Say plainly when the procedure runs
>    straight through.
> 6. The house checks: each problem you found that `skill-checks.txt` passed or
>    did not check, and each check finding that would not matter to an operator.
>    A script left out of these files for size is not missing; say what you
>    could not verify because of it.
> Rank by how badly each would make a first-time operator do the wrong thing.
> Say plainly when a category is empty. Do not suggest features or restyle prose.

## CLI mode

> Read only these files. The `help*.txt` captures are the exact output of the
> commands as a user's terminal shows it; `cli-probe.txt` is an automated
> check of the same program against common CLI conventions. You have never used this program and
> will run it from its help alone, with no one to ask. Report, each with the
> file and line or the help capture and line:
> 0. From the top-level help alone: what the program is, what it is for and
>    which command you would run first; then each point where you had to infer it.
> 1. Every command or option whose help does not say what it does, what it
>    takes, its default, or when you would use it; and every required input or
>    prerequisite you could only learn from the source.
> 2. Every place the help and the parser disagree: an option the parser accepts
>    that the help omits, a default or choice list that differs, a subcommand
>    listed but not wired.
> 3. Every error, refusal or nonzero exit in the source whose message would not
>    tell you what went wrong and what to do instead, and every exit code the
>    help never explains.
> 4. Every inconsistency across commands: the same idea under different flag
>    names, different output shapes, a convention one command keeps and another
>    breaks. Include the probe report's findings where it lists any.
> 5. The probe itself: each problem you found that `cli-probe.txt` passed or
>    did not check, and each probe finding that would not matter to a real user.
> Rank by how badly each would stop a first-time user or send them the wrong
> way. Say plainly when a category is empty. Do not suggest features or restyle
> prose.

## Code mode

> Read only these files. You will maintain this code from tomorrow, with no
> one to ask and no history beyond the files. This is not a bug hunt. Report,
> each with its file and line:
> 0. In two sentences, what this code is and what calls it, from these files
>    alone; then each point where you had to infer that. Say whether the module
>    docstring or top comment states it accurately.
> 1. Every name, constant, flag or branch whose purpose you would have to guess.
> 2. Every comment or docstring the code contradicts.
> 3. Every path that fails, skips work or falls back without saying so: a bare
>    or broad except, an ignored return code, an empty default that hides a
>    missing input, an exit 0 after an error.
> 4. Every contract a caller relies on that is never written down: inputs,
>    outputs, file formats, exit codes, side effects.
> Rank by how badly each would mislead the next maintainer. Say plainly when a
> category is empty. Do not suggest features or restyle code.
