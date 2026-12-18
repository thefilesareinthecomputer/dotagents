#!/usr/bin/env python3
"""loop - one round of kg's improvement loop: search every question, sort every miss, compare with the last round.

Each task (from doc_tasks.py or commit_tasks.py) is searched in its own repo, read in place; the index
lives under KG_STATE, never in the repo. Repos run in parallel, one index per worker. Each key file's
true rank is recorded to depth 200, and every question that misses the top 5 is sorted into one bucket:

  not-indexed   the key is not a file kg indexes (a question-set problem)
  suspect       the question comes from a changelog-like doc or is under 8 words
  absent        the key is not in kg's first 200 results
  docs-crowded  ranked 6 to 200 while markdown holds most of the top 5
  rank-11-200   ranked 11 to 200
  rank-6-10     ranked 6 to 10

With --against, the round is compared with a saved one task by task: a task wins when its score rose
(reciprocal rank within 10 for one key, recall@10 for several), loses when it fell; a two-sided sign
test, MRR@10 and recall@10 both ways, and repos up and down are printed. --require-gain exits 1 unless
the round won more tasks than it lost and more repos went up than down.

A round that may outlast the screen staying on runs under `caffeinate -i` (macOS), or a sleep ends it at its deadline.

Usage: KG_STATE=DIR loop.py BATTERY --base DIR [--split tune|holdout|all] [--sample N] [--repos NAME ...]
                            [--save RANKS.json] [--against RANKS.json [--require-gain]] [--misses N]
                            [--workers N] [--deadline SECONDS] [--kind code|markdown]

Exit codes: 0 the round ran (and, with --require-gain, gained); 1 no gain under --require-gain, or the
deadline passed (finished repos are printed and saved); 2 usage, an unreadable or mismatched file,
KG_STATE unset, a repo missing under --base, or a selection with no tasks.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import faulthandler
import hashlib
import json
import math
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import kg  # noqa: E402

DEPTH = 200
SUSPECT_SOURCE = re.compile(r"(?i)(^|/)(changelog|changes|history|release[_-]?notes?|news)[^/]*$")


def clean(text: str) -> str:
    """Text from a third-party repo with its control bytes (terminal escapes) replaced by spaces."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", text)


def bucket(task: dict, rank: int | None, paths: list[str], indexed: set[str]) -> str | None:
    """The stage at which a question that missed the top 5 lost its answer; None for a hit."""
    if rank is not None and rank <= 5:
        return None
    if not any(i in indexed for i in task["key"]["items"]):
        return "not-indexed"
    if SUSPECT_SOURCE.search(task.get("source", "")) or len(task["question"].split()) < 8:
        return "suspect"
    if rank is None:
        return "absent"
    if sum(p.lower().endswith((".md", ".markdown")) for p in paths[:5]) >= 3:
        return "docs-crowded"
    return "rank-6-10" if rank <= 10 else "rank-11-200"


def impact_task(db, corpus, indexed: set, t: dict) -> dict | None:
    """One held-out commit: kg gets one changed file, the others are hidden, history stops before the
    commit. Recall@10 of the hidden files per source, combined, and for searching the message alone."""
    items = sorted(t["key"]["items"])
    at = db.execute("SELECT n, ts FROM commits WHERE sha = ?", (t["commit"],)).fetchone()
    if len(items) < 2 or at is None:
        return None
    seed, hidden = items[0], set(items[1:])
    nb = kg.neighbors(db, seed, indexed, tuple(at))

    def recall(ranked: list[str]) -> float:
        return len(hidden & set(ranked[:10])) / len(hidden)
    by_source = {how: sorted(w, key=lambda f: -w[f]) for how, w in nb.items()}
    combined: dict[str, float] = {}
    for how, w in nb.items():   # each source scaled to its own best, history first, then imports, then names
        top = max(w.values(), default=1.0) or 1.0
        for f, x in w.items():
            combined[f] = combined.get(f, 0.0) + {"history": 1.0, "import": 0.7, "name": 0.5}[how] * x / top
    merged = sorted(combined, key=lambda f: -combined[f])
    found = kg.cmd_search(corpus, argparse.Namespace(words=[t["question"]], limit=11), {"db": db})
    search = [r["path"] for r in found if r["path"] != seed][:10]
    return {"rank": None, "recall": recall(merged), "bucket": None, "top": merged[:3],
            "sources": {**{how: recall(r) for how, r in by_source.items()}, "search": recall(search)}}


