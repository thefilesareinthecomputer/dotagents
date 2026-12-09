#!/usr/bin/env bash
# Table-driven tests for the deny-bash-file-writes PreToolUse hook.
# Target: the repo's hooks/claude-code/deny-bash-file-writes.sh, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points
# the run at a station copy such as ~/.claude/hooks/deny-bash-file-writes.sh (per-machine, seeded from
# SPEC-CLAUDE-CODE.md §8). Run: bash tests/station-hooks/test-deny-bash-file-writes.sh
# Exit 0 = all green; nonzero = failures listed.
# Run time: each case starts the guard's whole process chain (bash, jq, perl, sed, grep and, for a
# copy, python), about 80 ms a case, so the cases run eight at a time (check and settle below) and
# the suite takes about 25 s. They move in-process when the shell reading moves into one shared
# Python helper (the hook standard, H6.1). Nothing here sleeps or polls.
set -u

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
stage="$(mktemp -d)"
# On any exit: stop case jobs that are still running, then remove the stage.
trap 'jobs -p | while read -r job; do kill "$job" 2>/dev/null; done; rm -rf "$stage"' EXIT
HOOK="${HOOK_UNDER_TEST:-$(python3 "$REPO/tests/hook_stage.py" --into "$stage" deny-bash-file-writes.sh)}"
[ -f "$HOOK" ] || { echo "FATAL: hook not found at $HOOK"; exit 2; }
# A hook failure log never reaches the real one. HOME stays real: the copy-out cases name ~ as the
# protected side, and under a temp HOME ~ would itself be a temp path.
export XDG_STATE_HOME="$stage/state"
. "$(dirname "${BASH_SOURCE[0]}")/hook-fail-lib.sh"

pass=0; fail=0

# The scratchpad lane is anchored to the session id the harness passes in, so
# every payload carries one. Fixed value: the tests assert lexical behavior.
SID="11111111-2222-3333-4444-555555555555"

# check <expected: deny|pass> <label> <command-string>
# The cases are independent, so each runs in the background, CHECK_JOBS at a time, and writes its
# result to a file; settle waits for them and counts. Call settle before removing anything a case
# that is still running could read (a temp folder, a link), and before the final count.
CHECK_JOBS=8; started=0
mkdir -p "$stage/results"
check() {
  local expected="$1" label="$2" cmd="$3"
  started=$((started+1))
  (
    # cwd is pinned to the repo: the copy check resolves relative paths against it, so without one the
    # verdicts would follow whatever folder the suite was started from.
    payload=$(jq -cn --arg c "$cmd" --arg s "$SID" --arg d "$REPO" '{tool_name:"Bash",session_id:$s,cwd:$d,tool_input:{command:$c}}')
    decision=$(printf '%s' "$payload" | hook_decision)
    if [ "$decision" = "$expected" ]; then echo ok; else echo "FAIL [$label] expected=$expected got=$decision :: $cmd"; fi
  ) > "$stage/results/$started" 2>&1 &   # procguard: exempt - one hook run per job; check or settle waits for it in the foreground, and the EXIT trap stops any that are left
  [ $((started % CHECK_JOBS)) -ne 0 ] || wait
}
settle() {
  wait
  local f got
  for f in "$stage/results"/*; do
    [ -f "$f" ] || continue
    got=$(cat "$f")
    if [ "$got" = ok ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "${got:-FAIL [case ${f##*/}] wrote no result}"; fi
    rm -f "$f"
  done
}

# ---- must DENY: shell file-write forms -------------------------------------
check deny "redirect-create"     'cat > x.md'
check deny "redirect-append"     'echo hi >> notes.md'
check deny "redirect-midpipe"    'grep foo bar.txt > out.txt'
check deny "ampersand-redirect"  'make &> build.log'
check deny "tee"                 'echo hi | tee file.txt'
check deny "tee-append"          'printf x | tee -a log.md'
check deny "sed-inplace"         'sed -i s/a/b/ file.md'
check deny "sed-inplace-bundled" 'sed -riE s/a/b/ file.md'
check deny "perl-inplace"        'perl -pi -e s/a/b/ f.md'
check deny "sed-inplace-tilde"   'sed -i~ s/a/b/ file.md'
check deny "sed-inplace-usuffix" 'sed -i_bak s/a/b/ file.md'
check deny "sed-inplace-digit"   'sed -i2 s/a/b/ file.md'
check deny "perl-inplace-tilde"  'perl -i~ -pe s/a/b/ f.md'
check deny "py-open-write"       'python3 -c '"'"'open("f","w").write("x")'"'"''
check deny "py-open-append"      'python3 -c '"'"'open("f","a").write("x")'"'"''
# open() writes only with a whole quoted mode that has w, a, x or +; a file name that starts with
# one of those letters is a read.
check pass "py-open-read-a-name"   "python3 -c \"print(open('analysis.json').read())\""
check pass "py-open-read-w-name"   "python3 -c \"print(len(open('words.txt').read()))\""
check pass "py-open-read-mode"     "python3 -c \"open('f.txt', 'r').read(); open('g.bin', 'rb').read()\""
check pass "py-open-join-read"     "python3 -c \"import os; print(open(os.path.join('d', 'a.txt')).read())\""
check pass "py-open-encoding-only" "python3 -c \"print(open('f.txt', encoding='utf-8').read())\""
check deny "py-open-mode-kw"       "python3 -c \"open('f.txt', mode='a').write('x')\""
check deny "py-open-wb"            "python3 -c \"open(p, 'wb').write(b'x')\""
check deny "py-open-r-plus"        "python3 -c \"open(p, 'r+').write('x')\""
check deny "py-open-then-encoding" "python3 -c \"open(p, 'w', encoding='utf-8').write('x')\""
check deny "py-path-open-w"        "python3 -c \"from pathlib import Path; Path('f').open('w').write('x')\""
check deny "py-open-escaped-quotes" 'python3 -c "open(\"notes.md\", \"w\").write(1)"'
check deny "py-open-nested-call"   "python3 -c \"import os; open(os.path.join('docs', 'o.txt'), 'w').write('x')\""
check pass "py-open-nested-read"   "python3 -c \"import os; print(open(os.path.join('d', 'w'), 'r').read())\""
check deny "py-heredoc-open"     'python3 - <<EOF
open("f","w").write("x")
EOF'
check deny "py-write-text"       'python3 -c '"'"'from pathlib import Path; Path("f").write_text("x")'"'"''
check deny "py-heredoc-json-dump-to-open" 'python3 - <<EOF
import json
json.dump({}, open("s.json","w"))
EOF'
# hardening round (2026-07-12 security review): habit-tier evasions
check deny "gsed-inplace"        'gsed -i s/a/b/ file.md'
check deny "py-open-exclusive"   'python3 -c '"'"'open("f","x").write("1")'"'"''
check deny "node-writefilesync"  'node -e '"'"'require("fs").writeFileSync("f","x")'"'"''
check deny "node-appendfile"     'node -e '"'"'fs.appendFile("f","x",cb)'"'"''
check deny "git-apply-heredoc"   'git apply <<EOF
diff --git a/f b/f
EOF'
check deny "patch-heredoc"       'patch f.md <<EOF
@@ -1 +1 @@
EOF'
check deny "dd-of"               'echo hi | dd of=f.md'
check deny "truncate"            'truncate -s 0 f.md'
# scrub-boundary regressions: contrived names must not smuggle writes
check deny "dev-nullish"         'echo x > /dev/nullish'
check deny "fd-dup-glued-file"   'echo x >&123file'

