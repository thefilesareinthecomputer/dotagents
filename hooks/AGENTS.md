# Hooks folder rules

Every hook here follows the `hook-design` skill: load it before writing or changing a hook, a manifest entry or a hook message.
The rules are in `../skills/hook-design/references/standard.md` and `../lib/standards/tooling.md`; `../skills/hook-design/scripts/check_hooks.py` checks them, and `seed_hooks.py apply` refuses a hook that fails.

The git hooks here are not seeded: `dispatch` and its githooks(5) links (`pre-commit`, `commit-msg`, `pre-push`, ...) run in place through the global `core.hooksPath` that `install-git-hooks.sh` sets.
Git runs only files named after its hooks, so the agent hooks here are never run by git.
