# lib/

What more than one skill shares, so it exists once: Python modules that skills import, and the standards that several kinds of tooling or several skills follow.
Today that is `standards/tooling.md`, the rules that skills, command-line programs and hooks share; `standards/readme-rules.md`, the README rules that notes, proofread, repo and cli-design cite; and `standards/access-control.md`, the rules that hooks and permission settings share.

- A standard lands in `standards/` only when two or more kinds of tooling, or two or more skills, follow the same rule. Each follower (such as skill-design, cli-design, hook-design, notes or repo) keeps only what is particular to it and links here for the rest, citing rules by id (`T3.2`, `R3.1`). A rule is stated in one of the two places, never both.
- A standard's file name says what it governs and is never a name a host or tool reads as something else, such as `README.md` in any letter case.
- Linking a standard does not make a skill `repo-lib`: that marker is for imports only (below).

The rest of this file is about modules.

- A module lands here only when two or more skills need the same code. Code one skill uses stays in that skill's `scripts/`.
- A skill that imports from here declares it in its SKILL.md frontmatter: `metadata.ships: repo-lib`, and a `compatibility` line naming the module. The marker matches the imports, and an importer never redefines a name the module exports.
- A skill finds this folder from its own real path (`Path(__file__).resolve().parents[3] / "lib"`) and exits with a message naming the missing module when it is absent.
- A module never takes a stdlib or third-party module's name: importers put `lib/` first on `sys.path`, so it would shadow that module.
- Modules are stdlib only and run on the python3 that stock macOS ships (3.9). A `str | None` annotation needs `from __future__ import annotations`, a 3.10+ keyword such as `Path.write_text(newline=...)` is out, and a 3.11 module such as `tomllib` is imported inside a `try` that degrades.
- Each module has its tests in `tests/`, run with `python3 -m unittest discover -s lib/tests`. The importing skills' suites cover how they use it.
