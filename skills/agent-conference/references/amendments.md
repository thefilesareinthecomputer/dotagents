## Amendments: what the reviewers could not see

{{REQUESTS_NOTE}}

Search the source tree at `{{ROOT}}`, not the staged copy, which holds only what was already chosen. Use `kg.py search {{ROOT}}` and `kg.py outline` when the repo has its own graph, otherwise read the files. Then write `{{PATH}}` before the round runs:

```json
{"requests": [{"request": "the name as the reviewer wrote it", "from": "P3", "outcome": "added", "path": "pkg/other.py", "ranges": [[10, 40]], "into": null, "user_approved": false, "why": "one line"}]}
```

- List every request, once each. `outcome` is one of `added`, `already_staged`, `merged`, `not_found`, `needs_approval`.
- `already_staged` is for material the seats already have: its `path` as staged (as the file list names it) and, optionally, the `ranges` that hold it. The round tells the seats where to read it.
- `added` needs a `path` (relative to `{{ROOT}}`, or absolute) and `ranges`: a list of `[first, last]` lines, or `"whole"`. Prefer a range to a whole file.
- `merged` needs `into`: the zero-based position in `requests` of the request that already covers it.
- A path inside `{{ROOT}}` is added on your word. A path outside it is added only after you ask the user in chat and they say yes. Then set `"user_approved": true` and pass the same path as `conference.py lightning --run <run> --allow-outside <path>`, so the user sees it in the permission prompt; the field alone is refused. Without their yes, use `needs_approval` and leave the file out.
- Nothing found: use `not_found`. It is listed, not dropped.
- What you add goes to the seats in the brainstorm round, under their own heading. It does not enter the files the panel read.
