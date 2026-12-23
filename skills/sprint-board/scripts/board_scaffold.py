#!/usr/bin/env python3
"""Emit a structurally correct sprint-board markdown file from a spine.

EXECUTE this script; do not read it into context. It owns everything mechanical -
heading levels, ID assignment and regime, parent lines, dependency lines, fence
widths, separators, block skeletons - so the agent only ever writes prose into
the blocks. Output is deterministic: the same spine always produces the same
bytes.

    python3 board_scaffold.py SPINE.json [-o BOARD.md]

Spine shape (ids optional; titles required):

    {"epics": [
      {"id": "123456", "title": "Reporting Stability", "features": [
        {"title": "Delivery Reliability", "depends": ["234567"], "stories": [
          {"title": "Detect dropped jobs"}
        ]}
      ]}
    ]}

Any id present is preserved exactly. Missing ids are assigned: NNNNnn when the
spine already contains real six-digit ids, otherwise a zero-padded counter from
000000. Exit 0 on success, 2 on a malformed spine.

An item may also carry its body, so a whole board is written in one run and the
prose never has to be pasted into blocks by hand. Add a "body" object to the item;
an item without one gets the empty template. Lists are lists of strings.

    epic     outcome, question, out_of_scope[], end_state[], evidence[]
    feature  purpose, activities[], criteria[{"text", "stories": [ids]}], scope,
             owner, contributors
    story    request (optional), story, approach[], criteria[], validation[], done[]

A body with an unknown key, a missing key or a value of the wrong shape exits 2,
naming the item and the key.
"""

import argparse
import json
import re
import sys
from pathlib import Path

REAL_ID_RE = re.compile(r"^\d{6}$")
SCRATCH_ID_RE = re.compile(r"^0{2}\d{4}$")

EPIC_BODY = """**OUTCOME**:

**PRIMARY QUESTION ANSWERED**:

**OUT OF SCOPE**:
-

**END STATE**:
-

**COMPLETION EVIDENCE**:
- """

FEATURE_BODY = """**PURPOSE**:

**KEY ACTIVITIES**:
- [ ]

**ACCEPTANCE CRITERIA**:
- [ ] Criterion 1 (STORY-{TRACE})

**SCOPE BOUNDARY**:

**PRIMARY OWNER**:
**CONTRIBUTORS**: """

STORY_BODY = """**ORIGINAL REQUEST**:
{The ask in the requester's own terms. Omit where the item came from the decomposition.}

**USER STORY**:
As a ({role} OR {team}), (I OR we) need {new functionality}. This is due to \
{business case}. To achieve this functionality, (I OR we) will \
{development actions}. This will enable {downstream functionality}.

**DEVELOPMENT APPROACH**:
- [ ] Step 1:
- [ ] Step n: """

STORY_AC = """- [ ] Criterion 1
- [ ] Criterion n

**VALIDATION**:
_Starter queries, adapt or extend as needed._
- [ ] Query or command evidencing a criterion:
- [ ] Step that cannot be queried: an approval, a deploy, a confirmation

**DEFINITION OF DONE**:
- [ ] Evidence linked:
- [ ] Reviewed and approved by {role}
- [ ] Stored in {location}
- [ ] Impacted documentation updated, or confirmed unaffected"""


class SpineError(ValueError):
    pass


# The keys a "body" takes per level, in template order: text is one string, list is a list of strings.
BODY_KEYS = {
    "epic": (("outcome", "text"), ("question", "text"), ("out_of_scope", "list"), ("end_state", "list"),
             ("evidence", "list")),
    "feature": (("purpose", "text"), ("activities", "list"), ("criteria", "criteria"), ("scope", "text"),
                ("owner", "text"), ("contributors", "text")),
    "story": (("request", "text"), ("story", "text"), ("approach", "list"), ("criteria", "list"),
              ("validation", "list"), ("done", "list")),
}
OPTIONAL_BODY_KEYS = {"request"}


STORY_ID_RE = re.compile(r"^(STORY-)?(\d{6}|NNNN\d{2})$", re.IGNORECASE)


