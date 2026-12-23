# The shared README standard

The rules a repo's `README.md` follows. Four skills apply them, each citing a rule by id (`R2.1`) and keeping only what is particular to it:

- `skills/notes/references/doc-roles.md`: where a README sits among the root docs.
- `skills/proofread/SKILL.md`: doc mode reads a README against these rules.
- `skills/repo/SKILL.md`: `audit` checks R3.1 and R3.2 mechanically.
- `skills/tool-design/references/cli/guide.md`: a program that ships in a repo is documented under R3.

A rule is stated here and nowhere else. Where a skill says more on the same point, the skill holds the detail and the rule stays here.

## R1. What the README is

1. The README is the use guide, written for a reader who is not the author: what the repo is, how to run it, how to use what it ships.
2. It stays at roster level: it names the parts and links to each one's own file, and does not restate how each works. Rationale, gotchas, internals and status belong in working notes.
3. An architecture section belongs in the README when the mechanism is what the reader operates, such as a sync model, a protocol or a data flow.
4. The one-line split: the README says how to use the thing, the SPEC says what it is. What a SPEC holds is set in `skills/notes/references/doc-roles.md`.

## R2. Reading order

A newcomer reads from the top and stops once they have enough, so the order does the progressive disclosure.

1. One or two sentences: what it is and who it is for.
2. A quick start or quick reference to copy: install, the first command, the few uses most readers need.
3. When the repo has a command-line surface, the section in R3.
4. The commands or parts, at roster level, each linking to its own file for depth.
5. Depth last: configuration, the mechanism when the reader operates it (R1.3), troubleshooting.
6. Anything a newcomer needs before a step works, such as a prerequisite or a required setting, comes before that step.

## R3. The CLI section

1. A repo with a command-line surface has a section titled exactly "How to drive this repo's CLI".
2. It sits directly after the intro, install and quick start.
3. It shows a person how to operate the repo by hand, beside the agent that usually runs it: each command a person would run, what it does, and how to read its output and exit codes.
4. A command that install, setup or onboarding needs also appears in the earlier sections, where the reader needs it.
5. A repo with many commands names them in the section and links each to its own file.
6. Mechanical check: `repo.py audit` reports a missing section or a late position as `layout.readme_cli_section`. It checks R3.1 and R3.2 only; R3.3 to R3.5 need a reader.

## R4. Form

1. Headings a reader can scan.
2. Plain prose that reads naturally in order.
3. Every command is copyable as shown.

## R5. Installing a uv tool

1. A public repo that ships a uv tool documents two install lanes, in both Install and Updating, each pinned to a release tag:
   - from the remote, with no clone: `uv tool install git+https://github.com/<owner>/<repo>@v<version>`;
   - from a local clone: `git checkout v<version>`, then `uv tool install --reinstall .`.
2. A private repo documents the local lane only, since the remote lane needs public access.
3. Neither lane uses `-e`, and the README says why: an editable install runs from the source folder, so a branch switch, an edit or a moved folder changes or breaks the tool, and harnesses that sandbox tools refuse it.
4. The repo tags a release for each version it ships, so the remote lane has a tag to pin.
5. `uv tool install` ignores `uv.lock` in both lanes and resolves the newest version of every dependency, so the repo commits the lock exported as `constraints.txt` (`uv export --format requirements-txt --no-hashes --no-emit-project --all-extras`) and both lanes pass it with `-c`: the remote lane the tagged copy's raw URL, the local lane `-c constraints.txt`. CI refuses a release whose copy is older than the lock.
