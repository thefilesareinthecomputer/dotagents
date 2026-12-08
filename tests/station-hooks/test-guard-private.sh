#!/usr/bin/env bash
# Table-driven tests for the guard-private PreToolUse hook.
# Target: the repo's hooks/claude-code/guard-private.sh, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run at
# a station copy such as ~/.claude/hooks/guard-private.sh (per-machine, seeded from
# SPEC-CLAUDE-CODE.md §8). Run: bash tests/station-hooks/test-guard-private.sh
# Exit 0 = all green; nonzero = failures listed.
#
# block = exit 2 (any mention of ~/.claude/private or ~/.claude/state; a placing or
#         re-moding command aimed at ~/.claude-mem/bin; a fragment from the station
#         list at $HOME/.claude/private/guard-private-paths.txt, or a list it cannot parse)
# pass  = exit 0
# HOME points at a temp folder for the whole run, so the real station list is never read.
set -u

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
stage="$(mktemp -d)"; trap 'rm -rf "$stage"' EXIT
HOOK="${HOOK_UNDER_TEST:-$(python3 "$REPO/tests/hook_stage.py" --into "$stage" guard-private.sh)}"
[ -f "$HOOK" ] || { echo "FATAL: hook not found at $HOOK"; exit 2; }
export HOME="$stage/home" XDG_STATE_HOME="$stage/state"
mkdir -p "$HOME/.claude/private"
list="$HOME/.claude/private/guard-private-paths.txt"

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

# ---- station paths from $HOME/.claude/private/guard-private-paths.txt ----
check pass  "station-absent"      'cat ~/example-private-data/ledger.csv'
printf '\xef\xbb\xbfbom-first\tsaved with a byte-order mark\n# comment\n\nexample-private-data\tOnly the local agent reads it.\nno-reason-dir\ncrlf-dir\twhy\r\n  padded-dir  \tspaces around it\ng[ab]*\tglob characters are literal\nlast-no-newline\tend' > "$list"
check block "station-path"        'cat ~/example-private-data/ledger.csv'
check block "station-case"        'cat ~/Example-Private-Data/ledger.csv'
check block "station-no-reason"   'ls /tmp/no-reason-dir'
check block "station-bom"         'ls ~/bom-first'
check block "station-crlf"        'ls ~/crlf-dir/x'
check block "station-padded"      'ls ~/padded-dir'
check block "station-glob-text"   'ls ~/g[ab]*'
check pass  "station-glob-inert"  'ls ~/gax'
check block "station-last-line"   'cat ~/last-no-newline'
check pass  "station-other"       'cat ~/example-public/notes.md'
search block "station-grep"       '{"tool_name":"Grep","tool_input":{"pattern":"x","path":"~/example-private-data"}}'
msg=$(jq -cn '{tool_name:"Bash",tool_input:{command:"cat ~/example-private-data/x"}}' | bash "$HOOK" 2>&1 >/dev/null)
case "$msg" in
  "blocked: the command names example-private-data, which the user keeps private on this machine. Only the local agent reads it.") pass=$((pass+1)) ;;
  *) fail=$((fail+1)); echo "FAIL [station-message] got: $msg" ;;
esac
msg=$(jq -cn '{tool_name:"Bash",tool_input:{command:"ls ~/crlf-dir"}}' | bash "$HOOK" 2>&1 >/dev/null)
case "$msg" in *$'\r'*) fail=$((fail+1)); echo "FAIL [station-crlf-reason] carriage return in: $msg" ;; *) pass=$((pass+1)) ;; esac
printf 'mydir why not\n' > "$list"   # an editor that turned the tab into spaces
check block "station-spaces-not-tab"  'cp a.txt b.txt'
chmod 000 "$list"
check block "station-unreadable"  'cp a.txt b.txt'
chmod 600 "$list"; rm -f "$list"; mkdir "$list"
check block "station-not-a-file"  'cp a.txt b.txt'
rmdir "$list"

# ---- error paths: the guard blocks (exit 2 plus the stderr line) and logs ---------
. "$(dirname "${BASH_SOURCE[0]}")/hook-fail-lib.sh"
fail_init
GOOD='{"tool_name":"Bash","tool_input":{"command":"ls"}}'
guard_error_paths "$GOOD"
mkdir -p "$FAILD/home/.claude/private"
printf 'mydir why not\n' > "$FAILD/home/.claude/private/guard-private-paths.txt"
expect_block "err-station-list-unparseable" "$GOOD"
mkdir "$FAILD/home/.claude/private/dir-list"
rm -f "$FAILD/home/.claude/private/guard-private-paths.txt"
mkdir "$FAILD/home/.claude/private/guard-private-paths.txt"
expect_block "err-station-list-not-a-file" "$GOOD"
fail_done

echo "guard-private: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