def checked_text(where, name, value, one_line=False):
    """Refuse text the board cannot hold as written: a line of four backticks closes the block it sits
    in, so what follows would be read as new items; a one-line field takes one line; and a character
    with no UTF-8 form cannot be written at all. Lines are split the way the board's readers split them."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise SpineError(f"{where}: {name!r} holds a character that cannot be written as UTF-8; remove it")
    lines = value.splitlines()
    if one_line and len(lines) > 1:
        raise SpineError(f"{where}: {name!r} must be one line")
    for line in lines:
        if line.strip().startswith("````"):
            raise SpineError(f"{where}: {name!r} holds a line of four backticks, which would close its block; "
                             "use a three-backtick block inside a field")


def checked_body(kind, node):
    """The item's body with every key checked, or None when the item carries none."""
    body = node.get("body")
    if body is None:
        return None
    where = f"{kind.upper()}-{node['_id']} body"
    names = [name for name, _ in BODY_KEYS[kind]]
    if not isinstance(body, dict):
        raise SpineError(f"{where}: must be an object with the keys {', '.join(names)}")
    for key in body:
        if key not in names:
            raise SpineError(f"{where}: unknown key {key!r}; the keys are {', '.join(names)}")
    for name, shape in BODY_KEYS[kind]:
        if name not in body:
            if name in OPTIONAL_BODY_KEYS:
                continue
            raise SpineError(f"{where}: missing {name!r}; the keys are {', '.join(names)}")
        value = body[name]
        if shape == "text":
            if not isinstance(value, str) or not value.strip():
                raise SpineError(f"{where}: {name!r} must be a non-empty string")
            checked_text(where, name, value, one_line=name in ("owner", "contributors"))
        elif shape == "list":
            if not isinstance(value, list) or not value or not all(isinstance(v, str) and v.strip() for v in value):
                raise SpineError(f"{where}: {name!r} must be a list of non-empty strings")
            for item in value:
                checked_text(where, name, item)
        else:
            ok = isinstance(value, list) and value and all(
                isinstance(c, dict) and isinstance(c.get("text"), str) and c["text"].strip()
                and isinstance(c.get("stories"), list) and c["stories"]
                and all(isinstance(i, str) and STORY_ID_RE.match(i.strip()) for i in c["stories"]) for c in value)
            if not ok:
                raise SpineError(f"{where}: {name!r} must be a list of objects, each with 'text' and a "
                                 "non-empty 'stories' list of story ids (six digits or NNNNnn, with or "
                                 "without the STORY- prefix)")
            for c in value:
                extra = sorted(set(c) - {"text", "stories"})
                if extra:
                    raise SpineError(f"{where}: a criterion has the unknown key {extra[0]!r}; its keys are text and stories")
                checked_text(where, name, c["text"])
    return body


def boxes(lines):
    return "\n".join(f"- [ ] {str(line).strip()}" for line in lines)


def bullets(lines):
    return "\n".join(f"- {str(line).strip()}" for line in lines)


def story_ref(ident):
    ident = str(ident).strip()
    return ident if ident.upper().startswith("STORY-") else f"STORY-{ident}"


def epic_body(body):
    return (f"**OUTCOME**:\n{body['outcome'].strip()}\n\n"
            f"**PRIMARY QUESTION ANSWERED**:\n{body['question'].strip()}\n\n"
            f"**OUT OF SCOPE**:\n{bullets(body['out_of_scope'])}\n\n"
            f"**END STATE**:\n{bullets(body['end_state'])}\n\n"
            f"**COMPLETION EVIDENCE**:\n{bullets(body['evidence'])}")


def feature_body(body):
    criteria = "\n".join(
        f"- [ ] {c['text'].strip()} ({', '.join(story_ref(i) for i in c['stories'])})" for c in body["criteria"])
    return (f"**PURPOSE**:\n{body['purpose'].strip()}\n\n"
            f"**KEY ACTIVITIES**:\n{boxes(body['activities'])}\n\n"
            f"**ACCEPTANCE CRITERIA**:\n{criteria}\n\n"
            f"**SCOPE BOUNDARY**:\n{body['scope'].strip()}\n\n"
            f"**PRIMARY OWNER**: {body['owner'].strip()}\n**CONTRIBUTORS**: {body['contributors'].strip()}")


def story_bodies(body):
    request = f"**ORIGINAL REQUEST**:\n{body['request'].strip()}\n\n" if body.get("request") else ""
    description = (f"{request}**USER STORY**:\n{body['story'].strip()}\n\n"
                   f"**DEVELOPMENT APPROACH**:\n{boxes(body['approach'])}")
    acceptance = (f"{boxes(body['criteria'])}\n\n"
                  f"**VALIDATION**:\n_Starter queries, adapt or extend as needed._\n{boxes(body['validation'])}\n\n"
                  f"**DEFINITION OF DONE**:\n{boxes(body['done'])}")
    return description, acceptance


def walk(spine):
    """Flatten the spine into (kind, node, parent_node) in document order."""
    if not isinstance(spine, dict) or "epics" not in spine:
        raise SpineError("spine must be an object with an 'epics' list")
    if not isinstance(spine["epics"], list) or not spine["epics"]:
        raise SpineError("'epics' must be a non-empty list")
    out = []
    for epic in spine["epics"]:
        require_title(epic, "epic")
        out.append(("epic", epic, None))
        for feature in epic.get("features", []) or []:
            require_title(feature, "feature")
            out.append(("feature", feature, epic))
            for story in feature.get("stories", []) or []:
                require_title(story, "story")
                out.append(("story", story, feature))
    return out


