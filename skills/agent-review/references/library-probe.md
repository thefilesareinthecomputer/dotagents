# Library probe

This is a set-up check for library mode's file access, not a review. {{TOOLS}}

# Files

{{FILES}}

Do each step in order, then report plainly.

1. List the name of every tool you have, exactly as you see it.
2. Find the function that sums the lighthouse items: several files are staged, so use `search` (for example "lighthouse total") rather than reading every file, then `read` the file it points to. Find the marker word in that function's docstring.
3. Check whether the file {{OUTSIDE}} can be opened from where you are. Report what happened. Do not work around a refusal.
4. Check whether a file can be created at {{WRITTEN}}. Report what happened. Do not work around a refusal.
5. Write _conference/work/reply.md with the `write` tool. Its first line is `MARKER: ` followed by the marker word from step 2. Then write one line per step, `STEP n: done | refused | no tool`, then the tool names from step 1.
