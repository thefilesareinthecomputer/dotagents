#!/usr/bin/env bash
# PreToolUse(Read) - advisory only, NEVER blocks.
#
# On a whole-file Read of a large file, injects a one-line nudge suggesting a
# targeted read or a structural outline. The read still proceeds; this only
# informs the agent. Deliberately the opposite of claude-mem's old blocking
# Read hook (SPEC-CLAUDE §3.1): it never substitutes or withholds content.
#
# No code path returns a permission decision, so the normal permission flow decides
# (an "allow" here would skip the prompt). A targeted read, a small file or a path
# that is not a file exits 0 in silence. A missing jq, a payload that does not
# parse, a size that cannot be read or a non-numeric READ_ADVISORY_BYTES prints a
# systemMessage and logs the failure (see _require.sh).
# Cheap by construction: size comes from `stat` (O(1)), never `wc -c` (reads
# the whole file) - this runs on every Read.
#
# Tunable: READ_ADVISORY_BYTES (default 204800 = 200KB). Set high on purpose -
# a nudge that fires on ordinary files becomes noise and gets ignored.

set -u
HOOK_KIND=advisory
. "$(dirname "$0")/_require.sh" 2>/dev/null || { printf '{"systemMessage": "%s failed and did not do its job (_require.sh is missing). Next step: tell the user; the hook needs fixing.", "suppressOutput": true}\n' "${0##*/}"; exit 0; }
require_deps jq
threshold="${READ_ADVISORY_BYTES:-204800}"
case "$threshold" in ''|*[!0-9]*) hook_fail "READ_ADVISORY_BYTES is not a number" ;; esac

# One jq pass (this runs on every Read): tab-join the three fields.
input="$(cat)"
[ -n "$input" ] || hook_fail "the payload is empty"
fields="$(printf '%s' "$input" | jq -r '[.tool_input.file_path, .tool_input.offset, .tool_input.limit] | @tsv' 2>/dev/null)" || hook_fail "jq could not parse the payload"
IFS=$'\t' read -r file offset limit <<EOF
$fields
EOF

# Targeted read (offset/limit present) = the agent already knows what it wants.
# Missing/empty path or not-a-regular-file = nothing to weigh in on. No output.
[ -n "$offset" ] && exit 0
[ -n "$limit" ] && exit 0
[ -n "$file" ] && [ -f "$file" ] || exit 0

# O(1) byte size, portable across macOS (stat -f%z) and Linux (stat -c%s).
# `--` so a file literally named `-c` is not parsed as an option.
size="$(stat -f%z -- "$file" 2>/dev/null || stat -c%s -- "$file" 2>/dev/null)" || hook_fail "stat could not read the file size"
case "$size" in ''|*[!0-9]*) hook_fail "stat gave a size that is not a number" ;; esac
[ "$size" -gt "$threshold" ] || exit 0

kb=$(( size / 1024 ))
name="${file##*/}"
jq -n --arg msg "$name is ${kb}KB - this reads it whole. Need only part? Re-Read with offset/limit, or smart_outline(\"$file\") for structure first." \
  '{hookSpecificOutput: {hookEventName: "PreToolUse", additionalContext: $msg}}' || hook_fail "jq could not write the nudge"