def require_title(node, kind):
    if not isinstance(node, dict):
        raise SpineError(f"each {kind} must be an object")
    if not str(node.get("title", "")).strip():
        raise SpineError(f"every {kind} needs a non-empty 'title'")
    checked_text(f"{kind} {str(node['title']).strip()[:40]!r}", "title", str(node["title"]), one_line=True)


def assign_ids(nodes):
    """Fill in missing ids under the regime the spine implies."""
    given = [str(n.get("id")).strip() for _, n, _ in nodes if n.get("id")]
    for ident in given:
        if not REAL_ID_RE.match(ident) and not re.match(r"^NNNN\d{2}$", ident):
            raise SpineError(
                f"id {ident!r} is neither a six-digit number nor an NNNNnn placeholder"
            )
    if len(set(given)) != len(given):
        raise SpineError("spine contains duplicate ids")

    gapfill = any(REAL_ID_RE.match(i) and not SCRATCH_ID_RE.match(i) for i in given)
    used = set(given)
    counter = 0
    for _, node, _ in nodes:
        if node.get("id"):
            node["_id"] = str(node["id"]).strip()
            continue
        while True:
            counter += 1
            ident = f"NNNN{counter:02d}" if gapfill else f"{counter - 1:06d}"
            if ident not in used:
                break
        used.add(ident)
        node["_id"] = ident
    return gapfill


def depends_line(node):
    """The predecessor line, or nothing at all.

    Parent is the only link an item must declare. A predecessor is written only
    where something blocks the start, so an item with none carries no line rather
    than a line reading "none".
    """
    deps = node.get("depends") or []
    if isinstance(deps, str):
        deps = [deps]
    cleaned = [str(d).strip() for d in deps if str(d).strip()]
    return f"- Predecessor: {', '.join(cleaned)}\n" if cleaned else ""


def render(spine):
    nodes = walk(spine)
    assign_ids(nodes)
    # A feature criterion names the story that satisfies it, so the stub carries
    # the feature's first real child rather than a number nothing resolves to.
    first_child = {}
    for kind, node, parent in nodes:
        if kind == "story" and parent is not None:
            first_child.setdefault(id(parent), node["_id"])
    parts = []
    for kind, node, parent in nodes:
        ident = node["_id"]
        title = str(node["title"]).strip()
        body = checked_body(kind, node)
        if kind == "epic":
            parts.append(
                f"# EPIC-{ident}\n"
                f"- [ ] {title}\n\n"
                f"**DESCRIPTION**\n````\n{epic_body(body) if body else EPIC_BODY}\n````\n"
            )
        elif kind == "feature":
            parts.append(
                f"## FEATURE-{ident}\n"
                f"- [ ] {title}\n"
                f"- Owner: \n"
                f"- State: New\n"
                f"- Parent: EPIC-{parent['_id']}\n"
                f"{depends_line(node)}\n"
                f"**DESCRIPTION**\n````\n"
                f"{feature_body(body) if body else FEATURE_BODY.replace('{TRACE}', first_child.get(id(node), '000000'))}"
                f"\n````\n\n"
                f"**COMMENTS**\n````\n````\n"
            )
        else:
            description, acceptance = story_bodies(body) if body else (STORY_BODY, STORY_AC)
            parts.append(
                f"### STORY-{ident}\n"
                f"- [ ] {title}\n"
                f"- Owner: \n"
                f"- State: New\n"
                f"- Created date: \n"
                f"- Started date: \n"
                f"- Closed date: \n"
                f"- Parent: FEATURE-{parent['_id']}\n"
                f"{depends_line(node)}"
                f"- Branch: \n\n"
                f"**DESCRIPTION**\n````\n{description}\n````\n\n"
                f"**ACCEPTANCE CRITERIA**\n````\n{acceptance}\n````\n\n"
                f"**COMMENTS**\n````\n````\n\n"
                f"**COMMENT DRAFTS**\n````\n````\n"
            )
    return "\n---\n\n".join(parts)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Scaffold a sprint-board markdown file.")
    ap.add_argument("spine", help="path to the spine JSON file")
    ap.add_argument("-o", "--output", help="write here instead of stdout")
    ap.add_argument("--force", action="store_true",
                    help="overwrite --output if it already exists")
    args = ap.parse_args(argv)

    path = Path(args.spine)
    if not path.is_file():
        print(f"error: no such file: {path}", file=sys.stderr)
        return 2
    try:
        spine = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"error: spine is not valid JSON: {exc}", file=sys.stderr)
        return 2
    try:
        text = render(spine)
    except SpineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.output:
        out = Path(args.output)
        # A board carries tracker IDs and hand edits. Refuse rather than
        # truncate: the scaffolder cannot know what it would be replacing.
        if out.exists() and not args.force:
            print(f"error: {out} exists; pass --force to overwrite",
                  file=sys.stderr)
            return 2
        out.write_bytes((text + "\n").encode("utf-8"))
    else:
        sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; board text often is
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
