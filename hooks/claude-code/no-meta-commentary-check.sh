#!/usr/bin/env bash
# PostToolUse(Write|Edit|MultiEdit|NotebookEdit) - advisory only,
# NEVER blocks. The second half of no-meta-commentary.sh.
#
# It fires ONLY for a file the pre-side flagged in this session, and asks one
# question the pre-side cannot: did the phrase survive into the file as saved.
# Every other write is silent and touches no disk, so this is not a second scan
# of the same text - it is the check that the reminder was acted on or knowingly
# declined. The flag is one-shot: cleared on the first check either way, so a
# file cannot nag twice.
#
# Non-blocking agent-visible text goes through PostToolUse `additionalContext`.
# Bare stderr at exit 0 is swallowed by the harness (verified footgun, see
# memory_lint.py) - a hook that only prints there is a hook nobody reads.
#
# Never blocks, and never fails silently: a write nothing flagged exits 0 in silence;
# a missing jq, a missing or empty pattern file, a payload that does not parse, a flag
# file it cannot read or a saved file it cannot read prints a systemMessage and logs
# the failure (see _require.sh). A file under a tasks/ folder is checked against the
# same list as the pre-side, minus the patterns marked "# @tasks-ok".

set -u
HOOK_KIND=advisory
. "$(dirname "$0")/_require.sh" 2>/dev/null || { printf '{"systemMessage": "%s failed and did not do its job (_require.sh is missing). Next step: tell the user; the hook needs fixing.", "suppressOutput": true}\n' "${0##*/}"; exit 0; }
require_deps jq

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)" || hook_fail "the hook folder cannot be entered"
patfile="$here/no-meta-commentary.patterns"
[ -f "$patfile" ] || hook_fail "the pattern file is missing"

payload="$(cat)"
[ -n "$payload" ] || hook_fail "the payload is empty"
fields="$(printf '%s' "$payload" | jq -r '[.session_id, (.tool_input.file_path // .tool_input.notebook_path // "")] | @tsv' 2>/dev/null)" || hook_fail "jq could not parse the payload"
IFS=$'\t' read -r session file <<EOF
$fields
EOF
[ -n "$file" ] || exit 0

# Was this exact file flagged by the pre-side in this session?
sid="${session//[^A-Za-z0-9._-]/}"
[ -n "$sid" ] || sid="nosession"
[ -n "${XDG_STATE_HOME:-}${HOME:-}" ] || hook_fail "no state folder, since XDG_STATE_HOME and HOME are both unset"
state="${XDG_STATE_HOME:-${HOME:-}/.cache}/no-meta-commentary/$sid"
[ -e "$state" ] || [ -L "$state" ] || exit 0    # nothing flagged this session: silent
{ [ -f "$state" ] && [ ! -L "$state" ]; } || hook_fail "the flag file is not a regular file"
IFS= read -r flagged < "$state" 2>/dev/null || hook_fail "the flag file cannot be read"
rm -f -- "$state" 2>/dev/null || hook_fail "the flag file cannot be removed"   # one-shot: never nag twice
[ "$flagged" = "$file" ] || exit 0

# The write may have been a delete or a rename; and a huge file is not worth
# re-reading for a nudge.
[ -f "$file" ] || exit 0
size="$(stat -f%z -- "$file" 2>/dev/null || stat -c%s -- "$file" 2>/dev/null)" || hook_fail "stat could not read the file size"
case "$size" in ''|*[!0-9]*) hook_fail "stat gave a size that is not a number" ;; esac
[ "$size" -le 204800 ] || exit 0

case "$file" in
  */tasks/*) hook_patterns "$patfile" tasks ;;
  *) hook_patterns "$patfile" ;;
esac
pats="$HOOK_PATTERNS"

# Same stripping as the pre-side: a phrase inside a code span, a fenced block or
# a quotation is being named, not said. The file is read first so an unreadable
# one is said, not mistaken for a clean one.
saved="$(LC_ALL=C sed -e '/^[[:space:]]*```/,/^[[:space:]]*```/d' -e 's/`[^`]*`//g' -e 's/"[^"]*"//g' -- "$file" 2>/dev/null)" || hook_fail "the saved file cannot be read"
hit="$(printf '%s' "$saved" | LC_ALL=C grep -o -i -m1 -E "$pats" 2>/dev/null)"
[ $? -le 1 ] || hook_fail "grep could not run the patterns"
[ -n "$hit" ] || exit 0                         # corrected, or never landed: silent

name="${file##*/}"
jq -n --arg msg "\"$hit\" is still in $name as saved. Move it to the reply or drop it, unless it is genuinely part of the document - in which case it stays and this line is noise." \
  '{hookSpecificOutput: {hookEventName: "PostToolUse", additionalContext: $msg}}' || hook_fail "jq could not write the nudge"
exit 0
