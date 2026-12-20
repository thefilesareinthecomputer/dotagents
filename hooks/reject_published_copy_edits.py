#!/usr/bin/env python3
"""PreToolUse hook: refuse edits to published verbatim copies.
Purpose: refuse edits to published copies another repo owns and republishes.
Radius: PreToolUse on the file-write tools; refuses a write under a listed published-copy folder.

Some directories hold COPIES of files owned by another repo. They are
refreshed wholesale by a publisher, so an edit made here is erased by the
next republish - and worse, it silently reverts on a refresh long after
anyone remembers making it. The rule is that a change goes to the owner
repo and arrives back by republishing.

The rule already exists in prose (this repo's AGENTS.md says "Never edit
... anything under skills/"). Prose loses: it sits in context and nothing
consults it at the moment an obvious bug is sitting in an open file. On
2026-08-30 the rule was violated twice in one session by an agent that
could quote it. This hook interposes between the decision and the effect,
which prose cannot do.

A directory qualifies when its contents are produced by a generator rather
than authored in place. Three signals say so, and none of them names a
station, an account or a repo - this file travels, so the values live
outside it:

  MARKERS        a publisher leaves one of these in the directory it owns.
                 Any ancestor carrying one makes the target a published copy.
  MIRROR_SEGMENT a publication target is conventionally named `<name>-mirror`.
                 The whole tree is a copy; nothing in it is authored.
  PATHS_FILE     station-specific fragments for a published directory whose
                 publisher leaves no marker. One per line, `#` comments
                 allowed, read beside this hook and never committed with it.

Exit 2 blocks the call and feeds stderr back to the model.
Any internal error (unreadable input, an unreadable sidecar or ancestor folder) refuses the
write through _fail.block and names the hook, since a guard that cannot check must not let the
write through.
"""
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

# A publisher's own bookkeeping, left in the directory it refreshes. Their
# presence is the claim "this folder's contents come from somewhere else".
MARKERS = (".sources", ".published-copy")

# `<name>-mirror` is a publication target by convention, so the whole tree is
# a copy. Matched on a whole path segment: `foo-mirror/x` hits, `mirrors/x`
# and `foo-mirrored/x` do not.
MIRROR_SEGMENT = re.compile(r"(?:^|/)[^/]+-mirror(?:/|$)")

# Basenames authored INSIDE a published directory rather than published into
# it: the folder's own instructions to the local agent, and the publisher's
# source map. Allowed only at the root of the marked directory - a file of the
# same name one level down is published content like anything else.
ALLOWED_BASENAMES = {"AGENTS.md", "CLAUDE.md", ".sources", ".published-copy"}

# Station-specific fragments. A directory published by a tool that leaves no
# marker has nothing generic to match on, and the path that identifies it is a
# local constant - so it lives in a sidecar this file merely reads. No environment
# variable moves it; a leading `--paths-file PATH` exists for the tests only.
PATHS_FILE = Path(__file__).resolve().with_name("published-copy-paths.txt")
if len(sys.argv) >= 3 and sys.argv[1] == "--paths-file":
    PATHS_FILE = Path(sys.argv[2])

EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}


def fail_helper():
    """The shared failure helper, loaded from this folder; a hook that cannot load it still refuses."""
    try:
        spec = importlib.util.spec_from_file_location("_fail", Path(__file__).with_name("_fail.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as exc:
        print(f"blocked: reject_published_copy_edits.py could not load _fail.py ({type(exc).__name__}), so it "
              "refuses this call rather than let it through unchecked. Next step: restore _fail.py beside the "
              "hook, or the user switches the hook off in the harness's hook settings until it is fixed.",
              file=sys.stderr)
        sys.exit(2)


def station_fragments():
    """Path fragments from the sidecar. Missing file means no station entries,
    which is the correct state on a machine that publishes nothing."""
    try:
        lines = PATHS_FILE.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []                  # the sidecar is optional; any other failure to read it is an error
    out = []
    for line in lines:
        entry = line.strip()
        if entry and not entry.startswith("#"):
            out.append(entry.replace(os.sep, "/"))
    return out


def marked_ancestor(posix):
    """The nearest ancestor directory carrying a publisher marker, or None.
    The target itself is not considered: a marker file is not published by the
    tool that writes it."""
    for parent in Path(posix).parents:
        for marker in MARKERS:
            # os.stat, not Path.exists: since Python 3.14 exists() returns False on a permission
            # error, which would pass an unreadable ancestor silently. Only "not there" is absent;
            # any other error propagates and the guard reports it.
            try:
                os.stat(parent / marker)
            except (FileNotFoundError, NotADirectoryError):
                continue
            return parent
    return None


def verdict(posix):
    """(reason, marked_root) when the path is a published copy, else None."""
    for fragment in station_fragments():
        if fragment in posix:
            return ("a published verbatim copy, refreshed wholesale by its "
                    "publisher", None)
    if MIRROR_SEGMENT.search(posix):
        return ("inside a publication target, which is refreshed wholesale "
                "from its source repo", None)
    root = marked_ancestor(posix)
    if root is not None:
        return ("a published verbatim copy, in a directory carrying a "
                "publisher marker", root)
    return None


def target_paths(payload):
    """Every filesystem path this call would write to."""
    ti = payload.get("tool_input") or {}
    out = []
    for key in ("file_path", "notebook_path", "path"):
        if ti.get(key):
            out.append(str(ti[key]))
    for edit in ti.get("edits") or []:
        if isinstance(edit, dict) and edit.get("file_path"):
            out.append(str(edit["file_path"]))
    return out


def main():
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict):
        raise ValueError("stdin is not a JSON object")
    if payload.get("tool_name") not in EDIT_TOOLS:
        return 0

    for raw in target_paths(payload):
        path = os.path.realpath(os.path.expanduser(raw))
        posix = path.replace(os.sep, "/")
        found = verdict(posix)
        if found is None:
            continue
        why, root = found
        # The folder's own files are authored in place, but only at its root.
        if root is not None and Path(posix).name in ALLOWED_BASENAMES \
                and Path(posix).parent == root:
            continue
        sys.stderr.write(
            f"REFUSED: {raw}\n"
            f"That file is {why}.\n\n"
            "An edit here is erased by the next republish, and it "
            "reverts silently rather than conflicting, so the fix "
            "looks done and is not.\n\n"
            "Do this instead:\n"
            "  1. Send the change to the owning agent (agent-mail).\n"
            "  2. Have it applied and confirmed non-breaking there.\n"
            "  3. Republish, which copies it back verbatim.\n\n"
            "If the difference is a deliberate publish-time "
            "transform rather than a fix, add it to the publisher's "
            "transform list so it survives every republish.\n"
        )
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # an error of its own refuses the edit
        fail_helper().block("reject_published_copy_edits.py", exc)
