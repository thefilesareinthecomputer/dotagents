# Fanning out by feature

Read this before delegating Step 6 (Write the bodies) to parallel agents. Step numbers below are the Procedure steps in `SKILL.md`.

The feature is the fan-out seam. Stories inside one feature share a purpose, an
owner, acceptance criteria and the requirement that they not overlap each other,
so an agent holding one story is blind to exactly the context that keeps its
siblings coherent. Features are where real independence starts.

The gain is mostly context, not wall-clock. A per-feature agent grounds in only
the slice of the source its feature touches, which keeps the expensive read out
of the main context entirely.

**The spine must be frozen first.** Steps 4 and 5 produce every ID, title,
parent, dependency and position across the whole board, and the user has
approved it. Without that, agents invent IDs, claim each other's scope, and
write dependency lines pointing at items that never existed.

**Each agent receives**, and nothing more:

- The full approved spine, every item, so it can reference siblings by real ID.
- Its own feature and that feature's stories, named as the only items to author.
- The parent epic's body verbatim, as the contract to satisfy.
- `references/anatomy.md`, which carries the templates and the field rules.
- The identifier glossary from Step 2.
- The area of the grounding source its feature touches.

**Each agent returns block bodies as text and never touches the file.** Parallel
writes to one document corrupt it and break the ID guarantees. Assembly and
normalization stay in the main context.

**Batch by epic, and stop after the first one.** Once the spine is frozen,
features across epics are already independent, so batching is a review cadence
rather than a concurrency limit. Reviewing the first epic's returns catches a
systemic problem - grounding too shallow, stories sized wrong, register off -
after a handful of features instead of after twenty. When the first epic comes
back clean, the remaining epics can run without a stop between each.

**Do not fan out** at three features or fewer, or where features are coupled tightly
enough that a decision in one rewrites another - a shared contract or data model
being settled across several features at once. Coordination then costs more than
the parallelism returns, and serial authoring is the better call.
