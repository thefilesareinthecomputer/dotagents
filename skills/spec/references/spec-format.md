# Spec format

The four sections `scripts/spec_check.py` reads, and the Status line. A spec has more sections than these (the goal, existing code, non-goals, decisions for the user); the checker ignores them.

Each is a level-2 heading (`##`); the checker takes the first heading that starts with the section's name, so no earlier heading may start with "Plan" or "Requirements". A section runs to the next `#` or `##` line, fenced code included, so a fenced example holds no such line; a `###` heading stays inside its section.

## Status

One line near the top: `Status: <state>, <what is left> (YYYY-MM-DD)`. The date records when the spec was written or last verified against live code; update it on edits so `build` can spot stale specs. Before Step 4 approval, use `draft` or `proposed`. Once approved, four states keep the specs in `tasks/` reading as a queue rather than a pile:

- **building**: approved and being built now.
- **queued after `SPEC-<NAME>.md`**: approved, waiting its turn; the handoff's Next lists the queue in this order. Before promoting a `queued` or `parked` spec to `building`, run the activation check against live code and git on the active branch and refresh its date.
- **built, awaiting sign-off**: all slices built and verified; stays in `tasks/` until the user signs off and it moves to `tasks/completed/`.
- **parked**: set aside on the user's word; the file moves to `tasks/backlog/` with a `backlog.md` line.

## Intent

`## Intent`: the outcome the user wants and the reason, in their own words in double quotes, then the agent's restatement of it, the one the user said yes to at the end of the interview. Every slice is judged against this section: when the plan meets reality badly, a change that still serves the intent is allowed (the `build` skill), and one that does not goes back to the user.

```markdown
## Intent

The user: "I want the report as a CSV file I can open in a spreadsheet", so the numbers can be checked by hand.
As understood: the report leaves the tool whole, in a form a spreadsheet opens.
```

Never written from memory or paraphrase. Where a spec has none and the user's words are in the conversation or in the spec's own quotes, propose the statement from them and ask: "Is this a correct statement of intent? If not, tell me how to change it."

## The user's words

`## The user's words` (a date or note may follow in the heading): what the user said, verbatim, one quote per bullet. Nothing paraphrased goes here; it is what every requirement is checked against.

```markdown
## The user's words (2026-01-01, verbatim)

- "I want the report as a CSV file I can open in a spreadsheet"
- "and it must never drop a row"
```

## Requirements

`## Requirements`: one list item per requirement, numbered `R1`, `R2` and on, each quoting the words it traces to in double quotes (straight or curly), then what it means in one line. A quote must appear verbatim in "The user's words", letter case and punctuation included; only spacing and line breaks are ignored. Two separate phrases are two quotes. Every double-quoted span in the item is read as a quote, so the meaning after it uses backticks or single quotes, never double quotes. A line that is not a `-` or `*` bullet starting with `R<n>` is not read as a requirement. A requirement the user did not state is marked `(agent's own)` after its id and needs no quote; the checker passes it and lists it (`agent's own: PATH: R3`, and `agents_own` in `--json`) so the user approves it knowingly.

```markdown
## Requirements

- R1. "the report as a CSV file" - `report --csv` writes CSV.
- R2. "it must never drop a row" - row count in equals row count out.
```

## Plan

`## Plan`: one table row per slice, in build order. Columns, by header name (matched by the start of the name, any case; a header the checker cannot match gives `no-plan`):

| Column | Holds |
|---|---|
| Slice | `S<n>` and the behavior a caller would notice |
| Requirements | the `R<n>` it proves, one or more |
| Real | exactly `yes` when it runs on the real target (the user's repo, the live data), or `no` for fixtures only |
| Story | optional: the story the slice delivers, by its board ID (`STORY-000001`); the checker ignores it |
| Accept | the command in backticks, run from the repo root, that fails before the slice and passes after it; a `|` inside it is written `\|`. Only the first backticked span is the command; words after it may say what the new test shows |

The first table row under the heading is the header; the table ends at the first line that is not a row. With a `Story` column, the plan is where slices map to stories: a session handoff points at the spec and the stories and restates neither.

```markdown
## Plan

| Slice | Requirements | Real | Accept |
|---|---|---|---|
| S1 csv writer | R1 | no | `python3 -m unittest discover -s tests` |
| S2 row count on the real export | R1, R2 | yes | `python3 tools/check_rows.py data/real.db \| grep -q OK` |
```

## What the checker refuses

| Rule | When |
|---|---|
| `no-intent` | there is no `## Intent` section, or it quotes nothing the user said |
| `no-words` | the section is missing (an empty one shows as `unquoted` on every requirement) |
| `no-requirements`, `no-plan` | the section is missing or holds no requirement or slice row |
| `unquoted` | a requirement quotes nothing and is not marked `(agent's own)`, or a quote is not verbatim in the user's words |
| `duplicate-requirement` | an `R<n>` is defined twice |
| `slice-no-requirement` | a slice names no requirement, or one not defined |
| `bad-real` | Real is not `yes` or `no` |
| `trivial-accept` | Accept has no backticked command, or one whose result does not depend on the code: `true`, `false`, `:`, `exit N`, `test N -op N`, or anything starting with `echo` or `printf` (so `echo x; pytest` is refused too; drop the echo). The same list as `build`'s `slices.py start` |
| `no-real-slice` | a requirement has no slice with Real = `yes` |

It cannot tell whether a command fails now (`slices.py start` checks that), or whether it tests what the requirement means (the reviewer judges that).
