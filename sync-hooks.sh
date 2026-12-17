#!/usr/bin/env bash
# Purpose: install this repo's Claude Code hooks on this machine - the files and their wiring.
# Radius: ~/.claude/hooks (files this script installed earlier; anything else there is left
# alone) and the "hooks" key of ~/.claude/settings.json (entries whose command runs a script
# from ~/.claude/hooks; every other entry is kept). Nothing else.
#
#   bash sync-hooks.sh            copy hooks/ to ~/.claude/hooks, delete files it installed
#                                 before that hooks/ no longer has, write the wiring
#   bash sync-hooks.sh --check    change nothing; exit 1 naming each difference, 0 when none
#   bash sync-hooks.sh --render   print the wiring hooks/manifest.json describes
#   bash sync-hooks.sh --list     print the hook files it copies, one name a line
#   --home DIR                    stand in for the home folder (tests, dry runs)
#
# Copies, not links, unlike sync-skills.sh: a hook runs on every tool call, so a half-edited
# linked file would be live in every session at once. The list of installed files is kept in
# ~/.claude/hooks/.sync-hooks; a file that never came from here (a station-local list such as
# published-copy-paths.txt) is never deleted. Markdown, tests and caches are not hooks and are
# not copied. Exit 0 done or no difference, 1 differences found (--check), 2 bad usage, 3 error.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SRC="$REPO/hooks"
HOME_DIR="$HOME"
MODE=apply
while [ $# -gt 0 ]; do
  case "$1" in
    --check) MODE=check ;;
    --render) MODE=render ;;
    --list) MODE=list ;;
    --home) shift; HOME_DIR="${1:?--home needs a folder}" ;;
    -h|--help) sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "usage: bash sync-hooks.sh [--check | --render | --list] [--home DIR]" >&2; exit 2 ;;
  esac
  shift
done
DEST="$HOME_DIR/.claude/hooks"
SETTINGS="$HOME_DIR/.claude/settings.json"
LIST="$DEST/.sync-hooks"
command -v python3 >/dev/null || { echo "sync-hooks: python3 is required to write the wiring; install it and rerun" >&2; exit 3; }

# The hook files: every regular file directly in hooks/ but markdown, the manifest and dotfiles.
sources() {
  find "$SRC" -maxdepth 1 -type f ! -name '*.md' ! -name 'manifest.json' ! -name '.*' -exec basename {} \; | LC_ALL=C sort
}

# Files installed by the last run (the old seeder's ledger stands in on the first run).
installed() {
  if [ -f "$LIST" ]; then
    cat "$LIST"
  elif [ -f "$DEST/.seed-hooks.json" ]; then
    python3 -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1])).get("files", [])))' "$DEST/.seed-hooks.json"
  fi
}

if [ "$MODE" = list ]; then sources; exit 0; fi

diffs=0
note() { echo "sync-hooks: $*"; diffs=$((diffs + 1)); }

