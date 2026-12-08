#!/usr/bin/env bash
# Table-driven tests for the read-size-advisory PreToolUse hook.
# Target: the repo's hooks/claude-code/read-size-advisory.sh, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST
# points the run at a station copy such as ~/.claude/hooks/read-size-advisory.sh (per-machine, seeded from
# SPEC-CLAUDE-CODE.md §8). Run: bash tests/station-hooks/test-read-size-advisory.sh
# Exit 0 = all green; nonzero = failures listed.
#
# Contract: ADVISORY ONLY. No path returns a permission decision, so the normal
# permission flow decides; "allow" would skip the prompt.
# A "nudge" = additionalContext with no decision; "silent" = no output.
# It must fire ONLY on a whole-file Read of a file over the byte threshold.
set -u

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
stage="$(mktemp -d)"; trap 'rm -rf "$stage"' EXIT
HOOK="${HOOK_UNDER_TEST:-$(python3 "$REPO/tests/hook_stage.py" --into "$stage" read-size-advisory.sh)}"
[ -f "$HOOK" ] || { echo "FATAL: hook not found at $HOOK"; exit 2; }
mkdir -p "$stage/home"; export HOME="$stage/home" XDG_STATE_HOME="$stage/state"   # a hook failure log never reaches the real one
. "$(dirname "${BASH_SOURCE[0]}")/hook-fail-lib.sh"
command -v jq >/dev/null 2>&1 || { echo "FATAL: jq required"; exit 2; }

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp" "$stage"' EXIT
big="$tmp/big.txt"; small="$tmp/small.txt"
# 120KB and 1KB - content is irrelevant, only size is read (via stat).
head -c 122880 /dev/zero | tr '\0' 'x' > "$big"
head -c 1024 /dev/zero | tr '\0' 'y' > "$small"

pass=0; fail=0

# outcome(): "nudge" if additionalContext present, "silent" if no output,
# "BLOCK" if anything ever denies/asks (a contract violation).
outcome() {
  local payload out decision ctx
  payload="$1"
  out="$(printf '%s' "$payload" | READ_ADVISORY_BYTES="${THRESH:-102400}" hook_stdout)"
  [ -z "$out" ] && { echo "silent"; return; }
  printf '%s' "$out" | jq -e 'type == "object"' >/dev/null 2>&1 || { echo "MALFORMED"; return; }
  # a hook that failed says so in a systemMessage; that is never a quiet pass
  printf '%s' "$out" | jq -e 'has("systemMessage")' >/dev/null 2>&1 && { echo "FAILED"; return; }
  # Any decision is a verdict, and "allow" skips the permission prompt.
  if printf '%s' "$out" | jq -e '.hookSpecificOutput | objects | has("permissionDecision")' >/dev/null 2>&1; then
    decision="$(printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecision')"
    echo "BLOCK($decision)"; return
  fi
  ctx="$(printf '%s' "$out" | jq -r '.hookSpecificOutput.additionalContext // empty' 2>/dev/null)"
  [ -n "$ctx" ] && echo "nudge" || echo "silent"
}

check() {
  local expected="$1" label="$2" payload="$3"
  local got; got="$(outcome "$payload")"
  if [ "$got" = "$expected" ]; then pass=$((pass+1));
  else fail=$((fail+1)); echo "FAIL [$label] expected=$expected got=$got"; fi
}

# ---- must NUDGE: whole-file read of a large file ----------------------------
check nudge  "big-whole"        "$(jq -cn --arg f "$big" '{tool_name:"Read",tool_input:{file_path:$f}}')"

# ---- must stay SILENT -------------------------------------------------------
check silent "big-targeted-both" "$(jq -cn --arg f "$big" '{tool_name:"Read",tool_input:{file_path:$f,offset:10,limit:50}}')"
check silent "big-offset-only"   "$(jq -cn --arg f "$big" '{tool_name:"Read",tool_input:{file_path:$f,offset:10}}')"
check silent "big-limit-only"    "$(jq -cn --arg f "$big" '{tool_name:"Read",tool_input:{file_path:$f,limit:50}}')"
check silent "small-whole"       "$(jq -cn --arg f "$small" '{tool_name:"Read",tool_input:{file_path:$f}}')"
check silent "missing-file"      '{"tool_name":"Read","tool_input":{"file_path":"/no/such/file.md"}}'
check silent "empty-path"        '{"tool_name":"Read","tool_input":{}}'

# ---- fail-open: below threshold silent even when whole-file ------------------
THRESH=999999999 check silent "under-huge-threshold" "$(jq -cn --arg f "$big" '{tool_name:"Read",tool_input:{file_path:$f}}')"

# ---- error paths: a systemMessage and a log line, exit 0 ---------------------
fail_init
GOOD="$(jq -cn --arg f "$big" '{tool_name:"Read",tool_input:{file_path:$f}}')"
advisory_error_paths "$GOOD"
expect_report "err-empty-stdin" ''
expect_report "err-stat-fails" "$GOOD" "$HOOK" "$(fail_path_broken stat)"
READ_ADVISORY_BYTES=lots expect_report "err-bad-threshold" "$GOOD"
fail_done

echo
echo "read-size-advisory: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
