"""Scaffolder: composes core-kb + flavors, never overwrites, is byte-identical across runs, and writes no graph files."""
from __future__ import annotations

import filecmp
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SCAFFOLD = SKILL / "scripts" / "vault_scaffold.py"
CORE = SKILL / "templates" / "core-kb"
TEMPLATE = SKILL / "templates" / "project-kb"
REPO_VARIANTS = SKILL / "templates" / "repo-kb"
BRD = SKILL / "templates" / "brd.md"
# The vault filename of every seed file for each flavor composition, mapped to its one source copy.
CORE_SEEDS = {p.name: p for p in CORE.iterdir() if not p.name.startswith(".")}
SEEDS = {
    **CORE_SEEDS,
    **{p.name: p for p in TEMPLATE.iterdir() if not p.name.startswith(".")},
    "00-brd.md": BRD,
    "01-north-star.md": TEMPLATE.parent / "north-star.md",
    "notes-pr-reviews.md": TEMPLATE.parent / "pr-review.md",
    "notes-release-notes.md": TEMPLATE.parent / "release-notes.md",
}
REPO_SEEDS = {
    **CORE_SEEDS,
    **{p.name: p for p in REPO_VARIANTS.iterdir() if not p.name.startswith(".")},
    "notes-pr-reviews.md": TEMPLATE.parent / "pr-review.md",
    "notes-release-notes.md": TEMPLATE.parent / "release-notes.md",
}
CORE_COUNT = 12
REPO_COUNT = 14
SEED_COUNT = 19
DELIVERABLES = SKILL / "templates" / "deliverables"
# The deliverables folder's path for every seed file, mapped to its source, and the folders it makes.
DELIVERABLE_SEEDS = {**{p.name: p for p in DELIVERABLES.iterdir() if not p.name.startswith(".")},
                     **{f"templates/{n}": SKILL / "templates" / n for n in ("adr.md", "design-approach.md", "solution-design.md")}}
DELIVERABLE_FOLDERS = ("adrs", "solution-designs")
DELIVERABLE_COUNT = len(DELIVERABLE_SEEDS) + len(DELIVERABLE_FOLDERS)


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCAFFOLD), *args], capture_output=True, text=True)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)


