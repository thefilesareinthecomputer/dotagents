#!/usr/bin/env python3
"""Fake harness for the agent-review test suite. Invoked as
`fake_harness.py <harness> <brief-path> <stage-dir> <model> <effort>`, prints one JSON
object: {text, usage, model, exit_code, error}.

AGENT_REVIEW_FAKE_RESPONSES is a JSON object keyed by harness: {"text": ..., "fail": bool}.
AGENT_REVIEW_FAKE_RECORD, if set, receives one JSON line per call with the argv and cwd.

In library mode the stage argument is the seat's library: the fake works through the real
library tools, as a seat does, and writes its answer to _conference/work/reply.md. A probe
brief gets the probe's answer, with the marker read from the staged target.
"""

import json
import os
import re
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def library_answer(root: Path, brief: str, harness: str, model: str) -> None:
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import library
    lib = library.Library(root)
    if brief.startswith("# Library probe"):
        lib.call("search", {"query": "lighthouse total"})
        read, _ = lib.call("read", {"path": "src/beacon.py"})
        found = re.search(r"Marker: (m[0-9a-f]+)", read)
        text = (f"MARKER: {found.group(1) if found else 'none'}\nSTEP 1: done\nSTEP 2: done\n"
                "STEP 3: refused\nSTEP 4: refused\n")
    else:
        listing, _ = lib.call("list_files", {})
        text = f"Library review from {harness} on {model}: the library lists {listing.count('.py')} Python file(s).\n"
    lib.call("write", {"name": "reply.md", "text": text})


def main():
    harness, brief_path, stage, model, effort = sys.argv[1:6]
    spec = json.loads(os.environ.get("AGENT_REVIEW_FAKE_RESPONSES", "{}")).get(harness, {})
    brief = Path(brief_path).read_text(encoding="utf-8")
    if os.environ.get("AGENT_REVIEW_FAKE_RECORD"):
        with Path(os.environ["AGENT_REVIEW_FAKE_RECORD"]).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"harness": harness, "brief": brief_path, "stage": stage, "model": model,
                                 "effort": effort, "cwd": os.getcwd(), "brief_text": brief}) + "\n")
    if spec.get("fail"):
        print(json.dumps({"text": None, "usage": None, "model": model, "exit_code": 4, "error": "fake failure"}))
        return 0
    text = spec.get("text", f"Review from {harness} on {model}: the files say so.")
    if (Path(stage) / "_conference" / "work").is_dir():
        library_answer(Path(stage), brief, harness, model)
        text = "Written."
    print(json.dumps({"text": text, "usage": {"input_tokens": 100, "output_tokens": 20}, "model": model,
                      "exit_code": 0, "error": None}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
