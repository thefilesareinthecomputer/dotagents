# Cursor station sources (`.cursor/`)

This folder holds the Cursor seed manifest. The station spec is prose and lives in `docs/harnesses/`.

- [SPEC-CURSOR.md](../docs/harnesses/SPEC-CURSOR.md): the station spec.
- [seed.json](seed.json): the machine-readable seeding table read by `seed.py`. Nothing is written to a station today: skills load natively and privacy mode is an account setting.
- [sources/secrets-exclusions.gitignore](sources/secrets-exclusions.gitignore): ignore patterns for secret-bearing files; the spec's permissions section derives the CLI deny list from it.

Any seed template added later goes under `sources/`, never at a path the harness loads from a project.
Keep credentials, machine inventories and private path lists out of this folder.

From the repository root, inspect the proposed station changes, then apply them after review:

```bash
python3 skills/agent-harness-configs-sync/scripts/seed.py plan --harness cursor
python3 skills/agent-harness-configs-sync/scripts/seed.py apply --harness cursor
```