def score_repo(base: str, repo: str, tasks: list[dict], deadline: float, mode: str = "search", kind: str | None = None) -> dict:
    """Search one repo's tasks with one walk and one index refresh; runs in a worker."""
    root = (Path(base) / repo).resolve()
    t0 = time.time()   # wall clock, as the deadline is: a laptop that sleeps shows up as time, not a mystery
    # The searches run here, so the watchdog does too: a query stuck in SQLite never returns to Python,
    # and this thread ends the worker a minute past the deadline whatever it is doing.
    faulthandler.dump_traceback_later(max(deadline - time.time(), 1) + 60, exit=True)
    corpus = kg.Corpus(root, kg.load_config(root) or {"repos": kg.repos_in(root)}, None)
    indexed = set(corpus.files)
    ctx = {"db": kg.open_index(corpus)}
    if mode == "impact" and not kg.refresh_history(ctx["db"], root):
        ctx["db"].close()
        return {"_seconds": time.time() - t0, "_skipped": len(tasks)}
    out, last, slowest = {}, time.perf_counter(), 0.0
    try:
        for n, t in enumerate(tasks, 1):
            if time.time() > deadline:
                out["_timed_out"] = True
                break
            s0 = time.perf_counter()
            if mode == "impact":
                rec = impact_task(ctx["db"], corpus, indexed, t)
                if rec is None:   # one file only, or older than the history kept: counted, never silent
                    out["_skipped"] = out.get("_skipped", 0) + 1
                else:
                    out[t["id"]] = rec
                continue
            results = kg.cmd_search(corpus, argparse.Namespace(words=[t["question"]], limit=DEPTH + 1, kind=kind), ctx)
            slowest = max(slowest, time.perf_counter() - s0)
            paths = [r["path"] for r in results if r["path"] != t.get("source")][:DEPTH]
            items = t["key"]["items"]
            places = [paths.index(i) + 1 for i in items if i in paths]
            rank = min(places) if places else None
            out[t["id"]] = {"rank": rank, "recall": sum(p <= 10 for p in places) / len(items),
                            "bucket": bucket(t, rank, paths, indexed), "top": paths[:3]}
            if time.perf_counter() - last >= 10:   # never ten seconds of silence
                print(f"  ... {repo}: {n}/{len(tasks)} tasks, slowest search {slowest:.1f}s", file=sys.stderr, flush=True)
                last = time.perf_counter()
    finally:
        ctx["db"].close()
    faulthandler.cancel_dump_traceback_later()
    out["_seconds"] = time.time() - t0
    return out


def score(task: dict, rec: dict) -> float:
    """The per-task score paired comparison uses: reciprocal rank within 10, or recall@10 for several keys."""
    if len(task["key"]["items"]) > 1:
        return rec["recall"]
    return 1 / rec["rank"] if rec["rank"] and rec["rank"] <= 10 else 0.0


