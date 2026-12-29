# Interview

Adapted from agent-skills' `interview-me`, `spec-driven-development` and `idea-refine` (MIT, `LICENSE-agent-skills.md`).

What someone asks for ("a dashboard", "make it faster") is often the conventional name for what they want, not the thing itself. The cheapest time to find the gap is before the spec exists.

## When it is needed

The request leaves out at least one of: who it is for, why now, what success looks like, what limits it. Or two reasonable readings would lead to different work. A request that states all four, with one reading, skips the interview; say that in one line and write the spec.

## How

1. **Look at the current code first.** Except in a brand-new repo, inspect the live code implementation before asking a question to find pre-existing implementations, modules, or helpers that overlap with or partially cover the request. Treat code as first-class truth and docs or notes as second-class context that can go stale - verify anything from docs or notes against the code rather than taking it at face value. Check whether improving, extending, or simplifying what is already there can meet the need before proposing new files, modules, or features. A question the code answers is not asked, every guess is grounded in the verified code, and any overlapping code (or drift between docs/notes and code) is named to the user up front.
2. **Start with a guess and a number.** One sentence: what you think the user wants, and how sure you are (0 to 100). Below about 70, add what is missing.
3. **One question per message, with your guess at the answer and why.** People correct a wrong guess faster than they answer from scratch, and the next question often depends on this answer. Now and then guess in a direction you expect to be wrong, so agreement means something.
4. **Probe answers that sound like best practice.** "Scalable", "clean", "the standard way", "I should probably" are what a good answer sounds like, not what the user wants. Ask: "If you didn't have to justify this to anyone, what would you want?"
5. **Write their words down verbatim** as they are said. They become the spec's "The user's words", and every requirement quotes them.
6. **An idea, not yet a direction.** When the request could go two or more ways that lead to different work, one question offers two or three directions that differ in kind, one of them the simplest version that still solves the problem (when overlapping code exists, include extending, improving, or simplifying it rather than adding a parallel implementation), each with what it bets is true and what would kill it. Say plainly when one is weak, and why. The user's pick goes into the restate; the others go to Non-goals or Deferred.
7. **Restate** in six lines, in their words where possible: outcome, who benefits, why now, how we know it worked (a number or a check the user confirms, never "faster"), the binding limit, and what is not being built. The last line is never skipped: unspoken disagreement about scope is half of all misalignment.
8. **Get a plain yes.** "Sounds good", "whatever you think" and silence are not yes; ask which line to change, or offer two concrete options.

## When to stop

Stop when you can predict the user's answers to the next three questions you would ask. If five questions in all pass (the opening guess is not one) and you still cannot, stop and say so, with the restate as far as it goes and what is missing: something basic is, and more questions will not find it.

Assumptions you would otherwise fill in silently are stated, as a list the user can correct ("I am assuming X; correct me now"), never built on unsaid. Mark the ones that would make the work pointless if wrong: each is checked before the spec is written, or becomes the plan's first slice.
