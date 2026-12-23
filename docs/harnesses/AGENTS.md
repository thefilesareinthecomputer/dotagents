# Harness docs folder rules

This folder holds prose only: one station spec per harness and the contracts every spec shares.
The files a spec seeds live in that harness's root dot folder, `.<harness>/` (`seed.json` and `sources/`), and follow the same privacy, approval, parity and verification requirements as the specs.
[`README.md`](README.md) carries the index and the full convention; these are the rules that keep the specs and the seeds sound while editing them.

- **A spec is the source of truth for a station.**
  Bring a machine into line with it non-destructively: diff first, show what would change, and get approval before overwriting anything that already exists.
- **Seed files and the station files they seed stay in byte parity.**
  An edit to a seed in a dot folder is a pending change to every machine; never let the two copies drift silently.
- **No personal constants.**
  Specs and seeds carry no names, emails, handles, personal repo URLs, or device-specific paths.
  Anything personal is derived at runtime or asked of the user live.
- **Naming.**
  The spec is `SPEC-<HARNESS>.md`, named for the harness slug (`claude-code`, `copilot`), and is the only required file for a harness.
  A harness that takes seeds gets a root dot folder; a new harness gets a row in README's table.
- **Links.**
  Same-folder links are bare filenames; cross-folder links are relative (`../../.copilot/seed.json`).
  Contracts shared by several harnesses sit in this folder.
- **Hook scripts are seeded too** and follow [the hook standard](../../skills/tool-design/references/hook/standard.md) (H1, H6): plain POSIX ERE, named in `hooks/manifest.json`, never wired into a harness without a test.
- **Specs describe current state.**
  Session records and retired feature specs go to `tasks/completed/`, never here, and a claim that is doc-derived rather than confirmed by observation says so.
