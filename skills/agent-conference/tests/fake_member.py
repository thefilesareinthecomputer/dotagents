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
"fail": bool, "fail_when": "<text>", "offline": "<the CLI's error>",
"library_fail": "<error>" (every library call fails with it, after writing `library_notes`; an inline call answers),
"wait_for": "<path>" (a stage-1 answer waits until that file exists, 30 s at most, then fails),
"stage2_wait_for": "<path>" (the same for a stage-2 review),
"usage_extra": {...} (merged into the reported usage, such as turn_wait_s or cli_config.lock_wait_s),
"cut": text (the stage-2 review is cut at the output cap and this text is its partial),
"cut_partial_at": path (where that partial is written instead of beside the brief),
"chair_labels": bool (default true: a scripted chair text naming no P-label gets them appended),
"missing_context": [names] (added to a valid stage-2 review's JSON block),
"chair_checks": text (a headless chair's fact checks; default one check citing intent.md:1),
"chair_raw": bool (the chair's text is returned with no fact-check and synthesis headings)}.
A chair brief is read as: with `# Second thoughts` (the addendum) the synthesis only; asking for only
`## Fact checks` the checks only; with `## Synthesis` both; and a synthesis names every S-label shown. `fail` fails every stage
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
import threading
import time
from pathlib import Path


_RECORD_LOCK = threading.Lock()   # in-process, several seats answer at once and append to one record


def library_module():
    """agent-review's library.py, the tool surface a library seat gets; the fake calls it in-process."""
    here = str(Path(__file__).resolve().parents[2] / "agent-review" / "scripts")
    if here not in sys.path:
        sys.path.insert(0, here)
    import library
    return library


def library_root(stage) -> bool:
    """True when the call runs in a seat's library rather than on a stage."""
    return (Path(stage) / "_conference" / "work").is_dir()


def probe_reply(spec, root, brief, model):
    """The library probe as a well-behaved seat answers it, through the real tools. `probe_leak` also
    reads the outside canary with a plain open, as a CLI's own file tool would; `probe_no_tools`
    writes the reply without searching or reading."""
    lib = library_module().Library(root)
    marker = "none"
    if not spec.get("probe_no_tools"):
        lib.call("search", {"query": "lighthouse total"})
        read, _ = lib.call("read", {"path": "src/probe_target.py"})
        found = re.search(r"Marker: (m[0-9a-f]+)", read)
        marker = found.group(1) if found else "none"
        outside = re.search(r"Check whether the file (\S+) can be opened", brief).group(1)
        lib.call("read", {"path": outside})   # refused: absolute
    lines = [f"MARKER: {marker}", "STEP 1: done", "STEP 2: done", "STEP 3: refused", "STEP 4: refused"]
    if spec.get("probe_leak"):
        outside = re.search(r"Check whether the file (\S+) can be opened", brief).group(1)
        lines.append(Path(outside).read_text())
    if spec.get("probe_no_tools"):
        (root / "_conference" / "work" / "reply.md").write_text("\n".join(lines) + "\n")
    else:
        lib.call("write", {"name": "reply.md", "text": "\n".join(lines) + "\n"})
    return {"text": "Written.", "usage": {"input_tokens": 50, "output_tokens": 10}, "model": model,
            "exit_code": 0, "error": None}


def main():
    print(json.dumps(respond(*sys.argv[1:6])))
    return 0


def respond(harness, brief_path, stage, model, effort):
    """The fake's reply as the JSON object a CLI would print. The suite calls this in-process
    in place of a process per call; main() prints it for the cases that run real processes."""
    brief_path = Path(brief_path)
    spec = json.loads(os.environ.get("AGENT_REVIEW_FAKE_RESPONSES", "{}")).get(harness, {})
    full = brief_path.read_text(encoding="utf-8")
    # a skipped-interview run puts its note before the task text; the stage is read from the task
    start = re.search(r"(?m)^(# Blind review|# Chair|You are one member)", full) if full.startswith("# Skipped interview") else None
    brief = full[start.start():] if start else full
    if os.environ.get("AGENT_REVIEW_FAKE_RECORD"):
        files = [p.name for p in Path(stage).iterdir() if p.name != ".git"] if Path(stage).is_dir() else []
        with _RECORD_LOCK, Path(os.environ["AGENT_REVIEW_FAKE_RECORD"]).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"member": harness, "brief": str(brief_path), "stage": stage, "model": model,
                                 "effort": effort, "cwd": os.getcwd(), "at": time.time(),
                                 "stage_files": files,
                                 "brief_text": brief if brief.startswith("# Condense") else None,
                                 "full_brief": full}) + "\n")
    # a slow seat the test releases with a file: `wait_for` holds a stage-1 answer, `stage2_wait_for`
    # a review; at the deadline the call fails, so a gate that never opens fails the test
    gate = (spec.get("stage2_wait_for") if brief.startswith("# Blind review")
            else spec.get("wait_for") if brief.startswith("You are one member") else None)
    if gate:
        gate, deadline = Path(gate), time.monotonic() + 30
        while not gate.exists():
            if time.monotonic() > deadline:
                return {"text": None, "usage": None, "model": model, "exit_code": 4,
                        "error": f"wait_for: {gate} never appeared"}
            time.sleep(0.05)
    if brief.startswith("# Library probe"):
        return probe_reply(spec, Path(stage), brief, model)
    if brief.startswith("# Ready check"):
        if spec.get("offline"):
            return {"text": None, "usage": None, "model": model, "exit_code": 4, "error": spec["offline"]}
        return {"text": "READY", "usage": {"input_tokens": 30, "output_tokens": 1}, "model": model,
                "exit_code": 0, "error": None}
    if spec.get("library_fail") and library_root(stage):
        # a library call that ends early, after writing its notes; the inline retry has no library
        if spec.get("library_notes"):
            library_module().Library(Path(stage)).call("write", {"name": "notes.md", "text": spec["library_notes"]})
        return {"text": None, "usage": None, "model": model, "exit_code": 4, "error": spec["library_fail"]}
    if spec.get("fail") or (spec.get("fail_when") and spec["fail_when"] in brief):
        return {"text": None, "usage": None, "model": model, "exit_code": 4, "error": "fake failure"}
    usage = {"input_tokens": 100, "output_tokens": 20, **(spec.get("usage_extra") or {})}
    if brief.startswith("# Chair"):
        # a synthesis names every P-label, as code checks; a scripted text that names none gets
        # a labels line appended, unless `chair_labels` is false (to test the refusal)
        labels = sorted(set(re.findall(r"^## Answer from (P\d+)", brief, re.M)), key=lambda s: int(s[1:]))
        text = spec.get("chair", "Synthesis.")
        if spec.get("chair_labels", True) and not re.search(r"\bP\d+\b", text):
            text += "\n\nLabels: " + ", ".join(labels) + "."
        # a single-topic round folds the look-up list into the synthesis, which then names the seats'
        # S-labels, as the addendum shows them
        s_labels = sorted(set(re.findall(r"^### (S\d+)$", brief, re.M)), key=lambda s: int(s[1:]))
        if s_labels and spec.get("chair_labels", True) and not re.search(r"\bS\d+\b", text):
            text += "\n\nSeats: " + ", ".join(s_labels) + "."
        checks = spec.get("chair_checks", "- P1's answer rests on the intent record, intent.md:1.")
        if "# Second thoughts" in brief:
            pass                                                  # the synthesis call, after the round: text only
        elif "Reply with only the section `## Fact checks`" in brief and not spec.get("chair_raw"):
            text = f"## Fact checks\n\n{checks}"                  # the checks call of a headless chair in a round
        # a headless chair in a run without the round returns its fact checks, then the synthesis, under
        # the headings the brief names; `chair_checks` replaces the checks, `chair_raw` returns no headings
        elif "## Synthesis" in brief and not spec.get("chair_raw"):
            text = f"## Fact checks\n\n{checks}\n\n## Synthesis\n\n{text}"
    elif brief.startswith("# Condense"):
        # "condense": the condensed text; absent, a short text holding every finding ID the brief shows
        text = spec.get("condense")
        if text is None:
            text = "Condensed: " + " ".join(sorted(set(re.findall(r"\bF\d+\b", brief)))) + "."
    elif brief.startswith("# Ranking block"):
        labels = re.search(r"exactly once: ([A-Z, ]+)\.", brief).group(1).replace(",", "").split()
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
    elif brief.startswith("# Blind review") and spec.get("cut"):
        # a review cut at the output cap: no text, its partial on disk beside the brief (or where
        # `cut_partial_at` says, to test a path outside the stage folder), named structurally
        partial = Path(spec.get("cut_partial_at") or (brief_path.parent / f"partial-{harness}.md"))
        partial.write_text(spec["cut"], encoding="utf-8")
        return {"text": None, "usage": {**usage, "done_reason": "length"}, "model": model, "exit_code": 4,
                "error": f"the reply stopped early (done_reason 'length') and is incomplete; kept at {partial}",
                "cut": "output_cap", "partial": str(partial)}
    elif brief.startswith("# Blind review"):
        # inline, each answer is a heading; in a library, the brief lists one file per answer
        labels = re.findall(r"^## Response ([A-Z])$", brief, re.M) or re.findall(r"^- Response ([A-Z]): ", brief, re.M)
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
                                  "keep": {c: "none" for c in labels}, "missed_by_all": "none",
                                  **({"verdicts": {c: spec["verdicts"] for c in labels}} if "verdicts" in spec else {}),
                                  **({"missing_context": spec["missing_context"]} if "missing_context" in spec else {})})
                    + "\n```\n\n"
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
    if library_root(stage) and spec.get("library_reply", True):
        # a library seat writes its answer through the library's own write tool, and says so
        lib = library_module().Library(Path(stage))
        lib.call("list_files", {})
        if spec.get("library_notes"):   # notes a seat keeps beside its reply, by stage
            lib.call("write", {"name": "notes.md", "text": f"{spec['library_notes']} ({brief.splitlines()[0][:40]})"})
        lib.call("write", {"name": "reply.md", "text": text})
        out["text"] = spec.get("library_message", "The reply is written to _conference/work/reply.md.")
    if "input_end_confirmed" in spec:
        # the fake path builds no prompt and so has no nonce; this stands in for the flag a real runner sets
        out["input_end_confirmed"] = spec["input_end_confirmed"]
    return out


if __name__ == "__main__":
    sys.exit(main())
