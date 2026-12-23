# Skill format and routing

Paths in commands are relative to the skill directory unless marked as repo paths.
The [shared standard](../../../../lib/standards/tooling.md) covers all tooling.

## The profile

### Core (open standard, treat as mandatory)

| Field | Rule |
|---|---|
| `name` | lowercase a-z 0-9 hyphens, 1-64 chars, **must match the directory name**, no leading/trailing/consecutive hyphens, no "anthropic"/"claude" |
| `description` | **at most 1000 chars, the house cap; aim for 950 or fewer** (the standard allows 1024), checked by `scripts/check_descriptions.py`, **third person**, states what the skill does AND the concrete conditions that should trigger it, no XML tags. A plain scalar must contain no `: ` (colon followed by space) or the YAML fails to parse; use a spaced hyphen, or a `>-` folded block. |
| `license` | optional, include when a skill may be shared |
| `compatibility` | optional, at most 500 chars; only for real environment requirements, such as `lib/` for a `repo-lib` skill |
| `metadata` | optional string map; put all custom keys here. `ships: repo-lib` marks a skill that imports this repo's `lib/` (see `skills/AGENTS.md`) |
| `allowed-tools` | optional, experimental in the standard |

### Claude Code extensions (use deliberately; no-ops elsewhere)

`when_to_use`, `argument-hint`, `arguments`, `disable-model-invocation`,
`user-invocable`, `disallowed-tools`, `model`, `effort`, `context`, `agent`,
`background` (with `context: fork`), `hooks`, `paths`, `shell`. A skill must
still work if these are stripped. The standard's validator is
`skills-ref validate`; claude.ai, the API and `package_skill.py` reject keys
outside the core set, which is one more reason custom keys go under `metadata:`.
Common deliberate uses:

- `disable-model-invocation: true` for command-like skills that should never
  auto-fire (also removes the description from the context listing).
- `user-invocable: false` for model-only background knowledge.

Top-level fields outside these two sets (e.g. `version`, `last-modified`) are
ignored by Claude Code and may fail other consumers' validators. Anything a
tool genuinely consumes goes under `metadata:`; `version`/`last-modified`
specifically are not tracked on skills at all.

### Invocation and handoffs

In [Claude Code](https://code.claude.com/docs/en/skills#control-who-invokes-a-skill), `disable-model-invocation: true` hides the description and blocks independent Skill tool calls and subagent preloading. Omit the field or use `false` for automatic selection. A user can run a manual skill directly with a leading slash command. A standalone slash command within the user's message, separated from punctuation, permits invocation for that turn. Use the installed name including the plugin prefix. Mentioning a command in a skill file does not authorize it.

Test ordinary language, explicit invocation and any promised chain separately. For a manual step, describe the required user command or accept its existing artifact. Never bypass a refusal by reading the skill file to run it. Check tool results as well as attempts and verify every requested output survives the handoff. A tool launch alone cannot prove completion. Keep write and publication permissions separate.

### Structure (both specs agree)

- SKILL.md body **under 500 lines**; split extra content into `references/`.
- `scripts/`, `references/`, `assets/` are the conventional dirs; keep
  reference files **one level deep** from SKILL.md; give reference files over
  100 lines a table of contents. (`tests/` fixtures may nest; they are not
  read as references.)
- **`references/` is the name, not `resources/`.** The three conventional dirs
  split by consumer: `references/` = docs the model reads, `assets/` = files that
  end up in the output, `scripts/` = code it runs. Data a script reads or writes
  fits none of the three, and `resources/` is the local name for that fourth
  category (ai-engineering's corpus TSVs) - an addition to the convention, never
  a substitute for `references/`. A skill that puts model-read docs in
  `resources/` is not broken, but it is off-convention and it teaches the next
  author the wrong default.
- Scripts beat inline generated code; state whether the agent should EXECUTE
  or READ each script; scripts solve errors explicitly, never punt.
- No time-sensitive facts inline (they rot); date any that are unavoidable.

## Description discipline

Descriptions are the only thing loaded at startup (~100 tokens each); the body
loads on invocation. A skill that never fires is dead weight, and the listing
budget is finite (about 1 percent of the context window; `/doctor` shows
truncation), so every marginal skill hides a better one.

- Lead with capability, then enumerate **when-to-fire conditions**: user
  phrasings, file types, situations. Field experience (2025-12)
  shows newer models skip loading skills whose descriptions only say WHAT,
  so the WHEN clauses carry the trigger.
- Third person always ("Sends templated messages...", never "I can...").
- Positive framing; anti-pattern-framed skills fire worse.
- If a skill still auto-fires unreliably, convert it to explicit invocation
  (`disable-model-invocation: true`) rather than inflating the description.
- Consolidate overlapping skills; two skills competing for one trigger both
  lose.
- **For a cold read under step 5 of the [completion gate](completion.md)**, test the description alone. The
  session that built a skill writes in the builder's vocabulary. Lead with the
  name users say (the short common term, then its variants), then give the
  description alone to a fresh-context reader and ask which everyday requests
  it would and would not match, which common phrasings are missing, and which
  nearby requests it would wrongly pull in.
- Measured (2026-07-10, sonnet trigger evals across 16 skills): **situation
  clauses beat phrase lists** - describing the concrete moment ("ANY push
  intent, however casually phrased - do not just run git directly") moved
  recall 73% -> 93%, while quoting more user phrasings moved nothing; firm
  "MUST be used" framing cost zero precision. Orchestration-shaped skills
  (fan-out/delegation procedures) never model-invoke - the model plans
  directly instead of reading them; treat explicit invocation as their
  primary path.

- **Keep version history in Git.** Omit version numbers from frontmatter and footers.
  Nothing reads them, nothing bumps them, and a hand-maintained number that
  drifts from the file is worse than no number: git already holds the version
  history, with real timestamps and diffs. (Skills carried a `Version: X.Y.Z`
  footer until 2026-07-13; the footers were stripped and the rule inverted.)
  Genuinely niche metadata that some tool actually consumes goes under
  `metadata:` in frontmatter - never as a custom top-level key.
