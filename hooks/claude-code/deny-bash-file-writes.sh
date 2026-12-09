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
        my ($head, $rest, $whole) = ($1, $4, substr($_, $-[0], $+[0] - $-[0]));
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
  # arith_end(S, I): I is the first character after the "((" of a "$((". Returns the index of the
  # last ")" of the "))" that closes a plain arithmetic expansion, or -1. In an arithmetic
  # expansion ">" compares and ">>" shifts, so nothing in it is a redirect. Plain means the text up
  # to that "))" holds only names, digits, blanks, arithmetic operators, parentheses, and $name or
  # ${name}. Anything else (a quote, a backslash, a backtick, "#", a newline, "$(", a bracket, any
  # other ${...}) gets -1 and is read as shell text, because shells disagree there on where the
  # expansion ends or whether it is one at all: zsh runs $((cmd > f; echo ")")) as a command,
  # bash 3.2 does the same with a "#" comment before the "))", and zsh does not count the "(" in
  # ${x%(}. The shell reads "$((" as arithmetic only when the ")" that closes the inner "(" is
  # directly followed by ")"; "$((cmd) )" is a subshell in a substitution, and gets -1 too.
  sub arith_end {
    my ($s, $i) = @_;
    my $n = length($s); my $d = 0;
    for (; $i < $n; $i++) {
      my $c = substr($s, $i, 1);
      if ($c eq "\$") {
        return -1 unless substr($s, $i + 1, 80) =~ /^([A-Za-z_][A-Za-z0-9_]*|\{[A-Za-z_][A-Za-z0-9_]*\})/;
        $i += length($1); next;
      }
      return -1 unless $c =~ m{[A-Za-z0-9_ \t+\-*/%<>=!&|^~?:,.()]};
      if ($c eq "(") { $d++; }
      elsif ($c eq ")") {
        return (substr($s, $i + 1, 1) eq ")" ? $i + 1 : -1) if $d == 0;
        $d--;
      }
    }
    return -1;
  }
  # brace_end(S, I, INDQ): I is the first character after "${". Returns the index of the "}" that
  # closes a parameter expansion whose text cannot change how the shell pairs quotes or
  # parentheses, or -1: no "$", brace, backtick, backslash or double quote in it, and outside
  # double quotes no single quote or parenthesis either.
  sub brace_end {
    my ($s, $i, $indq) = @_;
    my $n = length($s);
    for (; $i < $n; $i++) {
      my $c = substr($s, $i, 1);
      return $i if $c eq "}";
      return -1 if $c eq "\$" || $c eq "{" || $c eq $BT || $c eq $BS || $c eq $DQ;
      return -1 if !$indq && ($c eq $SQ || $c eq "(" || $c eq ")");
    }
    return -1;
  }
  # subst_end(S, I, DEPTH): I is the first character of a $(...) body. Returns the index of the
  # ")" that closes it when the text alone settles where that is, or -1. It is -1 when the body
  # holds, outside its own quotes, a parenthesis that opens no "$(" (a subshell, a glob such as
  # [(], an escaped one), a bracket, a backtick, a comment, a heredoc, the word case or esac, or a
  # ${...} that brace_end does not accept: shells count parentheses differently in those (zsh and
  # dash do not count the "(" in ${x%(}; bash 3.2 does), and a case pattern ends in a ")" that
  # closes nothing. The caller then reads the body the way it did before this function existed.
  sub subst_end {
    my ($s, $i, $depth) = @_;
    my $n = length($s); my $start = $i;
    return -1 if $depth > 40;
    while ($i < $n) {
      my $c = substr($s, $i, 1);
      if ($c eq ")") { return substr($s, $start, $i - $start) =~ /\b(?:case|esac)\b/ ? -1 : $i; }
      return -1 if $c eq "(" || $c eq "[" || $c eq $BT || comment_at($s, $i) || substr($s, $i, 2) eq "<<";
      if ($c eq $BS) { return -1 if substr($s, $i + 1, 1) =~ /[()]/; $i += 2; next; }
      if ($c eq $SQ) { my $e = index($s, $SQ, $i + 1); return -1 if $e < 0; $i = $e + 1; next; }
      if ($c eq "\$" || $c eq $DQ) {
        my $indq = $c eq $DQ ? 1 : 0;
        $i++ if $indq;
        # One pass serves both: a "$" outside quotes, and the inside of a double-quoted string up
        # to its closing quote, where a "$(" or "${" still opens and a backslash still escapes.
        while ($i < $n) {
          my $q = substr($s, $i, 1);
          last if $indq && $q eq $DQ;
          if ($indq && $q eq $BS) { $i += 2; next; }
          return -1 if $indq && $q eq $BT;
          if ($q eq "\$") {
            my $d = substr($s, $i + 1, 1);
            if (!$indq && $d eq $SQ) {                     # ANSI-C quotes: \ escapes a quote
              my $j = $i + 2;
              while ($j < $n && substr($s, $j, 1) ne $SQ) { $j += substr($s, $j, 1) eq $BS ? 2 : 1; }
              return -1 if $j >= $n;
              $i = $j;
            } elsif ($d eq "(") {
              my $e = substr($s, $i + 2, 1) eq "(" ? arith_end($s, $i + 3) : subst_end($s, $i + 2, $depth + 1);
              return -1 if $e < 0;
              $i = $e;
            } elsif ($d eq "{") {
              my $e = brace_end($s, $i + 2, $indq);
              return -1 if $e < 0;
              $i = $e;
            }
          }
          $i++;
          last if !$indq;
        }
        return -1 if $indq && $i >= $n;
        $i++ if $indq;
        next;
      }
      $i++;
    }
    return -1;
  }
  sub unquoted {
    my ($s) = @_;
    my @o; my $n = length($s); my $i = 0; my $st = 0;  # st: 0 normal, 1 single, 2 double, 3 ANSI-C
    while ($i < $n) {
      my $c = substr($s, $i, 1);
      if ($st == 0) {
        if (comment_at($s, $i)) { my $e = index($s, "\n", $i); $i = $e < 0 ? $n : $e; next; }
        # A plain arithmetic expansion leaves one placeholder, as a quoted section does.
        if ($c eq "\$" && substr($s, $i + 1, 2) eq "((") {
          my $e = arith_end($s, $i + 3);
          if ($e >= 0) { push @o, $DQ; $i = $e + 1; next; }
        }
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
        # A substitution inside double quotes has its own quoting: a quote in its body does not
        # end the string around it. A body whose end the text settles (subst_end) is skipped
        # whole here, and the substitution view reads it, so the text after the string is read as
        # the shell reads it. Any other body is read character by character, as it always was. A
        # command gets 16 failed tries, so deep nesting cannot make this scan quadratic.
        if ($c eq "\$" && substr($s, $i + 1, 1) eq "(" && $main::subst_misses < 16) {
          my $e = subst_end($s, $i + 2, 0);
          if ($e >= 0) { $i = $e + 1; next; }
          $main::subst_misses++;
        }
        if ($c eq $BT) {
          my $j = $i + 1;
          while ($j < $n && substr($s, $j, 1) ne $BT) { $j += substr($s, $j, 1) eq $BS ? 2 : 1; }
          if ($j < $n) { $i = $j + 1; next; }
        }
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
      # A command that copies, moves, extracts or clones can plant a folder that holds links. A git
      # call counts unless its subcommand is one of the few that only read; a subcommand this does
      # not find (an option that takes a separate value) counts too.
      $main::makes_tree = /(?:^|[\s;&|(])(?:cp|gcp|mv|gmv|rsync|ditto|install|tar|gtar|bsdtar|unzip|cpio|pax|7z|7za|unar|jar)\s/ ? 1 : 0;
      while (/(?:^|[\s;&|(])git((?:\s+(?:-[Cc]\s+\S+|-\S+))*)\s+(\S+)/g) {
        $main::makes_tree = 1 unless $2 =~ /^(?:show|log|diff|status|rev-parse|rev-list|ls-files|ls-tree|cat-file|blame|grep|describe|shortlog|merge-base|name-rev|for-each-ref)\z/;
      }
      sub temp_ok {
        my ($p) = @_;
        return 0 if $main::makes_link || index($p, "..") >= 0 || -l $p;
        return 0 if -e $p && (stat($p))[3] > 1;
        # /tmp/claude-<uid>/ holds other sessions scratchpads and a tasks/ folder of
        # symlinks, so only a file directly in it (not in a folder under it) passes. Every other
        # FOLDER named /tmp/claude-* is refused as a possible tree of another user. A plain file
        # directly in /tmp whose name starts with claude- is in no such folder and is judged like
        # any other file in /tmp.
        my $uid = quotemeta($ENV{SCRATCH_UID});   # this user only, never a folder of another user
        my $direct = $p =~ m{^(?:/private)?/tmp/claude-$uid/[A-Za-z0-9._-]+\z};
        return 0 if $p =~ m{^(?:/private)?/tmp/claude-[^/]*/} && !$direct;
        # The folder may not exist yet (mkdir -p /tmp/x && cmd > /tmp/x/out): the target is then
        # judged by its nearest existing ancestor. A missing part can become a link only through
        # something this same command does, so that case gets no lane when the command links
        # (above) or copies, moves, extracts or clones. A dangling link stops the walk and fails.
        my $anc = dirname($p);
        my $missing = 0;
        while (!-e $anc && !-l $anc) {
          my $up = dirname($anc);
          last if $up eq $anc;
          $anc = $up; $missing = 1;
        }
        return 0 if $missing && $main::makes_tree;
        return 0 unless -d $anc;
        my $d = realpath($anc);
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

# Shell-level writers in a scanned view; prints the reason id of the first hit (the ids are the
# contract's, hooks/claude-code/manifest.json). A redirect is told apart by where it points.
shell_checks() {
  local v="$1"
  # 1. Remaining > or >> redirect (writes/truncates a file)
  if has "$v" '(^|[^<>])>{1,2}([^>]|$)'; then
    redirect_kind "$v" || return 1
  # 1b. <> read-write open (the > is preceded by <, so check 1's boundary misses it)
  elif has "$v" '<>'; then
    echo "redirect-read-write"
  # 2. tee (writes its stdin to files)
  elif has "$v" '(^|[|&;[:space:]])tee([[:space:]]|$)'; then
    echo "tee"
  # 3. in-place editors (bundled flags like -pi count; gsed = GNU sed)
  elif has "$v" '(^|[|&;[:space:]])(sed|gsed|perl)[^|;&]*[[:space:]](-[a-zA-Z]*i[^|;&[:space:]]*|--in-place(=[^|;&[:space:]]*)?)([[:space:]]|$)'; then
    echo "in-place-edit"
  # 4. inline patch application (heredoc-authored diffs bypass Edit review)
  elif has "$v" '(^|[|&;[:space:]])(git[[:space:]]+apply|patch)([[:space:]]|$)' && has "$raw" '<<'; then
    echo "inline-patch"
  # 5. raw writers
  elif has "$v" '(^|[|&;[:space:]])dd[[:space:]][^|;&]*of=|(^|[|&;[:space:]])truncate([[:space:]]|$)'; then
    echo "raw-writer"
  fi
}

# first_target VIEW: the target of the first redirect left in a scanned view, as the view holds it (a
# quoted or escaped part is the placeholder "), cut to 120 printable characters for the message.
first_target() {
  set -o pipefail   # only ever called inside $( ), as shell_view above
  printf '%s' "$1" | perl -0777 -ne 'print $1 if /(?:^|[^<>])>{1,2}(?!>)[ \t]*([^\s&|;()<>]*)/' \
    | LC_ALL=C tr -cd '[:print:]' | cut -c1-120
}

# redirect_kind VIEW: which of the four redirect reasons the first remaining redirect is. It runs
# inside $( ), so a failure is its return status and the caller ends the hook.
redirect_kind() {
  local t
  t=$(first_target "$1") || return 1
  case "$t" in
    ''|*'"'*|*'$'*|*'`'*) echo "redirect-unresolved" ;;
    /tmp/claude-*/*|/private/tmp/claude-*/*) echo "redirect-claude-tmp" ;;
    /tmp/*|/private/tmp/*|/var/folders/*|/private/var/folders/*) echo "redirect-temp-refused" ;;
    *) echo "redirect-file" ;;
  esac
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
#
# The whole-command triggers read TRIG: NOHD without the code string of a
# program that is not a shell (python3 -c '...', node -e, perl -e, ruby -e).
# That string is the program's code, as a heredoc body fed to it is: "bash -c"
# or "eval" in it starts no shell, and with the quotes off its "->" read as a
# redirect to the next word. Only a whole '...' or "..." string right after the
# code flag is left out; with any other spelling (an unclosed quote, $'...', a
# flag that takes a value before it) the string stays and is read as before.
# The scan goes left to right and takes every quoted string, escaped character
# and comment as one unit first, so the program's name inside one of those
# (echo " python -c "; bash -c "...") is never where a code string starts:
# what follows it there is shell text the outer shell runs.
# A shell that such code starts itself is out of reach, like a script file.
# The interpreter checks (6 to 8) read the code in RAW, and $(...) inside a
# double-quoted string is still found by the substitution trigger on NOHD.
case "$nohd" in
  *python*|*node*|*perl*|*ruby*) trig=$(printf '%s' "$nohd" | perl -0777 -pe '
      s{(\$\x27(?:[^\x27\\]|\\.)*\x27|\x27[^\x27]*\x27|"(?:[^"\\]|\\.)*"|\\.|(?:^|(?<=[\s;&|(]))\#[^\n]*)|((?:^|(?<=[\s;&|(\x60]))(?:[^\s/;&|(\x60]*/)*+(?:python[0-9.]*|node|perl|ruby)(?:\s+-[A-Za-z0-9-]+)*?\s+-[A-Za-z0-9]*[ce]\s+)(?:\x27[^\x27]*\x27|"(?:[^"\\]|\\.)*")}{defined $1 ? $1 : $2}gse;
    ') || hook_fail "the inline code strip (perl) failed" ;;
  *) trig="$nohd" ;;
esac
SH='([^[:space:]]*/)?(bash|sh|zsh|dash|ksh|fish)'
INLINE='(/+(\./+)*(dev|proc)/|<\(|=\()'
nested_whole=""; nested_subst=""
if has "$trig" "(^|[^A-Za-z0-9_.-])${SH}([[:space:]]+--?[A-Za-z-]+)*[[:space:]]+-[A-Za-z]*c([[:space:]]|\$)|(^|[;&|(\`[:space:]])eval([[:space:]]|\$)|(^|[;&|(\`[:space:]])(source|\\.)[[:space:]]+[\"'\$]*${INLINE}|\\\$\\{?SHELL"; then
  nested_whole=1
fi
if has "$trig" "\|[[:space:]]*${SH}([[:space:]]|\$)|(^|[;&|(\`[:space:]])${SH}([[:space:]]+--?[A-Za-z-]+)*[[:space:]]*<"; then
  nested_whole=1
fi
# The same builtins spelled so the trigger above misses them: quoted or
# escaped ('.', \., "source"), joined to ${IFS}, or renamed by an alias.
if has "$trig" "(^|[;&|(\`[:space:]])(\\\\eval|'eval'|\"eval\")([[:space:]]|\$)|(^|[;&|(\`[:space:]])(\\\\(\\.|source)|'(\\.|source)'|\"(\\.|source)\")[[:space:]]+[\"'\$]*${INLINE}|(^|[;&|(\`[:space:]])(\\.|eval|source)\\\$\\{?IFS|(^|[;&|(\`[:space:]])alias[[:space:]]"; then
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
        if (substr($s, $i, 3) eq "\$((") {                             # plain arithmetic is no body
          my $e = arith_end($s, $i + 3);
          if ($e >= 0) { $i = $e + 1; next; }
        }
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

# hit is the reason id; view is the scanned text the hit was found in; inner is the writer found
# inside nested code; detail is what the copy check or an interpreter check saw.
shellview=$(shell_view) || hook_fail "the shell view (perl or sed) failed"
hit=$(shell_checks "$shellview") || hook_fail "a shell check on the shell view failed"
view="$shellview"; inner=""; detail=""
if [ -z "$hit" ] && [ -n "$nested_whole" ]; then
  iv=$(inner_view whole) || hook_fail "the nested view (perl or sed) failed"
  h=$(shell_checks "$iv") || hook_fail "a shell check on the nested view failed"
  [ -n "$h" ] && { hit="nested-shell-write"; inner="$h"; view="$iv"; }
fi
if [ -z "$hit" ] && [ -n "$nested_subst" ]; then
  iv=$(inner_view subst) || hook_fail "the substitution view (perl or sed) failed"
  h=$(shell_checks "$iv") || hook_fail "a shell check on the substitution view failed"
  [ -n "$h" ] && { hit="substitution-write"; inner="$h"; view="$iv"; }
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
  if [ -n "$h" ]; then
    # One line, `<reason id><TAB><detail>`; the detail quotes the command, so it is cut to printable text.
    hit=$(printf '%s' "$h" | cut -f1) || hook_fail "reading the copy check's answer failed"
    detail=$(printf '%s' "$h" | cut -f2- | LC_ALL=C tr -cd '[:print:]' | cut -c1-300) || hook_fail "reading the copy check's answer failed"
    case "$hit" in
      copy-from-temp|copy-unknown-source|link-out-of-temp|copy-unreadable) ;;
      *) hook_fail "the copy check gave a reason this guard does not know" ;;
    esac
  fi
