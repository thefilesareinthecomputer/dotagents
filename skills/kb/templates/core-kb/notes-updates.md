---
type: reference
title: notes-updates
description: Status, team, ownership, assignment and delivery updates, one dated section per update.
tags:
  - updates
  - status
coverage_start: YYYY-MM-DD
updated: YYYY-MM-DD
---

# UPDATES
[YYYY-MONTH](#YYYY-MONTH)

Authored updates, newest first: status write-ups, team or ownership changes, new EPIC or scope assignments, and delivered artifacts on a date. An update records what changed in the project's state or roster on that day.

An update is a snapshot on a date and goes stale by design. Never edit an old one to make it current; write a new one. A durable mechanical or technical fact that outlives an update belongs in [notes-learnings](notes-learnings.md).

> [!note] Entry format
> One H2 per update, `## YYYY-MM-DD-<TOPIC>`. Each month opens with a `# YYYY-MONTH` H1 and gets a jump link at the top of the file. Every subsection is optional.

```markdown
## YYYY-MM-DD-TOPIC

- **Audience** <ROLE or group> - **Period** YYYY-MM-DD to YYYY-MM-DD

<where things stand>

### DONE
- <what shipped, and what it means for whoever is reading>

### IN FLIGHT
- <what is underway, with the date it is expected>

### BLOCKED
- <what is stuck, who owns unblocking it, and since when>
```

---
# YYYY-MONTH

---
