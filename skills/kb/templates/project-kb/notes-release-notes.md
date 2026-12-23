---
type: reference
title: notes-release-notes
description: Release notes, one dated section per release, saying what changed and what each reader must do.
tags:
  - release
  - changelog
coverage_start: YYYY-MM-DD
updated: YYYY-MM-DD
---

# RELEASE-NOTES
[YYYY-MONTH](#YYYY-MONTH)

One section per release, newest first, written for someone who has seen none of the work: what changed, and what they must do about it. A changelog lists every change; this file carries the ones a reader acts on, and says who has acted.

A release note is a record of what shipped on a date. Never edit an old one to match a later release; write a new section. A fact that outlives its release belongs in [notes-learnings](notes-learnings.md), and progress between releases belongs in [notes-updates](notes-updates.md).

> [!note] Entry format
> One H2 per release, `## YYYY-MM-DD-<VERSION>`, with the version written as it is tagged and dots as hyphens (`## 2026-01-15-V1-4-0`). Each month opens with a `# YYYY-MONTH` H1 and gets a jump link at the top of the file. ACTION NEEDED lists only steps a reader must take, each as a command or a short instruction; leave the subsection out when a release needs none. Every other subsection is optional.

```markdown
## YYYY-MM-DD-<VERSION>

- **Audience** <ROLE or group> - **Version** <tag> - **Replaces** <previous tag>

<one or two sentences on what this release is for>

### WHAT CHANGED
- <the change, named by the thing a reader would recognise: a command, a screen, a file, a behavior>

### ACTION NEEDED
- <the step, as a command or a short instruction, and what happens until it is done>

### WHO HAS ACTED
- [ ] <person, team or machine> - <date done, and how it was checked>

### KNOWN ISSUES
- <what is not right yet, who it affects, and the workaround>
```

---
# YYYY-MONTH

---
