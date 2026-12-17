"""The seeded status lines show the limits a session is under, in one order: session, weekly, then
the spend limit a gateway sets (monthly in the usual enterprise case), which appears only when the
input carries one.

Run: python3 -m unittest tests/test_statusline.py
"""
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = [ROOT / ".claude" / "sources" / "statusline.sh", ROOT / ".antigravity" / "sources" / "statusline.sh"]
ANSI = re.compile(r"\x1b\[[0-9;]*m")
BASE = {"model": {"display_name": "M"}, "context_window": {"used_percentage": 10}}


def line2(script: Path, payload: dict) -> str:
    r = subprocess.run(["bash", str(script)], input=json.dumps(payload), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return ANSI.sub("", r.stdout).splitlines()[1]


def limits(**spend) -> dict:
    rl = {"five_hour": {"used_percentage": 23.5}, "seven_day": {"used_percentage": 41.2}}
    if spend:
        rl["spend_limit"] = spend
    return {**BASE, "rate_limits": rl}


class SpendLimitSegment(unittest.TestCase):
    def test_a_monthly_limit_follows_session_and_weekly(self):
        for script in SCRIPTS:
            with self.subTest(script=script.parent.parent.name):
                out = line2(script, limits(used_percentage=62.8, resets_at=1740787200, period="monthly"))
                self.assertTrue(out.endswith("· session 24% · weekly 41% · monthly 63%"), out)

    def test_no_spend_limit_means_no_third_segment(self):
        for script in SCRIPTS:
            with self.subTest(script=script.parent.parent.name):
                self.assertTrue(line2(script, limits()).endswith("· session 24% · weekly 41%"))
                self.assertTrue(line2(script, BASE).endswith("· session -- · weekly --"))

    def test_the_label_is_the_period_and_never_a_second_weekly(self):
        script = SCRIPTS[0]
        self.assertTrue(line2(script, limits(used_percentage=5, period="daily")).endswith("· daily 5%"))
        self.assertTrue(line2(script, limits(used_percentage=104.2, period="weekly")).endswith("· spend 104%"))
        self.assertTrue(line2(script, limits(used_percentage=7)).endswith("· spend 7%"))        # period arrives later
        self.assertTrue(line2(script, limits(used_percentage=7, period="x; rm")).endswith("· spend 7%"))

    def test_a_value_that_is_not_a_percentage_shows_a_question_mark(self):
        for script in SCRIPTS:
            for bad in ("5abc", "nan", 1e300, {"a": 1}, "\u001b]0;x\u0007"):
                with self.subTest(script=script.parent.parent.name, value=bad):
                    self.assertTrue(line2(script, limits(used_percentage=bad, period="monthly")).endswith("· monthly ?"))


if __name__ == "__main__":
    unittest.main()
