#!/usr/bin/env bash
# Tests for the agent-mail-check SessionStart hook (advisory: it never blocks).
# Target: the repo's hooks/claude-code/agent-mail-check.sh, staged as a station holds it (tests/hook_stage.py), by default;
# HOOK_UNDER_TEST points the run at a station copy. Run: bash tests/station-hooks/test-agent-mail-check.sh
# Contract: no inbox or no mail is silent; mail gives one additionalContext notice listing up to three
# untrusted subjects; HOW-TO-*.md files do not count; a missing jq, a missing preamble or a message file
# that cannot be read prints a systemMessage and logs the failure instead of staying quiet.
set -u

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
stage="$(mktemp -d)"; trap 'rm -rf "$stage"' EXIT
HOOK="${HOOK_UNDER_TEST:-$(python3 "$REPO/tests/hook_stage.py" --into "$stage" agent-mail-check.sh)}"
[ -f "$HOOK" ] || { echo "FATAL: hook not found at $HOOK"; exit 2; }
command -v jq >/dev/null 2>&1 || { echo "FATAL: jq required"; exit 2; }
. "$(dirname "${BASH_SOURCE[0]}")/hook-fail-lib.sh"
fail_init
trap 'rm -rf "$stage" "$FAILD"' EXIT

pass=0; fail=0
proj="$FAILD/proj"; mkdir -p "$proj/.claude/inbox"
export CLAUDE_PROJECT_DIR="$proj"
run() { env HOME="$FAILD/home" XDG_STATE_HOME="$FAILD/state" bash "$HOOK" </dev/null 2>&1; }
eq() { if [ "$2" = "$3" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [$1] want=[$3] got=[$2]"; fi; }

eq "no-mail-silent" "$(run)" ""
printf 'subject: "first"\n' > "$proj/.claude/inbox/a.md"
printf 'x\n' > "$proj/.claude/inbox/HOW-TO-mail.md"
out="$(run)"
eq "mail-notice-count" "$(printf '%s' "$out" | jq -r '.hookSpecificOutput.additionalContext' | grep -c '1 unprocessed message')" "1"
eq "mail-notice-subject" "$(printf '%s' "$out" | jq -r '.hookSpecificOutput.additionalContext' | grep -c '\[first\]')" "1"
eq "mail-notice-event" "$(printf '%s' "$out" | jq -r '.hookSpecificOutput.hookEventName')" "SessionStart"
for n in b c d e; do printf 'subject: %s\n' "$n" > "$proj/.claude/inbox/$n.md"; done
eq "mail-more" "$(run | jq -r '.hookSpecificOutput.additionalContext' | grep -c '+2 more')" "1"

# ---- error paths: a systemMessage and a log line, exit 0 ---------------------
# (this hook never reads its stdin, so garbage stdin is not an error for it)
expect_report "err-no-jq" '' "$HOOK" "$NOJQ"
expect_report_nolog "err-no-require-file" '' "$(fail_stage_without _require.sh)"
chmod 000 "$proj/.claude/inbox/a.md"
expect_report "err-unreadable-message" ''
chmod 600 "$proj/.claude/inbox/a.md"
# a failing sed (the subject read) is the same error
expect_report "err-sed-fails" '' "$HOOK" "$(fail_path_broken sed)"

echo "agent-mail-check: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
