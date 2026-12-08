#!/usr/bin/env bash
# Shared by the shell hook suites in this folder; sourced, never run. It forces a hook's error paths
# and asserts the contract: no hook fails open and no hook failure is silent.
#   guard     a failure prints "blocked: <script> could not check this call (<what>) ..." on stderr and exits 2
#   advisory  a failure prints {"systemMessage": "<script> failed and did not do its job (<what>) ...",
#             "suppressOutput": true} and exits 0
# Both append one JSON line to $XDG_STATE_HOME/agent-hooks/failures.log. HOME and XDG_STATE_HOME point at a
# temp folder for every run, so nothing real is written.
# The caller defines HOOK, `pass` and `fail`. Functions:
#   fail_init                      make the temp folders and a PATH folder that holds every tool but jq
#   fail_stage_without FILE        copy the staged hooks folder without FILE; prints the staged hook's path
#   expect_block LABEL PAYLOAD [HOOKPATH [PATHDIR]]     guard error path (HOOKPATH defaults to $HOOK)
#   expect_report LABEL PAYLOAD [HOOKPATH [PATHDIR]]    advisory error path
#   expect_block_nolog / expect_report_nolog            the same for a hook that could not source _require.sh,
#                                                       which has no log writer (stderr / systemMessage only)

FAIL_BASH="$(command -v bash)"   # the bash this run uses; a restricted PATH cannot find it again

# hook_decision [HOOKPATH]: runs the hook on stdin; prints its permissionDecision, "pass" when it says
# nothing, or "EXIT(n)" when it exits nonzero. A suite that read only stdout would count a blocked call
# (exit 2, empty stdout) as a quiet pass, so every verdict check goes through this.
hook_decision() {
  local out rc
  out="$(bash "${1:-$HOOK}" 2>/dev/null)"; rc=$?
  if [ "$rc" -ne 0 ]; then printf 'EXIT(%s)' "$rc"; return; fi
  [ -n "$out" ] || { printf 'pass'; return; }
  printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecision // "pass"' 2>/dev/null || printf 'MALFORMED'
}

# hook_stdout [HOOKPATH]: the hook's stdout, or "EXIT(n)" when it exits nonzero.
hook_stdout() {
  local out rc
  out="$(bash "${1:-$HOOK}" 2>/dev/null)"; rc=$?
  if [ "$rc" -ne 0 ]; then printf 'EXIT(%s)' "$rc"; else printf '%s' "$out"; fi
}

fail_init() {
  FAILD="$(mktemp -d)"
  mkdir -p "$FAILD/home" "$FAILD/state" "$FAILD/bin"
  local t p
  for t in cat tr date mkdir dirname basename sed grep head cut id python3 perl stat rm wc env awk ls sort uname mktemp tail touch; do
    p="$(command -v "$t" 2>/dev/null)" && ln -sf "$p" "$FAILD/bin/$t"
  done
  rm -f "$FAILD/bin/jq"
  NOJQ="$FAILD/bin"
}

# fail_path_broken NAME: a PATH folder like the real one but with a NAME that always exits 1; prints it.
fail_path_broken() {
  local d; d="$(mktemp -d "$FAILD/path.XXXXXX")"
  local t
  for t in "$NOJQ"/*; do ln -s "$(readlink "$t" 2>/dev/null || echo "$t")" "$d/${t##*/}"; done
  ln -sf "$(command -v jq)" "$d/jq"
  rm -f "$d/$1"
  printf '#!/bin/sh\nexit 1\n' > "$d/$1"; chmod +x "$d/$1"
  printf '%s' "$d"
}

fail_stage_without() {
  local d; d="$(mktemp -d "$FAILD/stage.XXXXXX")"
  cp -R "$(dirname "$HOOK")" "$d/hooks"
  # -n: never descend into an existing link to a folder; a plain `ln -s` there once planted a
  # link inside the repo's own skills/ folder.
  [ -e "$(dirname "$HOOK")/../skills" ] && ln -sfn "$(cd "$(dirname "$HOOK")/../skills" && pwd)" "$d/skills"
  rm -f "$d/hooks/$1"
  printf '%s' "$d/hooks/$(basename "$HOOK")"
}

