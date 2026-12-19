#!/usr/bin/env bash
# Purpose: stop a destructive delete the user would not get back.
# Radius: PreToolUse on Bash; denies a recursive wipe of /, ~, ., .. or .git, asks before other recursive or glob deletes, and denies a subagent's destructive delete outside its scratch folder.
# PreToolUse guard (matcher Bash): intercepts destructive `rm` before it runs.
# Shell `rm` bypasses /rewind checkpointing and diff review the same way shell
# writes do, and a recursive rm of the wrong
# root is unrecoverable. Two tiers:
#
#   DENY - catastrophic, irreversible recursive wipes the agent must never do
#          on its own: recursive rm targeting /, ~, $HOME, . (cwd), .., or
#          .git. Denied outright; the agent does not get to self-approve.
#   ASK  - a real but plausibly-legitimate destructive delete (recursive dir
#          removal, or a glob). Routed to the user, with steering toward the
#          house convention: mv the target into an __archive/ folder instead.
#
# Routine low-blast removals (a single named file, no -r, no glob) PASS - the
# guard targets the dangerous habit, not every rm. find -delete, a forced git
# clean, rsync --delete and interpreter tree-deletes count as destructive too.
#
#   SCRATCH LANE - every target a literal path inside this session's
#          scratchpad: PASS, for the main session and subagents.
#   SUBAGENT - a payload with agent_id gets no ASK tier: anything destructive,
#          or any rmdir, outside the lane is DENIED, so it never becomes a
#          prompt to the user. The subagent reports what to delete instead. Companion to
# protected_paths.py.
# Needs jq (payload parsing), perl (the shell-quote state machine) and python3
# (the normpath climb check). A missing dependency denies the call instead of
# allowing it; see _require.sh.

HOOK_KIND=guard
. "$(dirname "$0")/_require.sh" 2>/dev/null || { echo "blocked: ${0##*/} could not check this call (_require.sh is missing), so it refuses it rather than let it through unchecked. Next step: fix the hook, or the user switches it off in the harness's hook settings until it is fixed; never retry the call another way." >&2; exit 2; }
require_deps jq perl python3

input=$(cat)
[ -n "$input" ] || hook_fail "the payload is empty"
tool=$(printf '%s' "$input" | jq -r '.tool_name // ""' 2>/dev/null) || hook_fail "jq could not parse the payload"
[ "$tool" = "Bash" ] || exit 0

cmd=$(printf '%s' "$input" | jq -r '.tool_input.command // ""' 2>/dev/null) || hook_fail "jq could not read the command"
[ -z "$cmd" ] && exit 0
# A payload with agent_id is a subagent's call. Subagents get no ask tier: a recursive, glob,
# bulk or folder delete outside this session's scratchpad is denied, so it never reaches the
# user as a prompt. The session id anchors the scratchpad lane (see scratch_lane below).
agent_id=$(printf '%s' "$input" | jq -r '.agent_id // ""' 2>/dev/null) || hook_fail "jq could not read the agent id"
session_id=$(printf '%s' "$input" | jq -r '.session_id // ""' 2>/dev/null) || hook_fail "jq could not read the session id"

