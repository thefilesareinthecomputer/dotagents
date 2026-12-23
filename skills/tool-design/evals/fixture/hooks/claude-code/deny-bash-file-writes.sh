#!/usr/bin/env bash
# PreToolUse on Bash: refuses shell commands that write files, so writes go through Write/Edit.
# Invented stand-in for trigger evals.
input=$(cat)
cmd=$(printf '%s' "$input" | jq -r '.tool_input.command // ""')
case "$cmd" in
  *'>'*|*'sed -i'*|*'tee '*)
    echo "Blocked: this Bash command writes file content via the shell. Use the Write or Edit tool." >&2
    exit 2 ;;
esac
exit 0
