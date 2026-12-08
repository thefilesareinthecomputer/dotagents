#!/usr/bin/env bash
# Table-driven tests for the deny-bash-file-writes PreToolUse hook.
# Target: the repo's hooks/claude-code/deny-bash-file-writes.sh, staged as a station holds it (tests/hook_stage.py), by default; HOOK_UNDER_TEST points
# the run at a station copy such as ~/.claude/hooks/deny-bash-file-writes.sh (per-machine, seeded from
# SPEC-CLAUDE-CODE.md §8). Run: bash tests/station-hooks/test-deny-bash-file-writes.sh
# Exit 0 = all green; nonzero = failures listed.
set -u

REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
stage="$(mktemp -d)"; trap 'rm -rf "$stage"' EXIT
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
check() {
  local expected="$1" label="$2" cmd="$3"
  local payload decision
  # cwd is pinned to the repo: the copy check resolves relative paths against it, so without one the
  # verdicts would follow whatever folder the suite was started from.
  payload=$(jq -cn --arg c "$cmd" --arg s "$SID" --arg d "$REPO" '{tool_name:"Bash",session_id:$s,cwd:$d,tool_input:{command:$c}}')
  decision=$(printf '%s' "$payload" | hook_decision)
  if [ "$decision" = "$expected" ]; then
    pass=$((pass+1))
  else
    fail=$((fail+1))
    echo "FAIL [$label] expected=$expected got=$decision :: $cmd"
  fi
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
check deny "tmp-missing-parent"    "echo x > $TD/nope/f.md"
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
rmdir "$OD"
check deny "tmp-claude-dotdot"     "cmd > /tmp/claude-$(id -u)/../x.log"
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
rm -rf "$LT"
# Everyday commands the first copy check refused.
check pass "commit-msg-semicolon"  'git commit -m "hooks: copy check covers cp and mv; tests added"'
check pass "commit-msg-newline"    "$(printf 'git commit -m "x\n\nthe tar check is not new"')"
check pass "rg-alternation"        'rg "cp|mv" hooks'
check pass "grep-alternation"      'grep -nE "install|ln -s" README.md'
check pass "cp-with-redirect"      'cp README.md /tmp/r.md 2>&1'
check pass "find-exec-into-tmp"    'find . -name "*.md" -exec cp {} /tmp/ \;'
check pass "ln-within-repo"        'ln -s ../README.md docs/README.md'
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

# ---- error paths: the guard blocks (exit 2 plus the stderr line) and logs ---------
fail_init
GOOD='{"tool_name":"Bash","session_id":"s","tool_input":{"command":"echo hi"}}'
guard_error_paths "$GOOD"
expect_block "err-no-copy-check"   '{"tool_name":"Bash","session_id":"s","tool_input":{"command":"cp a b"}}' "$(fail_stage_without _copy_out.py)"
fail_done

echo "----"
echo "passed=$pass failed=$fail"
[ "$fail" -eq 0 ]