fi

# --- RAW view: interpreter one-liners and heredoc bodies ---
# 6. python file-write: open() with a whole quoted mode that writes (w, a, x or +), after a comma
# or mode=, or as the one argument of a method (.open("w")). A file name that merely starts with
# one of those letters, as in open("analysis.json"), is a read. The quotes may be escaped (inside a
# double-quoted -c string), and the arguments before the mode may hold one level of call, as in
# open(os.path.join(d, name), "w").
MODE="[rbt]*[wax+][rwaxbt+]*"
Q="\\\\?['\"]"
if [ -n "$hit" ]; then
  :
elif has "$raw" "open\(([^()]|\([^()]*\))*(,|mode[[:space:]]*=)[[:space:]]*${Q}${MODE}${Q}|\.open\([[:space:]]*${Q}${MODE}${Q}"; then
  hit="interpreter-write"; detail="open() in a write mode"
# 7. pathlib writes
elif has "$raw" '\.write_text\(|\.write_bytes\('; then
  hit="interpreter-write"; detail="write_text() or write_bytes()"
# 8. node fs writes
elif has "$raw" '(writeFile|appendFile)(Sync)?[[:space:]]*\('; then
  hit="interpreter-write"; detail="writeFile() or appendFile()"
fi

[ -z "$hit" ] && exit 0

