#!/usr/bin/env bash
# PreToolUse on Bash: refuses recursive deletes outside the temp folder.
# Invented stand-in for trigger evals.
input=$(cat)
cmd=$(printf '%s' "$input" | jq -r '.tool_input.command // ""')
case "$cmd" in
  *'rm -r'*|*'rm -rf'*)
    echo "Denied." >&2
    exit 2 ;;
esac
exit 0