def sign_test(wins: int, losses: int) -> float:
    """Two-sided p of a split at least this uneven, ties dropped."""
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(0, min(wins, losses) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def compare(tasks: dict, now: dict, before: dict) -> tuple[int, int, int, int]:
    """Print the paired comparison; returns wins, losses, repos up, repos down."""
    wins = losses = 0
    per_repo: dict[str, float] = {}
    flips = []
    for tid, rec in now.items():
        if tid not in before:   # scored now, skipped then (impact): not a pair
            continue
        t = tasks[tid]
        old = before[tid]
        old_rec = old if isinstance(old, dict) else {"rank": old, "recall": 1.0 if old and old <= 10 else 0.0}
        d = score(t, rec) - score(t, old_rec)
        if d > 1e-9:
            wins += 1
            flips.append(("+", tid))
        elif d < -1e-9:
            losses += 1
            flips.append(("-", tid))
        per_repo[t["repo"]] = per_repo.get(t["repo"], 0.0) + d
    up = sum(1 for v in per_repo.values() if v > 1e-9)
    down = sum(1 for v in per_repo.values() if v < -1e-9)
    mrr = lambda recs: sum(score(tasks[k], v) for k, v in recs.items()) / max(len(recs), 1)   # noqa: E731
    old_recs = {k: (v if isinstance(v, dict) else {"rank": v, "recall": 1.0 if v and v <= 10 else 0.0})
                for k, v in before.items() if k in now}
    print(f"AGAINST: won {wins}, lost {losses}, unchanged {len(now) - wins - losses}; sign test p={sign_test(wins, losses):.3f}; "
          f"score {mrr(old_recs):.4f} -> {mrr(now):.4f}; repos up {up}, down {down}")
    for sign, tid in flips[:6]:
        print(f"   {sign} {clean(tid)}  {clean(tasks[tid]['question'][:90])}")
    return wins, losses, up, down


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="loop.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("battery", type=Path)
    ap.add_argument("--base", type=Path, required=True, help="the folder holding the repos")
    ap.add_argument("--split", choices=("tune", "holdout", "all"), default="tune")
    ap.add_argument("--sample", type=int, help="at most this many tasks per repo, the same ones every round")
    ap.add_argument("--repos", nargs="*", help="only these repos")
    ap.add_argument("--save", type=Path, help="write each task's rank, recall and bucket here")
    ap.add_argument("--against", type=Path, help="a saved round to compare with, task by task")
    ap.add_argument("--require-gain", action="store_true", help="exit 1 unless the round beats --against")
    ap.add_argument("--misses", type=int, default=0, help="print this many misses from each of the largest buckets")
    ap.add_argument("--kind", choices=("code", "markdown"), help="restrict search results by extension")
    ap.add_argument("--mode", choices=("search", "impact"), default="search",
                    help="impact: one file of a multi-file commit given, the others predicted from earlier history")
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1), help="repos scored at once")
    ap.add_argument("--deadline", type=int, default=600, help="seconds before the round stops itself")
    a = ap.parse_args(argv)
    if a.kind and a.mode != "search":
        ap.error("--kind applies only to search, omit it for impact")
    if not os.environ.get("KG_STATE"):
        print("loop: set KG_STATE to a folder outside the repos, so no index is written into them", file=sys.stderr)
        return 2
    if a.require_gain and not a.against:
        print("loop: --require-gain needs --against, the saved round to beat", file=sys.stderr)
        return 2
    if a.sample is not None and a.sample < 1:
        print("loop: --sample must be at least 1", file=sys.stderr)
        return 2
    try:
        raw = a.battery.read_bytes()
        tasks = json.loads(raw)["tasks"]
    except (OSError, ValueError, KeyError) as exc:
        print(f"loop: cannot read {a.battery} ({exc})", file=sys.stderr)
        return 2
    battery_hash = hashlib.sha256(raw).hexdigest()[:16]
    tasks = [t for t in tasks if (a.split == "all" or t["split"] == a.split) and (not a.repos or t["repo"] in a.repos)]
    if a.sample:   # a fixed sample per repo (by task id), so two rounds score the same tasks
        keep: dict[str, list] = {}
        for t in sorted(tasks, key=lambda t: hashlib.sha1(t["id"].encode()).hexdigest()):
            if len(keep.setdefault(t["repo"], [])) < a.sample:
                keep[t["repo"]].append(t)
        tasks = [t for ts in keep.values() for t in ts]
    if not tasks:
        print(f"loop: no task in {a.battery} matches --split {a.split}{' and --repos' if a.repos else ''}", file=sys.stderr)
        return 2
    by_repo: dict[str, list] = {}
    for t in tasks:
        by_repo.setdefault(t["repo"], []).append(t)
    outside = [r for r in by_repo if not (a.base / r).resolve().is_relative_to(a.base.resolve()) or r in ("", ".")]
    if outside:
        print(f"loop: the battery names repo {clean(outside[0])!r}, which is not a folder inside --base; "
              "a battery names repos by folder name only", file=sys.stderr)
        return 2
    missing = [r for r in by_repo if not (a.base / r).is_dir()]
    if missing:
        print(f"loop: {missing[0]} is not under {a.base}", file=sys.stderr)
        return 2
    before = None
    if a.against:
        try:
            saved = json.loads(a.against.read_text())
        except (OSError, ValueError) as exc:
            print(f"loop: cannot read --against {a.against} ({exc})", file=sys.stderr)
            return 2
        if saved.get("battery") and saved["battery"] != battery_hash:
            print(f"loop: {a.against} was scored on a different battery ({saved['battery']} vs {battery_hash}); "
                  "compare rounds of the same battery, or score a new baseline", file=sys.stderr)
            return 2
        before = saved.get("results") or {   # an older save: ranks and recall in two tables
            k: {"rank": v, "recall": saved.get("recall", {}).get(k, 1.0 if v and v <= 10 else 0.0)}
            for k, v in (saved.get("ranks") or {}).items()}
        chosen = {t["id"] for t in tasks}   # an impact round saves only the commits it could score: a subset
        if (set(before) != chosen) if a.mode == "search" else not set(before) <= chosen:
            print(f"loop: {a.against} holds different tasks than this selection; use the same --split, --sample "
                  "and --repos as the baseline", file=sys.stderr)
            return 2
    # A query stuck inside SQLite never returns to Python: this watchdog ends the process whatever it
    # is doing, a minute past the deadline; each finished repo is printed as it lands.
    faulthandler.dump_traceback_later(a.deadline + 60, exit=True)
    deadline = time.time() + a.deadline
    results: dict[str, dict] = {}
    timed_out = False
    skipped = 0
    t0 = time.time()
    print(f"loop: {len(tasks)} task(s) in {len(by_repo)} repo(s), {a.workers} at once", file=sys.stderr, flush=True)
    with concurrent.futures.ProcessPoolExecutor(max_workers=a.workers) as pool:
        futures = {pool.submit(score_repo, str(a.base), repo, mine, deadline, a.mode, a.kind): repo
                   for repo, mine in by_repo.items()}
        for fut in concurrent.futures.as_completed(futures):
            repo, out = futures[fut], fut.result()
            timed_out |= out.pop("_timed_out", False)
            secs = out.pop("_seconds")
            skips = out.pop("_skipped", 0)
            skipped += skips
            if skips:
                print(f"  {repo}: {skips} task(s) skipped (no git history, one changed file, or older than "
                      f"the {kg.HISTORY_COMMITS} commits kg keeps)", file=sys.stderr)
            results.update(out)
            got = [r["rank"] for r in out.values()]
            print(f"{repo:<22} {len(got):4d}  @1 {sum(1 for r in got if r == 1):4d}  @5 {sum(1 for r in got if r and r <= 5):4d}"
                  f"  @10 {sum(1 for r in got if r and r <= 10):4d}   {secs:6.1f}s", flush=True)
    faulthandler.cancel_dump_traceback_later()
    n = len(results)
    if n == 0:
        print(f"loop: no task was scored ({skipped} skipped); nothing to report", file=sys.stderr)
        return 1
    ranks = [r["rank"] for r in results.values()]
    at = {k: sum(1 for r in ranks if r and r <= k) for k in (1, 5, 10)}
    mean_recall = 100 * sum(r["recall"] for r in results.values()) / max(n, 1)
    if a.mode == "search":
        print(f"TOTAL {n} task(s): @1 {at[1]} ({100 * at[1] / max(n, 1):.0f}%)  @5 {at[5]} ({100 * at[5] / max(n, 1):.0f}%)  "
              f"@10 {at[10]} ({100 * at[10] / max(n, 1):.0f}%)  recall@10 {mean_recall:.1f}%  in {time.time() - t0:.0f}s")
    if a.mode == "impact":   # recall@10 of the hidden files, by where the prediction came from
        names = sorted({k for r in results.values() for k in r["sources"]})
        print(f"IMPACT {n} commit(s), {skipped} skipped, in {time.time() - t0:.0f}s, recall@10: combined "
              f"{mean_recall:.1f}%; " + "; ".join(
            f"{k} {100 * sum(r['sources'][k] for r in results.values()) / max(n, 1):.1f}%" for k in names))
    counts: dict[str, list] = {}
    for tid, r in results.items():
        if r["bucket"]:
            counts.setdefault(r["bucket"], []).append(tid)
    by_id = {t["id"]: t for t in tasks}
    print("MISSES: " + ", ".join(f"{b} {len(ids)}" for b, ids in sorted(counts.items(), key=lambda kv: -len(kv[1]))))
    for b, ids in sorted(counts.items(), key=lambda kv: -len(kv[1]))[:2]:
        for tid in ids[:a.misses]:
            t, r = by_id[tid], results[tid]
            print(f"   [{b}] {clean(t['question'][:140])}\n         want {clean(', '.join(t['key']['items'][:3]))} "
                  f"(rank {r['rank'] or '-'})\n         got  {clean(', '.join(r['top']))}")
    if a.save:
        a.save.write_text(json.dumps({"battery": battery_hash, "mode": a.mode, "kind": a.kind,
                                      "split": a.split, "results": results}, indent=0) + "\n", encoding="utf-8")
    if timed_out:
        print(f"loop: stopped at the {a.deadline}s deadline; the totals cover only finished tasks", file=sys.stderr)
        return 1
    if before is not None:
        wins, losses, up, down = compare(by_id, results, before)
        if a.require_gain and not (wins > losses and up > down):
            print("loop: no paired gain over --against: revert the change or try another", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
