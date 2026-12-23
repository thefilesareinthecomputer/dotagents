"""Shared input contract for offline coverage and live trigger probes."""

from pathlib import Path

from check_descriptions import frontmatter


def is_exempt(skill_md: Path) -> bool:
    """A manual-only skill can have intent examples but cannot auto-fire."""
    lines = frontmatter(skill_md.read_text(encoding="utf-8"))
    if lines is None:
        return False
    for line in lines:
        key, _, value = line.partition(":")
        if key == "disable-model-invocation":
            return value.split("#", 1)[0].strip().lower() == "true"
    return False


def validate_cases(cases):
    if not isinstance(cases, list) or not cases:
        raise ValueError("supply a nonempty list of trigger cases")
    seen = set()
    for n, case in enumerate(cases, 1):
        query = case.get("query") if isinstance(case, dict) else None
        if not isinstance(query, str) or not query.strip() or not isinstance(case.get("should_trigger"), bool):
            raise ValueError(f"case {n} needs a nonblank query and boolean should_trigger")
        if query.strip() in seen:
            raise ValueError(f"case {n} repeats a query, remove the duplicate")
        seen.add(query.strip())