# --- The refusal: one message per reason id (the contract's reasons), then the decision log ---
# The session's scratch folder is printed with its real path when the harness made exactly one.
scratch=""
case "$scratch_sid" in
  *[!A-Za-z0-9-]*) ;;
  *) set -- /tmp/claude-"$scratch_uid"/*/"$scratch_sid"/scratchpad
     [ "$#" -eq 1 ] && [ -d "$1" ] && [ ! -L "$1" ] && scratch="$1" ;;
esac
if [ -n "$scratch" ]; then
  lane="a file in this session's scratch folder ($scratch/) or directly in /tmp (such as /tmp/<name>.txt)"
else
  lane="a file directly in /tmp (such as /tmp/<name>.txt)"
fi
LIT="written as a literal, unquoted, absolute path with no variable and no '..'"
WRITE="Write file content with the Write or Edit tool, which keep the diff review, file-state tracking and /rewind"
ASKUSER="If a program's own output has to land on a tracked path, tell the user what and why, and they decide how to run it"

# what_of ID TARGET: the words for a shell writer found inside nested code.
what_of() {
  case "$1" in
    redirect-*) echo "a redirect writes to '${2:-a file}'" ;;
    tee) echo "tee writes a file" ;;
    in-place-edit) echo "sed -i or perl -i rewrites a file" ;;
    inline-patch) echo "git apply or patch reads a patch written inline" ;;
    raw-writer) echo "dd of= or truncate writes a file" ;;
    *) echo "a shell write" ;;
  esac
}

target=""
case "$hit$inner" in
  *redirect-*) target=$(first_target "$view") || hook_fail "reading the redirect target (perl) failed" ;;
esac

case "$hit" in
  redirect-file)
    msg="the shell redirect to '$target' writes a file outside the temp folders. $WRITE. A program's output can go to $lane, $LIT. $ASKUSER." ;;
  redirect-unresolved)
    shown="'$target'"
    case "$target" in ''|'"') shown="as a whole" ;; esac
    msg="the redirect target $shown is quoted, escaped, or holds a variable or substitution (a quoted part shows as \"), so the guard cannot tell where it writes. Send a program's output to $lane, $LIT. $WRITE." ;;
  redirect-claude-tmp)
    msg="'$target' is inside a /tmp/claude-* folder. Those names belong to the harness's per-user trees, which hold other sessions' scratch folders and links into ~/.claude, so the only folder there that takes a redirect is this session's own scratch folder. Send the output to $lane, $LIT; a folder of your own under /tmp needs a name that does not start with claude-." ;;
  redirect-temp-refused)
    why="it is a hard link, or its folder is a link or resolves outside the temp folder"
    case "$target" in *..*) why="it has '..' in it" ;; esac
    if has "$view" '(^|[[:space:];&|(])(ln|link)[[:space:]]'; then
      why="the same command runs ln, and a link the command makes itself cannot be checked before it runs"
    elif [ -L "$target" ]; then
      why="it is a symbolic link"
    elif [ ! -e "$(dirname "$target")" ]; then
      why="its folder does not exist yet and the same command copies, moves, extracts or clones, which can put a link there"
    fi
    msg="the temp path '$target' cannot take a redirect: $why. Send the output to a new file directly in /tmp (such as /tmp/<name>.txt), $LIT, in a command of its own." ;;
  redirect-read-write)
    msg="a <> redirect opens its file for writing as well as reading. Read a file with < or cat. $WRITE." ;;
  tee)
    msg="tee writes its input to a file. Let the output print, or send it with > to $lane, $LIT. $WRITE." ;;
  in-place-edit)
    msg="sed -i or perl -i rewrites a file in place. Change a file with the Edit tool. To transform text for reading, drop the -i and let the result print, or send it with > to $lane." ;;
  inline-patch)
    msg="git apply or patch is fed a patch written inside this command, which edits files with no review. Make the change with the Edit tool. A patch file that already exists outside the temp folders is applied by its path." ;;
  raw-writer)
    msg="dd of= or truncate writes a file directly. Create or change the file with the Write or Edit tool; to measure output, pipe it instead (dd ... | wc -c)." ;;
  nested-shell-write)
    msg="this command runs a nested shell (bash -c, eval, or a script piped or fed to a shell), and inside it $(what_of "$inner" "$target"). Quoted text is code to that shell, so every > in it counts, a quoted pattern or arrow included. Run the inner command directly with no nested shell, or let it redirect only to $lane, $LIT." ;;
  substitution-write)
    msg="inside a \$(...) or backtick substitution, $(what_of "$inner" "$target"). Take the write out of the substitution so it only prints, or let it redirect only to $lane, $LIT." ;;
  copy-from-temp)
    msg="$detail. Moving temp content to a real path is the same as writing that path from the shell. Read the temp file and write the destination with the Write or Edit tool. $ASKUSER." ;;
  copy-unknown-source)
    msg="$detail (a variable this command does not set on its own, a substitution, a glob in a folder name, stdin, or find or xargs output). Name each source as a literal path, or give the variable a literal path in the same command, on its own: S=path; cp \"\$S\" dest." ;;
  link-out-of-temp)
    msg="$detail, so a later write into the temp folder would land on the real path. Copy what the temp folder needs in place of the link (cp -R source /tmp/...)." ;;
  copy-unreadable)
    msg="$detail. Close every quote in the command; a copy the guard can read is judged on its paths." ;;
  interpreter-write)
    msg="the inline code calls $detail, which writes a file. $WRITE. A script that has to produce files is saved with the Write tool and run by its path (python3 /tmp/<name>.py); inline code can print instead." ;;
  *) hook_fail "a refusal with no message for its reason id" ;;
esac

hook_decision "$hit"
reason="Blocked (${0##*/}: $hit): $msg"
jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}' \
  || hook_fail "jq could not write the refusal"
exit 0
