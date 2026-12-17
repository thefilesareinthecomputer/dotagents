#!/usr/bin/env python3
"""probe - run a battery's search queries through kg against a real corpus and print what it found.

For each task with a key, kg's search runs once with the task's oracle words; the probe prints, per
key item, its rank among its own repo's results (or `-` when it is not in the top N), and the
seconds the search took. It stops itself at a deadline, so a slow index never hangs a session.

Usage: probe.py BATTERY --corpus DIR [--top N] [--floor ITEMS | --floor-pct PCT]
                [--max-search-seconds S] [--max-build-seconds S] [--deadline S]

Exit codes: 0 every bar named was met; 1 a bar was missed or the deadline passed (the reason is
printed); 2 usage, or a battery or corpus that cannot be read.
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import kg  # noqa: E402


def search(root: Path, words: list[str], top: int) -> tuple[list[dict], float]:
    t0 = time.perf_counter()   # a search's whole cost: the walk, the refresh and the query
    config = kg.load_config(root) or {"repos": kg.repos_in(root)}
    corpus = kg.Corpus(root, config, None)
    a = argparse.Namespace(words=words, limit=top)
    results = kg.cmd_search(corpus, a)
    return results, time.perf_counter() - t0


def rank_in_repo(results: list[dict], item: str) -> int | None:
    """The item's place among the results from its own repo (1 is first), or None."""
    repo = item.split("/")[0]
    mine = [r["path"] for r in results if r["path"].startswith(repo + "/") or not r.get("repo")]
    return mine.index(item) + 1 if item in mine else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="probe.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("battery", type=Path)
    ap.add_argument("--corpus", type=Path, required=True, help="the corpus folder the battery's keys name")
    ap.add_argument("--top", type=int, default=5, help="results per repo an item must be within (default 5)")
    ap.add_argument("--floor", type=int, help="exit 1 unless at least this many key items are found")
    ap.add_argument("--floor-pct", type=float, help="exit 1 unless at least this percent of key items are found")
    ap.add_argument("--max-search-seconds", type=float, help="exit 1 if a warm search takes longer")
    ap.add_argument("--max-build-seconds", type=float, help="exit 1 if the first refresh takes longer")
    ap.add_argument("--deadline", type=int, default=120, help="stop and exit 1 after this many seconds (default 120)")
    a = ap.parse_args(argv)
    try:
        tasks = [t for t in json.loads(a.battery.read_text())["tasks"] if t["key"].get("items")]
    except (OSError, ValueError, KeyError) as exc:
        print(f"probe: cannot read {a.battery} ({exc}); name a battery.json with tasks", file=sys.stderr)
        return 2
    if not a.corpus.is_dir():
        print(f"probe: --corpus {a.corpus} is not a folder", file=sys.stderr)
        return 2

    def out_of_time(*_):
        print(f"probe: stopped at the {a.deadline}s deadline; the index or the searches are too slow",
              file=sys.stderr)
        sys.exit(1)
    signal.signal(signal.SIGALRM, out_of_time)
    signal.alarm(a.deadline)
    root = a.corpus.resolve()
    config = kg.load_config(root) or {"repos": kg.repos_in(root)}
    t0 = time.perf_counter()
    kg.open_index(kg.Corpus(root, config, None)).close()
    build = time.perf_counter() - t0
    print(f"refresh {build:.1f}s")
    found = total = 0
    slowest = 0.0
    for t in tasks:
        results, secs = search(root, t["oracle"]["tool"][1:], a.top)
        slowest = max(slowest, secs)
        ranks = {i: rank_in_repo(results, i) for i in t["key"]["items"]}
        found += sum(r is not None for r in ranks.values())
        total += len(ranks)
        shown = "  ".join(f"{i.split('/')[0]}:{Path(i).name}={r or '-'}" for i, r in ranks.items())
        print(f"{t['id']:<34} {secs:5.2f}s  {shown}")
    pct = 100 * found / total if total else 0
    print(f"found {found} of {total} key items ({pct:.0f}%) within each repo's top {a.top}; "
          f"slowest search {slowest:.2f}s; refresh {build:.1f}s")
    missed = []
    if a.floor is not None and found < a.floor:
        missed.append(f"found {found}, floor {a.floor}")
    if a.floor_pct is not None and pct < a.floor_pct:
        missed.append(f"found {pct:.0f}%, floor {a.floor_pct:.0f}%")
    if a.max_search_seconds is not None and slowest > a.max_search_seconds:
        missed.append(f"slowest search {slowest:.2f}s, limit {a.max_search_seconds}s")
    if a.max_build_seconds is not None and build > a.max_build_seconds:
        missed.append(f"refresh {build:.1f}s, limit {a.max_build_seconds}s")
    for m in missed:
        print(f"probe: missed: {m}", file=sys.stderr)
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
