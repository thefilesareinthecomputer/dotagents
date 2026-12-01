#!/usr/bin/env python3
"""Fake panel member for the conference test suite, in the agent-review fake-harness shape:
`fake_member.py <harness> <brief-path> <stage-dir> <model> <effort>`, printing one JSON
object {text, usage, model, exit_code, error}.

AGENT_REVIEW_FAKE_RESPONSES is a JSON object keyed by harness: {"stage1": text, "stage2":
"<labels in rank order, e.g. CAB>" | "invalid" | null, "repair": "<labels>" | "null" | null (the
answer to a ranking-block repair brief: a ranking only; "null" returns {"ranking": null}; absent
or null means the repair fails too), "chair": text,
"condense": text (the answer to a condense brief; absent, a short text holding every F-ID in the brief),
"lightning": text (a seat's lightning-round reply), "lightning_chair": text (the round's summary),
"fail": bool, "fail_when": "<text>", "offline": "<the CLI's error>"}. `fail` fails every stage
but leaves the ready check passing, so a test can fail a member mid-run; `fail_when` fails only
the calls whose brief holds that text, such as one topic's question; `offline` fails the ready
check itself.
The stage is read from the brief's first heading. A stage-2 ranking is built from the
labels the brief shows, so the fake never knows who wrote what.
"""

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path


def main():
    harness, brief_path, stage, model, effort = sys.argv[1:6]
    brief_path = Path(brief_path)
    spec = json.loads(os.environ.get("AGENT_REVIEW_FAKE_RESPONSES", "{}")).get(harness, {})
    full = brief_path.read_text(encoding="utf-8")
    # a skipped-interview run puts its note before the task text; the stage is read from the task
    start = re.search(r"(?m)^(# Blind review|# Chair|You are one member)", full) if full.startswith("# Skipped interview") else None
    brief = full[start.start():] if start else full
    # `stage2_delay` makes one reviewer slow, so a test can see what starts before it ends.
    delay = float(spec.get("stage2_delay") or 0) if brief.startswith("# Blind review") else 0.0
    if os.environ.get("AGENT_REVIEW_FAKE_RECORD"):
        files = [p.name for p in Path(stage).iterdir() if p.name != ".git"] if Path(stage).is_dir() else []
        with Path(os.environ["AGENT_REVIEW_FAKE_RECORD"]).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"member": harness, "brief": str(brief_path), "stage": stage, "model": model,
                                 "effort": effort, "cwd": os.getcwd(), "at": time.time(), "delay": delay,
                                 "stage_files": files,
                                 "brief_text": brief if brief.startswith("# Condense") else None,
                                 "full_brief": full}) + "\n")
    if delay:
        time.sleep(delay)
    if brief.startswith("# Ready check"):
        if spec.get("offline"):
            print(json.dumps({"text": None, "usage": None, "model": model, "exit_code": 4, "error": spec["offline"]}))
        else:
            print(json.dumps({"text": "READY", "usage": {"input_tokens": 30, "output_tokens": 1}, "model": model,
                              "exit_code": 0, "error": None}))
        return 0
    if spec.get("fail") or (spec.get("fail_when") and spec["fail_when"] in brief):
        print(json.dumps({"text": None, "usage": None, "model": model, "exit_code": 4, "error": "fake failure"}))
        return 0
    usage = {"input_tokens": 100, "output_tokens": 20}
    if brief.startswith("# Chair"):
        text = spec.get("chair", f"Synthesis by {harness}.")
    elif brief.startswith("# Condense"):
        # "condense": the condensed text; absent, a short text holding every finding ID the brief shows
        text = spec.get("condense")
        if text is None:
            text = "Condensed: " + " ".join(sorted(set(re.findall(r"\bF\d+\b", brief)))) + "."
    elif brief.startswith("# Ranking block"):
        labels = re.search(r"exactly once: ([A-J, ]+)\.", brief).group(1).replace(",", "").split()
        order = spec.get("repair")
        if order is None:
            text = "Still no block, sorry."
        elif order == "null":
            # the review states no complete order, so the repair returns a null ranking
            text = "```json\n" + json.dumps({"ranking": None}) + "\n```"
        else:
            ranking = [c for c in order if c in labels] + [c for c in labels if c not in order]
            # a repair carries the ranking only; judgments are never revised here
            text = "```json\n" + json.dumps({"ranking": ranking}) + "\n```"
    elif brief.startswith("# Blind review"):
        labels = re.findall(r"^## Response ([A-J])$", brief, re.M)
        order = spec.get("stage2")
        if order == "invalid":
            # a usable review with an unusable ranking: the findings must still reach the chair
            text = ("I rank them: B, A.\n\n```json\n" + json.dumps({
                "rationale": {c: f"because {c}" for c in labels},
                "errors_found": {c: f"{c} misreads a.py:1" for c in labels},
                "keep": {c: "none" for c in labels}, "missed_by_all": "none", "disagreements": "none",
                "ranking": ["Z"]}) + "\n```")
        elif order is None:
            text = "No ranking block here."
        else:
            ranking = [c for c in order if c in labels] + [c for c in labels if c not in order]
            # Errors go back keyed by label, as the brief asks; a task skill's own summary
            # block follows the ranking, as the real CLIs do.
            text = (spec.get("stage2_prefix", "") + "Review paragraphs.\n\n```json\n"
                    + json.dumps({"ranking": ranking, "rationale": {c: f"because {c}" for c in labels},
                                  "errors_found": {c: f"{c} misreads a.py:1" for c in labels},
                                  "intent_gaps": {c: "none" for c in labels}, "disagreements": "none",
                                  "keep": {c: "none" for c in labels}, "missed_by_all": "none"}) + "\n```\n\n"
                    "```json\n{\"summary\": \"ranked\", \"files_changed\": [], \"notes\": \"\", \"blocked_on\": \"\"}\n```")
    elif brief.startswith("# Lightning round"):
        # "lightning": the whole reply; absent, prose and a block naming one item every seat shares
        # (spelled two ways) and one of its own; no seat name, so a leak in a brief is the script's
        text = spec.get("lightning")
        if text is None:
            spelling = "Property-based testing" if len(harness) % 2 else "property based Testing"
            own = "Idea " + hashlib.sha256(harness.encode()).hexdigest()[:6]
            text = ("## Outside the scope\n\nLook into property testing.\n\n## Second thoughts\n\nNo change.\n\n```json\n"
                    + json.dumps({"look_up": [{"item": spelling, "kind": "method", "why": "finds edge cases"},
                                              {"item": own, "kind": "tool", "why": "only this seat | piped"}],
                                  "mind_changed": "partly", "mind_change": "moved a little"}) + "\n```")
    elif brief.startswith("# Lightning chair"):
        # "lightning_chair": the summary; absent, one that names every seat label the brief shows
        labels = re.findall(r"^## Reply from (S\d+)", brief, re.M)
        text = spec.get("lightning_chair", "## Look-up list\n\nFrom " + ", ".join(labels) + ".\n\n## Second thoughts\n\nNone.")
    else:
        text = spec.get("stage1", f"Answer from {harness}: the files say so.")
    out = {"text": text, "usage": usage, "model": model, "exit_code": 0, "error": None}
    if "input_end_confirmed" in spec:
        # the fake path builds no prompt and so has no nonce; this stands in for the flag a real runner sets
        out["input_end_confirmed"] = spec["input_end_confirmed"]
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
