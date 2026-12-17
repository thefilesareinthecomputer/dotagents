# goose station sources (`.goose/`)

This folder holds the goose seed manifest. The station spec is prose and lives in `docs/harnesses/`.

- [SPEC-GOOSE.md](../docs/harnesses/SPEC-GOOSE.md): the station spec.
- [seed.json](seed.json): the machine-readable seeding table read by `seed.py`. It seeds one telemetry key into `~/.config/goose/config.yaml`; skills load natively.

Any seed template added later goes under `sources/`, never at a path the harness loads from a project.
Keep credentials, machine inventories and private path lists out of this folder.

From the repository root, inspect the proposed station changes, then apply them after review:

```bash
python3 skills/agent-harness-configs-sync/scripts/seed.py plan --harness goose
python3 skills/agent-harness-configs-sync/scripts/seed.py apply --harness goose
```
