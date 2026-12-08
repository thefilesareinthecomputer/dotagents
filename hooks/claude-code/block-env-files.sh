#!/usr/bin/env bash
# PreToolUse guard: keeps Read/Edit/Write/Grep/Glob and Bash away from .env files.
#
# .env files routinely hold secrets (API keys, DB creds, tokens). A file tool that
# names one is denied, with a clear instruction to STOP and talk to the user instead
# of working around the block. A Bash command that mentions one is denied too: an
# "ask" was observed (2026-11-27) to let such a command run in auto mode with no
# prompt reaching the user, so it does not protect anything there. A commit message that names a dotenv file goes through
# `git commit -F <file>`. The conventional non-secret variants (.env.example,
# .env.sample, .env.template, .env.dist, .env.defaults) are allowed everywhere.
#
# Companion to the permissions.deny rules in settings.json. The deny rules are the
# declarative first line; this hook adds the Bash coverage (deny rules can't pattern
# match arbitrary shell commands) and the human-readable "ask the user" guidance.
# Needs jq; a missing jq denies the call instead of allowing it (see _require.sh).

HOOK_KIND=guard
. "$(dirname "$0")/_require.sh" 2>/dev/null || { echo "blocked: ${0##*/} could not check this call (_require.sh is missing), so it refuses it rather than let it through unchecked. Next step: fix the hook, or the user switches it off in the harness's hook settings until it is fixed; never retry the call another way." >&2; exit 2; }
require_deps jq

input=$(cat)
[ -n "$input" ] || hook_fail "the payload is empty"
tool=$(printf '%s' "$input" | jq -r '.tool_name // ""' 2>/dev/null) || hook_fail "jq could not parse the payload"

# Collect candidate path-ish tokens based on which tool fired.
# Canonical tool names only: the transcript labels (Update, Create) never
# reach a hook, which sees tool_name as the tools reference lists it.
case "$tool" in
  Read|Edit|Write|MultiEdit|NotebookEdit)
    candidates=$(printf '%s' "$input" | jq -r '.tool_input.file_path // .tool_input.notebook_path // ""' 2>/dev/null) || hook_fail "jq could not read the file path"
    ;;
  Glob)
    candidates=$(printf '%s' "$input" | jq -r '[.tool_input.path // "", .tool_input.pattern // ""] | join(" ")' 2>/dev/null) || hook_fail "jq could not read the Glob arguments"
    ;;
  Grep)
    candidates=$(printf '%s' "$input" | jq -r '[.tool_input.path // "", .tool_input.glob // "", .tool_input.pattern // ""] | join(" ")' 2>/dev/null) || hook_fail "jq could not read the Grep arguments"
    ;;
  Bash)
    candidates=$(printf '%s' "$input" | jq -r '.tool_input.command // ""' 2>/dev/null) || hook_fail "jq could not read the command"
    ;;
  *)
    exit 0
    ;;
esac

# Strip quotes and backslashes, lowercase (the default macOS volume ignores case,
# so .ENV opens .env), then split on whitespace and shell separators, backticks
# and braces included, so each path-ish token can be basename-checked. basename
# keeps ".environment" etc. from matching, since only ".env" and ".env.<suffix>"
# basenames trip the guard. Globs and $'..' encodings cannot be caught by matching
# text, so this is a guardrail, not a boundary.
cleaned=$(printf '%s' "$candidates" | tr -d "\"'\\\\" | tr '[:upper:]' '[:lower:]' | tr '=|;:,()&<>`{}' ' ') || hook_fail "tr failed cleaning the candidates"

is_blocked=0
hit=""
# set -f keeps a glob token such as .env* literal instead of expanding it against
# the hook's own working directory; a glob over dotenv files is a hit too.
set -f
for word in $cleaned; do
  b=$(basename -- "$word" 2>/dev/null) || hook_fail "basename failed on a token"
  case "$b" in
    .env|.env.*|.env[*?[]*)
      case "$b" in
        .env.example|.env.sample|.env.template|.env.dist|.env.defaults|.env.example.*) ;;
        *) is_blocked=1; hit="$b" ;;
      esac
      ;;
  esac
done
set +f

if [ "$is_blocked" -eq 1 ]; then
  # A Bash command that names a dotenv file is denied even when the text is
  # only a mention, because an "ask" is not shown to the user in auto mode.
  if [ "$tool" = "Bash" ]; then
    reason="Blocked: this Bash command names a protected .env file (${hit}), which may hold secrets. Do NOT retry with another tool, a glob, an encoding or a rewording. Stop and talk to the user: if you need a value, ask them to paste just that value; if a commit message must name the file, write the message to a file and use git commit -F."
    jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'
    exit 0
  fi
  reason="Blocked: this ${tool} call targets a protected .env file (${hit}), which may hold secrets (API keys, credentials, tokens). Do NOT retry via another tool or shell trick. Stop and talk to the user: (1) if you need a specific config value, ask them to paste just that value; (2) if they genuinely want you to read or modify the .env file, ask them to confirm so they can approve it explicitly; (3) if you only need variable names/shape, suggest a committed .env.example instead. Surface this to the user rather than working around it."
  jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'
  exit 0
fi

exit 0
