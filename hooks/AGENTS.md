# Hooks folder rules

Every hook here follows the `tool-design` skill (hook mode): load it before writing or changing a hook, a manifest entry or a hook message.
The rules are in `../skills/tool-design/references/hook/standard.md` and `../lib/standards/tooling.md`; `../skills/tool-design/scripts/check_hooks.py` checks them; run it before `bash sync-hooks.sh`, which installs this folder to ~/.claude/hooks and writes the wiring from manifest.json.
Every hook opens with a `Purpose:` and a `Radius:` line (`../lib/standards/tooling.md` T11).

The git hooks are not here: they live in the sanitize skill (`skills/sanitize/git-hooks/`) and install into git's global ~/.config/git/hooks.

Retired hooks live in `../hooks-archive/`, with `RETIRED.md` saying why each one went. Read it before building a hook, so a retired mistake is not built again.
