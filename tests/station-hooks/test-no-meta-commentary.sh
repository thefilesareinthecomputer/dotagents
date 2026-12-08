#!/usr/bin/env bash
# Tests for the no-meta-commentary pair: no-meta-commentary.sh (PreToolUse) and
# no-meta-commentary-check.sh (PostToolUse).
# Target: the repo's hooks/claude-code/no-meta-commentary.sh and no-meta-commentary-check.sh, staged as a
# station holds them (tests/hook_stage.py), by default;
# PRE_UNDER_TEST and POST_UNDER_TEST point the run at station copies under ~/.claude/hooks/.
# Run: bash tests/station-hooks/test-no-meta-commentary.sh
#
# Contract: NEITHER side ever blocks. The pre-side nudges only on incoming text
# carrying a listed shape, or on a new report-shaped filename. The post-side is
# silent unless the pre-side flagged that exact file in that session, and its
# flag is one-shot.
#
# The pattern list is validated against REAL files elsewhere (SPEC §8): a green
# run here proves the mechanism, not that the list is right.
set -u

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
stage="$(mktemp -d)"; trap 'rm -rf "$stage"' EXIT
staged="$(python3 "$REPO/tests/hook_stage.py" --into "$stage" no-meta-commentary.sh)"   # one stage holds both hooks
PRE="${PRE_UNDER_TEST:-$staged}"
POST="${POST_UNDER_TEST:-${staged%/*}/no-meta-commentary-check.sh}"
for h in "$PRE" "$POST"; do [ -f "$h" ] || { echo "FATAL: hook not found at $h"; exit 2; }; done
command -v jq >/dev/null 2>&1 || { echo "FATAL: jq required"; exit 2; }

tmp="$(mktemp -d)"; trap 'rm -rf "$tmp" "$stage"' EXIT
# Isolate the state dir so a test run cannot touch the real one.
mkdir -p "$tmp/home"; export XDG_STATE_HOME="$tmp/state" HOME="$tmp/home"
. "$(dirname "${BASH_SOURCE[0]}")/hook-fail-lib.sh"

pass=0; fail=0
sid=0