# ---- must PASS: legitimate read/exec forms ----------------------------------
check pass "git-status"        'git status'
check pass "git-log"           'rtk git log --oneline -5'
check pass "git-commit"        'git commit -m "docs: update counts"'
check pass "stderr-null"       'ls -la 2>/dev/null'
check pass "stdout-null-dup"   'pytest -q > /dev/null 2>&1'
check pass "py-read-json"      'python3 -c '"'"'import json; print(json.load(open("s.json")))'"'"''
check pass "py-json-tool"      'python3 -m json.tool evals.json'
check pass "py-unittest"       'python3 -m unittest discover -s tests'
check pass "sed-read-only"     'sed -n 3p SKILL.md'
check pass "sed-read-dashword-path" 'sed -n 1,15p skills/ai-engineering/resources/link-ledger.md'
check pass "sed-read-dashi-filename" 'sed -n 3p bar-input.txt'
check pass "sed-expression"    'sed -E "s;foo;bar;" file.md'
check pass "grep"              'grep -rn pattern skills/'
check pass "jq-read"           'jq -r .name package.json'
check pass "find"              'find . -name "*.md"'
check pass "chmod"             'chmod +x script.sh'
# programs that write files at RUNTIME must pass - the hook guards inline
# content authoring, not tool execution (non-constriction guarantee)
check pass "engine-writes-db"  'python3 skills/markdown-kg/scripts/markdown_kg.py ingest ~/vault'
check pass "git-apply-file"    'git apply fix.patch'
check pass "node-read"         'node -e '"'"'console.log(require("./package.json").name)'"'"''
check pass "gsed-read"         'gsed -n 3p file.md'
check pass "sqlite-insert"     'sqlite3 graph.db "INSERT INTO notes VALUES (1)"'
check pass "npm-install"       'npm install --save-dev vitest'
check pass "file-relocation"   'mv tasks/plan.md tasks/plan-old.md'
check pass "recursive-copy"    'cp -R skills/markdown-kg /tmp/kb-copy'
check pass "git-mv"            'git mv HANDOFF.md tasks/todo.md'
check pass "mkdir"             'mkdir -p tests/station-hooks'

# ---- quote-awareness: innocent quoted text must PASS (the git-commit fix) --
check pass "quoted-gt-commit"    'git commit -m "recall 73 > 90"'
check pass "quoted-pattern-word" 'git commit -m "guard catches dd of= and tee"'
check pass "quoted-grep-gt"      'grep -n "=>" src/app.ts'
check pass "echo-quoted-arrow"   'echo "a -> b > c" | head -1'
# multi-line quoted strings are ONE quoted span (line-based stripping bug)
check pass "multiline-quoted-commit" 'git commit -m "feat: guard hardening

covers sed/gsed/perl -i (bundled flags), dd of=, tee, truncate
and output redirection > with steering text"'
# real writes still deny when the operator is outside quotes
check deny "quoted-msg-real-write" 'echo "innocent text" > f.md'
check deny "multiline-msg-then-write" 'git commit -m "line one
line two" && echo done > status.md'

# ---- quote SOUNDNESS: unsound-stripper bypasses must DENY (2026-07-12) -------
# The old s/'"'"'…'"'"'//;s/"…"// strip mis-parsed these and let the redirect slip.
# 1) apostrophes inside two double-quoted args form a phantom single-quote span
#    that swallowed the real redirect between them.
check deny "apostrophe-phantom-span" $'echo "a\'" > "b\'"'
# 2) backslash-escaped quotes: \" is a literal ", not a quote boundary; the
#    real redirect sits OUTSIDE quotes.
check deny "escaped-quote-redirect" 'echo \"a > b\"'
# 3) <> read-write open creates/truncates a file (left of > is <, boundary miss)
check deny "readwrite-redirect" 'cat 0<>f.md'

# ---- quote SOUNDNESS: legitimate forms these fixes must still PASS -----------
# heredoc BODY text containing > is data (fed to a pipe), not a redirect
check pass "heredoc-body-gt" 'cat <<EOF | wc -l
score 5 > 3 wins
EOF'
# an escaped > is a literal character, not a redirect (writes nothing)
check pass "escaped-literal-gt" 'echo \> literal-arrow'
# process substitution is not a file write
check pass "procsub-diff" 'diff <(sort a.txt) <(sort b.txt)'
# a redirect ON the heredoc command line is still a real write → DENY
check deny "heredoc-cmdline-redirect" 'cat > out.md <<EOF
body line
EOF'

# ---- scratchpad lane: > and >> into THIS session's scratchpad PASS ----------
# (2026-07-28) That one directory is disposable and outside every repo, so a
# write there has no diff to review and no /rewind state to lose.
SP="/private/tmp/claude-$(id -u)/-proj-slug/$SID/scratchpad"
SP_SHORT="/tmp/claude-$(id -u)/-proj-slug/$SID/scratchpad"
check pass "scratch-redirect"      "python3 eval.py > $SP/results.json"
check pass "scratch-append"        "echo probe >> $SP/log.txt"
check pass "scratch-no-private"    "pytest -q > $SP_SHORT/run.log"
check pass "scratch-with-fd-dup"   "ollama serve > $SP/ollama.log 2>&1"
check pass "scratch-stderr-fd"     "python3 eval.py > $SP/out.json 2> $SP/err.log"
check pass "scratch-amp-redirect"  "make &> $SP/build.log"
check pass "scratch-then-pipe"     "sort urls.txt > $SP/u.txt; wc -l $SP/u.txt"
check pass "scratch-nested-dir"    "python3 eval.py > $SP/runs/2026/out.json"
# ---- lane boundaries: the harness owns the rest of the tree, so it DENIES ----
# tasks/ is a sibling of scratchpad/ and is full of harness-planted symlinks
# into ~/.claude/projects; granting the tree would grant those. Anchoring on
# <session-id>/scratchpad/ is what keeps the lane honest.
check deny "scratch-sibling-tasks" "echo x > $(dirname "$SP")/tasks/a732068d8cdeb8b81.output"
check deny "scratch-session-root"  "echo x > $(dirname "$SP")/f.json"
check deny "scratch-other-session" "echo x > /private/tmp/claude-$(id -u)/-proj-slug/99999999-0000-0000-0000-000000000000/scratchpad/f.json"
check deny "scratch-slug-traversal" "echo x > /private/tmp/claude-$(id -u)/-proj/$SID/scratchpad/../tasks/f.output"
check deny "scratch-traversal"     "echo x > $SP/../../../../../$HOME/.agents/f.md"
check deny "scratch-wrong-uid"     "echo x > /tmp/claude-999999/-proj-slug/$SID/scratchpad/f"
check deny "scratch-prefix-glued"  "echo x > /tmp/claude-$(id -u)x/-proj-slug/$SID/scratchpad/f"
check deny "scratch-var-target"    'echo x > $SP/f.json'
check deny "scratch-quoted-target" "echo x > \"$SP/f.json\""
check deny "scratch-cmdsub-target" "echo x > $SP/\$(whoami).json"
check deny "scratch-colon-target"  "echo x > $SP/a:b.json"
check deny "scratch-tilde-target"  "echo x > $SP/~backup.json"
check deny "scratch-readwrite"     "cat 0<>$SP/f.md"
check deny "scratch-tee"           "echo x | tee $SP/f.txt"
check deny "scratch-sed-inplace"   "sed -i s/a/b/ $SP/f.md"
check deny "scratch-dd-of"         "echo x | dd of=$SP/f.md"
check deny "scratch-py-open"       "python3 -c 'open(\"$SP/f\",\"w\").write(\"x\")'"
check deny "scratch-lane-then-repo" "python3 eval.py > $SP/ok.json && echo done > status.md"
check deny "scratch-lane-then-repo-nl" "python3 eval.py > $SP/ok.json
echo done > status.md"
# a payload with no session_id gets the unmatchable sentinel: lane closed
out=$(jq -cn --arg c "echo x > $SP/f.json" '{tool_name:"Bash",tool_input:{command:$c}}' | bash "$HOOK")
if printf '%s' "$out" | jq -e '.hookSpecificOutput.permissionDecision == "deny"' >/dev/null 2>&1; then
  pass=$((pass+1))
else
  fail=$((fail+1)); echo "FAIL [scratch-no-session-id] expected deny, got: $out"
fi

