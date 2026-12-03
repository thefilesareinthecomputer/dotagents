# Hooks folder rules

Every script here is seeded to a station and runs under that station's tools, not this one's.

- **Where a hook lives is its scope, and it lives in exactly one folder.**
  - `hooks/` (this folder): hooks generalized for every harness that has hooks. Each reads its input through `_input.py`, has a test for every harness in its manifest `harnesses` list, and is wired into those harnesses.
  - `hooks/<harness>/` (today `claude-code/`): hooks bound to one harness, because they read its tool input, write its output format, or enforce rules about that harness itself. The folder's own `manifest.json` names the harness.
  - A hook moves from a harness folder to `hooks/` once it is generalized and tested for every harness that has hooks.
  - `seed_hooks.py` refuses a file name found in two folders, since every folder lands flat in one station folder.
  - Shared helpers that are never wired (`_input.py`, `_require.sh`, `procguard.py`, `web_download.py` and the other `_` files) stay here; a hook's own data file lives beside that hook.
- **Tests run a hook as a station holds it**, staged flat with `skills/` beside it by `tests/hook_stage.py`, because the scripts find their helpers in their own folder and the sanitize engine at `../skills/`.
- **Regexes stay plain POSIX ERE plus `\b`, and a distinctive multi-word phrase beats a clever construct.**
  The Bash tool's `grep` is ugrep, a script started from it finds BSD grep, and a seeded hook meets BSD or GNU grep on the next machine.
  An unsupported construct fails by not matching, so the hook exits 0 and looks healthy while detecting nothing.
  Check `grep --version` before concluding that a matching bug is in the pattern.
- **Python runs on the station's `python3`, which on stock macOS is 3.9.**
  A module with a `str | None` annotation starts with `from __future__ import annotations`, and a 3.11 module such as `tomllib` is imported inside a `try` that degrades.
  A hook that crashes on import exits 1, which the harness treats as a pass; `tests/test_python_floor.py` catches the import-time cases.
  Stock 3.9's `compile()` segfaults on deeply nested source where `ast.parse` survives, so code that reads untrusted source walks the syntax tree and never compiles it.
- **A script is seeded only when a `manifest.json` names it**, with its bindings; a companion file (a preamble, a word list, an example list) is copied without a binding.
  The git hooks are not seeded. `dispatch`, the links named after githooks(5) hooks (`pre-commit`, `commit-msg`, `pre-push`, ...) and `install-git-hooks.sh` sit in this folder.
  They are used in place through the global `core.hooksPath` that `install-git-hooks.sh` sets, and every link points at `dispatch`.
  Git runs only files named after its hooks, so the agent hooks here are never run by git.
- **Hook input is harness-specific.** A script reads it through `_input.py` or is marked in the manifest as tested for one harness only; it is never wired into a harness it has no test for.
- **An advisory hook returns context, never a permission decision.**
  A PreToolUse `allow` is a verdict the harness acts on, so a hook that only nudges emits `additionalContext` alone.
- **A hook that starts a process follows the lifecycle standard** ([`../skills/skill-authoring/references/process-lifecycle.md`](../skills/skill-authoring/references/process-lifecycle.md)).
  It spawns through the companion `procguard.py`, and a child meant to outlive the hook runs under `--detached` with a time limit, because the harness's hook timeout never reaches a detached child.
- **Payload text never passes through a shell string operation.**
  A bash `${var//...}` over the incoming text is quadratic in its size, which is how one hook ran for hours on a large write while the harness's 5-second budget silently skipped it.
  Text goes from `jq` straight into the matching command, or the hook is Python; its suite holds a 300 KB write under 2 seconds.