class TestSeed(Base):
    def test_reusable_documents_have_one_source(self) -> None:
        for name in ("north-star", "pr-review", "release-notes", "adr", "design-approach", "solution-design"):
            self.assertTrue((TEMPLATE.parent / f"{name}.md").is_file(), name)
        # Epic/Feature/Story templates live once in sprint-board/references/anatomy.md.
        self.assertFalse((TEMPLATE.parent / "user-story.md").exists())
        self.assertEqual(SEEDS["01-north-star.md"], TEMPLATE.parent / "north-star.md")
        self.assertEqual(SEEDS["notes-pr-reviews.md"], TEMPLATE.parent / "pr-review.md")
        self.assertEqual(SEEDS["notes-release-notes.md"], TEMPLATE.parent / "release-notes.md")
        self.assertEqual(REPO_SEEDS["notes-release-notes.md"], TEMPLATE.parent / "release-notes.md")

    def test_seed_writes_every_template_file(self) -> None:
        result = run("--target", str(self.tmp), "--name", "TEST")
        self.assertEqual(result.returncode, 0, result.stderr)
        dest = self.tmp / "PROJECTS" / "TEST"
        names = sorted(p.name for p in dest.iterdir())
        self.assertEqual(names, sorted(SEEDS))
        self.assertEqual(len(names), SEED_COUNT)
        for name, src in SEEDS.items():
            self.assertTrue(filecmp.cmp(src, dest / name, shallow=False), name)

    def test_rerun_skips_everything_and_writes_nothing(self) -> None:
        run("--target", str(self.tmp), "--name", "TEST")
        dest = self.tmp / "PROJECTS" / "TEST"
        (dest / "00-brd.md").write_text("edited by hand\n")
        before = {p.name: p.stat().st_mtime_ns for p in dest.iterdir()}
        result = run("--target", str(self.tmp), "--name", "TEST")
        self.assertEqual(result.returncode, 0)
        # a summary line per folder plus one per file and deliverables folder
        self.assertEqual(result.stdout.count("skipped"), SEED_COUNT + DELIVERABLE_COUNT + 2)
        self.assertEqual((dest / "00-brd.md").read_text(), "edited by hand\n")
        self.assertEqual({p.name: p.stat().st_mtime_ns for p in dest.iterdir()}, before)

    def test_partial_vault_gets_only_the_gaps(self) -> None:
        dest = self.tmp / "PROJECTS" / "TEST"
        dest.mkdir(parents=True)
        (dest / "index.md").write_text("mine\n")
        result = run("--target", str(self.tmp), "--name", "TEST")
        self.assertEqual(result.returncode, 0)
        self.assertEqual((dest / "index.md").read_text(), "mine\n")
        self.assertEqual(len(list(dest.iterdir())), SEED_COUNT)

    def test_an_older_run_sheet_name_fills_the_role(self) -> None:
        for older in ("user-stories-runsheet.md", "user-stories-tasks.md"):
            with self.subTest(older=older), tempfile.TemporaryDirectory() as d:
                tmp = Path(d)
                dest = tmp / "PROJECTS" / "TEST"
                dest.mkdir(parents=True)
                (dest / older).write_text("the existing run sheet\n")
                result = run("--target", str(tmp), "--name", "TEST")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse((dest / "user-runsheet.md").exists())
                self.assertIn(f"user-runsheet.md (the vault already has {older}", result.stdout)
                self.assertEqual(len(list(dest.iterdir())), SEED_COUNT)  # the older name stands in for the new one

    def test_older_split_chat_files_fill_the_general_notes_role(self) -> None:
        for older in ("notes-chat-notes-client.md", "notes-chat-notes-internal.md"):
            with self.subTest(older=older), tempfile.TemporaryDirectory() as d:
                dest = Path(d) / "PROJECTS" / "TEST"
                dest.mkdir(parents=True)
                (dest / older).write_text("the existing chat log\n")
                result = run("--target", d, "--name", "TEST")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse((dest / "notes-general-notes.md").exists())
                self.assertIn(f"notes-general-notes.md (the vault already has {older}", result.stdout)

    def test_dry_run_writes_nothing(self) -> None:
        result = run("--target", str(self.tmp), "--name", "TEST", "--dry-run")
        self.assertEqual(result.returncode, 0)
        self.assertFalse((self.tmp / "PROJECTS").exists())
        self.assertEqual(result.stdout.count("would write"), SEED_COUNT + DELIVERABLE_COUNT + 2)

    def test_two_seeds_are_byte_identical(self) -> None:
        run("--target", str(self.tmp / "a"), "--name", "X")
        run("--target", str(self.tmp / "b"), "--name", "X")
        cmp = filecmp.dircmp(self.tmp / "a" / "PROJECTS" / "X", self.tmp / "b" / "PROJECTS" / "X")
        self.assertFalse(cmp.diff_files or cmp.left_only or cmp.right_only)

    def test_seed_prints_the_pointer_relative_to_the_host_repo(self) -> None:
        repo = self.tmp / "repo"
        (repo / ".git").mkdir(parents=True)
        result = run("--target", str(repo), "--name", "TEST")
        self.assertIn("Project knowledge vault: `PROJECTS/TEST/`", result.stdout)
        self.assertNotIn("graph", result.stdout)
        self.assertNotIn(".kg", result.stdout)
        self.assertIn("persistent memory", result.stdout)
        self.assertNotIn(str(self.tmp), result.stdout.split("next:", 1)[1])
        into = run("--into", str(repo / "kb"))
        self.assertIn("This repo's project vault is `kb/`; graduated docs are in `docs/`.",
                      into.stdout)
        self.assertNotIn("DELIVERABLES", into.stdout)
        self.assertNotIn("next:", run("--target", str(repo), "--name", "DRY", "--dry-run").stdout)

    def test_name_must_be_a_single_visible_folder(self) -> None:
        for bad in ("a/b", ".hidden", "..", "tab\there"):
            with self.subTest(name=bad):
                self.assertEqual(run("--target", str(self.tmp), "--name", bad).returncode, 2)