[ "$MODE" = render ] || {
  [ "$MODE" = check ] || mkdir -p "$DEST"
  src_list=$(sources)
  for f in $src_list; do
    if ! cmp -s "$SRC/$f" "$DEST/$f"; then
      if [ "$MODE" = check ]; then note "$f: ${DEST/#$HOME_DIR/~} copy is missing or differs"
      else cp -p "$SRC/$f" "$DEST/$f.sync-new" && mv "$DEST/$f.sync-new" "$DEST/$f" && echo "copied $f"; fi
    fi
  done
  set -f   # ledger names are words, never globs
  for f in $(installed); do
    case "$f" in */*|..*) note "$f: not a plain hook name in the ledger; left alone"; continue ;; esac
    case $'\n'"$src_list"$'\n' in *$'\n'"$f"$'\n'*) continue ;; esac
    [ -e "$DEST/$f" ] || continue
    if [ "$MODE" = check ]; then note "$f: retired, still installed"
    else rm -f "$DEST/$f" && echo "removed $f (retired)"; fi
  done
  set +f
  if [ "$MODE" = apply ]; then
    printf '%s\n' "$src_list" > "$LIST.new" && mv "$LIST.new" "$LIST"
    rm -f "$DEST/.seed-hooks.json"
  elif [ -f "$DEST/.seed-hooks.json" ]; then
    note ".seed-hooks.json: the old seeder's ledger is still there"
  fi
}

# The wiring: render it from the manifest, then (apply) replace the managed entries in settings.json.
set +e
python3 - "$MODE" "$SRC" "$SETTINGS" <<'PY'
import json, os, sys, tempfile
from pathlib import Path

mode, src, settings = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, str(src))
from _input import TOOL_CLASSES  # the one class -> tool-name map
CLASSES = TOOL_CLASSES["claude-code"]
HOME = "~/.claude/hooks"  # the form the harness expands; the live wiring uses it
INTERP = {".py": "python3", ".sh": "bash"}
GUARD_EVENT = "PreToolUse"  # the event whose hooks decide a call; each of its handlers blocks when it fails

def fail(msg):
    print(f"sync-hooks: {msg}", file=sys.stderr)
    sys.exit(3)

try:
    entries = json.loads((src / "manifest.json").read_text())["entries"]
except (OSError, ValueError, KeyError) as e:
    fail(f"hooks/manifest.json could not be read ({e}); fix it and rerun")

wiring = {}
for e in entries:
    script = e["script"]
    if not (src / script).is_file():
        fail(f"the manifest names {script}, which hooks/ does not hold")
    interp = INTERP.get(Path(script).suffix) or fail(f"{script}: no interpreter for its extension")
    for b in e["bindings"]:
        if "sources" in b:
            matcher = "|".join(b["sources"])
        else:
            names = []
            for c in b.get("matcher", []):
                names += CLASSES.get(c) or fail(f"{script}: unknown tool class {c}")
            matcher = "|".join(names)
        hook = {"type": "command", "command": f"{interp} {HOME}/{script}"}
        if "timeout" in b:
            hook["timeout"] = b["timeout"]
        if b["event"] == GUARD_EVENT:
            hook["onFailure"] = "block"   # a guard that crashes, times out or prints garbage refuses the call
        groups = wiring.setdefault(b["event"], [])
        group = next((g for g in groups if g.get("matcher", "") == matcher), None)
        if group is None:
            group = {"matcher": matcher, "hooks": []} if matcher else {"hooks": []}
            groups.append(group)
        group["hooks"].append(hook)

if mode == "render":
    print(json.dumps(wiring, indent=2))
    sys.exit(0)

def managed(cmd):
    return "/.claude/hooks/" in cmd.replace("$HOME/", "~/")

try:
    current = json.loads(settings.read_text()) if settings.exists() else {}
except ValueError as e:
    fail(f"{settings} is not valid JSON ({e}); fix it by hand, then rerun")
kept = {}
for event, groups in (current.get("hooks") or {}).items():
    for g in groups:
        hooks = [h for h in g.get("hooks", []) if not managed(h.get("command", ""))]
        if hooks:
            kept.setdefault(event, []).append({**g, "hooks": hooks})
merged = {ev: kept.get(ev, []) + wiring.get(ev, []) for ev in list(kept) + [e for e in wiring if e not in kept]}

def flat(w):
    # "" and 0 stand for an absent field, so two entries that differ only there still sort
    return sorted((ev, g.get("matcher", ""), h.get("command", ""), h.get("timeout") or 0, h.get("onFailure") or "")
                  for ev, gs in w.items() for g in gs for h in g.get("hooks", []))

have, want = flat(current.get("hooks") or {}), flat(merged)
if have == want:
    sys.exit(0)
if mode == "check":
    # Message shapes are an interface: the seed-drift notice relays only lines of these shapes.
    said = 0
    def say(verb, t, note=""):
        global said
        said += 1
        print(f"sync-hooks: settings.json {verb} {t[0]} {t[1] or '*'} -> {t[2]}" + (f" ({note})" if note else ""))
    held, wanted, explained = {t[:4] for t in have}, {t[:4] for t in want}, set()
    for t in sorted(set(want) - set(have)):
        if t[:4] not in held:
            say("lacks", t)
        else:                       # the entry is there, without the failure behavior the manifest gives it
            say("lacks", t, f"onFailure: {t[4] or 'unset'}")
            explained.add(t[:4])
    for t in sorted(set(have) - set(want)):
        if t[:4] not in wanted:
            say("still has", t)
        elif t[:4] not in explained:
            say("still has", t, "a second time")
    if not said:
        print("sync-hooks: settings.json holds the same hook entry more than once; run bash sync-hooks.sh to rewrite the wiring")
    sys.exit(1)
current["hooks"] = merged
settings.parent.mkdir(parents=True, exist_ok=True)
fd, tmp = tempfile.mkstemp(dir=settings.parent, prefix=".settings.", suffix=".json")
with os.fdopen(fd, "w") as f:
    f.write(json.dumps(current, indent=2) + "\n")
os.replace(tmp, settings)
print(f"wrote the hook wiring into {settings}")
print("restart open Claude Code sessions: one that was open during this write may not honor its permission rules until it restarts")
PY
code=$?
set -e
[ "$code" -le 1 ] || exit "$code"
[ "$code" -eq 1 ] && diffs=$((diffs + 1))
if [ "$MODE" = check ]; then
  [ "$diffs" -eq 0 ] && echo "sync-hooks: ${DEST/#$HOME_DIR/~} and its wiring match hooks/" && exit 0
  echo "sync-hooks: $diffs difference(s); run bash sync-hooks.sh to apply" >&2
  exit 1
fi
