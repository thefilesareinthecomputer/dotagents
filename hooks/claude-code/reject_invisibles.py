#!/usr/bin/env python3
"""PreToolUse hook: reject invisible / non-standard characters in NEW content.

Checks only what the model is writing (Write content, Edit new_string,
MultiEdit edits[].new_string, NotebookEdit new_source). old_string is exempt
by design: matching existing file bytes requires reproducing whatever is
already there.

Allowed whitespace: space, tab, LF, CR. Everything else that renders as
nothing or as a look-alike space is rejected: NBSP, soft hyphen, zero-widths,
bidi controls, BOM, word joiners, line/paragraph separators, exotic Unicode
spaces, variation selectors, interlinear annotation marks, private use.

Exit 2 blocks the tool call and feeds stderr back to the model.

The codepoint table is the sanitize skill's (skills/sanitize/scripts/detect.py, the one
rule source), found beside this hook's folder; no environment variable moves it.
This hook blocks every row of it, a BOM at offset 0 included. When the table cannot
load, or the input is unreadable, the write is refused through _fail.block, which names the hook.
"""
import importlib.util
import json
import sys
from pathlib import Path


def load_detect():
    """The engine by exact file path: a missing folder must not import some other
    module that happens to be named `detect`."""
    path = Path(__file__).resolve().parent.parent / "skills" / "sanitize" / "scripts" / "detect.py"
    if not path.is_file():
        raise FileNotFoundError("detect.py")
    spec = importlib.util.spec_from_file_location("detect", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["detect"] = module
    spec.loader.exec_module(module)
    return module


def bad_chars(text, detect):
    hits = {}
    for i, _rule in detect.hidden_chars(text, skip_leading_bom=False):
        hits.setdefault(f'U+{ord(text[i]):04X}', []).append(i)
    return hits


def main():
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict):
        raise ValueError("stdin is not a JSON object")
    ti = payload.get('tool_input', {}) or {}
    tool = payload.get('tool_name', '')
    if tool == 'Write':
        text = ti.get('content', '')
    elif tool == 'Edit':
        text = ti.get('new_string', '')
    elif tool == 'NotebookEdit':
        text = ti.get('new_source', '')
    elif tool == 'MultiEdit':
        edits = ti.get('edits', [])
        text = '\n'.join(e.get('new_string', '') for e in edits
                         if isinstance(e, dict)) if isinstance(edits, list) else ''
    else:
        return 0
    if not isinstance(text, str):
        raise ValueError(f"the new text of a {tool} call is not a string")
    detect = load_detect()      # a missing or broken codepoint table raises: the guard reports it
    hits = bad_chars(text, detect)
    if not hits:
        return 0
    detail = '; '.join(
        f'{cp} at offset(s) {", ".join(map(str, pos[:5]))}'
        f'{" ..." if len(pos) > 5 else ""}'
        for cp, pos in sorted(hits.items()))
    print(f'invisible/non-standard characters rejected in new content: '
          f'{detail}. Replace each with a plain space or remove it; '
          f'old_string matching is exempt, new content is not.',
          file=sys.stderr)
    return 2


def fail_helper():
    """The shared failure helper, loaded from this folder; a hook that cannot load it still refuses."""
    try:
        spec = importlib.util.spec_from_file_location("_fail", Path(__file__).with_name("_fail.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as exc:
        print(f"blocked: reject_invisibles.py could not load _fail.py ({type(exc).__name__}), so it "
              "refuses this call rather than let it through unchecked. Next step: restore _fail.py beside "
              "the hook, or the user switches the hook off in the harness's hook settings until it is fixed.",
              file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:                                  # an error of its own refuses the write
        fail_helper().block("reject_invisibles.py", exc)
