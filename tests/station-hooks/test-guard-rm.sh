#!/usr/bin/env bash
# Table-driven tests for the guard-rm PreToolUse hook.
# Target: the repo's hooks/guard-rm.sh, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points the run at
# a station copy such as ~/.claude/hooks/guard-rm.sh (per-machine, seeded from SPEC-CLAUDE-CODE.md
# §8). Run: bash tests/station-hooks/test-guard-rm.sh
# Exit 0 = all green; nonzero = failures listed.
#
# Tiers: deny = catastrophic/irreversible wipe (agent cannot self-approve);
#        ask  = recursive or glob delete (routes to the user, steer to mv);
#        pass = routine single-file removal (low blast radius).
set -u

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
stage="$(mktemp -d)"; trap 'rm -rf "$stage"' EXIT
HOOK="${HOOK_UNDER_TEST:-$(python3 "$REPO/tests/hook_stage.py" --into "$stage" guard-rm.sh)}"
[ -f "$HOOK" ] || { echo "FATAL: hook not found at $HOOK"; exit 2; }
mkdir -p "$stage/home"; export HOME="$stage/home" XDG_STATE_HOME="$stage/state"   # a hook failure log never reaches the real one
. "$(dirname "${BASH_SOURCE[0]}")/hook-fail-lib.sh"

pass=0; fail=0

check() {
  local expected="$1" label="$2" cmd="$3"
  local payload decision
  payload=$(jq -cn --arg c "$cmd" '{tool_name:"Bash",tool_input:{command:$c}}')
  decision=$(printf '%s' "$payload" | hook_decision)
  if [ "$decision" = "$expected" ]; then
    pass=$((pass+1))
  else
    fail=$((fail+1))
    echo "FAIL [$label] expected=$expected got=$decision :: $cmd"
  fi
}

# ---- must DENY: catastrophic / irreversible recursive wipes -----------------
check deny "rf-root"            'rm -rf /'
check deny "rf-root-glob"       'rm -rf /*'
check deny "rf-home-tilde"      'rm -rf ~'
check deny "rf-home-slash"      'rm -rf ~/'
check deny "rf-home-var"        'rm -rf $HOME'
check deny "rf-home-braces"     'rm -rf ${HOME}'
check deny "rf-cwd-dot"         'rm -rf .'
check deny "rf-cwd-dotslash"    'rm -rf ./'
check deny "rf-parent"          'rm -rf ..'
check deny "fr-git"             'rm -fr .git'
check deny "rf-root-space-foot" 'rm -rf / tmp'
check deny "midchain-home"      'cd /tmp && rm -rf ~'
check deny "long-recursive-home" 'rm --recursive --force ~'
check deny "sudo-root"          'sudo rm -rf /'
check deny "cmdsub-root"        'echo $(rm -rf /)'
check deny "brace-group-git"    '{ rm -rf .git; }'
# a QUOTED catastrophic target must still DENY - quoting a home/root wipe does
# not make it safe (the target is hidden from the unquoted view, so the
# catastrophic check reads a quote-stripped view of a confirmed-real rm).
check deny "quoted-home-var"    'rm -rf "$HOME"'
check deny "quoted-home-braces" 'rm -rf "${HOME}"'
check deny "quoted-root"        'rm -rf "/"'
check deny "quoted-home-chain"  'cd /tmp && rm -rf "$HOME"'
check deny "singlequoted-home"  "rm -rf '/'"
# path arithmetic that RESOLVES to a root/home ancestor must DENY (normpath)
check deny "climb-home-var"     'rm -rf $HOME/../..'
check deny "climb-quoted-home"  'rm -rf "$HOME"/../..'
check deny "climb-tilde"        'rm -rf ~/../..'
check deny "delete-home-parent" "rm -rf $(dirname "$HOME")"
# ...but a real subdir reached THROUGH .. must NOT be mistaken for a wipe
check ask  "subdir-via-dotdot"  'rm -rf $HOME/projects/../old-cache'

