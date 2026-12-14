#!/usr/bin/env python3
"""PostToolUse(Write|Edit) check for skill, subagent and command descriptions.
Purpose: check a skill, subagent or command description right after it is written.
Radius: PostToolUse on the file-write tools for a SKILL.md or an agents/ or commands/ markdown file; reports, never blocks.

Fires after a write whose path is a SKILL.md, or a markdown file directly under
an agents/ or commands/ folder, and checks that file's frontmatter description
with skill-design's check_descriptions.py, so the rule lives in one place:
at most 1000 characters (the house cap, inside the standard's 1024), and no ': '
in a plain scalar. Both pass Claude Code silently and break stricter parsers
(Copilot's skill loader, strict YAML), which is why an agent editing one never
notices on its own.

A violation exits 2, which returns stderr to the agent so it is fixed now.
Footgun, verified: exit 1 is swallowed silently, so failures use 2.

Paths with a `tests` or `fixtures` component are skipped, because test fixtures
carry deliberately invalid skills. The checker is found at
~/.claude/skills/skill-design/scripts/check_descriptions.py, or at the path in
SKILL_DESCRIPTION_CHECKER. Stdlib only, no network. A violation blocks (exit 2); a failure of the
hook itself (a missing checker, input that is not JSON, an unreadable file, a crash) never blocks a
write: _fail.report shows the user a systemMessage naming the hook, logs it, and exits 0. A path
that is not a skill, agent or command definition is silent.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _fail  # noqa: E402

HOOK = "skill_description_lint.py"


def checker_path() -> Path:
    override = os.environ.get("SKILL_DESCRIPTION_CHECKER")
    if override:
        return Path(override)
    return Path.home() / ".claude" / "skills" / "skill-design" / "scripts" / "check_descriptions.py"


def load_checker(path: Path):
    spec = importlib.util.spec_from_file_location("check_descriptions", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve the module through sys.modules
    spec.loader.exec_module(module)
    return module


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError as exc:
        _fail.report(HOOK, f"hook input is not JSON ({exc})")

    fp = (payload.get("tool_input") or {}).get("file_path", "")
    if not fp:
        return 0
    path = Path(fp)
    described = path.name == "SKILL.md" or (path.suffix == ".md" and path.parent.name in ("agents", "commands"))
    if not described or {"tests", "fixtures"} & set(path.parts) or not path.is_file():
        return 0
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        return 0   # a plain document under some project's agents/ folder, not a definition

    checker = checker_path()
    if not checker.is_file():
        _fail.report(HOOK, f"the description checker {checker} is missing, so {path} was not checked",
                     next_step="install skill-design's check_descriptions.py there, or set SKILL_DESCRIPTION_CHECKER")
    cd = load_checker(checker)
    desc = cd.parse_description(text)
    found = cd.problems(desc)
    if not found:
        return 0

    length = len(desc.text) if desc.text is not None else 0
    print(
        f"skill-description [FAIL]: {path} - description is {length} characters; "
        f"{'; '.join(found)}. Trim it without dropping its trigger clauses, then confirm "
        f"with: python3 {checker} {path}",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        _fail.report(HOOK, exc)  # a hook bug never blocks a skill write, but the user hears of it
