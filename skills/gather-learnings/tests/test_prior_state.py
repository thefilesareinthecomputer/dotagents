"""Tests for scripts/prior_state.py: the pure helpers, and the whole run against small
vault fixtures read as plain markdown, with no graph anywhere."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import prior_state as ps  # noqa: E402


class TestTerms(unittest.TestCase):
    def test_identifier_like_keeps_names_and_drops_words(self):
        for t in ['username_key', 'webapps_gl_transactions.sql', 'ConfigLoader',
                  '<source-system>[-<company>]-<field>', 'b0c0272']:
            self.assertTrue(ps.identifier_like(t), t)
        for t in ['main', 'overwrite', 'true', 'ab_']:
            self.assertFalse(ps.identifier_like(t), t)

    def test_terms_split_work_items_from_other_identifiers(self):
        items, other = ps.terms_of(
            'STORY-1234 moved `export_job` to `main`; ADR-003 still Proposed.')
        self.assertEqual(items, {'STORY-1234'})
        self.assertEqual(other, {'export_job', 'ADR-003'})


class TestShapes(unittest.TestCase):
    def test_subsections_split_on_h3(self):
        body = '## 2026-03-16 - entry\n\n### First\nOne.\n\n### Second\nTwo.\n'
        self.assertEqual([h for h, _ in ps.subsections(body)], ['First', 'Second'])

    def test_section_date_falls_back_to_the_heading_path(self):
        self.assertEqual(ps.section_date({'note_id': 'notes-learnings',
                                          'heading_path': 'M > 2026-03-13 - x > Y'}),
                         '2026-03-13')
        self.assertEqual(ps.section_date({'note_id': 'notes-meeting-notes',
                                          'doc_date': '2026-03-10', 'heading_path': ''}),
                         '2026-03-10')

    def test_current_state_documents_are_undated(self):
        self.assertEqual(ps.section_date({'note_id': 'user-runsheet',
                                          'doc_date': '2026-02-01', 'heading_path': ''}), '')

    def test_the_run_sheet_is_not_an_authored_note(self):
        for name in ('user-runsheet', 'user-stories-runsheet', 'user-stories-tasks'):
            self.assertTrue(name.startswith(ps.NOT_AUTHORED), name)

    def test_cited_entries_are_found_by_their_date(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'notes-learnings.md').write_text(
                '# L\n\n## 2026-03-16 - today\n### X\nBody.\n\n'
                '## 2026-03-11 - older\n### Y\nBody.\n', encoding='utf-8')
            got = ps.cited_entries(Path(d), 'as the 2026-03-11 entry recorded', '2026-03-16')
            self.assertEqual([s['date'] for s in got], ['2026-03-11'])

    def test_deepest_drops_a_parent_whose_child_also_hit(self):
        parent = {'note_id': 'n', 'heading_path': 'A > B'}
        child = {'note_id': 'n', 'heading_path': 'A > B > C'}
        other = {'note_id': 'm', 'heading_path': 'A > B'}
        kept = ps.deepest([(parent, set()), (child, set()), (other, set())])
        self.assertEqual([h for h, _ in kept], [child, other])

def write_vault(root: Path) -> Path:
    (root / 'notes-meetings.md').write_text(
        '---\ntype: meeting_note\n---\n\n# MEETINGS\n\n# 2026-MARCH\n\n'
        '## 2026-03-10-PLANNING\n\nSTORY-12 moved to review.\n\n'
        '## 2026-03-16-STANDUP\n\nSTORY-12 is done; STORY-123 is not.\n', encoding='utf-8')
    (root / 'notes-learnings.md').write_text(
        '# LEARNINGS\n\n# 2026-MARCH\n\n'
        '## 2026-03-16 - today\n\n### Export uses `export_job` now\nSTORY-12 shipped it.\n\n'
        '## 2026-03-11 - older\n\n### Export used `export_job` weekly\nBody.\n\n'
        '### Unrelated\nNothing shared.\n', encoding='utf-8')
    (root / '02-design.md').write_text(
        '# DESIGN\n\n## Export\n\nThe `export_job` runs weekly.\n\n```\n# not a heading\n```\n',
        encoding='utf-8')
    (root / 'AGENTS.md').write_text('# Contract\n\nSTORY-12 `export_job`\n', encoding='utf-8')
    return root


def run_main(*args: str) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ps.main(list(args))
    return code, out.getvalue() + err.getvalue()


class TestSections(unittest.TestCase):
    def test_headings_nest_fences_and_frontmatter_are_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            secs = ps.sections_of(write_vault(Path(d)) / 'notes-meetings.md')
            self.assertEqual([s['heading_path'] for s in secs],
                             ['MEETINGS', '2026-MARCH', '2026-MARCH > 2026-03-10-PLANNING',
                              '2026-MARCH > 2026-03-16-STANDUP'])
            self.assertEqual(secs[1]['lines'], '7-15')
            self.assertEqual(secs[2]['lines'], '9-12')
            design = ps.sections_of(Path(d) / '02-design.md')
            self.assertEqual([s['heading_path'] for s in design], ['DESIGN', 'DESIGN > Export'])

    def test_a_section_matches_by_its_own_text_not_its_childs(self):
        with tempfile.TemporaryDirectory() as d:
            secs = ps.load_sections(write_vault(Path(d)))
            hits = ps.mentions(secs, 'export_job')
            self.assertNotIn('2026-MARCH', {h['heading_path'] for h in hits})
            self.assertIn('DESIGN > Export', {h['heading_path'] for h in hits})

    def test_a_work_item_id_matches_whole_tokens_only(self):
        with tempfile.TemporaryDirectory() as d:
            secs = ps.load_sections(write_vault(Path(d)))
            word = [h['heading_path'] for h in ps.mentions(secs, 'STORY-12', word=True)]
            self.assertEqual(len(word), 3, word)  # PLANNING, STANDUP, today's learnings; STORY-123 is another item
            self.assertEqual(len(ps.mentions(secs, 'STORY-12')), 3)

    def test_contract_files_are_not_notes(self):
        with tempfile.TemporaryDirectory() as d:
            secs = ps.load_sections(write_vault(Path(d)))
            self.assertNotIn('AGENTS', {s['note_id'] for s in secs})


class TestRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.vault = write_vault(Path(tmp.name))

    def test_a_vault_with_no_graph_runs_and_lists_prior_state(self):
        code, out = run_main(str(self.vault), '--today', '2026-03-16')
        self.assertEqual(code, 0, out)
        self.assertIn('STORY-12  (named today in notes-meetings.md)', out)
        self.assertIn('2026-03-10  notes-meetings L9-12', out)
        first, second = out.split('STORY-123')
        self.assertNotIn('no earlier mention', first)
        self.assertIn('no earlier mention', second)
        self.assertFalse((self.vault / '.kg').exists())

    def test_learnings_candidates_share_identifiers_with_todays_entry(self):
        code, out = run_main(str(self.vault), '--today', '2026-03-16')
        self.assertEqual(code, 0, out)
        entry = out.split('### Export uses `export_job` now')[1]
        self.assertIn('Export used `export_job` weekly  shared: `export_job`', entry)
        self.assertIn('authored: 02-design L', entry)
        self.assertNotIn('Unrelated', entry)

    def test_no_entry_today_says_so_and_exits_0(self):
        code, out = run_main(str(self.vault), '--today', '2026-04-01')
        self.assertEqual(code, 0, out)
        self.assertIn('no learnings entry dated 2026-04-01 yet', out)

    def test_a_missing_vault_folder_is_an_error_with_the_fix(self):
        code, out = run_main(str(self.vault / 'nope'), '--today', '2026-03-16')
        self.assertEqual(code, 2)
        self.assertIn('not a folder', out)

    def test_the_graph_flag_is_gone(self):
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
            ps.main([str(self.vault), '--graph', str(self.vault)])
        self.assertEqual(cm.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