# ---- must ASK: recursive or glob deletes (real, but route to the user) ------
check ask "rf-node-modules"  'rm -rf node_modules'
check ask "rf-build-dir"     'rm -rf build/'
check ask "r-subtree"        'rm -r ~/projects/old-thing'
check ask "glob-logs"        'rm *.log'
check ask "glob-suffix"      'rm foo*'
check ask "rf-relative-dir"  'rm -rf ./dist'
check ask "glob-bracket"     'rm file[0-9].txt'
check ask "find-exec-rm"     'find . -name "*.tmp" -exec rm -rf {} +'
check ask "xargs-rm"         'find . -name "*.pyc" | xargs rm -f'

# ---- must PASS: routine, low-blast removals & non-rm commands ----------------
check pass "single-file"     'rm foo.txt'
check pass "single-tmp"      'rm /tmp/scratch.log'
check pass "force-single"    'rm -f stale.lock'
check pass "interactive"     'rm -i notes.md'
check pass "two-explicit"    'rm a.txt b.txt'
check pass "not-rm-word"     'npm run rm-stuff'
check pass "rm-substring"    'echo alarm clock'
check pass "quoted-rm-text"  'git commit -m "rm -rf / is dangerous"'
check pass "quoted-in-echo"  'echo "rm -rf ~"'
check pass "no-rm"           'git status'
check pass "rmdir-empty"     'rmdir emptydir'

# ---- delete forms other than rm: the main session is asked -------------------
check ask  "find-delete"     'find /tmp/old -name "*.tmp" -delete'
check ask  "git-clean"       'git clean -fdx'
check ask  "rsync-delete"    'rsync -a --delete empty/ target/'
check ask  "py-rmtree"       "python3 -c 'import shutil; shutil.rmtree(\"/tmp/old\")'"
check pass "git-clean-dry"   'git clean -n'
check pass "find-no-delete"  'find . -name "*.tmp"'

