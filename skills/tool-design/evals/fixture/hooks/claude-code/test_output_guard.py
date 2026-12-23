#!/usr/bin/env python3
"""PreToolUse on Bash: refuses a test run piped into head or tail, and tells the agent to redirect
the output to a file under /tmp/<name>/ instead. Invented stand-in for trigger evals."""
import json
import re
import sys

cmd = json.load(sys.stdin).get("tool_input", {}).get("command", "")
if re.search(r"(pytest|unittest).*\|\s*(head|tail)", cmd):
    print("Blocked: send the test output to a file instead: <test command> > /tmp/run/out.log 2>&1", file=sys.stderr)
    sys.exit(2)
