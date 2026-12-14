# ADR 0002: code-kg keeps static symbol edges always and observed calls only on request

Status: Superseded on 2026-12-14 by the small `kg` baseline (docs/SPEC.md, "`kg` skill"); the engines this record describes are in `skills-archive/kg-archived-2026-12-14/`. Was: Accepted

Decision owner: user

Contributors: .agents

## Context

code-kg indexes every function, class and method as a symbol, and its `edges` table relates files to files.
Answering "what calls this symbol" or "what does this class extend" needs edges between symbols.
Reading source finds every call that is written down and none that are made through `getattr`, registries or overridden methods.
Running the code finds what happened on one run and nothing about code that run never reached.

## Options considered

1. **Static edges only.** Always available and offline, but blind to dynamic dispatch.
2. **Observed edges only.** A tracer over a test run records real calls, but a run that executed little code proves little.
3. **Static edges always, observed edges on request.** Each answer can then say which kind of evidence it rests on.
4. **A tree-sitter parser for the non-Python languages.** It adds a dependency, and the skill is stdlib only.

## Decision

Option 3, with stdlib readers.

- Static edges live in their own table, `symbol_edges`, keyed by symbol id, with `<file>::<module>` as the source for a file's top-level code.
  The file-to-file `edges` table is unchanged.
- Python is read with `ast`.
  Bash, SQL, JavaScript, TypeScript, HTML, CSS and the infrastructure formats go through stdlib scanners.
  No language uses tree-sitter.
- Every row carries a status: `resolved`, `weak`, `ambiguous`, `external` or `unresolved`.
  Only a resolved row has a target.
  A weak or ambiguous row lists candidate symbols and is never promoted to a guess.
- Rows read from source are labeled `extracted`.
  Rows a query derives, such as `flow` chaining a callee's parameters through a call site or `--include-inferred` joining recorded relations, are labeled `inferred`.
- Observed edges are opt-in.
  `coverage <repo> run --yes --calls` runs the repo's own tests with a stdlib tracer installed as `sitecustomize.py` on `PYTHONPATH`, from a temp folder outside the repo, and prints the command it will run.
  Without `--yes` it refuses and says why.
  The tracer cannot share `sys.settrace` with coverage.py, so a `python3 -m coverage run` wrapper is dropped for a traced run.
- Observed rows are keyed by run and kept apart from the static rows, in `observed_calls`, `observed_entries` and `observed_lines`.
  `observed <symbol>` gives each static edge one of four states: observed, `caller_never_ran`, `line_never_ran` or `line_ran_not_called`.
  The result is marked `STALE` when the tree changed since the run.

## Consequences

- Observed runs add evidence of use and never remove it.
  Only `line_ran_not_called` counts against a static edge, and only for that run's inputs.
- `dead --symbols` reports "no resolved use", not "dead", and moves a symbol the run entered into an `observed_live` group.
- Running the tracer executes repo code, so it sits behind the same consent gate as `coverage run`.
  A repo that is untrusted or heavy runs its tests in a container and folds the result in with `coverage ingest`.
- Calls through `getattr`, registries and overrides reached by dispatch stay invisible to the static layer.
  `observed --gap` lists the observed calls the static graph missed.
- A new language needs a scanner of its own, written to stay linear-time on hostile files.
