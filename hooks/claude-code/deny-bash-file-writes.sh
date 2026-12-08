#!/usr/bin/env bash
# PreToolUse guard: DENIES Bash commands that author file content via the
# shell (redirects, tee, sed/perl -i, python write modes, heredoc-to-file).
# File content changes must go through the Write/Edit tools - they carry
# read-before-write enforcement, diff review, the ~/.claude folder guard,
# file-state tracking, and /rewind checkpointing. A shell write bypasses all
# of it, so it is blocked outright, not routed to a permission prompt.
#
# Companion to block-env-files.sh and ask-before-claude-folder-edits.sh.
# If a command legitimately needs a program's own output on disk, the agent
# must say so and the USER decides how to run it - the agent does not get a
# dialog to approve its own bypass.
#
# Needs jq (payload parsing) and perl (the shell-quote state machine). A
# missing dependency denies the call instead of allowing it; see _require.sh.

HOOK_KIND=guard
. "$(dirname "$0")/_require.sh" 2>/dev/null || { echo "blocked: ${0##*/} could not check this call (_require.sh is missing), so it refuses it rather than let it through unchecked. Next step: fix the hook, or the user switches it off in the harness's hook settings until it is fixed; never retry the call another way." >&2; exit 2; }
require_deps jq perl

input=$(cat)
[ -n "$input" ] || hook_fail "the payload is empty"
tool=$(printf '%s' "$input" | jq -r '.tool_name // ""' 2>/dev/null) || hook_fail "jq could not parse the payload"
[ "$tool" = "Bash" ] || exit 0

cmd=$(printf '%s' "$input" | jq -r '.tool_input.command // ""' 2>/dev/null) || hook_fail "jq could not read the command"
[ -z "$cmd" ] && exit 0

# Two scanning views of the command:
#
# RAW (quotes intact) - for interpreter code passed as argument strings,
# where the write call legitimately lives inside quotes:
#   python3 -c 'open("f","w")' / node -e 'fs.writeFileSync(...)'
#
# SHELL (only characters OUTSIDE shell quotes) - for shell-level write
# operators, which only act when unquoted. This is what lets innocent quoted
# text pass: git commit -m "recall 73 > 90" writes nothing.
# NESTED (quotes off) - for code a nested shell, eval or command substitution
# will run, and a copy check for files carried out of the temp lane; both are
# described where they run below.
#
# The SHELL view is built by a single-pass shell quote STATE MACHINE, not a
# blind s/'…'//;s/"…"// strip. The blind strip was unsound - it treated an
# apostrophe inside a double-quoted arg as a single-quote opener, and it did
# not honor backslash escapes, so real redirects between such tokens slipped
# through (echo "a'" > "b'"  and  echo \"a > b\"). The state machine emits a
# character only when it sits outside quotes and is not backslash-escaped, so
# those redirects survive into the view and are caught.
#
# It reads the command with heredoc BODIES removed (NOHD below, which keeps the
# command line and the <<WORD marker) so a '>' in heredoc DATA is not misread as
# a redirect, while a redirect ON the heredoc command line (cat > f <<EOF) is
# still caught, and heredoc-fed patch/apply is still detected via the <<-in-raw
# check below.
#
# Finally it scrubs harmless redirects: /dev/null sinks and fd-to-fd
# duplications (2>&1, >&2). Boundaries required so `/dev/nullish` and
# `>&123file` cannot smuggle a write past the scrub.
#
# One sanctioned lane, scrubbed last: a > or >> whose target is a literal path
# inside THIS session's scratchpad directory, which is disposable and sits
# outside every repo, so a write there has no diff to review and no /rewind
# state to lose. Program output and intermediates belong there; anything bound
# for a tracked file still goes through Write/Edit.
#
# The lane is anchored to <uid>/<slug>/<session-id>/scratchpad/, NOT to the
# /tmp/claude-<uid>/ tree at large. The wider tree is not disposable: the
# harness plants a sibling tasks/ directory full of symlinks pointing into
# ~/.claude/projects (342 of them on this station), so granting the tree would
# hand out truncate access to subagent transcripts inside the very folder
# ask-before-claude-folder-edits.sh guards - reachable by accident, not just by
# malice. Anchoring on the session id also stops one session from clobbering a
# concurrently running session's working files.
#
# A second lane: a > or >> whose literal target sits in the system temp roots
# (/tmp, /private/tmp, or macOS's per-user /var/folders/<a>/<b>/T), outside the
# /tmp/claude-* tree above, except that a file directly in /tmp/claude-<uid>/
# passes like any file in an existing temp folder; a folder under it does not
# (other sessions' scratchpads, the tasks/ symlink farm). Most denied shell writes were scratch output bound
# for exactly these paths, and none of them has a diff to review. The target
# must not be a symlink or a hard link and its parent must resolve inside the
# same temp root, so a link planted before the call cannot turn the lane into a
# write elsewhere, and a command that makes a link gets no lane at all.
scratch_uid=$(id -u 2>/dev/null) && [ -n "$scratch_uid" ] || hook_fail "id -u failed"
scratch_sid=$(printf '%s' "$input" | jq -r '.session_id // ""' 2>/dev/null) || hook_fail "jq could not read the session id"
[ -z "$scratch_sid" ] && scratch_sid="no-such-session"

