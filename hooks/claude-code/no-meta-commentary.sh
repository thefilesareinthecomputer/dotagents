#!/usr/bin/env bash
# PreToolUse(Write|Edit|MultiEdit|NotebookEdit) - advisory only,
# NEVER blocks. GLOBAL (fires in every project).
#
# The rule is "chat is for chat, not files": commentary about the work, notes
# addressed to the user, and narration of what just happened belong in the reply,
# not in an authored file. The file gets the instruction, the path, the criterion.
#
# This hook does not decide that - no pattern list can. It scans only the text
# ABOUT to be written for a short list of high-precision chat-register shapes
# (no-meta-commentary.patterns) and, on a hit, injects one line naming the phrase.
# The write proceeds either way. A hit is a prompt to look, not a verdict.
#
# Scoped by measurement, not by document class: an earlier version of this rule
# was filed under "deliverables" and so fired on deliverables and nowhere else.
# The paths excluded below are the sites that legitimately QUOTE these phrases
# (the slop catalog, the hooks that carry the list, test fixtures) and the files
# written in first person by design (memory, agent mail).
#
# Never blocks, and never fails silently: a path it does not cover exits 0 in silence;
# a missing jq, a missing or empty pattern file, a payload that does not parse or a
# flag folder that cannot be written prints a systemMessage and logs the failure
# (see _require.sh), so a broken hook is told to the user rather than looking healthy.
# Cheap by construction: one jq pass and one grep over the incoming text only -
# never the whole file - because this runs on every write in every session.
#
# tasks/ is work in progress, so the three patterns marked "# @tasks-ok" in the
# pattern file (honest status words such as "not yet complete") stay silent for a
# file under a tasks/ folder and fire everywhere else; every other pattern fires
# there too.

set -u
HOOK_KIND=advisory
. "$(dirname "$0")/_require.sh" 2>/dev/null || { printf '{"systemMessage": "%s failed and did not do its job (_require.sh is missing). Next step: tell the user; the hook needs fixing.", "suppressOutput": true}\n' "${0##*/}"; exit 0; }
require_deps jq

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)" || hook_fail "the hook folder cannot be entered"
patfile="$here/no-meta-commentary.patterns"
[ -f "$patfile" ] || hook_fail "the pattern file is missing"

# The payload is read once; jq pulls each field raw. The text goes straight
# from jq into the matching pipeline below and never into a bash variable: a
# bash substitution over a large string is quadratic, and an earlier version
# that unescaped a @tsv field that way ran past its 5-second budget on every
# write above a few tens of kilobytes.
payload="$(cat)"
[ -n "$payload" ] || hook_fail "the payload is empty"
session="$(printf '%s' "$payload" | jq -r '.session_id // ""' 2>/dev/null)" || hook_fail "jq could not parse the payload"
file="$(printf '%s' "$payload" | jq -r '.tool_input.file_path // .tool_input.notebook_path // ""' 2>/dev/null)" || hook_fail "jq could not read the file path"

[ -n "$file" ] || exit 0

# Sites that legitimately hold these phrases: the catalog that documents them,
# the hooks carrying the list (this script matches itself otherwise), test
# fixtures, and the two file classes written in first person by design.
case "$file" in
  */hooks/*|*/skills/ai-slop-magic-eraser/*|*/tests/*|*/fixtures/*) exit 0 ;;
  */projects/*/memory/*|*/inbox/*|*/processed/*) exit 0 ;;
esac

# One ERE per line, which grep -E treats as alternatives when passed as a single
# newline-joined operand. A tasks/ file drops the patterns marked "# @tasks-ok".
case "$file" in
  */tasks/*) hook_patterns "$patfile" tasks ;;
  *) hook_patterns "$patfile" ;;
esac
pats="$HOOK_PATTERNS"

name="${file##*/}"
msg=""

# A phrase inside a code span, a fenced block or a quotation is being NAMED, not
# said - documentation about the rule quotes its own patterns, which is how this
# hook fires on the file that documents it. Strip those before matching.
strip() { LC_ALL=C sed -e '/^[[:space:]]*```/,/^[[:space:]]*```/d' -e 's/`[^`]*`//g' -e 's/"[^"]*"//g'; }

# Only the INCOMING text: Write (.content), Edit (.new_string) and MultiEdit
# (.edits[].new_string), so an edit that REMOVES a flagged phrase stays silent.
# The jq filter is total (tostring, optional iteration), so a payload that parsed
# above cannot fail it. LC_ALL=C keeps the case-insensitive grep byte-wise; under
# a UTF-8 locale the same alternation runs an order of magnitude slower. grep exits
# 1 for no match; any higher status is a pattern it could not run.
hit="$(printf '%s' "$payload" | jq -r '
    ((.tool_input.content // "") | tostring) + "\n" + ((.tool_input.new_string // "") | tostring)
      + "\n" + ([.tool_input.edits[]? | (.new_string // empty | tostring)] | join("\n"))' 2>/dev/null \
  | strip | LC_ALL=C grep -o -i -m1 -E "$pats" 2>/dev/null)"
[ $? -le 1 ] || hook_fail "grep could not run the patterns"
if [ -n "$hit" ]; then
  msg="\"$hit\" in $name reads as chat rather than content. If it is about the work, addressed to the user, or narrating what just happened, say it in the reply instead - the file gets the instruction, the path, the criterion. Keep it only if it is genuinely part of the document."
fi

# Path-only signal: the session-report habit that content patterns miss. A new
# REPORT/SUMMARY/FINDINGS/analysis file outside tasks/ is usually a reply that
# went into a file. Existing files are silent - they are already established.
if [ -z "$msg" ] && [ ! -e "$file" ]; then
  case "$file" in
    */tasks/*) ;;
    *REPORT*.md|*SUMMARY*.md|*FINDINGS*.md|*-analysis.md|*-report.md|*-summary.md)
      msg="$name looks like a session report. A finding usually belongs in the reply rather than in a new file - write the file only if the user asked for it." ;;
  esac
fi

[ -n "$msg" ] || exit 0

# Flag this file for the post-side, which checks whether the correction landed.
# Written only when something fired, so the quiet path touches no disk at all.
sid="${session//[^A-Za-z0-9._-]/}"
[ -n "$sid" ] || sid="nosession"
[ -n "${XDG_STATE_HOME:-}${HOME:-}" ] || hook_fail "no state folder, since XDG_STATE_HOME and HOME are both unset"
dir="${XDG_STATE_HOME:-${HOME:-}/.cache}/no-meta-commentary"
if [ -L "$dir" ] || ! mkdir -p -m 700 "$dir" 2>/dev/null || [ -L "$dir/$sid" ]; then
  hook_fail "the flag folder cannot be used"
fi
{ printf '%s\n' "$file" > "$dir/$sid"; } 2>/dev/null || hook_fail "the flag file cannot be written"

# Context only, no permissionDecision: an "allow" from an advisory hook would
# be a permission verdict, and this hook has no standing to give one.
jq -n --arg msg "$msg" \
  '{hookSpecificOutput: {hookEventName: "PreToolUse", additionalContext: $msg}}' || hook_fail "jq could not write the nudge"
exit 0
