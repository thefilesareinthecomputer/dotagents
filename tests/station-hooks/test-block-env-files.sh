#!/usr/bin/env bash
# Table-driven tests for the block-env-files PreToolUse hook.
# Target: the repo's hooks/claude-code/block-env-files.sh, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the
# run at a station copy such as ~/.claude/hooks/block-env-files.sh (per-machine, seeded from
# SPEC-CLAUDE-CODE.md §8). Run: bash tests/station-hooks/test-block-env-files.sh
# Exit 0 = all green; nonzero = failures listed.
#
# Contract: a file tool naming a dotenv file is DENIED, and so is a Bash command
# that mentions one, since an "ask" was observed to let the command run in auto
# mode with no prompt reaching the user; the committed non-secret variants and everything else are silent.
set -u

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
stage="$(mktemp -d)"; trap 'rm -rf "$stage"' EXIT
HOOK="${HOOK_UNDER_TEST:-$(python3 "$REPO/tests/hook_stage.py" --into "$stage" block-env-files.sh)}"
[ -f "$HOOK" ] || { echo "FATAL: hook not found at $HOOK"; exit 2; }
mkdir -p "$stage/home"; export HOME="$stage/home" XDG_STATE_HOME="$stage/state"   # a hook failure log never reaches the real one
. "$(dirname "${BASH_SOURCE[0]}")/hook-fail-lib.sh"
command -v jq >/dev/null 2>&1 || { echo "FATAL: jq required"; exit 2; }

pass=0; fail=0

# outcome(): the permissionDecision, or "silent" when the hook says nothing.
outcome() {
  local out
  out="$(printf '%s' "$1" | hook_stdout)"
  [ -z "$out" ] && { echo "silent"; return; }
  printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecision // "?"' 2>/dev/null
}

check() {
  local expected="$1" label="$2" payload="$3"
  local got; got="$(outcome "$payload")"
  if [ "$got" = "$expected" ]; then pass=$((pass+1));
  else fail=$((fail+1)); echo "FAIL [$label] expected=$expected got=$got"; fi
}

bash_payload() { jq -cn --arg c "$1" '{tool_name:"Bash",tool_input:{command:$c}}'; }
file_payload() { jq -cn --arg t "$1" --arg f "$2" '{tool_name:$t,tool_input:{file_path:$f}}'; }

# ---- file tools: DENY on the file itself ------------------------------------
check deny   "read-dotenv"        "$(file_payload Read /repo/.env)"
check deny   "edit-dotenv-local"  "$(file_payload Edit /repo/.env.local)"
check deny   "write-dotenv-prod"  "$(file_payload Write /repo/.env.production)"

# ---- file tools: the committed non-secret variants are silent ---------------
check silent "read-example"       "$(file_payload Read /repo/.env.example)"
check silent "read-sample"        "$(file_payload Read /repo/.env.sample)"
check silent "read-envrc"         "$(file_payload Read /repo/.envrc)"
check silent "read-environment"   "$(file_payload Read /repo/.environment.md)"
check deny   "grep-glob-dotenv"    '{"tool_name":"Grep","tool_input":{"pattern":"KEY","path":"config","glob":".env*"}}'

# ---- Bash: DENY on any mention - an ask is not shown to the user in auto mode
check deny   "bash-cat"           "$(bash_payload 'cat .env')"
check deny   "bash-cp-nested"     "$(bash_payload 'cp config/.env.local /tmp/x')"
check deny   "bash-grep-glob"     "$(bash_payload 'grep -rlF model ~/dev/*/.env* ~/.config')"
check deny   "bash-commit-msg"    "$(bash_payload 'git commit -m "docs: mention .env handling"')"
check deny   "bash-string-literal" "$(bash_payload "python3 -c \"print('.env')\"")"
check deny   "bash-backticks"     "$(bash_payload 'echo `cat .env`')"
check deny   "bash-brace-list"    "$(bash_payload 'cat {.env,}')"
check deny   "bash-brace-suffix"  "$(bash_payload 'cat .env{,}')"
check deny   "bash-upper-case"    "$(bash_payload 'cat .ENV')"
check deny   "bash-mixed-local"   "$(bash_payload 'cat .Env.local')"
check deny   "bash-backslash"     "$(bash_payload 'cat .e\nv')"

# ---- Bash: silent ----------------------------------------------------------
check silent "bash-commit-file"   "$(bash_payload 'git commit -F /tmp/commit-msg.txt')"
check silent "bash-example"       "$(bash_payload 'cat .env.example')"
check silent "bash-process-env"   "$(bash_payload 'grep -rn process.env src/')"
check silent "bash-plain"         "$(bash_payload 'git status --short')"

# ---- other tools and garbage: silent ---------------------------------------
check silent "agent-tool"         '{"tool_name":"Agent","tool_input":{"prompt":"read .env"}}'

# ---- error paths: the guard blocks (exit 2 plus the stderr line) and logs ---------
fail_init
guard_error_paths "$(bash_payload 'ls')"
expect_block "err-basename-fails" "$(bash_payload 'cat .env')" "$HOOK" "$(fail_path_broken basename)"
fail_done

echo
echo "block-env-files: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
