"""Check the offline benchmark contract without invoking a model or a reference repo."""
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import doc_tasks
import loop


class DocQuestions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "demo"
        self.root.mkdir()
        for name in ("first.py", "second.py"):
            (self.root / name).write_text("def dispatch(): pass\n")

    def test_one_source_stays_in_one_split(self):
        (self.root / "guide.md").write_text("\n\n".join(
            f"How to dispatch the next delivery from queue {i} [implementation](first.py)"
            for i in range(25)))
        tasks = doc_tasks.tasks_for(self.root, 8)
        self.assertEqual(len(tasks), 25)
        self.assertEqual(len({t["split"] for t in tasks}), 1)
        self.assertEqual(tasks, doc_tasks.tasks_for(self.root, 8))

    def test_conflicting_answers_are_reported_and_never_scored(self):
        for name in ("first", "second"):
            (self.root / (name + ".md")).write_text(
                f"How to dispatch the next delivery from this queue [implementation]({name}.py)")
        excluded = []
        self.assertEqual(doc_tasks.tasks_for(self.root, 8, excluded), [])
        self.assertEqual({t["key"]["items"][0] for t in excluded}, {"first.py", "second.py"})

    def test_filter_is_used_by_the_loop(self):
        from unittest.mock import patch
        (self.root / "guide.md").write_text("# Dispatch\n")
        task = dict(id="case", question="dispatch", key={"items": ["first.py"]})
        with patch.dict("os.environ", KG_STATE=str(self.root.parent / "state")):
            def score(kind):
                return loop.score_repo(str(self.root.parent), self.root.name, [task], time.time() + 30,
                                       kind=kind)["case"]
            self.assertIn("guide.md", score(None)["top"])
            filtered = score("code")
            self.assertNotIn("guide.md", filtered["top"])
            self.assertIn("first.py", filtered["top"])


if __name__ == "__main__":
    unittest.main()
