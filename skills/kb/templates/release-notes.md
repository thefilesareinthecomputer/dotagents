---
type: reference
title: notes-release-notes
description: Verbose release notes and staged upcoming releases, covering what changed, why, reader actions and who has acted.
tags:
  - release
  - changelog
coverage_start: YYYY-MM-DD
updated: YYYY-MM-DD
---

# RELEASE-NOTES
[UPCOMING](#UPCOMING)
[YYYY-MONTH](#YYYY-MONTH)

One section per release, newest first, written for someone who has seen none of the work: what changed, why, what it affects, and what they must do about it. `CHANGELOG.md` is the concise bullet record of shipped changes; `notes-release-notes.md` is the fuller companion with context, breaking impact, step-by-step actions, verification tracking, and staged notes for upcoming releases that have not shipped yet.

Stage upcoming releases under `# UPCOMING` as changes land. When a release ships, move its staged section down under `# YYYY-MONTH` as a dated `## YYYY-MM-DD-<VERSION>` entry and tighten anything that changed before tagging.

Once shipped, a release note is a record of what went out on a date. Never edit a shipped section to match a later release; write a new section. A durable fact that outlives its release belongs in [notes-learnings](notes-learnings.md), and day-to-day progress between releases belongs in [notes-updates](notes-updates.md).

> [!note] Entry format
> Upcoming releases sit under `# UPCOMING` as `## STAGED: <VERSION or NEXT>` (undated and edited in place until tagged). Shipped releases sit under `# YYYY-MONTH` as `## YYYY-MM-DD-<VERSION>`, with the version written as it is tagged and dots as hyphens (`## 2026-01-15-V1-4-0`). Each month opens with a `# YYYY-MONTH` H1 and gets a jump link at the top of the file. `ACTION NEEDED` lists only steps a reader or operator must take, each as a command or a short instruction; leave the subsection out when a release needs none. Every other subsection is optional.

```markdown
## YYYY-MM-DD-<VERSION>

- **Audience** <ROLE or group> - **Version** <tag> - **Replaces** <previous tag>

<one or two paragraphs on what this release is for, why it changed, and what is different in practice>

### WHAT CHANGED
- <the change, named by what a reader will recognize: a command, a flag, a screen, a file, or a behavior, with context and links to PRs, stories, or ADRs>

### BREAKING / IMPACT
- <what changes for existing users, configs, or workflows, and what breaks or stays behind until they act>

### ACTION NEEDED
- <the ordered step, as a command or short instruction, how to verify it, and what happens until it is done>

### WHO HAS ACTED
- [ ] <person, team, environment or machine> - <date done, and how it was checked>

### KNOWN ISSUES
- <what is not right yet, who it affects, and the workaround>
```

---
# UPCOMING

Staged notes for upcoming releases that have not shipped yet. Not a shipped record. Each block is a `## STAGED: <VERSION or NEXT>` section, which stays current and undated until the release is cut, then moves down into the dated history as `## YYYY-MM-DD-<VERSION>`.

```markdown
## STAGED: <VERSION or NEXT>

- **Target** <planned tag or milestone> - **Status** <scoping | in progress | ready to cut> - **Audience** <ROLE or group>

<what this upcoming release aims to deliver and why>

### WHAT CHANGED (STAGED)
- <change already landed on the release branch, with context and link to story, PR or ADR>

### PLANNED / STILL IN FLIGHT
- <change expected before the cut, or open item that could slip>

### BREAKING / IMPACT
- <expected compatibility, config, or workflow impact>

### ACTION NEEDED ON RELEASE
- <upgrade, migration, or rollout steps readers or operators will need once shipped>

### RELEASE CHECKLIST / BLOCKERS
- [ ] <verification, docs, changelog sync, or sign-off still needed before tagging>
```

---
# YYYY-MONTH

---