class TestInto(Base):
    """--into seeds the vault into the named folder itself, such as a code repo's docs/."""

    def test_into_seeds_the_folder_itself(self) -> None:
        dest = self.tmp / "repo" / "docs"
        result = run("--into", str(dest))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(p.name for p in dest.iterdir()), sorted(SEEDS))
        self.assertFalse((self.tmp / "repo" / "PROJECTS").exists())
        self.assertFalse((dest / "PROJECTS").exists())

    def test_into_rerun_fills_gaps_and_keeps_edits(self) -> None:
        dest = self.tmp / "docs"
        run("--into", str(dest))
        (dest / "00-brd.md").write_text("edited by hand\n")
        (dest / "log.md").unlink()
        result = run("--into", str(dest))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((dest / "00-brd.md").read_text(), "edited by hand\n")
        self.assertTrue((dest / "log.md").exists())

    def test_into_refuses_a_folder_with_its_own_agent_rules(self) -> None:
        for name, text in (("AGENTS.md", "# Docs folder rules\n"), ("CLAUDE.md", "Repo notes for Claude.\n")):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as d:
                dest = Path(d) / "docs"
                dest.mkdir()
                (dest / name).write_text(text)
                result = run("--into", str(dest))
                self.assertEqual(result.returncode, 1)
                self.assertIn(name, result.stdout)
                self.assertEqual([p.name for p in dest.iterdir()], [name])
                self.assertEqual((dest / name).read_text(), text)

    def test_into_refuses_a_symlinked_or_lookalike_rules_file(self) -> None:
        outside = self.tmp / "repo-rules.md"
        outside.write_text("# Project Knowledge Vault - the contract\n")
        cases = (("AGENTS.md", lambda p: p.symlink_to(outside)),
                 ("CLAUDE.md", lambda p: p.write_text("@AGENTS.md\n\nRepo notes for Claude.\n")))
        for name, make in cases:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as d:
                dest = Path(d) / "docs"
                dest.mkdir()
                make(dest / name)
                result = run("--into", str(dest))
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual([p.name for p in dest.iterdir()], [name])

    def test_into_accepts_the_contract_it_wrote(self) -> None:
        dest = self.tmp / "docs"
        run("--into", str(dest))
        (dest / "index.md").unlink()
        result = run("--into", str(dest))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue((dest / "index.md").exists())

    def test_into_seeds_each_offered_location(self) -> None:
        for rel in ("kb", "knowledge", "knowledge-base"):
            with self.subTest(rel=rel), tempfile.TemporaryDirectory() as d:
                repo = Path(d)
                (repo / ".git").mkdir()
                result = run("--into", str(repo / rel))
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertIn(f"This repo's project vault is `{rel}/`", result.stdout)
                self.assertFalse((repo / f"{rel}-DELIVERABLES").exists())

    def test_into_refuses_a_folder_with_subfolders_that_is_not_a_vault(self) -> None:
        dest = self.tmp / "docs"
        (dest / "images").mkdir(parents=True)
        (dest / "guide.md").write_text("# Guide\n")
        result = run("--into", str(dest))
        self.assertEqual(result.returncode, 1)
        self.assertIn("docs/kb/", result.stdout)
        self.assertEqual(sorted(p.name for p in dest.iterdir()), ["guide.md", "images"])
        self.assertFalse((self.tmp / "docs-DELIVERABLES").exists())
        here = subprocess.run([sys.executable, str(SCAFFOLD), "--into", "."],
                              capture_output=True, text=True, cwd=dest)
        self.assertEqual(here.returncode, 1)
        self.assertIn("such as kb/", here.stdout)
        (dest / "index.md").symlink_to(dest / "guide.md")  # a link is not a vault marker
        self.assertEqual(run("--into", str(dest)).returncode, 1)

    def test_into_still_fills_a_flat_folder_or_an_existing_vault(self) -> None:
        flat = self.tmp / "notes"
        flat.mkdir()
        (flat / "meeting.md").write_text("# Meeting\n")
        self.assertEqual(run("--into", str(flat)).returncode, 0)
        # A vault from before the contract: index.md, log.md and 00-brd.md together.
        vault = self.tmp / "vault"
        (vault / "attachments").mkdir(parents=True)
        for name in ("index.md", "log.md", "00-brd.md"):
            (vault / name).write_text("# Note\n")
        result = run("--into", str(vault))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue((vault / "notes-learnings.md").exists())

    def test_into_a_stray_index_or_log_does_not_skip_the_flat_check(self) -> None:
        for marker in ("index.md", "log.md"):
            with self.subTest(marker=marker), tempfile.TemporaryDirectory() as d:
                dest = Path(d) / "docs"
                (dest / "adr").mkdir(parents=True)
                (dest / marker).write_text("# Docs\n")
                result = run("--into", str(dest))
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(sorted(p.name for p in dest.iterdir()), ["adr", marker])

    def test_into_dry_run_writes_nothing(self) -> None:
        dest = self.tmp / "docs"
        result = run("--into", str(dest), "--dry-run")
        self.assertEqual(result.returncode, 0)
        self.assertFalse(dest.exists() or (self.tmp / "docs-DELIVERABLES").exists())
        self.assertEqual(result.stdout.count("would write"), SEED_COUNT + 1)

    def test_into_symlinked_folder_is_refused(self) -> None:
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        (self.tmp / "docs").symlink_to(elsewhere)
        result = run("--into", str(self.tmp / "docs"))
        self.assertEqual(result.returncode, 1)
        self.assertFalse(any(elsewhere.iterdir()))

    def test_into_and_target_are_exclusive_and_one_is_required(self) -> None:
        for args in ((), ("--name", "X"), ("--target", str(self.tmp)),
                     ("--into", str(self.tmp / "d"), "--target", str(self.tmp), "--name", "X"),
                     ("--into", str(self.tmp / "d"), "--name", "X")):
            with self.subTest(args=args):
                self.assertEqual(run(*args).returncode, 2)