# pre <file> <content> -> "nudge" | "silent" | "BLOCK(x)"
pre() {
  local out dec ctx
  out="$(jq -n --arg f "$1" --arg c "$2" --arg s "$3" \
        '{session_id:$s, tool_input:{file_path:$f, content:$c}}' | hook_stdout "$PRE")"
  [ -z "$out" ] && { echo silent; return; }
  printf '%s' "$out" | jq -e 'type == "object" and (has("systemMessage") | not)' >/dev/null 2>&1 || { echo "FAILED($out)"; return; }
  dec="$(printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecision // "none"')"
  ctx="$(printf '%s' "$out" | jq -r '.hookSpecificOutput.additionalContext // empty')"
  [ "$dec" != none ] && { echo "DECISION($dec)"; return; }
  [ -n "$ctx" ] && echo nudge || echo silent
}
post() {
  local out
  out="$(jq -n --arg f "$1" --arg s "$2" '{session_id:$s, tool_input:{file_path:$f}}' | hook_stdout "$POST")"
  [ -z "$out" ] && { echo silent; return; }
  printf '%s' "$out" | jq -e 'type == "object" and (has("systemMessage") | not)' >/dev/null 2>&1 || { echo "FAILED($out)"; return; }
  printf '%s' "$out" | jq -e '.hookSpecificOutput.additionalContext' >/dev/null 2>&1 && echo nudge || echo silent
}
check() { local got="$1" want="$2"; if [ "$got" = "$want" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [$3] want=$want got=$got"; fi; }

# ---- pre-side: content signals -----------------------------------------------
check "$(pre "$tmp/a.md" "I have created the parser." s1)"        nudge  "first-person narration"
check "$(pre "$tmp/a.md" "## Summary of Changes"      s1)"        nudge  "session-report heading"
check "$(pre "$tmp/a.md" "Let me know if you want more." s1)"     nudge  "addressed to the reader"
check "$(pre "$tmp/a.md" "The parser handles CSV. Run make test." s1)" silent "ordinary content"
check "$(pre "$tmp/a.md" "Note that it is idempotent." s1)"       silent "prefix is not a match"
check "$(pre "$tmp/a.md" ""                            s1)"      silent "empty content"

# A phrase being NAMED rather than said: documentation about this rule quotes
# its own patterns, and any file documenting the hook trips it otherwise.
check "$(pre "$tmp/a.md" 'without them `note that I` matches inside it' s1)"  silent "inline code span"
check "$(pre "$tmp/a.md" 'the banned shape is "let me know"'            s1)"  silent "quoted string"
check "$(pre "$tmp/a.md" '```
I have created the parser.
```'                                                                   s1)"  silent "fenced block"
check "$(pre "$tmp/a.md" 'Note that I left the parser alone.'           s1)"  nudge  "same phrase as prose"

# ---- pre-side: path scoping --------------------------------------------------
check "$(pre "/x/hooks/thing.sh" "I have created it"   s1)"       silent "hooks dir carries the list"
check "$(pre "/x/skills/ai-slop-magic-eraser/S.md" "hope this helps" s1)" silent "the catalog quotes them"
check "$(pre "/x/tests/f.md" "I have created it"       s1)"       silent "test fixtures"
check "$(pre "/x/projects/p/memory/m.md" "I have created it" s1)" silent "memory is first person by design"
check "$(pre "/x/.claude/inbox/m.md" "I have created it" s1)"     silent "agent mail is correspondence"

# ---- pre-side: report-filename signal ----------------------------------------
check "$(pre "$tmp/AUDIT-REPORT.md" "Findings."        s1)"       nudge  "new report file"
check "$(pre "$tmp/tasks/AUDIT-REPORT.md" "Findings."  s1)"       silent "tasks/ is where records live"
printf 'x\n' > "$tmp/EXISTING-REPORT.md"
check "$(pre "$tmp/EXISTING-REPORT.md" "Findings."     s1)"       silent "existing file is established"

# ---- never decides -----------------------------------------------------------
# Advisory means no permissionDecision at all: an "allow" would be a verdict
# that could stand beside another hook's deny or ask.
dec="$(jq -n --arg f "$tmp/a.md" '{session_id:"s9", tool_input:{file_path:$f, content:"I have created it"}}' \
      | bash "$PRE" 2>/dev/null | jq -r '.hookSpecificOutput | has("permissionDecision")')"
check "$dec" false "no permission verdict"

# ---- cheap on large writes ---------------------------------------------------
# The hook runs on every write with a 5-second budget. A 300 KB payload once
# took minutes (bash substitution over the text); it has to finish in 2 s.
big="$(python3 -c 'print("The parser handles CSV and the tests run green.\n" * 6000, end="")')"
start=$(python3 -c 'import time; print(time.time())')
got="$(pre "$tmp/big.md" "$big" s10)"
secs=$(python3 -c "import time; print(round(time.time() - $start, 2))")
check "$got" silent "large clean write stays silent"
if python3 -c "import sys; sys.exit(0 if $secs < 2 else 1)"; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [large write under 2 s] took ${secs}s"; fi
got="$(pre "$tmp/big2.md" "$big
Let me know if you want more." s11)"
check "$got" nudge "large write with a hit at the end"

# ---- tasks/ is work in progress: three status patterns stay silent there -----
mkdir -p "$tmp/tasks" "$tmp/docs"
for phrase in "This is a subset of the work." "Coverage is partial." "Not yet complete."; do
  check "$(pre "$tmp/tasks/plan.md" "$phrase" s20)"  silent "tasks/ passes: $phrase"
  check "$(pre "$tmp/docs/plan.md"  "$phrase" s20)"  nudge  "docs/ still flagged: $phrase"
  check "$(pre "$tmp/plan.md"       "$phrase" s20)"  nudge  "no folder still flagged: $phrase"
done
check "$(pre "$tmp/tasks/plan.md" "Let me know if you want more." s20)"  nudge "tasks/ still flagged on another pattern"
check "$(pre "$tmp/tasks/plan.md" "Not yet complete. Let me know." s20)" nudge "tasks/ flagged when both appear"
check "$(pre "$tmp/tasks/plan.md" "I have created the parser." s20)"     nudge "tasks/ still flagged on narration"
# the post-side reads the same list for the same path
printf 'Not yet complete.\nLet me know if you want more.\n' > "$tmp/tasks/post.md"
printf 'Not yet complete.\nLet me know if you want more.\n' > "$tmp/docs/post.md"
pre "$tmp/tasks/post.md" "Let me know if you want more." s21 >/dev/null
msg="$(jq -n --arg f "$tmp/tasks/post.md" '{session_id:"s21", tool_input:{file_path:$f}}' | bash "$POST" | jq -r '.hookSpecificOutput.additionalContext')"
case "$msg" in '"Let me know" is still in post.md'*) pass=$((pass+1)) ;; *) fail=$((fail+1)); echo "FAIL [post tasks/ reports the other pattern] $msg" ;; esac
pre "$tmp/docs/post.md" "Not yet complete." s22 >/dev/null
msg="$(jq -n --arg f "$tmp/docs/post.md" '{session_id:"s22", tool_input:{file_path:$f}}' | bash "$POST" | jq -r '.hookSpecificOutput.additionalContext')"
case "$msg" in '"Not yet complete" is still in post.md'*) pass=$((pass+1)) ;; *) fail=$((fail+1)); echo "FAIL [post docs/ reports the status pattern] $msg" ;; esac

# ---- error paths: a systemMessage and a log line, exit 0 ---------------------
fail_init
PREGOOD="$(jq -cn '{session_id:"e1",tool_input:{file_path:"/x/doc.md",content:"The parser handles CSV."}}')"
PREHIT="$(jq -cn '{session_id:"e1",tool_input:{file_path:"/x/doc.md",content:"Let me know."}}')"
HOOK="$PRE"
advisory_error_paths "$PREGOOD"
expect_report "pre-err-empty-stdin" ''
expect_report "pre-err-no-pattern-file" "$PREGOOD" "$(fail_stage_without no-meta-commentary.patterns)"
bad="$(fail_stage_without no-meta-commentary.patterns)"
printf '# only a comment\n' > "${bad%/*}/no-meta-commentary.patterns"
expect_report "pre-err-no-patterns-in-file" "$PREGOOD" "$bad"
bad="$(fail_stage_without no-meta-commentary.patterns)"
printf '(unbalanced\n' > "${bad%/*}/no-meta-commentary.patterns"
expect_report "pre-err-grep-rejects-a-pattern" "$PREGOOD" "$bad"
# a flag folder that cannot be made: its name is taken by a file
printf x > "$FAILD/state/no-meta-commentary"
expect_report "pre-err-flag-folder-unusable" "$PREHIT"
rm -f "$FAILD/state/no-meta-commentary"
HOOK="$POST"
POSTGOOD='{"session_id":"e2","tool_input":{"file_path":"/x/f.md"}}'
advisory_error_paths "$POSTGOOD"
expect_report "post-err-empty-stdin" ''
expect_report "post-err-no-pattern-file" "$POSTGOOD" "$(fail_stage_without no-meta-commentary.patterns)"
mkdir -p "$FAILD/state/no-meta-commentary/e2"     # the flag "file" is a folder
expect_report "post-err-flag-not-a-file" "$POSTGOOD"
rmdir "$FAILD/state/no-meta-commentary/e2"
printf '%s\n' "$FAILD/unreadable.md" > "$FAILD/state/no-meta-commentary/e2"
printf 'Let me know.\n' > "$FAILD/unreadable.md"; chmod 000 "$FAILD/unreadable.md"
expect_report "post-err-saved-file-unreadable" "$(jq -cn --arg f "$FAILD/unreadable.md" '{session_id:"e2",tool_input:{file_path:$f}}')"
chmod 600 "$FAILD/unreadable.md"
fail_done

# ---- post-side: only after a flag, one-shot ----------------------------------
dirty="$tmp/dirty.md"; printf '# T\n\nI have created the parser.\n' > "$dirty"
clean="$tmp/clean.md";  printf '# T\n\nThe parser handles CSV.\n'    > "$clean"

check "$(post "$dirty" s2)"                                       silent "no flag -> silent"
pre "$dirty" "I have created the parser." s3 >/dev/null
check "$(post "$dirty" s3)"                                       nudge  "flagged and it survived"
check "$(post "$dirty" s3)"                                       silent "flag is one-shot"
pre "$clean" "I have created the parser." s4 >/dev/null
check "$(post "$clean" s4)"                                       silent "flagged but corrected"
pre "$dirty" "I have created the parser." s5 >/dev/null
check "$(post "$clean" s5)"                                       silent "different file -> silent"
pre "$dirty" "I have created the parser." s6 >/dev/null
check "$(post "$dirty" s7)"                                       silent "different session -> silent"
pre "$dirty" "I have created the parser." s8 >/dev/null
rm -f "$dirty"
check "$(post "$dirty" s8)"                                       silent "file gone -> silent"

echo
echo "no-meta-commentary: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
