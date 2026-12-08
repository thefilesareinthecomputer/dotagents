#!/usr/bin/env bash
# PreToolUse hook on Bash, Grep and Glob: refuse any shell command or search that
# names ~/.claude/private or ~/.claude/state, and any command that places or
# re-modes a file in ~/.claude-mem/bin.
#
# private holds the station's identifier term list and state the gate ack files;
# claude-mem/bin is first on PATH for claude-mem's worker while
# CLAUDE_MEM_CHROMA_UVX_PATH names it (the retired uvx wrapper). The file tools are
# denied on all three in settings.json; this closes the shell path (cat, sed,
# python -c, cp). Reads of claude-mem/bin stay allowed. For claude-mem/bin the
# verbs here are half of it: redirects, tee, sed -i, dd and interpreter writes are
# deny-bash-file-writes.sh's, so both hooks stay wired.
# It matches the literal path fragment only, so a command that reaches the folder
# through a variable or a symlink is not caught - this is the honest-case guard,
# not a sandbox. For Grep and Glob the same holds: a relative path from a cwd
# inside ~/.claude, a ".." segment, a wildcard such as .claude/priv*, and a plain
# recursive search of ~/.claude are not caught; the Read(...) deny rules cover
# those best-effort. Exit 2 blocks the call. A missing jq denies the call instead
# of letting it run; see _require.sh.
#
# Station paths: ~/.claude/private/guard-private-paths.txt (the station's private
# folder, never committed and closed to the model; format in
# guard-private-paths.example.txt) adds paths the user keeps private on this
# machine, one "fragment<TAB>reason" per line, matched without regard to case. A
# Bash, Grep or Glob call naming a fragment is blocked with its reason, under the
# same literal-text limits as above. This hook does not see Read, Edit or Write:
# each station path also needs Read(...) and Edit(...) deny rules in the station's
# settings.json, which never leaves the machine's private repo. No file means no
# station paths. A file that is not a readable regular file, or a line that cannot
# be parsed (whitespace inside a fragment), blocks every call, since the guard
# cannot tell what it protects. Carriage returns, a byte-order mark and spaces
# around a fragment are dropped before matching.

set -uo pipefail
HOOK_KIND=guard
. "$(dirname "$0")/_require.sh" 2>/dev/null || { echo "blocked: ${0##*/} could not check this call (_require.sh is missing), so it refuses it rather than let it through unchecked. Next step: fix the hook, or the user switches it off in the harness's hook settings until it is fixed; never retry the call another way." >&2; exit 2; }
require_deps jq

INPUT="$(cat)"
[ -n "$INPUT" ] || hook_fail "the payload is empty"
TOOL="$(printf '%s' "$INPUT" | jq -r '.tool_name // empty' 2>/dev/null)" || hook_fail "jq could not parse the payload"
case "$TOOL" in
  # Grep and Glob: a Read deny rule covers them only best-effort, so their path,
  # pattern and glob arguments get the same literal check as a shell command.
  Grep|Glob)
    # Each argument alone, and the path joined to the glob and to the pattern, since a call can
    # split the folder across them (path ~/.claude, glob private/*); "/./" and "//" collapse.
    CMD="$(printf '%s' "$INPUT" | jq -r '
      .tool_input as $t
      | [$t.path, $t.pattern, $t.glob] | map(if type == "string" then . else "" end) as [$p, $pat, $g]
      | [$p, $pat, $g, ($p + "/" + $g), ($p + "/" + $pat)]
      | map(gsub("/(\\./)+"; "/") | gsub("/+"; "/")) | join("\n")' 2>/dev/null)" || hook_fail "jq could not read the search arguments"
    WHAT="the search" ;;
  *)
    CMD="$(printf '%s' "$INPUT" | jq -r '.tool_input.command // empty' 2>/dev/null)" || hook_fail "jq could not read the command"
    WHAT="the command" ;;
esac
[ -n "$CMD" ] || exit 0

STATION_PATHS="$HOME/.claude/private/guard-private-paths.txt"
if [ -e "$STATION_PATHS" ] || [ -L "$STATION_PATHS" ]; then
  if [ ! -f "$STATION_PATHS" ] || [ ! -r "$STATION_PATHS" ]; then
    hook_fail "the station path list is not a readable file"
  fi
  shopt -s nocasematch  # the default macOS volume ignores case, so the match does too
  n=0
  while IFS= read -r line || [ -n "$line" ]; do
    n=$((n + 1))
    line="${line%$'\r'}"                                   # list lines only, never the payload
    [ "$n" -eq 1 ] && line="${line#$'\xef\xbb\xbf'}"
    frag="${line%%$'\t'*}"
    reason=""; [ "$frag" != "$line" ] && reason="${line#*$'\t'}"
    frag="${frag#"${frag%%[![:space:]]*}"}"; frag="${frag%"${frag##*[![:space:]]}"}"
    case "$frag" in ''|'#'*) continue ;; esac
    case "$frag" in
      *[[:space:]]*)
        hook_fail "line $n of the station path list has whitespace inside its path fragment, and a tab must separate the reason"
        ;;
    esac
    case "$CMD" in
      *"$frag"*)
        echo "blocked: $WHAT names $frag, which the user keeps private on this machine. ${reason:-Ask the user.}" >&2
        exit 2
        ;;
    esac
  done < "$STATION_PATHS"
  shopt -u nocasematch
fi

case "$CMD" in
  *".claude/private"*)
    echo "blocked: $WHAT names ~/.claude/private, which holds the station's private term list. Its contents are not the model's to read or write; the reject_identifiers hook reads it on its own." >&2
    exit 2
    ;;
  *".claude/state"*)
    # The gate ack files live here. Touching one eases the memory gate or
    # the daemon-storm block for an hour, which is the user's call from a
    # real shell, never an agent's or a seat's.
    echo "blocked: $WHAT names ~/.claude/state, which holds the gate ack files. Easing a gate is the user's decision from their own shell." >&2
    exit 2
    ;;
  *".claude-mem/bin"*)
    [ "$WHAT" = "the search" ] && exit 0       # reading the folder is fine
    # While CLAUDE_MEM_CHROMA_UVX_PATH names this folder, claude-mem puts it first on
    # PATH for its worker and every claude it spawns, so a file placed here shadows
    # git, node or claude in those runs. Reading or removing it is fine.
    if printf '%s' "$CMD" | grep -qE '(^|[|&;[:space:]])(cp|mv|install|ln|chmod|chown|touch|rsync|tar|unzip|curl|wget)([[:space:]]|$)'; then
      echo "blocked: the command places or re-modes a file in ~/.claude-mem/bin, which claude-mem puts first on PATH for its worker and every claude it spawns. Nothing belongs there since the uvx wrapper was retired (SPEC-CLAUDE-CODE.md §3.1); remove the folder instead." >&2
      exit 2
    fi
    ;;
esac
exit 0
