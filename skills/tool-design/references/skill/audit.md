# Auditing existing skills

Apply the [shared standard](../../../../lib/standards/tooling.md), especially T7 for portability.
Paths in commands start at the skill directory unless a repo path is given.

## Audit checklist

Run over `skills/*/SKILL.md`, `agents/*.md`, `commands/*.md`:

1. Frontmatter parses; `name` matches directory; lowercase-hyphen; <=64 chars.
2. `description` non-empty, at most 1000 chars (the house cap, aim for 950; 1024 is the
   standard's hard limit), third person, has explicit when-to-fire conditions,
   no XML, and no `: ` in a plain scalar. `scripts/check_descriptions.py`
   checks the cap and the colon rule over every skill and exits 1 on either.
   Claude Code's parser is lenient about both, so neither shows up
   until a stricter harness reads the file - Copilot rejected 8 of 24 skills on
   these two faults on 2026-08-08. Check with `copilot skill list` and
   `opencode debug skill`, run from outside any repository; neither needs
   authentication and both name the file and reason for every rejection.
3. No top-level fields outside the standard + Claude Code sets; custom keys
   under `metadata:`; no `Version:`/`Last modified:` line anywhere in the file.
4. Body <=500 lines; references one level deep; scripts' execute-vs-read
   intent stated.
5. Advisory agents have read-only `tools:` allowlists.
6. Path hygiene per the security checklist, where installed (no home-directory paths).
7. Trigger sanity: does the description enumerate the situations this repo
   actually uses it in?
8. Spawns: `scripts/check_spawns.py <skill-dir>` exits 0.
9. Cross-OS: `scripts/check_portable.py <changed scripts>` exits 0.
10. Every machine: no literal home path, user name, machine name, or a limit
    or tool version tuned to one machine (T7).

## Tooling

- **skill-creator plugin** (`/plugin install skill-creator@claude-plugins-official`):
  scaffolding (`init_skill.py`), packaging, `quick_validate.py`, and a full
  eval framework (`run_eval.py`, `run_loop.py`, `aggregate_benchmark.py`,
  grader/comparator/analyzer agents, HTML eval viewer).
- `skills-ref validate` (open-standard reference validator) for interop
  checks on anything shared outside Claude Code.
- `scripts/trigger_eval.py` measures a skill's trigger evals the way a real session
  sees it, and `scripts/trigger_ab.py` A/B tests a changed description on it; the
  eval convention covers both. The plugin's own `run_eval.py` is not used for
  triggers.
- `scripts/procguard.py` is the spawn guard every process-starting skill copies.
  `scripts/check_spawns.py` lints spawns, or with `--inventory` lists every spawn
  site.
- `scripts/check_portable.py` lints Python scripts for constructs that break on Windows.
  It does not read shell, PowerShell or cmd files; review those by hand.

## Cross-OS scripts

Skills are built on macOS and must keep working there. A new or edited script also
runs on Windows wherever that costs little rework, and on Linux when it comes free.
The portable forms change nothing on macOS. `references/cross-os.md` has the rules,
and `scripts/check_portable.py <paths>` flags their violations in the files an edit
touches. Pre-existing findings in files an edit does not touch can stay.