# _fail_run PAYLOAD HOOKPATH PATHDIR: sets F_RC, F_OUT, F_ERR; clears the log first.
_fail_run() {
  local payload="$1" hp="${2:-$HOOK}" pd="${3:-$PATH}"
  rm -f "$FAILD/state/agent-hooks/failures.log"
  printf '%s' "$payload" | env PATH="$pd" HOME="$FAILD/home" XDG_STATE_HOME="$FAILD/state" \
    "$FAIL_BASH" "$hp" >"$FAILD/out" 2>"$FAILD/err"
  F_RC=$?
  F_OUT="$(cat "$FAILD/out")"; F_ERR="$(cat "$FAILD/err")"
  F_LOG="$(cat "$FAILD/state/agent-hooks/failures.log" 2>/dev/null)"
}

_fail_ok() { pass=$((pass + 1)); }
_fail_bad() { fail=$((fail + 1)); echo "FAIL [$1] $2"; }

_fail_log_ok() {  # kind
  printf '%s' "$F_LOG" | jq -e --arg n "$name" --arg k "$1" \
    'select(.hook == $n and .kind == $k and (.what | length > 0) and (.ts | length > 0))' >/dev/null 2>&1
}

_expect_block() {  # label payload hookpath pathdir logflag
  local label="$1" name; name="$(basename "${3:-$HOOK}")"
  _fail_run "$2" "$3" "$4"
  local want="blocked: $name could not check this call ("
  local tail="so it refuses it rather than let it through unchecked. Next step: fix the hook, or the user switches it off in the harness's hook settings until it is fixed; never retry the call another way."
  if [ "$F_RC" -ne 2 ]; then _fail_bad "$label" "expected exit 2, got $F_RC; stdout=$F_OUT stderr=$F_ERR"
  elif [ -n "$F_OUT" ]; then _fail_bad "$label" "a blocked call printed on stdout: $F_OUT"
  elif [ "${F_ERR#"$want"}" = "$F_ERR" ] || [ "${F_ERR%"), $tail"}" = "$F_ERR" ]; then _fail_bad "$label" "stderr is not the block line: $F_ERR"
  elif [ "$5" = log ] && ! _fail_log_ok blocked; then _fail_bad "$label" "no blocked line in the failure log: $F_LOG"
  else _fail_ok; fi
}

_expect_report() {  # label payload hookpath pathdir logflag
  local label="$1" name; name="$(basename "${3:-$HOOK}")"
  _fail_run "$2" "$3" "$4"
  local msg
  msg="$(printf '%s' "$F_OUT" | jq -r 'select(.suppressOutput == true) | .systemMessage' 2>/dev/null)"
  if [ "$F_RC" -ne 0 ]; then _fail_bad "$label" "expected exit 0, got $F_RC; stderr=$F_ERR"
  elif [ "${msg#"$name failed and did not do its job ("}" = "$msg" ] || [ "${msg%"). Next step: tell the user; the hook needs fixing."}" = "$msg" ]; then
    _fail_bad "$label" "no systemMessage with suppressOutput; stdout=$F_OUT"
  elif [ "$5" = log ] && ! _fail_log_ok failed; then _fail_bad "$label" "no failed line in the failure log: $F_LOG"
  else _fail_ok; fi
}

expect_block()        { _expect_block "$1" "$2" "${3:-$HOOK}" "${4:-$PATH}" log; }
expect_block_nolog()  { _expect_block "$1" "$2" "${3:-$HOOK}" "${4:-$PATH}" nolog; }
expect_report()       { _expect_report "$1" "$2" "${3:-$HOOK}" "${4:-$PATH}" log; }
expect_report_nolog() { _expect_report "$1" "$2" "${3:-$HOOK}" "${4:-$PATH}" nolog; }

# The error paths every hook shares. GOOD ($1) is a payload the hook would otherwise handle.
guard_error_paths() {
  expect_block "err-no-jq"           "$1" "$HOOK" "$NOJQ"
  expect_block "err-garbage-stdin"   'not even json'
  expect_block "err-empty-stdin"     ''
  expect_block_nolog "err-no-require-file" "$1" "$(fail_stage_without _require.sh)"
}
advisory_error_paths() {
  expect_report "err-no-jq"           "$1" "$HOOK" "$NOJQ"
  expect_report "err-garbage-stdin"   'not even json'
  expect_report_nolog "err-no-require-file" "$1" "$(fail_stage_without _require.sh)"
}
fail_done() { rm -rf "$FAILD"; }
