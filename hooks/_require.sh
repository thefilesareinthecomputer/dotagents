#!/usr/bin/env bash
# Sourced by the shell hooks that depend on external programs or companion files.
# No hook fails open and no hook failure is silent. A hook whose work does not
# apply to a call (another tool, no match, no file path) exits 0 in silence; a
# hook that CANNOT do its work calls hook_fail, which depends on what the hook is:
#   HOOK_KIND=guard (default)  a hook that can block: stderr names the hook and
#     the cause, exit 2, so the call is refused rather than let through unchecked.
#   HOOK_KIND=advisory         a hook that only informs: a systemMessage for the
#     user on stdout, exit 0, so a broken notice never stops the session.
# Both append one JSON line {"ts","hook","kind","what"} to
# ${XDG_STATE_HOME:-$HOME/.local/state}/agent-hooks/failures.log, the log
# _fail.py writes; a log that cannot be written is said on stderr. JSON is built
# with printf because jq may be the missing program, and `what` must be a fixed
# string written in the hook; characters outside [A-Za-z0-9 ._:,()/=-] are
# dropped from it so the JSON stays well formed.
# A machine missing a station dependency (jq, perl, python3) is refused every
# call a guard covers until the dependency is installed; recovery is a package
# install, not an edit through the agent.
# Usage, first thing after the shebang comment (the fallback runs when this file
# itself cannot be sourced; HOOK_KIND is set before the source line):
#   HOOK_KIND=guard
#   . "$(dirname "$0")/_require.sh" 2>/dev/null || { echo "blocked: $(basename "$0") could not check this call (_require.sh is missing), so it refuses it rather than let it through unchecked. Next step: fix the hook, or the user switches it off in the harness's hook settings until it is fixed; never retry the call another way." >&2; exit 2; }
#   require_deps jq perl

hook_fail() {
  local what hook kind log ts
  what=$(printf '%s' "$1" | LC_ALL=C tr -cd 'A-Za-z0-9 ._:,()/=-')
  hook=$(printf '%s' "${0##*/}" | LC_ALL=C tr -cd 'A-Za-z0-9._-')
  kind=failed; [ "${HOOK_KIND:-guard}" = guard ] && kind=blocked
  log="${XDG_STATE_HOME:-${HOME:-/nonexistent}/.local/state}/agent-hooks/failures.log"
  ts=$(date +%Y-%m-%dT%H:%M:%S 2>/dev/null)
  if mkdir -p "${log%/*}" 2>/dev/null \
    && printf '{"ts":"%s","hook":"%s","kind":"%s","what":"%s"}\n' "$ts" "$hook" "$kind" "$what" >> "$log" 2>/dev/null; then
    :
  else
    echo "$hook: could not write the hook failure log $log" >&2
  fi
  if [ "$kind" = blocked ]; then
    echo "blocked: $hook could not check this call ($what), so it refuses it rather than let it through unchecked. Next step: fix the hook, or the user switches it off in the harness's hook settings until it is fixed; never retry the call another way." >&2
    exit 2
  fi
  printf '{"systemMessage": "%s failed and did not do its job (%s). Next step: tell the user; the hook needs fixing.", "suppressOutput": true}\n' "$hook" "$what"
  exit 0
}

# hook_decision REASON_ID: a guard's decision log (the hook standard, H5.4). Appends one JSON line
# {"ts","hook","reason"} per refusal to agent-hooks/<hook name without its extension>.log under the
# state folder, and never any payload text, so block rates and false blocks can be counted. The log
# shrinks here: the write that takes it past 1 MiB cuts it to its newest 2000 lines. A log that
# cannot be written is said on stderr and the refusal still stands.
hook_decision() {
  local id hook log ts size
  id=$(printf '%s' "$1" | LC_ALL=C tr -cd 'a-z0-9-')
  hook=$(printf '%s' "${0##*/}" | LC_ALL=C tr -cd 'A-Za-z0-9._-')
  log="${XDG_STATE_HOME:-${HOME:-/nonexistent}/.local/state}/agent-hooks/${hook%.*}.log"
  ts=$(date +%Y-%m-%dT%H:%M:%S 2>/dev/null)
  if mkdir -p "${log%/*}" 2>/dev/null \
    && printf '{"ts":"%s","hook":"%s","reason":"%s"}\n' "$ts" "$hook" "$id" >> "$log" 2>/dev/null; then
    size=$(wc -c < "$log" 2>/dev/null | tr -d ' ')
    case "$size" in ''|*[!0-9]*) size=0 ;; esac
    if [ "$size" -gt 1048576 ]; then
      tail -n 2000 "$log" > "$log.trim" 2>/dev/null && mv -f "$log.trim" "$log" 2>/dev/null \
        || echo "$hook: could not trim its decision log $log" >&2
    fi
  else
    echo "$hook: could not write its decision log $log" >&2
  fi
}

# hook_patterns FILE [tasks]: sets HOOK_PATTERNS to the patterns of a pattern file (one ERE per line; blank
# lines and # comment lines dropped). With "tasks", the pattern line right after a
# "# @tasks-ok" marker line is dropped too: those patterns stay silent for files under a
# tasks/ folder, where honest status words belong. Fails the hook when the file cannot be
# read or holds no patterns, so a missing list is never read as "nothing to match". Call it
# directly, never inside $( ): hook_fail exits, and inside a substitution that ends only the
# substitution.
hook_patterns() {
  HOOK_PATTERNS=$(awk -v tasks="${2:-}" '
    /^# @tasks-ok[[:space:]]*$/ { if (tasks != "") skip = 1; next }
    /^#/ || /^[[:space:]]*$/ { next }
    skip { skip = 0; next }
    { print }' "$1" 2>/dev/null) || hook_fail "the pattern file cannot be read"
  [ -n "$HOOK_PATTERNS" ] || hook_fail "the pattern file holds no patterns"
}

# require_deps NAME... fails the hook (hook_fail) when any named program is
# missing from PATH. Names come from the hook's own argument list, never from
# tool input, and a name with any character outside [A-Za-z0-9_.-] is skipped.
require_deps() {
  local missing="" dep
  for dep in "$@"; do
    case "$dep" in *[!A-Za-z0-9_.-]*) continue ;; esac
    command -v "$dep" >/dev/null 2>&1 || missing="$missing $dep"
  done
  [ -z "$missing" ] && return 0
  hook_fail "dependency missing:$missing"
}
