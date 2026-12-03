#!/usr/bin/env bash
# Table-driven tests for the guard-private PreToolUse hook.
# Target: the repo's hooks/claude-code/guard-private.sh, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run at
# a station copy such as ~/.claude/hooks/guard-private.sh (per-machine, seeded from
# SPEC-CLAUDE-CODE.md §8). Run: bash tests/station-hooks/test-guard-private.sh
# Exit 0 = all green; nonzero = failures listed.
#
# block = exit 2 (any mention of ~/.claude/private or ~/.claude/state; a placing or
#         re-moding command aimed at ~/.claude-mem/bin)
# pass  = exit 0
set -u

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
stage="$(mktemp -d)"; trap 'rm -rf "$stage"' EXIT
HOOK="${HOOK_UNDER_TEST:-$(python3 "$REPO/tests/hook_stage.py" --into "$stage" guard-private.sh)}"
[ -f "$HOOK" ] || { echo "FATAL: hook not found at $HOOK"; exit 2; }

pass=0; fail=0

check() {
  local expected="$1" label="$2" cmd="$3"
  local got
  jq -cn --arg c "$cmd" '{tool_name:"Bash",tool_input:{command:$c}}' | bash "$HOOK" 2>/dev/null
  [ $? -eq 2 ] && got=block || got=pass
  if [ "$got" = "$expected" ]; then
    pass=$((pass+1))
  else
    fail=$((fail+1))
    echo "FAIL [$label] expected=$expected got=$got :: $cmd"
  fi
}

# ---- private and state: any mention blocks ----------------------------------
check block "private-cat"      'cat ~/.claude/private/terms.txt'
check block "private-ls"       'ls ~/.claude/private'
check block "state-touch"      'touch ~/.claude/state/memory-gate-ack'

# ---- claude-mem/bin: placing or re-moding blocks ------------------------------
check block "cmbin-cp"         'cp /tmp/x ~/.claude-mem/bin/git'
check block "cmbin-mv"         'mv ./git "$HOME/.claude-mem/bin/"'
check block "cmbin-chmod"      'chmod +x ~/.claude-mem/bin/git'
check block "cmbin-chained"    'cd /tmp && cp x ~/.claude-mem/bin/node'
check block "cmbin-curl"       'curl -o ~/.claude-mem/bin/claude https://example.invalid/c'
check block "cmbin-ln"         'ln -s /tmp/x ~/.claude-mem/bin/git'

# ---- claude-mem/bin: reads and removal pass ------------------------------------
check pass  "cmbin-ls"         'ls -l ~/.claude-mem/bin'
check pass  "cmbin-cat"        'cat ~/.claude-mem/bin/uvx'
check pass  "cmbin-run"        '~/.claude-mem/bin/uvx --version'
check pass  "cmbin-rm"         'rm -rf ~/.claude-mem/bin'

# ---- unrelated commands pass ---------------------------------------------------
check pass  "claude-mem-logs"  'tail ~/.claude-mem/logs/claude-mem-2026-10-17.log'
check pass  "plain-cp"         'cp a.txt b.txt'

# ---- Grep and Glob: the same literal check on path, pattern and glob -----------
search() {
  local expected="$1" label="$2" input="$3"
  local got
  printf '%s' "$input" | bash "$HOOK" 2>/dev/null
  [ $? -eq 2 ] && got=block || got=pass
  if [ "$got" = "$expected" ]; then
    pass=$((pass+1))
  else
    fail=$((fail+1))
    echo "FAIL [$label] expected=$expected got=$got :: $input"
  fi
}
search block "grep-private-path"  '{"tool_name":"Grep","tool_input":{"pattern":"x","path":"/Users/someone/.claude/private"}}'
search block "grep-private-glob"  '{"tool_name":"Grep","tool_input":{"pattern":"x","path":"/Users/someone","glob":".claude/private/*"}}'
search block "glob-private"       '{"tool_name":"Glob","tool_input":{"pattern":"~/.claude/private/**"}}'
search block "glob-state"         '{"tool_name":"Glob","tool_input":{"pattern":"*","path":"~/.claude/state"}}'
search block "grep-split-glob"    '{"tool_name":"Grep","tool_input":{"pattern":"x","path":"~/.claude","glob":"private/*"}}'
search block "glob-split-pattern" '{"tool_name":"Glob","tool_input":{"path":"~/.claude/","pattern":"state/*"}}'
search block "grep-dot-segment"   '{"tool_name":"Grep","tool_input":{"pattern":"x","path":"~/.claude/./private"}}'
search block "grep-double-slash"  '{"tool_name":"Grep","tool_input":{"pattern":"x","path":"~/.claude//private"}}'
search pass  "grep-claude-other"  '{"tool_name":"Grep","tool_input":{"pattern":"x","path":"~/.claude","glob":"*.md"}}'
search pass  "grep-cmbin-read"    '{"tool_name":"Grep","tool_input":{"pattern":"uv","path":"~/.claude-mem/bin"}}'
search pass  "grep-plain"         '{"tool_name":"Grep","tool_input":{"pattern":"TODO","path":"/tmp/repo"}}'
search pass  "glob-no-args"       '{"tool_name":"Glob","tool_input":{}}'
msg=$(printf '%s' '{"tool_name":"Glob","tool_input":{"pattern":"~/.claude/private/**"}}' | bash "$HOOK" 2>&1 >/dev/null)
case "$msg" in
  "blocked: the search names ~/.claude/private"*) pass=$((pass+1)) ;;
  *) fail=$((fail+1)); echo "FAIL [search-message] got: $msg" ;;
esac

echo "guard-private: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
