# Knowledge Management Kit

I have a very particular set of skills. Give me a user story and I’ll look for the meeting that started it, the decision that shaped it and the test that backs it up. If the trail goes cold, I’ll tell you where.

Start with the task at hand. The skills exchange ordinary files and can be installed separately. Use Python 3 for the local scripts. A project can use a flat Markdown folder without Git, a graph, a memory service or a particular editor. Branch comparisons require Git history or a supplied diff.

## Choose a tool

| Goal | Skill | What to use or keep |
|---|---|---|
| Set up or adopt a project | kb | Shared `core-kb` composed with `project-kb` or `repo-kb` flavors. Reuse the existing folder. |
| Find evidence or estimate impact | kg | Search, inspect a section, follow imports and citations, or intersect clues. Verify the source lines. |
| Maintain work items | sprint-board | Active, completed and backlog sections. Repoint links when stories move. |
| Prepare work or a briefing | get-ready | An ordered run sheet with user actions, agent handoffs and observable checks, or a brief in chat. |
| Condense a transcript | compact-notes | Dated decisions, questions and actions. Preserve attribution and back up before replacing text. |
| Reconcile project findings | gather-learnings | Dated facts with supporting links. Keep unresolved questions and incomplete actions. |
| Compare a change or draft feedback | pr-review | Technical findings against requirements. Draft comments only on request. |
| Resume or close work | hi, notes | One next action, current documentation and a focused handoff. |
| Update personal memory | reflect | Approved changes in the available store, or an unsaved proposal. |
| Understand or retain an idea | teach-me | Direct explanation or practice. |
| Verify an external question | deep-research | A dated, cited answer. Web access is needed for external verification. |
| Edit text or shorten a reply | proofread, cmon | A scoped proofread or full edit, or a concise response. |

## Working across projects

- **Project manager.** Choose the project folder, then bring the meeting notes or slide text. Ask for a short engineering brief with the agreed outcome, proposed changes, unresolved questions and next check. Keep internal evidence in that project. A standalone folder works without Git.
- **Engineer.** Point to a story, the relevant checkout and the notes folder. Ask for affected callers, configuration and tests, branch overlap and last month's pitfalls. Verify causes against dated sections. Recent commits show activity, with no guarantee that someone is still working on a branch.
- **Architect.** Use the one-page design approach to compare options before a review. Revise the draft from the meeting and record any consequential decision separately. Preserve links between the originating learning, review outcome, ADR and story.

Keep the project label with every result when comparing projects. A portfolio summary can stay in chat. Choose a single destination for an edit unless the request names several.

## Where evidence lives

Keep current behavior and architecture in docs. In a repo, keep decisions in docs/adr and designs in docs/designs. In a standalone project use the deliverables folder. The vault keeps the timeline. Link the dated discussion to the decision heading and the related story. Keep raw research in its research folder and cite relevant findings in the vault. Use a unique heading or the dated parent for repeated sections.

For a scheduling change, start at the story or code. Look for callers, configuration, tests and operating instructions. Distinguish verified dependencies from inferred risks. For a historical question, start at the learning or ADR, follow the initiating discussion and check for supersession. Verify a merge separately. A commit date alone cannot establish when work reached the main branch.

## Check a local bundle

Run `python3 -m unittest discover -s tests -p test_knowledge_kit.py` from the source root. The tests place tools in separate folders and use a temporary project. They check handoff without a spec tool, dated evidence, a broken link following a story move, its repair and a bounded intersection. The vault linter checks local note links. Verify links to other folders from the project root.

For a local Claude plugin check, copy the selected skill directories under the plugin's skills folder. Include their scripts, templates and references. Keep the manifest, README and license at the plugin level. Run `claude plugin validate <folder>` and compare the discovered skills to the selection. Keep private evidence, project data and machine configuration out of the package.

## Choose how to invoke a skill

In Claude Code, hi, compact-notes, gather-learnings and pr-review require an explicit user command. Use the installed name from the slash menu. A command at the beginning runs directly. In a longer request a standalone slash name gives Claude permission to invoke that skill on that turn. Keep punctuation separate. A reference in another skill cannot grant permission. See [Claude Code invocation rules](https://code.claude.com/docs/en/skills#control-who-invokes-a-skill).

For example, with the plugin installed, ask in one message for this sequence.

> For the selected project only, use /knowledge-management-kit:compact-notes on the meeting log, then /knowledge-management-kit:gather-learnings to draft a linked finding and a separate open question. Give me two ordered steps for the engineer. Keep all three outputs in chat.

In another harness, use its direct invocation mechanism. A requested draft or review gives no permission to edit, publish or send messages.

## Resume work without repeating it

Start from the active handoff. Reuse existing stories and an approved plan. During a build, capture one verified finding with its source and resume the same task. For a batch of meetings, reconcile the chosen window instead. Verify decisions against the primary material and preserve unresolved questions. A handoff records where to resume. The learning records what changed and why.

For development closeout, [wrap-up](../skills/wrap-up/SKILL.md) reuses verified evidence and updates affected notes once. [Sprint-board](../skills/sprint-board/SKILL.md) owns story moves and parent decisions. Leave pending acceptance open. Include reflection only when requested.

## Trace a shared destination

Run the KG script from a selected project. This example uses two fixed locations and a literal destination.

```
python3 <skill-dir>/scripts/kg.py explore --at kb/story.md:3 --at ui.py:1 --waypoint timeout --budget 1024
```

The route shows recorded imports and Markdown links in either direction. Check each edge and the target line before inferring impact. Separate projects or disconnected files may have no shared route. With prose, pair an alternative wording with an independent clue. Check the surrounding passage before using the match.