LINT = SKILL / "scripts" / "vault_lint.py"


class TestRepoMode(Base):
    """--into derives the roles a repo owns: a SPEC.md defaults to the concise repo-kb flavor."""

    def repo(self, spec: str | None = "docs/SPEC.md") -> Path:
        repo = self.tmp / "repo"
        (repo / ".git").mkdir(parents=True)
        if spec:
            (repo / spec).parent.mkdir(parents=True, exist_ok=True)
            (repo / spec).write_text("# Spec\n")
        return repo

    def test_a_repo_spec_uses_concise_repo_kb_flavor(self) -> None:
        for spec in ("docs/SPEC.md", "SPEC.md"):
            with self.subTest(spec=spec):
                repo = self.repo(spec)
                result = run("--into", str(repo / "kb"))
                self.assertEqual(result.returncode, 0, result.stdout)
                names = {p.name for p in (repo / "kb").iterdir()}
                self.assertFalse(names & {"00-brd.md", "01-north-star.md", "notes-email-notes.md",
                                          "notes-meeting-notes.md", "user-stories-research.md"})
                self.assertIn("notes-release-notes.md", names)
                self.assertEqual(names, set(REPO_SEEDS))
                self.assertEqual(len(names), REPO_COUNT)
                self.assertIn("the repo's SPEC.md owns 00-brd.md, 01-north-star.md", result.stdout)
                for variant in REPO_VARIANTS.iterdir():
                    self.assertTrue(filecmp.cmp(variant, repo / "kb" / variant.name, shallow=False),
                                    variant.name)
                self.assertTrue(filecmp.cmp(TEMPLATE.parent / "release-notes.md",
                                            repo / "kb" / "notes-release-notes.md", shallow=False))
                shutil.rmtree(repo)

    def test_without_a_spec_the_full_seed_lands(self) -> None:
        repo = self.repo(None)
        run("--into", str(repo / "kb"))
        self.assertEqual({p.name for p in (repo / "kb").iterdir()}, set(SEEDS))
        self.assertTrue(filecmp.cmp(TEMPLATE / "index.md", repo / "kb" / "index.md", shallow=False))

    def test_explicit_flavors_core_repo_and_mix_all_lint_clean(self) -> None:
        cases = (
            ("core", ["--flavor", "core"], set(CORE_SEEDS), CORE_COUNT),
            ("repo", ["--flavor", "repo"], set(REPO_SEEDS), REPO_COUNT),
            ("mix", ["--flavor", "project", "--flavor", "repo"],
             set(SEEDS) - {"00-brd.md", "01-north-star.md"}, SEED_COUNT - 2),
        )
        for label, flags, expected, count in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as td:
                repo = Path(td) / "repo"
                (repo / ".git").mkdir(parents=True)
                (repo / "docs").mkdir()
                (repo / "docs" / "SPEC.md").write_text("# Spec\n")
                dest = repo / "kb"
                result = run("--into", str(dest), *flags)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                names = {p.name for p in dest.iterdir()}
                self.assertEqual(names, expected)
                self.assertEqual(len(names), count)
                lint = subprocess.run([sys.executable, str(LINT), str(dest), "--json"],
                                      capture_output=True, text=True)
                self.assertEqual(lint.returncode, 0, lint.stdout)

    def test_core_and_repo_templates_link_no_project_only_roles(self) -> None:
        files = [p for folder in (CORE, REPO_VARIANTS) for p in folder.iterdir() if p.name != "AGENTS.md"]
        files.extend([TEMPLATE.parent / "pr-review.md", TEMPLATE.parent / "release-notes.md"])
        for p in files:
            self.assertNotRegex(
                p.read_text(encoding="utf-8"),
                r"\[\[00-brd|\[\[01-north-star|\(00-brd\.md\)|\(01-north-star\.md\)",
                f"{p.parent.name}/{p.name}",
            )

    def test_the_seed_lints_clean_and_a_rerun_changes_nothing(self) -> None:
        repo = self.repo()
        run("--into", str(repo / "kb"))
        lint = subprocess.run([sys.executable, str(LINT), str(repo / "kb"), "--json"],
                              capture_output=True, text=True)
        self.assertEqual(lint.returncode, 0, lint.stdout)
        before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in (repo / "kb").iterdir()}
        again = run("--into", str(repo / "kb"))
        self.assertEqual(again.returncode, 0, again.stdout)
        self.assertNotIn("00-brd", again.stdout.split("next:", 1)[0].replace("owns 00-brd", ""))
        self.assertEqual({p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in (repo / "kb").iterdir()},
                         before)