raw="$cmd"
# has TEXT PATTERN: grep -qE, with a grep failure told apart from "no match". A guard never reads
# its own error as a pass; inside $( ) the caller checks the status.
has() {
  printf '%s' "$1" | grep -qE -- "$2"
  local rc=$?
  [ "$rc" -le 1 ] || hook_fail "grep failed on a guard pattern"
  return "$rc"
}

# NOHD: the command with its DATA heredoc bodies removed (<<WORD / <<-WORD / <<"WORD" / <<'WORD').
# The command line up to its newline and the <<WORD marker stay; the body and the terminator line
# go. A body fed to a program that is not a shell (python3 - <<EOF, git commit -F -) is that
# program's data, so every check below except the interpreter checks (6 to 8) reads this copy.
# A body a shell may read is shell text and stays: the line that opens the heredoc names a shell,
# eval or a source of inline code, or ends in a pipe, or the command pipes into a shell anywhere
# outside the bodies. A here-string (<<<) is not a heredoc.
case "$cmd" in
  *'<<'*) nohd=$(printf '%s' "$cmd" | perl -0777 -pe '
      my $HD = qr/(?<![<\\])(<<-?[ \t]*(["\x27]?)([A-Za-z_]\w*)\2([^\n]*)\n)(.*?)(\n[ \t]*\3\b[^\n]*)/s;
      my $SHW = qr/(?:^|[\s|;&(\x60])["\x27\\]?(?:\S*\/)?(?:bash|sh|zsh|dash|ksh|fish|eval)["\x27]?(?:\s|$)|(?:^|[\s;&|(\x60])["\x27\\]?(?:source|\.)["\x27]?\s+["\x27\$]*(?:\/+(?:\.\/+)*(?:dev|proc)\/|<\(|=\()|\$\{?SHELL/;
      (my $bare = $_) =~ s/$HD/$1/g;
      my $piped = $bare =~ /\|(?:[^|;&\n]*?[\s\/])?(?:bash|sh|zsh|dash|ksh|fish)(?:\s|$)/m ? 1 : 0;
      s{$HD}{
        my ($head, $rest, $whole) = ($1, $4, $&);
        my ($pre) = substr($_, 0, $-[0]) =~ /([^\n]*)\z/;
        ($piped || ($pre . $head) =~ $SHW || $rest =~ /\|\s*\z/) ? $whole : $head
      }ge;
    ') || hook_fail "the heredoc strip (perl) failed" ;;
  *) nohd="$cmd" ;;
esac
# The shell quoting state machine, as perl source both views load: unquoted()
# returns only the unquoted, unescaped characters of shell text. A quoted
# section and an escaped character each leave one $DQ placeholder, so text on
# either side never joins into a path the shell will not open:
# > /tmp/."./../x" reads as /tmp/." and misses both lanes, and >"f" keeps a
# character after the > for check 1. (No apostrophe may appear in this source.)
UNQUOTED='
  my $SQ = chr(39); my $DQ = chr(34); my $BS = chr(92); my $BT = chr(96);
  # A "#" that starts a word opens a comment, which runs to the end of its line: an apostrophe in
  # a comment is not a quote, and must not hide the lines after it.
  sub comment_at {
    my ($s, $i) = @_;
    return substr($s, $i, 1) eq "#" && ($i == 0 || substr($s, $i - 1, 1) =~ /[\s;&|(]/);
  }
  sub unquoted {
    my ($s) = @_;
    my @o; my $n = length($s); my $i = 0; my $st = 0;  # st: 0 normal, 1 single, 2 double, 3 ANSI-C
    while ($i < $n) {
      my $c = substr($s, $i, 1);
      if ($st == 0) {
        if (comment_at($s, $i)) { my $e = index($s, "\n", $i); $i = $e < 0 ? $n : $e; next; }
        if    ($c eq $BS) { push @o, $DQ; $i += 2; next; }   # escape: next char is literal
        elsif ($c eq "\$" && substr($s, $i + 1, 1) eq $SQ) { push @o, $DQ; $st = 3; $i += 2; next; }
        elsif ($c eq $SQ) { push @o, $DQ; $st = 1; $i++; next; }
        elsif ($c eq $DQ) { push @o, $DQ; $st = 2; $i++; next; }
        else { push @o, $c; $i++; next; }
      } elsif ($st == 1) {                             # single quotes: literal, no escapes
        $st = 0 if $c eq $SQ; $i++; next;
      } elsif ($st == 3) {                             # ANSI-C quotes: \ escapes next, also a quote
        if ($c eq $BS) { $i += 2; next; }
        $st = 0 if $c eq $SQ; $i++; next;
      } else {                                         # double quotes: \ escapes next
        if ($c eq $BS) { $i += 2; next; }
        $st = 0 if $c eq $DQ; $i++; next;
      }
    }
    return join("", @o);
  }
'
shell_view() {
  set -o pipefail   # only ever called inside $( ), so a failed perl or sed is the status the caller sees
  printf '%s' "$nohd" | perl -0777 -ne "$UNQUOTED"' print unquoted($_);' | scrub
}

# The scrub: harmless redirects, then the two sanctioned lanes. A function so
# the nested view below goes through the same rules.
scrub() {
  sed -E 's;[0-9]*>{1,2}[[:space:]]*/dev/null([[:space:]&|;)]|$);\1;g' \
  | sed -E 's;[0-9]*>&[0-9]+([^0-9A-Za-z_./-]|$);\1;g' \
  | SCRATCH_UID="$scratch_uid" SCRATCH_SID="$scratch_sid" perl -0777 -pe '
      # Scrub redirects into this session scratchpad (the sanctioned lane).
      # The target charset excludes $ ` ~ quotes and whitespace, so no expansion
      # or command substitution can hide inside an allowed path - what this
      # matches is what the shell will open. A quoted or escaped part of a
      # target is a placeholder in this view, outside the charset, so it still
      # denies; that is deliberate, not a gap. Any ".." in the path keeps the redirect, so
      # traversal out of the scratchpad denies. The (?<![<]) guard keeps <>
      # read-write opens out of the lane, so check 1b below still sees them.
      s{(?<![<])(?:\d*|&)>{1,2}[ \t]*((?:/private)?/tmp/claude-\Q$ENV{SCRATCH_UID}\E/[A-Za-z0-9._-]+/\Q$ENV{SCRATCH_SID}\E/scratchpad/[A-Za-z0-9._/-]+)(?=[ \t&|;)\n]|\z)}
       {index($1, "..") >= 0 ? $& : ""}ge;
      # Temp-root lane: same target charset, then a filesystem check. A link
      # made in the same command does not exist yet when this runs, so a
      # command that runs ln gets no lane; an existing hard link (count > 1)
      # gets none either.
      use Cwd qw(realpath); use File::Basename qw(dirname);
      $main::makes_link = /(?:^|[\s;&|(])(?:ln|link)\s/ ? 1 : 0;
      sub temp_ok {
        my ($p) = @_;
        return 0 if $main::makes_link || index($p, "..") >= 0 || -l $p;
        return 0 if -e $p && (stat($p))[3] > 1;
        # /tmp/claude-<uid>/ holds other sessions scratchpads and a tasks/ folder of
        # symlinks, so only a file directly in it (not in a folder under it) passes.
        my $uid = quotemeta($ENV{SCRATCH_UID});   # this user only, never a folder of another user
        my $direct = $p =~ m{^(?:/private)?/tmp/claude-$uid/[A-Za-z0-9._-]+\z};
        return 0 if $p =~ m{^(?:/private)?/tmp/claude-} && !$direct;
        return 0 unless -d dirname($p);
        my $d = realpath(dirname($p));
        return 0 unless defined $d;
        return 0 if $d =~ m{^(?:/private)?/tmp/claude-} && !($direct && $d =~ m{^(?:/private)?/tmp/claude-$uid\z});
        return 1 if $p =~ m{^(?:/private)?/tmp/} && $d =~ m{^(?:/private)?/tmp(?:/|\z)};
        return 1 if $p =~ m{^(?:/private)?/var/folders/[A-Za-z0-9_+-]+/[A-Za-z0-9_+-]+/T/}
                 && $d =~ m{^(?:/private)?/var/folders/[A-Za-z0-9_+-]+/[A-Za-z0-9_+-]+/T(?:/|\z)};
        return 0;
      }
      s{(?<![<])(?:\d*|&)>{1,2}[ \t]*((?:/private)?/(?:tmp|var/folders)/[A-Za-z0-9._/+-]+)(?=[ \t&|;)\n]|\z)}
       {temp_ok($1) ? "" : $&}ge;
    '
}

# Shell-level writers in a scanned view; prints the first hit.
shell_checks() {
  local v="$1"
  # 1. Remaining > or >> redirect (writes/truncates a file)
  if has "$v" '(^|[^<>])>{1,2}([^>]|$)'; then
    echo "output redirection (> / >>)"
  # 1b. <> read-write open (the > is preceded by <, so check 1's boundary misses it)
  elif has "$v" '<>'; then
    echo "read-write redirect (<>)"
  # 2. tee (writes its stdin to files)
  elif has "$v" '(^|[|&;[:space:]])tee([[:space:]]|$)'; then
    echo "tee"
  # 3. in-place editors (bundled flags like -pi count; gsed = GNU sed)
  elif has "$v" '(^|[|&;[:space:]])(sed|gsed|perl)[^|;&]*[[:space:]](-[a-zA-Z]*i[^|;&[:space:]]*|--in-place(=[^|;&[:space:]]*)?)([[:space:]]|$)'; then
    echo "in-place edit (sed/gsed/perl -i)"
  # 4. inline patch application (heredoc-authored diffs bypass Edit review)
  elif has "$v" '(^|[|&;[:space:]])(git[[:space:]]+apply|patch)([[:space:]]|$)' && has "$raw" '<<'; then
    echo "inline patch (git apply/patch fed by heredoc)"
  # 5. raw writers
  elif has "$v" '(^|[|&;[:space:]])dd[[:space:]][^|;&]*of='; then
    echo "dd of="
  elif has "$v" '(^|[|&;[:space:]])truncate([[:space:]]|$)'; then
    echo "truncate"
  fi
}

# NESTED view. Quoted text is data to the outer shell but code to a shell it
# starts: bash/sh -c, eval, a script piped or fed by heredoc into a shell, and
# $(...) or backticks, which run even inside double quotes. When the raw
# command has one, the code it runs is scanned again with its quotes taken
# off: the whole command for a nested shell, the substitution bodies alone for
# $(...) and backticks, so a quoted ">" elsewhere in the command is not read
# as a redirect.
#
# Every trigger reads NOHD: the word "eval" or a lone "." inside a python or
# commit-message heredoc body starts no shell, and a body a shell reads is
# still in that copy.
#
# "source" and "." run inline code only when they read it from a /dev or /proc
# path (stdin, a file descriptor) or a process substitution (INLINE). Sourcing
# a file is a script run, the same out-of-reach class as `bash file`; and a
# lone "." is far more often an argument (find . -name, grep -r x .), which
# must not flip a command to the quotes-off view, where every quoted ">" would
# read as a redirect. A source path held in a variable is out of reach.
SH='([^[:space:]]*/)?(bash|sh|zsh|dash|ksh|fish)'
INLINE='(/+(\./+)*(dev|proc)/|<\(|=\()'
nested_whole=""; nested_subst=""
if has "$nohd" "(^|[^A-Za-z0-9_.-])${SH}([[:space:]]+--?[A-Za-z-]+)*[[:space:]]+-[A-Za-z]*c([[:space:]]|\$)|(^|[;&|(\`[:space:]])eval([[:space:]]|\$)|(^|[;&|(\`[:space:]])(source|\\.)[[:space:]]+[\"'\$]*${INLINE}|\\\$\\{?SHELL"; then
  nested_whole=1
fi
if has "$nohd" "\|[[:space:]]*${SH}([[:space:]]|\$)|(^|[;&|(\`[:space:]])${SH}([[:space:]]+--?[A-Za-z-]+)*[[:space:]]*<"; then
  nested_whole=1
fi
# The same builtins spelled so the trigger above misses them: quoted or
# escaped ('.', \., "source"), joined to ${IFS}, or renamed by an alias.
if has "$nohd" "(^|[;&|(\`[:space:]])(\\\\eval|'eval'|\"eval\")([[:space:]]|\$)|(^|[;&|(\`[:space:]])(\\\\(\\.|source)|'(\\.|source)'|\"(\\.|source)\")[[:space:]]+[\"'\$]*${INLINE}|(^|[;&|(\`[:space:]])(\\.|eval|source)\\\$\\{?IFS|(^|[;&|(\`[:space:]])alias[[:space:]]"; then
  nested_whole=1
fi
if has "$nohd" '\$\(|`'; then
  nested_subst=1
fi
inner_view() {
  set -o pipefail   # only ever called inside $( ), as shell_view above
  printf '%s' "$nohd" | INNER="$1" perl -0777 -ne "$UNQUOTED"'
    # level(): walk one level of shell text from $i, collecting the body of every $(...) and
    # backtick pair the shell will run, innermost first. Single-quoted text holds none; inside
    # double quotes they still run; an escaped one does not. Inside a substitution it returns at
    # the unquoted ")" that closes it.
    sub level {
      my ($s, $i, $inner, $out) = @_;
      my $n = length($s); my $dq = 0; my $d = 0;
      while ($i < $n) {
        my $c = substr($s, $i, 1);
        if ($c eq $BS) { $i += 2; next; }
        if (!$dq && comment_at($s, $i)) { my $e = index($s, "\n", $i); $i = $e < 0 ? $n : $e; next; }
        if (!$dq && $c eq "\$" && substr($s, $i + 1, 1) eq $SQ) {      # ANSI-C quotes: \ escapes a quote
          my $j = $i + 2;
          while ($j < $n && substr($s, $j, 1) ne $SQ) { $j += substr($s, $j, 1) eq $BS ? 2 : 1; }
          $i = $j + 1; next;
        }
        if (!$dq && $c eq $SQ) { my $e = index($s, $SQ, $i + 1); $i = $e < 0 ? $n : $e + 1; next; }
        if ($c eq $DQ) { $dq = !$dq; $i++; next; }
        if (substr($s, $i, 2) eq "\$(") {
          my $e = level($s, $i + 2, 1, $out);
          push @$out, substr($s, $i + 2, $e - $i - 2);
          $i = $e + 1; next;
        }
        if ($c eq $BT) {
          my $j = $i + 1;
          while ($j < $n && substr($s, $j, 1) ne $BT) { $j += substr($s, $j, 1) eq $BS ? 2 : 1; }
          push @$out, substr($s, $i + 1, $j - $i - 1);
          $i = $j + 1; next;
        }
        if (!$dq) {
          $d++ if $c eq "(";
          if ($c eq ")") { return $i if $inner && $d == 0; $d--; }
        }
        $i++;
      }
      return $n;
    }
    my $s = $_;
    if ($ENV{INNER} eq "subst") {
      # Quoting starts afresh inside a substitution, so each body is reduced to its own unquoted
      # characters: a ">" quoted inside $(awk ...) is data, one outside quotes there is a redirect.
      my @bodies; level($s, 0, 0, \@bodies);
      print join("\n", map { unquoted($_) } @bodies);
    } else {
      # A nested shell runs its quoted argument as code, so the whole command loses its quotes.
      $s =~ s/\\(.)/$1/gs;
      $s =~ tr/\x22\x27//d;
      print $s;
    }
  ' | scrub
}

shellview=$(shell_view) || hook_fail "the shell view (perl or sed) failed"
hit=$(shell_checks "$shellview") || hook_fail "a shell check on the shell view failed"
if [ -z "$hit" ] && [ -n "$nested_whole" ]; then
  iv=$(inner_view whole) || hook_fail "the nested view (perl or sed) failed"
  h=$(shell_checks "$iv") || hook_fail "a shell check on the nested view failed"
  [ -n "$h" ] && hit="$h inside a nested shell or eval"
fi
if [ -z "$hit" ] && [ -n "$nested_subst" ]; then
  iv=$(inner_view subst) || hook_fail "the substitution view (perl or sed) failed"
  h=$(shell_checks "$iv") || hook_fail "a shell check on the substitution view failed"
  [ -n "$h" ] && hit="$h inside a command substitution"
fi
# COPY-OUT: a copy, link, extract or patch that carries temp content to a real
# path launders a temp write into it (_copy_out.py has the full rule). It is
# handed NOHD as the command, so a copier word in a data heredoc body is not a
# command, and one in a body a shell reads still is.
if [ -z "$hit" ] && has "$nohd" '(^|[^A-Za-z0-9_-])(cp|gcp|mv|gmv|install|rsync|ditto|ln|tar|gtar|bsdtar|unzip|cpio|pax|patch|apply)([^A-Za-z0-9_-]|$)'; then
  copy_in="$input"
  if [ "$nohd" != "$cmd" ]; then
    copy_in=$(printf '%s' "$input" | jq -c --arg c "$nohd" '.tool_input.command = $c' 2>/dev/null) || hook_fail "jq could not build the copy check input"
  fi
  h=$(printf '%s' "$copy_in" | python3 "$(dirname "$0")/_copy_out.py" 2>/dev/null) || hook_fail "the copy check _copy_out.py failed to run"
  [ -n "$h" ] && hit="copy out of the temp folder: $h"
fi

if [ -n "$hit" ]; then
  :
# --- RAW view: interpreter one-liners and heredoc bodies ---
# 6. python file-write: open() with write/append/exclusive-create mode
elif has "$raw" "open\([^)]*['\"](w|a|x|r\+|w\+|a\+|x\+|wb|ab|xb)"; then
  hit="python open() in write mode"
# 7. pathlib writes
elif has "$raw" '\.write_text\(|\.write_bytes\('; then
  hit="pathlib write_text/write_bytes"
# 8. node fs writes
elif has "$raw" '(writeFile|appendFile)(Sync)?[[:space:]]*\('; then
  hit="node fs write (writeFile/appendFile)"
fi

[ -z "$hit" ] && exit 0

reason="Blocked: this Bash command writes file content via the shell (${hit}). File content changes go through the Write/Edit tools ONLY - they carry diff review, the ~/.claude folder guard, file-state tracking, and /rewind checkpointing; shell writes bypass all of them. Do NOT rephrase the command to evade this. Reformulate: author the content with Write/Edit, or read program output from stdout instead of a file. Program output and intermediates may be redirected with > or >> to a literal path under /tmp or the macOS temp folder (/var/folders/.../T) - unquoted, absolute, no variables, no '..', parent directory already existing; copying that output into a tracked path afterwards is the same violation as writing there directly. If a program's own output genuinely must land on a tracked path, tell the user what and why, and let them run it."
jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'
exit 0