# ---- subagents: deny outside this session's scratchpad -----------------------
# A payload with agent_id is a subagent's call. Its recursive, glob, bulk and folder
# deletes are refused outside /tmp/claude-<uid>/<slug>/<session-id>/scratchpad/;
# inside that lane they pass. The session id and uid anchor the lane, as in
# the retired shell-write guard, so another session's folder or the sibling tasks/ tree
# (links into ~/.claude/projects) is never in it.
SID="test-session-0001"
UIDN=$(id -u)
LANE="/private/tmp/claude-$UIDN/-x-proj/$SID/scratchpad"
subcheck() {
  local expected="$1" label="$2" cmd="$3" sid="${4:-$SID}"
  local payload decision
  payload=$(jq -cn --arg c "$cmd" --arg s "$sid" '{tool_name:"Bash",tool_input:{command:$c},agent_id:"a1b2c3",session_id:$s,cwd:"/tmp"}')
  decision=$(printf '%s' "$payload" | hook_decision)
  if [ "$decision" = "$expected" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [sub-$label] expected=$expected got=$decision :: $cmd"; fi
}
subcheck pass "rf-tmp"          'rm -rf /tmp/arbase'
subcheck pass "rf-tmp-two"      'rm -rf /tmp/arbase /tmp/arbase2/out'
subcheck deny "rf-tmp-root"     'rm -rf /tmp/'
subcheck deny "rf-claude-tree"  "rm -rf /tmp/claude-$UIDN/other"
subcheck deny "rf-repo-dir"     'rm -r tasks/wip'
subcheck deny "glob"            'rm *.log'
subcheck deny "xargs"           'find . -name "*.pyc" | xargs rm -f'
subcheck deny "rmdir"           'rmdir tasks/wip'
subcheck deny "find-delete"     'find /tmp/old -delete'
subcheck deny "git-clean"       'git clean -fdx'
subcheck deny "rsync-delete"    'rsync -a --delete empty/ target/'
subcheck deny "py-rmtree"       "python3 -c 'import shutil; shutil.rmtree(\"/tmp/old\")'"
subcheck deny "lane-parent"     "rm -rf /private/tmp/claude-$UIDN/-x-proj/$SID"
subcheck deny "lane-sibling"    "rm -rf /private/tmp/claude-$UIDN/-x-proj/$SID/tasks"
subcheck deny "lane-dotdot"     "rm -rf $LANE/../tasks"
subcheck deny "lane-other-sid"  "rm -rf $LANE/out" "another-session"
subcheck deny "lane-quoted"     "rm -rf \"$LANE/out\""
subcheck deny "lane-glob"       "rm -rf $LANE/*"
subcheck deny "lane-mixed"      "rm -rf $LANE/out tasks/wip"
subcheck deny "catastrophic"    'rm -rf ~'
subcheck pass "lane-rf"         "rm -rf $LANE/out"
subcheck pass "lane-tmp-alias"  "rm -rf /tmp/claude-$UIDN/-x-proj/$SID/scratchpad/build"
subcheck pass "lane-rmdir"      "rmdir $LANE/empty"
subcheck pass "single-file"     'rm stale.lock'
subcheck pass "no-delete"       'git status'
# the main session's lane delete passes too; with no session id in the payload the lane
# cannot be anchored, so the delete is asked
for row in "pass|$SID" "ask|"; do
  want=${row%%|*}; sid=${row#*|}
  got=$(jq -cn --arg c "rm -rf $LANE/out" --arg s "$sid" '{tool_name:"Bash",tool_input:{command:$c},session_id:$s}' | hook_decision)
  if [ "$got" = "$want" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [main-lane sid=$sid] expected=$want got=$got"; fi
done
out=$(jq -cn --arg c 'rm -rf tasks/wip' '{tool_name:"Bash",tool_input:{command:$c},agent_id:"a1",session_id:"s"}' | bash "$HOOK" | jq -r '.hookSpecificOutput.permissionDecisionReason')
case "$out" in *scratchpad*) pass=$((pass+1));; *) fail=$((fail+1)); echo "FAIL [sub-reason-names-lane] $out";; esac

# ---- a variable the same command sets once to a temp folder is that folder ----
# Seen 2026-12-18 in 14 days of commands: 243 recursive deletes named a variable, 222 of them one
# the command itself had just set from `mktemp -d` or to a literal temp path.
varcheck() {
  local expected="$1" label="$2" cmd="$3" agent="${4:-}"
  local payload decision
  payload=$(jq -cn --arg c "$cmd" --arg s "$SID" --arg a "$agent" '{tool_name:"Bash",tool_input:{command:$c},session_id:$s,cwd:"/work/repo"} + (if $a == "" then {} else {agent_id:$a} end)')
  decision=$(printf '%s' "$payload" | hook_decision)
  if [ "$decision" = "$expected" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [var-$label] expected=$expected got=$decision :: $cmd"; fi
}
varcheck pass "mktemp-quoted"    'd=$(mktemp -d); cp a.txt "$d/"; rm -rf "$d"'
varcheck pass "mktemp-braces"    'd="$(mktemp -d)" && cd "$d" && ls; rm -rf ${d}'
varcheck pass "literal-temp"     'R=/tmp/rmprobe; mkdir -p $R; rm -rf $R'
varcheck pass "sub-mktemp"       'd=$(mktemp -d); rm -rf "$d"' a1b2c3
varcheck ask  "not-set-here"     'rm -rf "$d"'
varcheck ask  "set-twice"        'd=$(mktemp -d); d=$HOME; rm -rf "$d"'
varcheck ask  "set-by-read"      'd=$(mktemp -d); read d; rm -rf "$d"'
varcheck ask  "set-by-for"       'for d in a b; do x=1; done; d=$(mktemp -d); rm -rf "$d"'
varcheck ask  "with-suffix"      'd=$(mktemp -d); rm -rf "$d/sub"'
varcheck ask  "with-glob"        'd=$(mktemp -d); rm -rf "$d"/*'
varcheck ask  "with-dotdot"      'd=$(mktemp -d); rm -rf "$d/../x"'
varcheck ask  "claude-tree"      "R=/tmp/claude-$UIDN/x; rm -rf \$R"
varcheck ask  "outside-temp"     'R=/srv/data/proj; rm -rf $R'
varcheck ask  "other-var-beside" 'd=$(mktemp -d); rm -rf "$d" "$other"'
# a quoted target beside a temp path is still a target (found 2026-12-18: it passed unread)
varcheck ask  "quoted-beside"    'rm -rf /tmp/arbase "/srv/data/proj"'
varcheck ask  "quoted-var-beside" 'rm -rf /tmp/arbase "$other"'
varcheck deny "sub-quoted-beside" 'rm -rf /tmp/arbase "/srv/data/proj"' a1b2c3
varcheck ask  "escaped-beside"   'rm -rf /tmp/arbase /srv/some\ data/proj'
varcheck deny "home-beside"      'd=$(mktemp -d); rm -rf "$d" $HOME'
varcheck deny "sub-not-set"      'rm -rf "$d"' a1b2c3
# found by the security review of 2026-12-18: an assignment that does not set the shell's variable
varcheck deny "prefix-home"      'HOME=/tmp/x true; rm -rf "$HOME"'
varcheck ask  "prefix-pwd"       'PWD=/tmp/x true; rm -rf "$PWD"'
varcheck ask  "prefix-plain"     'd=/tmp/x true; rm -rf "$d"'
varcheck ask  "conditional"      '[ -n "$CI" ] && d=/tmp/x; rm -rf "$d"'
varcheck ask  "after-then"       'if true; then d=/tmp/x; fi; rm -rf "$d"'
varcheck ask  "in-subshell"      '(d=/tmp/x); rm -rf "$d"'
varcheck ask  "eval-resets"      'd=/tmp/x; n=d; eval "$n=$HOME"; rm -rf "$d"'
varcheck ask  "source-resets"    'd=/tmp/x; . ./env.sh; rm -rf "$d"'
varcheck ask  "exported"         'export d=/tmp/x; rm -rf "$d"'
varcheck pass "and-then-rm"      'd=$(mktemp -d) && cd "$d" && rm -rf "$d"'
varcheck pass "template"         'T=$(mktemp -d /tmp/secrev.XXXXXX); cd "$T"; git init -q up; rm -rf "$T"'
varcheck pass "dash-t"           'T=$(mktemp -d -t probe); touch "$T/a"; rm -rf "$T"'
varcheck pass "printf-uses-it"   'tmp=$(mktemp -d); printf "x\n" > "$tmp/a.txt"; rm -rf "$tmp"'
varcheck pass "dot-argument"     'd=$(mktemp -d); cd $d && git init -q && git add . ; rm -rf $d'
varcheck pass "read-from-it"     'd=$(mktemp -d); read -r line < "$d/x" || true; rm -rf "$d"'
varcheck ask  "template-in-cwd"  'T=$(mktemp -d ./probe.XXXX); rm -rf "$T"'
varcheck ask  "printf-sets-it"   'd=$(mktemp -d); printf -v d "%s" "$HOME"; rm -rf "$d"'
varcheck ask  "for-resets"       'd=$(mktemp -d); for d in a b; do :; done; rm -rf "$d"'
varcheck ask  "dot-after-then"   'd=/tmp/x; if true; then . ./env.sh; fi; rm -rf "$d"'
varcheck ask  "dot-after-and"    'd=/tmp/x; true && . ./env.sh; rm -rf "$d"'

# ---- non-Bash tools pass through untouched ----------------------------------
out=$(printf '{"tool_name":"Read","tool_input":{"file_path":"/tmp/x"}}' | bash "$HOOK")
if [ -z "$out" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [non-bash-passthrough] got: $out"; fi

# ---- deny output is valid harness JSON --------------------------------------
out=$(printf '{"tool_name":"Bash","tool_input":{"command":"rm -rf /"}}' | bash "$HOOK")
if printf '%s' "$out" | jq -e '.hookSpecificOutput.permissionDecision == "deny" and (.hookSpecificOutput.permissionDecisionReason | length > 0)' >/dev/null; then
  pass=$((pass+1))
else
  fail=$((fail+1)); echo "FAIL [deny-json-shape] $out"
fi

# ---- error paths: the guard blocks (exit 2 plus the stderr line) and logs ---------
fail_init
RMPAY='{"tool_name":"Bash","tool_input":{"command":"rm a.txt"}}'
guard_error_paths "$RMPAY"
expect_block "err-perl-fails"    "$RMPAY" "$HOOK" "$(fail_path_broken perl)"
expect_block "err-python-fails"  "$RMPAY" "$HOOK" "$(fail_path_broken python3)"
fail_done

echo "----"
echo "passed=$pass failed=$fail"
[ "$fail" -eq 0 ]