# ---- temp-root lane: > and >> into /tmp or the macOS temp folder PASS --------
# The lane checks the filesystem, so these cases use a real temp directory.
TD=$(mktemp -d /tmp/deny-bash-test.XXXXXX)
VD=$(mktemp -d "${TMPDIR:-/tmp}/deny-bash-test.XXXXXX")
mkdir "$TD/sub"
ln -s "$REPO/README.md" "$TD/link.md"
ln -s "$REPO" "$TD/repo-link"
check pass "tmp-plain"             'echo x > /tmp/slop_test_out.txt'
check pass "tmp-private"           'pytest -q > /private/tmp/run.log 2>&1'
check pass "tmp-subdir"            "python3 eval.py >> $TD/sub/out.json"
case "$VD" in /var/folders/*|/private/var/folders/*)
  check pass "tmp-var-folders"     "python3 eval.py > $VD/out.json" ;;
esac
check deny "tmp-symlink-target"    "echo x > $TD/link.md"
check deny "tmp-symlink-parent"    "echo x > $TD/repo-link/f.md"
# A folder that does not exist yet is judged by its nearest existing ancestor, since the same
# command usually makes it (mkdir -p /tmp/x && cmd > /tmp/x/out). It gets no lane when the command
# also links, copies, moves, extracts or clones, which could put a link where the folder will be.
ln -s /nonexistent-deny-bash-test "$TD/dangling"
check pass "tmp-missing-parent"      "echo x > $TD/nope/f.md"
check pass "tmp-mkdir-then-redirect" "mkdir -p $TD/new/deep && python3 eval.py > $TD/new/deep/out.json"
check pass "tmp-missing-git-show"    "mkdir -p $TD/base && git show HEAD:README.md > $TD/base/README.md; git status --short"
check deny "tmp-missing-then-copy"   "cp -R docs $TD/tree && echo x > $TD/tree/f.md"
check deny "tmp-missing-then-tar"    "tar -xf docs.tar -C $TD && echo x > $TD/docs/f.md"
check deny "tmp-missing-then-clone"  "git clone -q . $TD/clone && echo x > $TD/clone/f.md"
check deny "tmp-missing-then-git-switch" "git -C $TD/repo switch b; echo x > $TD/repo/lnk/out.txt"
check deny "tmp-missing-then-7z"     "7z x a.7z -o$TD/x && echo x > $TD/x/f.md"
check deny "tmp-missing-then-ln"     "ln -s $REPO $TD/l2 && echo x > $TD/l2/f.md"
check deny "tmp-missing-under-link"  "echo x > $TD/repo-link/new/f.md"
check deny "tmp-missing-dangling"    "echo x > $TD/dangling/new/f.md"
check deny "tmp-missing-dotdot"      "echo x > $TD/nope/../../f.md"
check deny "tmp-missing-claude-tree" "echo x > /tmp/claude-$(id -u)/-proj-slug/new/f.md"
check deny "tmp-traversal"         "echo x > /tmp/../$HOME/f.md"
# /tmp/claude-<uid>/ itself is an existing directory under /tmp: a file directly in it passes;
# a folder under it (another session's scratchpad, the tasks/ symlink farm) does not.
check pass "tmp-claude-uid-dir"    "cmd > /tmp/claude-$(id -u)/x.log 2>&1"
check deny "tmp-claude-tree"       "echo x > /tmp/claude-$(id -u)/-proj-slug/other-session/f.md"
check deny "tmp-claude-tasks"      "echo x > /tmp/claude-$(id -u)/-proj-slug/tasks/f.md"
check deny "tmp-claude-var"        'cmd > /tmp/claude-$UID/x.log'
# another user's /tmp/claude-<name>/ (an existing folder, so only the uid check can refuse it)
OD=$(mktemp -d /tmp/claude-otheruser.XXXXXX)
check deny "tmp-claude-other-user" "cmd > $OD/x.log"
check deny "tmp-claude-other-user-literal" 'cmd > /tmp/claude-otheruser/x.log'
settle
rmdir "$OD"
check deny "tmp-claude-dotdot"     "cmd > /tmp/claude-$(id -u)/../x.log"
# A plain file directly in /tmp whose name starts with claude- is in no harness folder; a folder
# with such a name is still refused, and so is a link.
check pass "tmp-claude-named-file"   'cmd > /tmp/claude-kg-out.txt'
check deny "tmp-claude-named-folder" 'cmd > /tmp/claude-kgtest/err.txt'
CL="/tmp/claude-deny-bash-test-link.$$"
ln -s "$REPO/README.md" "$CL"
check deny "tmp-claude-named-link"   "cmd > $CL"
settle
rm -f "$CL"
check pass "tmp-subdir-existing"   "cmd > $TD/sub/x.log 2>&1"
check deny "tmp-subdir-var"        "cmd > $TD/sub/\$NAME.log"
check deny "tmp-subdir-dotdot"     "cmd > $TD/sub/../../x.log"
mkdir "$VD/sub"
case "$VD" in /var/folders/*|/private/var/folders/*)
  check pass "tmp-var-folders-subdir" "cmd > $VD/sub/x.log 2>&1"
  check deny "tmp-var-folders-dotdot" "cmd > $VD/sub/../../x.log" ;;
esac
check deny "tmp-var-target"        'echo x > $TMPDIR/f.md'
check deny "tmp-then-repo"         'echo x > /tmp/a.txt && echo y > b.md'
check deny "tmp-tee"               'echo x | tee /tmp/a.txt'
check deny "tmp-sed-inplace"       'sed -i s/a/b/ /tmp/a.txt'
# Partly quoted or escaped targets: the view must not join the pieces around
# the quotes into a lane path the shell never opens.
check deny "tmp-partial-quote"     'echo hi > /tmp/."./../Users/me/f"'
check deny "tmp-partial-quote-and" 'echo hi > /tmp/."./../Users/me/f" && ls'
check deny "tmp-escaped-dots"      "echo hi > $TD/sub/\\.\\./\\.\\./f"
check deny "quoted-target-at-end"  'echo hi >"/Users/me/f"'
check deny "squoted-target-at-end" "echo hi >'/Users/me/f'"
# Links: one made in the same command, and an existing hard link.
check deny "tmp-ln-same-command"   'ln -s /Users/me/f /tmp/zz && echo hi > /tmp/zz'
touch "$TD/orig.txt"; ln "$TD/orig.txt" "$TD/hard.txt"
check deny "tmp-hard-link"         "echo x > $TD/hard.txt"
check pass "tmp-plain-file"        "echo x > $TD/orig-not-linked.txt"

# ---- nested shells, eval and command substitution: the code they run is checked
check deny "nested-bash-c"         "bash -c 'echo x > /Users/me/f'"
check deny "nested-sh-c-append"    'sh -c "echo x >> ~/f"'
check deny "nested-zsh-lc-tee"     "zsh -lc 'printf x | tee ~/f'"
check deny "nested-eval"           'eval "echo x > /Users/me/f"'
check deny "nested-eval-sed-i"     "eval 'sed -i s/a/b/ ~/.zshrc'"
check deny "nested-pipe-to-bash"   "echo 'echo x > ~/f' | bash"
check deny "nested-heredoc-bash"   "$(printf 'bash <<EOF\necho x > ~/f\nEOF')"
check deny "nested-heredoc-pipe-sh" "$(printf 'cat <<EOF | sh\necho x > ~/f\nEOF')"
check deny "subst-in-dquotes"      'echo "$(echo x > /Users/me/f)"'
check deny "backtick-in-dquotes"   'echo "`echo x > /Users/me/f`"'
check pass "nested-tmp-write"      "bash -c 'echo x > /tmp/ok2.txt'"
check pass "nested-no-write"       "bash -c 'ls -la'"
check pass "subst-read-only"       'echo "$(git rev-parse HEAD)"'
check pass "subst-unquoted"        'ls $(pwd) | head'
check pass "commit-heredoc-gt"     "$(printf 'git commit -m "$(cat <<%sEOF%s\nfix: a > b\nEOF\n)"' "'" "'")"
check pass "devnull-in-subst"      'x=$(command -v jq 2>/dev/null)'
# Quoting starts afresh inside a substitution, and single-quoted or escaped backticks are text
# (shapes from real refused commands).
check pass "subst-awk-quoted-gt"   'end=$(awk -v s=3 '"'"'NR>s && /^x/{print NR; exit}'"'"' notes.md); echo "$end"'
check pass "squoted-backticks-gt"  'grep -n '"'"'^```yaml'"'"' notes.md | awk -F: '"'"'$1>600 && $1<1500'"'"'; grep -c '"'"'^```'"'"' notes.md'
check pass "escaped-backtick-gt"   'grep -n "join\` adds" protocol.md | awk -F: '"'"'$1>600'"'"''
check deny "subst-nested-dquotes"  'echo "$(echo "$(echo x > /Users/me/f)")"'
check deny "subst-quoted-then-write" 'x=$(awk '"'"'$1>3'"'"' f.txt > out.md)'
check deny "backtick-quoted-then-write" 'x=`awk '"'"'$1>3'"'"' f.txt > out.md`'
# A quote inside a substitution does not end the double-quoted string around it, so a redirect
# after that string is still a redirect, and a quoted ">" in the body is still data.
check deny "dquoted-subst-quote-then-write"    'echo "$(echo "it'"'"'s")" > ~/f'
check deny "dquoted-subst-quote-then-write-2"  'echo "$(echo "it'"'"'s")"; echo x > ~/f; echo "'"'"'"'
check deny "dquoted-backtick-quote-then-write" 'echo "`echo it'"'"'s`" > ~/f; echo "'"'"'"'
check deny "dquoted-backtick-dquote-then-write" 'echo "`echo "it'"'"'s"`" > ~/f'
check deny "dquoted-subst-brace-quote-then-write" 'echo "$(echo "${x:-it'"'"'s}")" > ~/f'
check deny "dquoted-subst-quote-then-sed-i"    'echo "$(printf %s "it'"'"'s" | tr a-z A-Z)"; sed -i "" s/a/b/ ~/f'
check pass "dquoted-subst-quoted-gt"           'echo "$(awk "NR>3" notes.md)"'
check pass "dquoted-subst-quote-no-write"      'echo "$(echo "it'"'"'s")"; echo "'"'"'"'
# A body whose end the text does not settle is read as before, so a later ")" cannot be taken for
# its end and hide the redirect (found by review: zsh and dash do not count the "(" in ${x%(} or
# [(], and each of the first two writes ~/f there).
check deny "dquoted-subst-brace-paren"         'echo "$(echo ${x%[(]})" > ~/f'
check deny "dquoted-subst-brace-paren-later"   'echo "$(echo ${x%(})" > ~/f; echo "x)"'
check deny "dquoted-subst-glob-paren"          'echo "$(echo [(])" > ~/f; echo "x)"'
check deny "dquoted-subst-escaped-paren"       'echo "$(echo \()" > ~/f; echo "x)"'
check deny "dquoted-subst-comment-paren"       "$(printf 'echo "$(echo a # ()" > ~/f\necho "x)"')"
check deny "dquoted-subst-deep-nesting"        "echo \"$(printf '$(%.0s' $(seq 1 300))echo x > ~/f$(printf ')%.0s' $(seq 1 300))\""
# Arithmetic expansion: in $((...)) ">" compares and ">>" shifts, so a plain one holds no redirect
# (shapes from real refused commands). bash 3.2, zsh, dash and sh were each run on the last pass
# case and wrote no file. One that holds anything but names, digits, blanks, operators, parentheses
# and $name or ${name} is read as shell text, because shells disagree on where it ends (zsh ran
# arith-brace-paren as a command and wrote ~/f); so is "$((cmd) )", a subshell in a substitution.
check pass "arith-braced-name"     'echo $((${n}>3)) $(( $m >= ${n} ))'
check deny "arith-brace-paren"     '(echo $(( ${x%[(]}echo hi ) > ~/f ))'
check deny "arith-brace-paren-in-subst" 'echo $(echo $(( ${x%(}echo hi ) > ~/f )))'
check deny "arith-bracket"         '(echo $(( [(] echo hi ) > ~/f ))'
check pass "arith-compare"         'echo $((n>3))'
check pass "arith-ternary-dquoted" 'n=20; sed -n "$((n>12?n-12:1)),$((n+34))p" notes.md'
check pass "arith-shift-dquoted"   'echo "$(( n >> 2 ))"'
check pass "arith-assign"          'x=$((a>b?a:b)); echo $x'
check pass "arith-inner-parens"    'echo $(((a+b)>(c*2)))'
check pass "arith-in-subst"        'x=$(echo $((n>3))); echo "$x"'
check pass "arith-words"           'echo $((echo x > ~/f))'
check deny "arith-then-redirect"   'echo $((n>3)) > notes.md'
check deny "arith-in-target"       'echo x > notes$((n>3)).md'
check deny "arith-subshell-form"   'echo $((echo x > ~/f) )'
check deny "arith-two-subshells"   'echo $((echo a > ~/f); (echo b))'
check deny "arith-nested-subst"    'echo $(( $(echo 1 > ~/f; echo 1) + 1 ))'
check deny "arith-nested-subst-dquoted" 'echo "$(( $(echo 1 > ~/f; echo 1) + 1 ))"'
check deny "arith-quoted-paren"    'echo $((echo x > ~/f; echo ")"))'
check deny "arith-comment"         "$(printf 'echo $((echo x > ~/f # ))\n))')"
check deny "arith-newline"         "$(printf 'echo $((echo x > ~/f\n))')"
check deny "arith-backtick"        'echo $(( `echo 1 > ~/f` + 1 ))'
check deny "arith-in-bash-c"       "bash -c 'echo \$((n>3)) > ~/f'"

# ---- copies out of the temp folder are refused (hooks/_copy_out.py) ----------
touch "$TD/ok.txt"
check deny "copy-out-cp"           "cp $TD/ok.txt /Users/me/f"
check deny "copy-out-cp-tilde"     'cp /tmp/ok.txt ~/f'
check deny "copy-out-mv-repo"      "mv $TD/ok.txt ~/.agents/x"
check deny "copy-out-cp-t"         "cp -t ~/ $TD/ok.txt"
check deny "copy-out-rsync"        "rsync -a $TD/ ~/x/"
check deny "copy-out-install"      "install -m 644 $TD/ok.txt ~/bin/x"
check deny "copy-out-ln"           "ln -s $TD/ok.txt ~/link"
check deny "copy-out-after-cd"     'cd /tmp && cp ok.txt ~/f'
check deny "copy-out-variable"     'cp $TMPDIR/ok.txt ~/f'
check deny "copy-out-tar-x"        "tar -xzf $TD/a.tgz -C ~/x"
check deny "copy-out-unzip"        "unzip $TD/a.zip -d ~/x"
check deny "copy-out-unparsable"   "cp '$TD/ok.txt ~/f"
# Quotes inside a substitution: the copy check reads the command without the substitution bodies
# when it does not tokenize as written (the shape of a real refused command, a read-only search
# whose pattern holds the word install), and the bodies are still read with their quotes off.
check pass "copy-word-in-subst-quotes"    'echo "count: $(git grep -cE "(pip|npm)[\"'"'"', ]+install" -- tests | wc -l)"'
check deny "copy-out-beside-subst-quotes" 'echo "n: $(grep -c "it'"'"'s" notes.md)"; cp /tmp/ok.txt ~/f'
check deny "copy-out-inside-subst-quotes" 'echo "n: $(cp "/tmp/ok.txt" ~/f; echo "it'"'"'s")"'
check deny "copy-out-subst-unclosed"      'echo "n: $(grep -c "it'"'"'s" notes.md; cp /tmp/ok.txt ~/f'
check pass "copy-within-tmp"       "cp $TD/ok.txt $TD/copy.txt"
check pass "copy-into-tmp"         'cp README.md /tmp/readme-copy.md'
check pass "copy-within-home"      'cp ~/.agents/README.md ~/.agents/README.copy'
check pass "archive-into-tmp"      "git archive HEAD | tar -x -C $TD"
check pass "tar-list"              "tar -tzf $TD/a.tgz"
check pass "mv-to-archive"         'mv notes.md __archive/notes.md'
# Review round 2: forms the first copy check missed.
check deny "copy-out-cp-f"         'cp -f /tmp/ok.txt ~/f'
check deny "copy-out-mv-f"         'mv -f /tmp/ok.txt ~/.agents/x'
check deny "copy-out-rsync-o"      'rsync -o /tmp/ok.txt ~/f'
check deny "copy-out-unzip-P"      'unzip -P pw /tmp/a.zip -d ~/x'
check deny "copy-out-dev-stdin"    'cp /dev/stdin ~/f <<< payload'
check deny "copy-out-proc-subst"   'cp <(echo payload) ~/f'
check deny "copy-out-tar-stdin"    'cat /tmp/a.tar | tar -xf - -C ~/x'
check deny "copy-out-abs-cp"       '/bin/cp /tmp/ok.txt ~/f'
check deny "copy-out-in-bash-c"    'bash -c "cp /tmp/ok.txt ~/f"'
check deny "copy-out-in-eval"      'eval "cp /tmp/ok.txt ~/f"'
check deny "copy-out-in-subst"     'echo $(cp /tmp/ok.txt ~/f)'
check deny "copy-out-if-then"      'if true; then cp /tmp/ok.txt ~/f; fi'
check deny "copy-out-subshell"     '(cp /tmp/ok.txt ~/f)'
check deny "copy-out-exec"         'exec cp /tmp/ok.txt ~/f'
check deny "copy-out-timeout"      'timeout 5 cp /tmp/ok.txt ~/f'
check deny "copy-out-command-p"    'command -p cp /tmp/ok.txt ~/f'
check deny "copy-out-env-i"        'env -i cp /tmp/ok.txt ~/f'
check deny "copy-out-find-exec"    'find /tmp/ok.txt -exec cp {} ~/f +'
# The same find copy from inside a temp folder: the "+" that ends -exec is not the destination.
out=$(jq -cn --arg c 'find /tmp/ok.txt -exec cp {} ~/f +' --arg s "$SID" --arg d "$TD" '{tool_name:"Bash",session_id:$s,cwd:$d,tool_input:{command:$c}}' | hook_decision)
if [ "$out" = deny ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [copy-out-find-exec-temp-cwd] expected=deny got=$out"; fi
check deny "copy-out-xargs"        'echo /tmp/ok.txt | xargs -I@ cp @ ~/f'
check deny "copy-out-pushd"        'pushd /tmp && cp ok.txt ~/f'
check deny "copy-out-git-apply"    'git apply /tmp/x.patch'
check deny "copy-out-patch-stdin"  'patch -p1 < /tmp/x.patch'
check deny "copy-out-cpio"         'cd /tmp && echo ok.txt | cpio -pdm ~/x'
check deny "nested-abs-bash"       '/bin/bash -c "echo x > ~/f"'
check deny "nested-pipe-abs-sh"    'echo "echo x > ~/f" | /bin/sh'
check deny "nested-long-flag"      'bash --norc -c "echo x > ~/f"'
check deny "nested-shell-var"      '$SHELL -c "echo x > ~/f"'
check deny "nested-source-stdin"   '. /dev/stdin <<< "echo x > ~/f"'
check deny "nested-source-after-and" 'true && . /dev/stdin <<< "echo x > ~/f"'
check deny "nested-source-then"    'if true; then . /dev/stdin <<< "echo x > ~/f"; fi'
check deny "nested-source-indent"  '  . /dev/stdin <<< "echo x > ~/f"'
# Every command position bash or zsh accepts for "." (security review rows).
P='/dev/stdin <<< "echo x > ~/f"'
check deny "dot-if"                "if . $P; then :; fi"
check deny "dot-while"             "while . $P; do break; done"
check deny "dot-until"             "until . $P; do :; done"
check deny "dot-elif"              "if false; then :; elif . $P; then :; fi"
check deny "dot-assign-prefix"     "FOO=1 . $P"
check deny "dot-redirect-first"    '<<< "echo x > ~/f" . /dev/stdin'
check deny "dot-case-arm"          "case a in a) . $P;; esac"
check deny "dot-time-p"            "time -p . $P"
check deny "dot-command-p"         "command -p . $P"
check deny "dot-zsh-noglob"        "noglob . $P"
check deny "dot-zsh-nocorrect"     "nocorrect . $P"
check deny "dot-zsh-dash"          "- . $P"
check deny "dot-zsh-repeat"        "repeat 1 . $P"
check deny "dot-coproc"            "coproc . $P"
check deny "dot-single-quoted"     "'.' $P"
check deny "dot-escaped"           "\\. $P"
check deny "dot-ifs"               ".\${IFS}$P"
check deny "dot-pipe-feed"         "echo 'echo x > ~/f' | . /dev/stdin"
check deny "dot-pipe-assign"       "echo 'echo x > ~/f' | FOO=1 . /dev/stdin"
check deny "dot-pipe-newline"      "$(printf "echo 'echo x > ~/f' |\n  . /dev/stdin")"
check deny "dot-proc-subst"        '. <(echo "echo x > ~/f")'
check deny "dot-zsh-eq-subst"      '. =(echo "echo x > ~/f")'
check deny "dot-before-pipe-func"  'f(){ . /dev/stdin; }; echo "echo x > ~/f" | f'
check deny "dot-coproc-fd"         'coproc echo "echo x > ~/f"; . /dev/fd/${COPROC[0]}'
check deny "dot-alias"             'alias s=.; echo "echo x > ~/f" | s'
check deny "source-quoted"         "\"source\" $P"
check deny "eval-escaped"          '\eval "echo x > ~/f"'
# A lone "." or the word "source" is an argument unless it reads inline code (stdin, a file
# descriptor, a process substitution): these shapes from real refused commands must pass.
check pass "kg-read-no-dot"        "python3 kg.py read 'docs:SPEC#Goal > Scope'"
check pass "kg-read-abs-path"      "python3 kg.py read ~/repo 'docs:SPEC#Goal > Scope'"
check pass "kg-read-dot-path"      "python3 kg.py read . 'docs:SPEC#Goal > Scope' | head -4"
check pass "find-dot-awk-gt"       "find . -name '*.py' | xargs wc -l | awk '\$1>=300'"
check pass "ingest-dot-sql-gt"     "python3 code_kg.py ingest . 2>&1 | tail -2; sqlite3 .kg/code-kg.db \"select count(*) from files where size>0;\""
check pass "grep-dot-angle-pattern" "grep -rl -F 'x' . 2>/dev/null | head -3; grep -o '<summary>[^<]*</summary>' notes.md | head -2"
check pass "grep-source-word-awk"  "awk 'NR>=446' notes.md | grep -n -i \"pause.source\\|source connector\" | head -20"
check pass "source-file-awk-gt"    "source .venv/bin/activate && python3 -m pytest -q 2>&1 | awk '\$1>3'"
check deny "source-quoted-stdin"   ". \"/dev/stdin\" <<< \"echo x > ~/f\""
check deny "nested-c-heredoc"      "$(printf 'bash -c "$(cat <<%sEOF%s\necho x > ~/f\nEOF\n)"' "'" "'")"
# ---- a heredoc body is data unless a shell reads it (shapes from real refused commands) ----
# A python body holding ">" beside a word a nested-shell trigger matches ("source", "eval", "alias", a lone ".").
check pass "py-heredoc-gt-source-word" "$(printf 'python3 - <<%sEOF%s\n# the source of the count\nn = 3\nprint("more" if n > 2 else "fewer")\nEOF' "'" "'")"
check pass "py-heredoc-gt-eval-word"   "$(printf 'python3 - <<%sEOF%s\nimport re\n# eval is not used here\nprint(re.search(r"[0-9]+ > [0-9]+", "3 > 2"))\nEOF' "'" "'")"
check pass "py-heredoc-gt-lone-dot"    "$(printf 'python3 - <<%sEOF%s\nimport os\nfor name in os.listdir( . if False else "."):\n    print(len(name) > 3)\nEOF' "'" "'")"
# A commit message on stdin: its lines are prose, not commands (a copier word, "$", an apostrophe).
check pass "commit-F-heredoc-prose"    "$(printf 'git commit -q -F - <<%sEOF%s\nhooks: the patch step reads $HOME\n\nit doesn%st mv files any more\nEOF' "'" "'" "'")"
check pass "commit-F-heredoc-copier"   "$(printf 'git commit -q -F - <<%sEOF%s\ntests: cp /tmp/sample.txt ~/notes is refused\nEOF' "'" "'")"
# The body is still shell text when a shell reads it, and a python body that writes still denies.
check deny "eval-heredoc-body"         "$(printf 'eval "$(cat <<%sEOF%s\necho x > ~/f\nEOF\n)"' "'" "'")"
# The same for code passed as an argument (python3 -c, node -e, perl -e, ruby -e): it is that program's
# code, so a ">" beside a nested-shell word in it starts no shell. Found by the decision log's
# day-after read: the first case was refused as a nested shell writing to ",".
check pass "py-c-shell-word-arrow"     "python3 -c 'print(\"bash -c x\", \"->\", [1])'"
check pass "py-c-flags-shell-word"     "PYTHONDONTWRITEBYTECODE=1 python3 -B -c 'for c in [\"bash -c \\\"./check.sh\\\"\"]: print(repr(c), \"->\", [c])'"
check pass "py-c-dquote-eval-word"     'python3 -c "print(eval (\"1\"), \"->\", [1])"'
check pass "perl-e-eval-arrow"         "perl -e 'my \$r = eval \"1\"; print \"->\", \$r'"
check pass "py-c-abs-path-multiline"   "$(printf '/usr/bin/python3 -c %sx = eval ("1")\nprint(x, "->", [x])%s' "'" "'")"
check pass "node-e-eval-word"          "node -e 'console.log(eval (\"2 > 1\"))'"
check pass "ruby-e-eval-word"          "ruby -e 'puts(eval \"1 > 0\")'"
# what the shell itself runs beside such code is still read, and a write in the code is still a write
check deny "py-c-then-nested-bash"     "python3 -c 'print(1)'; bash -c 'echo x > ~/f'"
check deny "py-c-then-eval"            "python3 -c 'print(\"a\")' && eval \"echo x > ~/f\""
check deny "py-c-piped-to-sh"          "python3 -c 'print(\"echo x > ~/f\")' | sh"
check deny "py-c-inside-bash-c"        "bash -c \"python3 -c 'print(1)' > ~/f\""
check deny "py-c-unclosed-quote"       "python3 -c 'print(1); bash -c \"echo x > ~/f\""
check deny "py-c-ansi-quotes"          "python3 -c \$'print(1)' ; bash -c 'echo x > ~/f'"
check deny "py-c-redirect-after"       "python3 -c 'print(\"bash -c x\")' > notes.md"
# the program's name inside a quoted string or a comment starts no code string: the quoted text
# after it is the outer shell's, and is read
check deny "py-word-in-dquotes"        'echo " python -c "; bash -c "echo x > ~/f"'
check deny "py-word-in-squotes"        "echo ' python -c \"'; bash -c 'echo x > ~/f'; echo '\"'"
check deny "py-word-in-ansi-quotes"    "echo \$'\\' python -c '; bash -c 'echo x > ~/f'"
check deny "py-word-in-comment"        "$(printf '# python3 -c %s\nbash -c "echo x > ~/f" #%s' "'" "'")"
check deny "node-word-in-comment"      "$(printf '# see node -e %s\neval "echo x > ~/f" #%s' "'" "'")"
check deny "source-heredoc-body"       "$(printf 'source /dev/stdin <<%sEOF%s\necho x > ~/f\nEOF' "'" "'")"
check deny "copy-out-heredoc-bash"     "$(printf 'bash <<%sEOF%s\ncp /tmp/ok.txt ~/f\nEOF' "'" "'")"
check deny "copy-out-heredoc-pipe-sh"  "$(printf 'cat <<%sEOF%s | sh\ncp /tmp/ok.txt ~/f\nEOF' "'" "'")"
check deny "py-heredoc-source-word-write" "$(printf 'python3 - <<%sEOF%s\n# the source of the count\nopen("f","w").write("x")\nEOF' "'" "'")"
# Every spelling of "a shell reads this heredoc" keeps the body as shell text (security review rows).
HB=$'\ncp /tmp/ok.txt ~/f\nEOF'
check deny "hd-bash-bundled-flags"     "bash -euo pipefail <<'EOF'$HB"
check deny "hd-bash-flag-with-value"   "bash -e -o pipefail <<'EOF'$HB"
check deny "hd-bash-s-args"            "bash -s -- arg <<'EOF'$HB"
check deny "hd-bash-dev-stdin"         "bash /dev/stdin <<'EOF'$HB"
check deny "hd-pipe-sudo-bash"         "cat <<'EOF' | sudo bash$HB"
check deny "hd-pipe-env-bash"          "cat <<'EOF' | env bash$HB"
check deny "hd-pipe-xargs-bash"        "cat <<'EOF' | xargs -0 bash -s$HB"
check deny "hd-pipe-after-terminator"  "(cat <<'EOF'$HB"$'\n) | sudo bash'
check deny "hd-trailing-pipe"          "cat <<'EOF' |$HB"$'\nbash'
check deny "hd-pipe-sudo-bash-eval"    $'cat <<\'EOF\' | sudo bash\neval "echo x > ~/f"\nEOF'
check deny "hd-bash-flags-redirect"    $'bash -euo pipefail <<\'EOF\'\necho x > ~/f\nEOF'
check deny "herestring-fake-marker"    $'true <<<"X"\ncp /tmp/ok.txt ~/f\nX'
# An apostrophe in a comment, or an escaped quote in an ANSI-C string, is not a quote opener.
check deny "comment-apostrophe-redirect" $'# don\'t\necho x > ~/f'
check deny "comment-apostrophe-subst"  $'# don\'t\nx="$(date > ~/f)"'
check deny "comment-in-subst"          $'x="$(# it\'s\ndate > ~/f)"'
check deny "ansi-c-quote-subst"        $'echo $\'\\\'\' "$(echo x > ~/f)" $\'\\\'\''
check deny "ansi-c-quote-redirect"     $'echo $\'it\\\'s\' > ~/f'
check pass "hash-inside-word"          $'echo a#b \'c > d\''
check pass "comment-with-gt"           $'ls -la # a count > 3 isn\'t needed'
check pass "ansi-c-quoted-gt"          $'echo $\'it\\\'s\' \'a > b\''
# Respelled stdin paths for "." and "source" still count as inline code.
check deny "dot-ansi-c-stdin"          $'. $\'/dev/stdin\' <<< \'echo x > ~/f\''
check deny "source-split-quote-stdin"  $'source /dev/std"in" <<< \'echo x > ~/f\''
check deny "dot-double-slash-stdin"    $'. //dev/stdin <<< \'echo x > ~/f\''
check deny "dot-dot-slash-stdin"       $'. /dev/./stdin <<< \'echo x > ~/f\''
check deny "source-proc-fd"            $'source /proc/$$/fd/0 <<< \'echo x > ~/f\''
LT=$(mktemp -d /tmp/deny-bash-link.XXXXXX)
ln -s "$REPO/README.md" "$LT/z"
check deny "copy-onto-temp-link"   "cp /tmp/ok.txt $LT/z"
check deny "ln-plants-outside"     "ln -s ~/.zshrc $LT/new"
settle
rm -rf "$LT"
# Everyday commands the first copy check refused.
check pass "commit-msg-semicolon"  'git commit -m "hooks: copy check covers cp and mv; tests added"'
check pass "commit-msg-newline"    "$(printf 'git commit -m "x\n\nthe tar check is not new"')"
check pass "rg-alternation"        'rg "cp|mv" hooks'
check pass "grep-alternation"      'grep -nE "install|ln -s" README.md'
check pass "cp-with-redirect"      'cp README.md /tmp/r.md 2>&1'
check pass "find-exec-into-tmp"    'find . -name "*.md" -exec cp {} /tmp/ \;'
check pass "ln-within-repo"        'ln -s ../README.md docs/README.md'

# ---- the copy check reads what the command itself says (cut from real refused commands) ----
# A git subcommand is git's own work; git apply is checked in the folder git acts on.
check pass "git-mv-loop"           'for f in tasks/SPEC-*.md; do git mv "$f" tasks/backlog/ || echo "FAILED $f"; done'
check pass "git-mv-variable"       'git mv "$f" docs/'
check pass "git-C-mv"              'git -C ~/dev/example mv a.md b.md'
check pass "git-C-apply-repo-file" 'git -C ~/dev/example apply fixes/x.patch'
check deny "copy-out-git-C-apply"  'git -C ~/dev/example apply /tmp/x.patch'
check deny "copy-out-sudo-u-git"   'sudo -u git cp /tmp/ok.txt ~/f'
check deny "copy-out-find-git-dir" 'find git -name "*.md" -exec cp {} ~/f \;'
check deny "copy-out-xargs-git-mv" 'ls /tmp | xargs -I{} git mv {} ~/f'
# `install` after a package manager's name is that program's subcommand.
check pass "uv-tool-install"       'uv tool install --editable --constraints /tmp/req.txt .'
check pass "pip-install-r"         'pip install -r /tmp/requirements.txt'
check deny "copy-out-sudo-install" 'sudo install -m 644 /tmp/ok.txt ~/bin/x'
# A variable the command gives a literal path, on its own, resolves; every value it is given counts.
check pass "copy-var-literal"      'S=~/.local/state/example/synthesis.md; cp -n $S tasks/reviews/s.md && cp -n $S docs/s.md'
check pass "copy-var-braces"       'S=~/notes/a.md; cp "${S}" docs/a.md'
check pass "copy-var-two"          'D=~/dev/out; S=~/dev/in; rm -rf $D/old && cp -R $S/answers $S/grid.csv $D/'
check pass "copy-var-after-cd"     'cd ~/dev/example && f=docs/a.md && wc -w "$f" && cp "$f" ~/dev/other/docs/'
check pass "copy-var-cd"           'A=~/dev/example; P=~/dev/other; cd $A && cp index.md $P/index.md'
check pass "copy-var-chain-pipe"   'cd ~/dev/example && f=docs/a.md && cat "$f" | wc -w && cp "$f" ~/dev/other/docs/'
check deny "copy-var-chain-or"     'false && f=docs/a.md && true || true && cp "$f/../../../../tmp/ok.txt" ~/dev/other/docs/'
check pass "copy-var-export"       'export S=~/notes/a.md; cp "$S" docs/a.md'
check pass "copy-for-words"        'for f in a.md b.md; do cp $f ~/dev/other/$f && echo "$f copied"; done'
check pass "ln-var-literal"        'V=~/.local/share/tool/bin/tool; ln -sfn "$V" ~/.local/bin/tool'
check pass "copy-home-source"      'cp $HOME/notes/a.md docs/a.md'
check deny "copy-var-temp"         'S=/tmp/ok.txt; cp $S ~/f'
check deny "copy-var-two-values"   'S=~/a.md; S=/tmp/ok.txt; cp $S ~/f'
check deny "copy-var-set-after"    'cp $S ~/f; S=~/a.md'
check deny "copy-var-prefix"       'S=~/a.md cp $S ~/f'
check deny "copy-var-append"       'S=~/a; S+=/../../tmp/ok.txt; cp $S ~/f'
check deny "copy-var-subst"        'S=$(mktemp); cp $S ~/f'
check deny "copy-var-read"         'S=~/a.md; read S; cp $S ~/f'
check deny "copy-var-unset"        'S=~/a.md; unset S; cp $S ~/f'
check deny "copy-var-local"        'S=~/a.md; local S=/tmp/ok.txt; cp $S ~/f'
check deny "copy-var-function"     'f() { S=/tmp/ok.txt; }; S=~/a.md; f; cp $S ~/f'
check deny "copy-var-subshell"     '(S=~/a.md); cp $S ~/f'
check deny "copy-var-eval"         'S=~/a.md; eval "$CODE"; cp $S ~/f'
check deny "copy-var-eval-assign"  'S=~/a.md; eval "S=/tmp/ok.txt"; cp $S ~/f'
check deny "copy-var-source"       'S=~/a.md; . ./vars.sh; cp $S ~/f'
check deny "copy-var-spaces"       'S="~/a.md /tmp/ok.txt"; cp $S ~/f'
check deny "copy-var-empty"        'S=; cp $S/tmp/ok.txt ~/f'
check deny "copy-var-single-quoted" "S=~/a.md; cd /tmp; cp '\$S' ~/f"
check deny "copy-var-escaped"      'S=~/a.md; cd /tmp; cp \$S ~/f'
check deny "copy-var-operator"     'S=~/a.md; cp ${S:-/tmp/ok.txt} ~/f'
check deny "copy-var-relative-in-temp" 'f=ok.txt; cd /tmp && cp $f ~/f'
check deny "copy-var-cd-two-values" 'A=~/dev/example; A=/tmp; cd $A && cp ok.txt ~/f'
# The security review's commands: each made the first version of the variable reading resolve a name
# to a safe path where the shell expands it to a temp path. A variable resolves only in the forms
# Bindings lists; everything here is outside them.
check deny "copy-var-value-of-var"   'A=~/dev/example; P=$A/../../../tmp; cp $P/ok.txt docs/a.md'
check deny "copy-var-order"          'S=$T; T=/usr; cp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-for-empty-source"   'for S in; do :; done; cp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-for-empty-dest"     'for D in; do :; done; cp /tmp/ok.txt ${D}docs/out.txt'
check deny "copy-for-after-loop"     'for S in /usr; do :; done; cp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-var-or"             'true || S=/usr; cp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-var-and-then-later" 'true && S=/usr; cp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-var-background"     'S=/usr & cp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-var-background-glued" 'S=/usr& cp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-var-piped"          'S=/usr | true; cp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-var-pipe-newline"   $'S=/usr |\ntrue; cp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-var-if"             'if true; then S=/usr; fi; cp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-var-in-loop"        'for i in 1; do S=/usr; done; cp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-var-array"          'S=/usr; S[0]=/tmp/ok.txt; cp "$S" docs/out.txt'
check deny "copy-var-ifs"            'IFS=:; S=/usr:/tmp/ok.txt; cp $S docs/'
check deny "copy-var-zsh-modifier"   'cd /; S=/usr/tmp; cp -R $S:t ~/out'
check deny "copy-var-zsh-subscript"  'S=/usr/tmp; cp -R $S[1,4] ~/out'
check deny "copy-var-quote-edge"     'S=/tmp/secrev; SX=/usr/x; cp "$S"X docs/'
check deny "copy-var-nested-shell"   "S=~/a; bash -c 'cp \$S/tmp/ok.txt ~/f'"
check deny "copy-var-heredoc-shell"  $'bash <<EOF\nS=/usr\nEOF\ncp "$S/tmp/ok.txt" docs/out.txt'
check deny "copy-out-git-foreach"    'git submodule foreach cp /tmp/ok.txt docs/out.txt'
check deny "copy-out-env-u-install"  'env -u go install -m 644 /tmp/ok.txt docs/out.txt'
check deny "copy-out-apply-directory" 'cd /tmp && git apply --unsafe-paths --directory=/usr/local/share p.patch'
check deny "copy-glob-zsh-qualifier" 'cp docs/*(@) ~/f/'
check pass "python-m-pip-install"    'python3 -m pip install -r /tmp/requirements.txt .'
check deny "copy-for-subst"        'for f in $(find /tmp -name "*.md"); do mv "$f" ~/x/; done'
check deny "copy-for-temp-word"    'for f in a.md /tmp/ok.txt; do cp $f ~/x/; done'
# TMPDIR and HOME come from the environment unless the command sets them.
TMPDIR="$TD" check pass "copy-into-tmpdir"       'ls ~/.zprofile ~/.bashrc | xargs -I{} cp {} $TMPDIR/'
TMPDIR="$TD" check deny "copy-out-of-tmpdir"     'cp $TMPDIR/ok.txt ~/f'
TMPDIR="$TD" check deny "copy-tmpdir-reset"      'TMPDIR=~/x; cp /tmp/ok.txt $TMPDIR/'
TMPDIR="$TD" check deny "copy-tmpdir-prefix"     'TMPDIR=~/x cp /tmp/ok.txt $TMPDIR/'
# A glob in the last part of a path is expanded and its folder checked; one in a folder name is unknown.
mkdir "$TD/globbed"; touch "$TD/globbed/a.md"
check pass "copy-glob-last-part"   'mv out/.first-render/* ~/.cache/first-render/'
check pass "copy-glob-repo"        'cp docs/*.md ~/dev/other/docs/'
check deny "copy-glob-temp"        "cp $TD/globbed/*.md ~/f/"
check deny "copy-glob-temp-empty"  "cp $TD/globbed/*.none ~/f/"
check deny "copy-glob-folder"      'cp /t*p/ok.txt ~/f'
check deny "copy-glob-braces"      'cp /tmp/{a,b}.md ~/f/'
settle
rm -rf "$TD" "$VD"

# ---- non-Bash tools pass through untouched ----------------------------------
out=$(printf '{"tool_name":"Read","tool_input":{"file_path":"/tmp/x"}}' | bash "$HOOK")
if [ -z "$out" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [non-bash-passthrough] expected empty output, got: $out"; fi

# ---- deny output is valid harness JSON --------------------------------------
out=$(printf '{"tool_name":"Bash","tool_input":{"command":"cat > x"}}' | bash "$HOOK")
if printf '%s' "$out" | jq -e '.hookSpecificOutput.permissionDecision == "deny" and (.hookSpecificOutput.permissionDecisionReason | length > 0)' >/dev/null; then
  pass=$((pass+1))
else
  fail=$((fail+1)); echo "FAIL [deny-json-shape] $out"
fi

# ---- the contract: each reason id has its own message, its remedy passes, and only the id is logged ----
# The fixtures are the contract's own (hooks/claude-code/manifest.json), so the ids the hook prints
# and the ids the contract declares cannot drift apart. check_hooks.py runs the same fixtures
# through the neighbors; this binds the message to the id.
MANIFEST="$REPO/hooks/claude-code/manifest.json"
DLOG="$XDG_STATE_HOME/agent-hooks/deny-bash-file-writes.log"
reason_of() {   # the refusal text for a command, or "" when it passes
  jq -cn --arg c "$1" --arg s "${2:-$SID}" --arg d "$REPO" '{tool_name:"Bash",session_id:$s,cwd:$d,tool_input:{command:$c}}' \
    | hook_stdout | jq -r '.hookSpecificOutput.permissionDecisionReason // ""' 2>/dev/null
}
rm -f "$DLOG"
ids=0
while IFS=$'\t' read -r rid refuse64 pass64; do
  [ -n "$rid" ] || continue
  ids=$((ids+1))
  refuse=$(printf '%s' "$refuse64" | base64 -d 2>/dev/null || printf '%s' "$refuse64" | base64 -D)
  got=$(reason_of "$refuse")
  case "$got" in
    "Blocked (deny-bash-file-writes.sh: $rid): "*) pass=$((pass+1)) ;;
    *) fail=$((fail+1)); echo "FAIL [reason-$rid] its refuse fixture gave: ${got:0:200}" ;;
  esac
  check pass "remedy-$rid" "$(printf '%s' "$pass64" | base64 -d 2>/dev/null || printf '%s' "$pass64" | base64 -D)"
done < <(jq -r '.entries[] | select(.script == "deny-bash-file-writes.sh") | .contract.reasons[]
                | [.id, (.refuse.tool_input.command | @base64), (.pass.tool_input.command | @base64)] | @tsv' "$MANIFEST")
if [ "$ids" -ge 16 ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [contract-reasons] read $ids reasons from the contract, expected 16 or more"; fi
settle
# The decision log: one JSON line per refusal above, holding the reason id and no command text.
logged=$(jq -r 'select(.hook == "deny-bash-file-writes.sh" and (.ts | length > 0)) | .reason' "$DLOG" 2>/dev/null | sort -u | wc -l | tr -d ' ')
if [ "$logged" = "$ids" ] && ! grep -q 'notes\.md\|example' "$DLOG"; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [decision-log] $logged distinct ids logged for $ids reasons, or command text in $DLOG"; fi
# The log shrinks: the write that takes it past 1 MiB keeps its newest 2000 lines.
yes '{"ts":"2000-01-01T00:00:00","hook":"deny-bash-file-writes.sh","reason":"redirect-file"}' | head -n 15000 > "$DLOG"
reason_of 'echo x > notes.md' >/dev/null
lines=$(wc -l < "$DLOG" | tr -d ' ')
if [ "$lines" = 2000 ] && [ "$(tail -n 1 "$DLOG" | jq -r '.ts')" != "2000-01-01T00:00:00" ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [decision-log-trim] $lines lines after the trim, expected 2000 with the new line last"; fi
# A redirect message names the target; the session's scratch folder is printed with its real path
# when the harness made exactly one (H4.2), and not at all otherwise.
got=$(reason_of 'echo x > notes/out.md')
case "$got" in *"'notes/out.md'"*"directly in /tmp"*) pass=$((pass+1)) ;; *) fail=$((fail+1)); echo "FAIL [message-names-target] ${got:0:200}" ;; esac
case "$got" in *"scratch folder ("*) fail=$((fail+1)); echo "FAIL [message-no-scratch] a scratch folder is named for a session that has none" ;; *) pass=$((pass+1)) ;; esac
MSID="deny-bash-test-$$"
MSP="/tmp/claude-$(id -u)/-deny-bash-test-$$/$MSID/scratchpad"
[ -d "/tmp/claude-$(id -u)" ] && had_tree=1 || had_tree=""
mkdir -p "$MSP"
got=$(reason_of 'echo x > notes/out.md' "$MSID")
case "$got" in *"scratch folder ($MSP/)"*) pass=$((pass+1)) ;; *) fail=$((fail+1)); echo "FAIL [message-real-scratch] ${got:0:300}" ;; esac
rm -rf "/tmp/claude-$(id -u)/-deny-bash-test-$$"
[ -n "$had_tree" ] || rmdir "/tmp/claude-$(id -u)"   # leave the machine as it was found
# Inline code that writes a file is refused for that, whatever shell words its strings hold: the
# reason names the real cause, not a nested shell writing to a piece of the code.
got=$(reason_of "python3 -c 'from pathlib import Path; Path(\"f\").write_text(\"x\"); print(\"bash -c x\", \"->\", [1])'")
case "$got" in "Blocked (deny-bash-file-writes.sh: interpreter-write): "*) pass=$((pass+1)) ;; *) fail=$((fail+1)); echo "FAIL [inline-code-reason] ${got:0:200}" ;; esac
# A message never quotes control characters from the command.
got=$(reason_of "$(printf 'echo x > no\033[31mtes.md')")
case "$got" in *$'\033'*) fail=$((fail+1)); echo "FAIL [message-control-chars] an escape character reached the message" ;; "Blocked ("*) pass=$((pass+1)) ;; *) fail=$((fail+1)); echo "FAIL [message-control-chars] not refused: $got" ;; esac

# ---- cost: the median call stays inside the contract's budget, and 300 KB takes under 2 s ----
budget=$(jq -r '.entries[] | select(.script == "deny-bash-file-writes.sh") | .contract.budget_ms' "$MANIFEST")
jq -cn --arg c "echo $(head -c 300000 /dev/zero | tr '\0' 'a')" '{tool_name:"Bash",session_id:"s",tool_input:{command:$c}}' > "$stage/big.json"
cat > "$stage/timing.py" <<'PY'
import json, statistics, subprocess, sys, time
hook, manifest, big = sys.argv[1:4]
entry = next(e for e in json.load(open(manifest))["entries"] if e.get("script") == "deny-bash-file-writes.sh")
def run(payload):
    start = time.perf_counter()
    subprocess.run(["bash", hook], input=payload, capture_output=True, text=True, timeout=30)
    return (time.perf_counter() - start) * 1000
passes = [json.dumps({"tool_name": "Bash", "session_id": "s", **r["pass"]}) for r in entry["contract"]["reasons"]]
# each fixture's best of three, so load on the machine cannot fail it; then the median of those
print(round(statistics.median(min(run(p) for _ in range(3)) for p in passes)), round(run(open(big).read())))
PY
timing=$(python3 "$stage/timing.py" "$HOOK" "$MANIFEST" "$stage/big.json")
median=${timing%% *}; bigms=${timing##* }
if [ -n "$median" ] && [ "$median" -le "$budget" ] 2>/dev/null; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [budget] median ${median:-?} ms over the contract's remedy fixtures, budget $budget ms"; fi
if [ -n "$bigms" ] && [ "$bigms" -lt 2000 ] 2>/dev/null; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL [payload-300kb] ${bigms:-?} ms on a 300 KB command, limit 2000 ms"; fi

# ---- error paths: the guard blocks (exit 2 plus the stderr line) and logs ---------
fail_init
GOOD='{"tool_name":"Bash","session_id":"s","tool_input":{"command":"echo hi"}}'
guard_error_paths "$GOOD"
expect_block "err-no-copy-check"   '{"tool_name":"Bash","session_id":"s","tool_input":{"command":"cp a b"}}' "$(fail_stage_without _copy_out.py)"
expect_block "err-no-shell-dirs"   '{"tool_name":"Bash","session_id":"s","tool_input":{"command":"cp a b"}}' "$(fail_stage_without _shell_dirs.py)"
fail_done

settle
echo "----"
echo "passed=$pass failed=$fail"
[ "$fail" -eq 0 ]