class TestDeliverables(Base):
    """Every vault gets a sibling <vault>-DELIVERABLES/ folder for the documents the project ships."""

    def test_a_deliverables_folder_cannot_become_another_projects_vault(self):
        first = run("--target", str(self.tmp), "--name", "Lake")
        self.assertEqual(first.returncode, 0, first.stderr)
        out = self.tmp / "PROJECTS" / "Lake-DELIVERABLES"
        for name in (out.name, "Lake-deliverables"):
            attempt = run("--target", str(self.tmp), "--name", name)
            self.assertEqual(attempt.returncode, 2)
            self.assertIn("reserved", attempt.stderr)
        self.assertFalse((out / "notes-learnings.md").exists())

    def test_existing_vault_is_never_seeded_as_shared_deliverables(self):
        projects = self.tmp / "PROJECTS"
        occupied = projects / "Lake-DELIVERABLES"
        occupied.mkdir(parents=True)
        (occupied / "notes-learnings.md").write_text("private")
        result = run("--target", str(self.tmp), "--name", "Lake")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("notes-learnings.md", result.stderr + result.stdout)
        self.assertFalse((projects / "Lake").exists())
        self.assertEqual(list(occupied.iterdir()), [occupied / "notes-learnings.md"])

    def test_seed_writes_the_deliverables_folder_beside_the_vault(self) -> None:
        result = run("--target", str(self.tmp), "--name", "TEST")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        out = self.tmp / "PROJECTS" / "TEST-DELIVERABLES"
        for name, src in DELIVERABLE_SEEDS.items():
            self.assertTrue(filecmp.cmp(src, out / name, shallow=False), name)
        for folder in DELIVERABLE_FOLDERS:
            self.assertTrue((out / folder).is_dir(), folder)
        self.assertFalse((self.tmp / "PROJECTS" / "TEST" / "adrs").exists())

    def test_rerun_keeps_the_deliverables_and_their_edits(self) -> None:
        run("--target", str(self.tmp), "--name", "TEST")
        out = self.tmp / "PROJECTS" / "TEST-DELIVERABLES"
        (out / "index.md").write_text("edited by hand\n")
        (out / "adrs" / "ADR-001-example.md").write_text("a record\n")
        result = run("--target", str(self.tmp), "--name", "TEST")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual((out / "index.md").read_text(), "edited by hand\n")
        self.assertEqual((out / "adrs" / "ADR-001-example.md").read_text(), "a record\n")

    def test_symlinked_templates_folder_is_refused_not_followed(self) -> None:
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        out = self.tmp / "PROJECTS" / "TEST-DELIVERABLES"
        out.mkdir(parents=True)
        (out / "templates").symlink_to(elsewhere)
        result = run("--target", str(self.tmp), "--name", "TEST")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("symlink", result.stdout)
        self.assertFalse(any(elsewhere.iterdir()))

    def test_into_makes_no_deliverables_folder(self) -> None:
        """A vault in a repo ships its ADRs and designs from the repo's docs/."""
        vault = self.tmp / "v"
        vault.mkdir()
        result = subprocess.run([sys.executable, str(SCAFFOLD), "--into", "."],
                                capture_output=True, text=True, cwd=vault)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.tmp / "v-DELIVERABLES").exists())
        self.assertFalse((vault / "v-DELIVERABLES").exists())

    def test_symlinked_deliverables_folder_is_refused(self) -> None:
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        (self.tmp / "PROJECTS").mkdir()
        (self.tmp / "PROJECTS" / "TEST-DELIVERABLES").symlink_to(elsewhere)
        result = run("--target", str(self.tmp), "--name", "TEST")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("symlink", result.stdout)
        self.assertFalse(any(elsewhere.iterdir()))