# A variable this same command sets exactly once, from `mktemp -d` or to a literal path inside the
# temp folders, names temp scratch, so the bare variable (quoted or not, nothing appended) is read
# as that folder and takes the temp lane below. The assignment must be a statement of its own: at
# the start of the command or after `;` or a newline, and followed by `;`, `&&`, a newline or the
# end, so a prefix on another command (`d=/tmp/x true`), one behind `&&`, `||`, `then` or `(`, and
# one in a pipeline do not count. A name the hook's own environment already holds (HOME, PWD,
# TMPDIR and the like) never counts, and a command that holds eval, source or the `.` command is
# left alone, since either can set the variable out of sight. Anything else about a variable stays
# a question: set twice, set by read or a loop, or used with a suffix, a glob or `..`.
case "$cmd" in
  *rm*'$'*)
    cmd=$(printf '%s' "$cmd" | python3 -c '
import os, re, sys
c = sys.stdin.read()
# eval or source anywhere, or `.` as a command word (the start of a simple command, or after then, do, else, elif)
if re.search(r"\b(?:eval|source)\b|(?:^|[;&|(){}\n]|\b(?:then|do|else|elif))[ \t]*\.[ \t]", c):
    sys.stdout.write(c)
    sys.exit(0)
TEMP = r"(?:/private)?(?:/tmp|/var/folders/[A-Za-z0-9_+-]+/[A-Za-z0-9_+-]+/T)/(?!claude-)[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*"
# mktemp -d alone, with -t NAME, or with a template that is itself a literal temp path
MKTEMP = r"\$\(mktemp -d(?: -t [A-Za-z0-9._-]+| " + TEMP + r")?\)"
SET = re.compile(r"(?:^|(?<=[;\n]))[ \t]*([A-Za-z_][A-Za-z0-9_]*)=(\"?)(" + MKTEMP + r"|" + TEMP + r")\2(?=[ \t]*(?:;|&&|\n|$))")
for name, _, value in {m.groups() for m in SET.finditer(c)}:
    if name in os.environ:
        continue
    if len(re.findall(r"(?<![A-Za-z0-9_])" + name + r"\+?=", c)) != 1:
        continue
    # set some other way: the loop variable of for or select, printf -v, or named as a bare word
    # (not `$name`, not part of a path) by read, declare, local, typeset, export, unset and the like
    word = r"(?<![${/A-Za-z0-9_.-])" + name + r"(?![A-Za-z0-9_/.-])"
    if re.search(r"\b(?:for|select)[ \t]+" + name + r"\b|\bprintf[ \t]+-v[ \t]+" + name + r"\b"
                 r"|\b(?:read|getopts|declare|local|typeset|unset|export|mapfile|readarray)\b[^;|&\n]*" + word, c):
        continue
    literal = value if value.startswith("/") else "/tmp/guard-rm-mktemp-" + name
    bare = r"(?:\"\$\{" + name + r"\}\"|\"\$" + name + r"\"|\$\{" + name + r"\}|\$" + name + r"(?![A-Za-z0-9_]))(?![A-Za-z0-9_/.*?\[\"\x27$~-])"
    c = re.sub(bare, lambda _m: literal, c)
sys.stdout.write(c)
') || hook_fail "python3 failed reading the command's temp variables"
    ;;
esac

# Unquoted view via a shell quote state machine (identical quoting rules to
# the retired shell-write parser): emit only characters OUTSIDE quotes and not
# backslash-escaped. This makes `echo "rm -rf /"` inert (the rm is quoted) and
# reads unquoted targets literally (rm -rf $HOME keeps "$HOME"; rm -rf "$HOME"
# has its target stripped and so falls to ASK, never a silent pass).
shellview=$(printf '%s' "$cmd" | perl -0777 -ne '
  my $s = $_;
  my $SQ = chr(39); my $DQ = chr(34); my $BS = chr(92);
  my @o; my $n = length($s); my $i = 0; my $st = 0;  # 0 normal, 1 single, 2 double
  while ($i < $n) {
    my $c = substr($s, $i, 1);
    if ($st == 0) {
      if    ($c eq $BS) { $i += 2; next; }
      elsif ($c eq $SQ) { $st = 1; $i++; next; }
      elsif ($c eq $DQ) { $st = 2; $i++; next; }
      else { push @o, $c; $i++; next; }
    } elsif ($st == 1) {
      $st = 0 if $c eq $SQ; $i++; next;
    } else {
      if ($c eq $BS) { $i += 2; next; }
      $st = 0 if $c eq $DQ; $i++; next;
    }
  }
  print join("", @o);
') || hook_fail "perl failed building the unquoted view"

# Collect the argument text of every real `rm` command word (from the rm up to
# the next unquoted separator), so flags/targets of OTHER commands in a chain
# do not trip the guard. The rm may be introduced by a separator (start, | & ;
# ( ) { } newline backtick) OR by a command wrapper that runs it (sudo,
# command, env, xargs, time, nice) OR by find's -exec/-execdir. Matches rm,
# /bin/rm, /usr/bin/rm. `rm-stuff`, `alarm`, `run rm-foo` do NOT match (no
# separator/wrapper before the rm word).
rmargs=$(printf '%s' "$shellview" | perl -0777 -ne '
  my @segs;
  while (/(?:^|[|&;(){}\n`]|\b(?:sudo|command|env|xargs|time|nice)\b|-exec(?:dir)?\b)[ \t]*(?:\/(?:usr\/)?bin\/)?rm\b([^|&;()\n]*)/g) {
    push @segs, $1;
  }
  print join(" ", @segs);
') || hook_fail "perl failed reading the rm arguments"

# The same for rmdir, which removes a folder: a subagent's rmdir is held to the lane.
rmdirargs=$(printf '%s' "$shellview" | perl -0777 -ne '
  my @segs;
  while (/(?:^|[|&;(){}\n`]|\b(?:sudo|command|env|xargs|time|nice)\b|-exec(?:dir)?\b)[ \t]*(?:\/(?:usr\/)?bin\/)?rmdir\b([^|&;()\n]*)/g) {
    push @segs, $1;
  }
  print join(" ", @segs);
') || hook_fail "perl failed reading the rmdir arguments"

# Delete forms that are not rm: find -delete, a forced git clean, rsync --delete, and an
# interpreter one-liner calling a tree-delete API. Asked in the main session, denied in a
# subagent. Code is quoted, so that check reads the raw command, and only when an
# interpreter is named.
otherdel=0
if printf '%s' "$shellview" | grep -qE '(^|[^[:alnum:]_-])find[[:space:]][^|&;]*[[:space:]]-delete([[:space:]]|$)' \
  || printf '%s' "$shellview" | grep -qE '(^|[^[:alnum:]_-])git[[:space:]]([^|&;]*[[:space:]])?clean([[:space:]][^|&;]*)?[[:space:]](-[a-zA-Z]*f|--force)' \
  || printf '%s' "$shellview" | grep -qE '(^|[^[:alnum:]_-])rsync[[:space:]][^|&;]*--delete'; then
  otherdel=1
fi
if printf '%s' "$cmd" | grep -qE '\b(python[0-9.]*|node|perl|ruby|bun|deno|pwsh|powershell)\b' \
  && printf '%s' "$cmd" | grep -qE '\b(rmtree|removedirs|rm_rf|rm_r|remove_tree|rmSync|rmdirSync|rimraf|Remove-Item|rmdir)\b|\bfs\.rm\b'; then
  otherdel=1
fi

hasrm=0; [ -n "$(printf '%s' "$rmargs" | tr -d '[:space:]')" ] && hasrm=1
hasrmdir=0; [ -n "$(printf '%s' "$rmdirargs" | tr -d '[:space:]')" ] && hasrmdir=1
# Nothing that deletes → nothing to guard.
[ "$hasrm" -eq 0 ] && [ "$hasrmdir" -eq 0 ] && [ "$otherdel" -eq 0 ] && exit 0

recursive=0
if printf '%s' "$rmargs" | grep -qE '(^|[[:space:]])-[a-zA-Z]*[rR]' \
  || printf '%s' "$rmargs" | grep -qE '(^|[[:space:]])--recursive([[:space:]]|$)'; then
  recursive=1
fi

glob=0
printf '%s' "$rmargs" | grep -qE '[*?]|\[[^]]*\]' && glob=1

# Dynamic target: rm fed by find -exec or xargs deletes an unbounded, not-yet-
# visible set of paths - destructive enough to route to the user even when the
# command line itself shows no -r/glob (e.g. `find … | xargs rm -f`).
dynamic=0
printf '%s' "$shellview" | grep -qE '(xargs[^|&;]*[[:space:]]rm([[:space:]]|$))|(-exec(dir)?[[:space:]]+(sudo[[:space:]]+)?rm([[:space:]]|$))' && dynamic=1

# Catastrophic targets (only decisive together with recursion): filesystem
# root, home, current/parent dir, or the git dir.
#
# These are scanned on a quote-CHARACTER-stripped view of the rm args, not the
# quote-stripped-CONTENT shellview: quoting a doomsday target must NOT soften
# the verdict - `rm -rf "$HOME"` is exactly as fatal as `rm -rf $HOME`, so the
# quotes are peeled off (`"$HOME"` -> $HOME, `"/"` -> /) and the target is
# still caught. This only runs after `recursive` (from the quote-aware
# shellview) has confirmed a REAL rm command word, so `echo "rm -rf ~"` never
# reaches here (its rm is inside quotes, so shellview shows no rm at all).
catargs=$(printf '%s' "$cmd" | tr -d '\42\47' | perl -0777 -ne '
  my @segs;
  while (/(?:^|[|&;(){}\n`]|\b(?:sudo|command|env|xargs|time|nice)\b|-exec(?:dir)?\b)[ \t]*(?:\/(?:usr\/)?bin\/)?rm\b([^|&;()\n]*)/g) {
    push @segs, $1;
  }
  print join(" ", @segs);
') || hook_fail "perl failed reading the rm arguments for the root check"

catastrophic=0
if printf '%s' "$catargs" | grep -qE '(^|[[:space:]])/([[:space:]]|$)' \
  || printf '%s' "$catargs" | grep -qE '(^|[[:space:]])/\*' \
  || printf '%s' "$catargs" | grep -qE '(^|[[:space:]])~/?([[:space:]]|$)' \
  || printf '%s' "$catargs" | grep -qE '(^|[[:space:]])\$\{?HOME\}?/?([[:space:]]|$)' \
  || printf '%s' "$catargs" | grep -qE '(^|[[:space:]])\.\.?/?([[:space:]]|$)' \
  || printf '%s' "$catargs" | grep -qE '(^|[[:space:]])\.git([[:space:]/]|$)'; then
  catastrophic=1
fi

# Path-arithmetic climb: a home/root-anchored target that RESOLVES (via ..) to
# the home dir, an ancestor of it, or / is a wipe in disguise (rm -rf
# $HOME/../.. -> /). normpath collapses the .. so we compare the real
# destination - and, crucially, this does NOT flag a genuine subdir reached
# through .. (rm -rf $HOME/projects/../old -> $HOME/old, left as ASK). Only
# absolute / ~ / $HOME-anchored tokens are resolved (relative paths need a cwd
# we don't trust). python3 is a §2 dep; require_deps blocks the call without it,
# and a python3 crash blocks too (exit 3, not 1, means "no hit").
if [ "$catastrophic" -eq 0 ]; then
  printf '%s' "$catargs" | python3 -c '
import os, sys, shlex
home = os.path.expanduser("~")
data = sys.stdin.read()
try:
    toks = shlex.split(data)
except Exception:
    toks = data.split()
hit = False
for t in toks:
    if t.startswith("-"):
        continue
    x = t.replace("${HOME}", home).replace("$HOME", home)
    if x == "~" or x.startswith("~/"):
        x = home + x[1:]
    if not x.startswith("/"):
        continue
    n = os.path.normpath(x)
    if n == "/" or n == home or home.startswith(n + "/"):
        hit = True
        break
sys.exit(0 if hit else 3)
'
  rc=$?   # 0 hit, 3 no hit; 1 is a python crash, which must not read as "no hit"
  [ "$rc" -eq 0 ] || [ "$rc" -eq 3 ] || hook_fail "python3 failed resolving the rm targets"
  [ "$rc" -eq 0 ] && catastrophic=1
fi

if [ "$recursive" -eq 1 ] && [ "$catastrophic" -eq 1 ]; then
  reason="Blocked: this is a recursive rm targeting a filesystem/home root, the current directory, or .git - an irreversible wipe with blast radius far beyond one file, and it bypasses /rewind entirely. This is never a safe agent action. Do NOT rephrase to evade it. If a specific directory genuinely must go, name it explicitly (not /, ~, \$HOME, ., or .git) and hand the exact command to the user to run."
  jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'
  exit 0
fi

# Scratchpad lane: an rm or rmdir whose every target is a literal path inside THIS session's
# scratchpad, /tmp/claude-<uid>/<slug>/<session-id>/scratchpad/ (or the /private/tmp
# realpath), passes for the main session and subagents alike. The same anchor as the write
# lane the retired shell-write guard used: never the wider /tmp/claude-<uid> tree, whose sibling
# tasks/ folder links into ~/.claude/projects, and never another session's folder. Fails
# closed: no session id, a quoted target (absent from the shell view), a glob, `$`, `~`,
# `..`, a find/xargs/other delete form, or a target whose real path leaves the scratchpad
# (a planted link) keeps the call out of the lane.
scratch_lane=0
# The lane reads its targets from the shell view, where a quoted word has no content. So a quote or
# a backslash anywhere in an rm or rmdir's own arguments keeps the call out of the lane: a quoted
# path beside a temp path (`rm -rf /tmp/x "/somewhere/else"`) would otherwise go unread.
rawrm=$(printf '%s' "$cmd" | perl -0777 -ne '
  my @segs;
  while (/(?:^|[|&;(){}\n`]|\b(?:sudo|command|env|xargs|time|nice)\b|-exec(?:dir)?\b)[ \t]*(?:\/(?:usr\/)?bin\/)?rm(?:dir)?\b([^|&;()\n]*)/g) {
    push @segs, $1;
  }
  print join(" ", @segs);
') || hook_fail "perl failed reading the raw rm arguments"
quoted=0
case "$rawrm" in *\"*|*\'*|*\\*) quoted=1 ;; esac
if [ -n "$session_id" ] && [ "$dynamic" -eq 0 ] && [ "$otherdel" -eq 0 ] && [ "$glob" -eq 0 ] && [ "$quoted" -eq 0 ]; then
  printf '%s %s' "$rmargs" "$rmdirargs" | SCRATCH_SID="$session_id" python3 -c '
import os, re, sys
sid = os.environ.get("SCRATCH_SID", "")
uid = str(os.getuid())
lane = re.compile(r"^(?:/private)?/tmp/claude-" + re.escape(uid) + r"/[A-Za-z0-9._-]+/" + re.escape(sid)
                  + r"/scratchpad/[A-Za-z0-9._/-]+$")
# A literal path inside the temp folders (/tmp, or the macOS per-user T/ folder) outside the
# /tmp/claude-* tree is scratch work of the agent, and its real path must stay there.
temp = re.compile(r"^((?:/private)?/tmp|(?:/private)?/var/folders/[A-Za-z0-9_+-]+/[A-Za-z0-9_+-]+/T)"
                  r"/(?!claude-)[A-Za-z0-9._-]+(?:/[A-Za-z0-9._/-]*)?$")
paths = [t for t in sys.stdin.read().split() if not t.startswith("-")]
ok = bool(paths) and bool(sid)
for t in paths:
    if ".." in t.split("/"):
        ok = False
        break
    if lane.match(t):
        root = os.path.realpath(t[: t.index("/scratchpad/") + len("/scratchpad")])
    elif temp.match(t):
        root = os.path.realpath(temp.match(t).group(1))
    else:
        ok = False
        break
    if not os.path.realpath(t).startswith(root + "/") or os.path.islink(t.rstrip("/")):
        ok = False
        break
sys.exit(0 if ok else 3)
'
  rc=$?   # 0 in the lane, 3 not in it; 1 is a python crash
  [ "$rc" -eq 0 ] || [ "$rc" -eq 3 ] || hook_fail "python3 failed checking the scratchpad lane"
  [ "$rc" -eq 0 ] && scratch_lane=1
fi
[ "$scratch_lane" -eq 1 ] && exit 0

if [ -n "$agent_id" ]; then
  if [ "$recursive" -eq 1 ] || [ "$glob" -eq 1 ] || [ "$dynamic" -eq 1 ] || [ "$otherdel" -eq 1 ] || [ "$hasrmdir" -eq 1 ]; then
    reason="Blocked: a subagent may not delete folders or delete recursively, by glob, in bulk or through find, git clean, rsync --delete or an interpreter outside the temp folders (/tmp, the per-user T/ folder) and this session's scratchpad. Leave the files in place and list in your report what should be deleted; the main session asks the user. Do NOT rephrase to evade this."
    jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'
    exit 0
  fi
  exit 0
fi

if [ "$recursive" -eq 1 ] || [ "$glob" -eq 1 ] || [ "$dynamic" -eq 1 ] || [ "$otherdel" -eq 1 ]; then
  reason="This deletes recursively, by glob, over a find/xargs set, or through find -delete, git clean, rsync --delete or an interpreter - destructive, and it bypasses /rewind checkpointing (a shell delete is not recoverable the way a Write/Edit is). Prefer the reversible path: mv the target into an __archive/ folder, or work in this session's scratchpad, where deletes pass. If it truly must be deleted, confirm the exact paths first - a glob, -r, or find/xargs can match more than intended."
  jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"ask",permissionDecisionReason:$r}}'
  exit 0
fi

exit 0
