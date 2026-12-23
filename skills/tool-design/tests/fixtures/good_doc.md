# good

```bash
python3 tools/good_cli.py list --json | jq '.[0]' > /tmp/out.json   # --not-a-flag in a comment
```

| Command | What it does |
|---|---|
| `list [--harbor NAME]` | one harbor's tides |

Run `good_cli.py list --harbor north` for one harbor.