class TestSymlinks(Base):
    def test_symlinked_file_is_refused_not_followed(self) -> None:
        dest = self.tmp / "PROJECTS" / "T"
        dest.mkdir(parents=True)
        outside = self.tmp / "OUTSIDE.md"
        (dest / "log.md").symlink_to(outside)
        result = run("--target", str(self.tmp), "--name", "T")
        self.assertEqual(result.returncode, 1)
        self.assertFalse(outside.exists())
        self.assertIn("log.md", result.stdout)
        self.assertIn("symlink", result.stdout)
        self.assertEqual(len([p for p in dest.iterdir() if not p.is_symlink()]), SEED_COUNT - 1)

    def test_symlinked_projects_dir_is_refused(self) -> None:
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        (self.tmp / "v").mkdir()
        (self.tmp / "v" / "PROJECTS").symlink_to(elsewhere)
        result = run("--target", str(self.tmp / "v"), "--name", "T")
        self.assertEqual(result.returncode, 1)
        self.assertFalse(any(elsewhere.iterdir()))


class TestNoGraph(Base):
    """The scaffolder writes notes only: no graph folder, config, ignore file or database."""

    def test_a_seed_writes_no_graph_files_in_either_folder(self) -> None:
        result = run("--target", str(self.tmp), "--name", "T")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for root in (self.tmp / "PROJECTS" / "T", self.tmp / "PROJECTS" / "T-DELIVERABLES"):
            names = {p.name for p in root.rglob("*")}
            self.assertFalse({n for n in names if n.startswith((".kg", ".kgignore")) or n.endswith(".db")}, names)
        self.assertNotIn("graph", result.stdout.lower())

    def test_repo_mode_writes_no_graph_files_and_no_docs_step(self) -> None:
        repo = self.tmp / "repo"
        (repo / ".git").mkdir(parents=True)
        (repo / "docs").mkdir()
        result = run("--into", str(repo / "kb"))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((repo / "kb" / ".kg").exists())
        self.assertFalse((repo / "docs" / ".kg").exists())
        self.assertNotIn("3.", result.stdout.split("next:", 1)[1])

    def test_the_removed_graph_flag_is_a_usage_error(self) -> None:
        result = run("--target", str(self.tmp), "--name", "T", "--no-graph")
        self.assertEqual(result.returncode, 2)
        self.assertFalse((self.tmp / "PROJECTS").exists())


class TestSkillLayout(unittest.TestCase):
    """Verify the kb skill name and *-kb template profile layout."""

    def test_skill_declares_name_kb(self) -> None:
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^name:\s*kb\s*$")

    def test_template_profiles_use_kb_suffix(self) -> None:
        subdirs = sorted(p.name for p in (SKILL / "templates").iterdir() if p.is_dir())
        self.assertEqual(subdirs, ["core-kb", "deliverables", "project-kb", "repo-kb"])
