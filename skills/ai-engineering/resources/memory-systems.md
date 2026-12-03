# Agent memory systems: design doctrine for fully local memory

Researched 2026-11-28. Evidence confidence: medium to low. Licenses and releases were read from the GitHub API on that date; most benchmark numbers in this field are self-reported, and every use of one below is marked. Where a rule rests on house judgment rather than a source, it says so.

The house position on building agent memory that runs on one machine with local models: the direct answer, the principles, the memory types and layers, a map of every technique, a reference design, its build order, the anti-patterns, the projects worth knowing and the evidence.

## Contents

0. The direct answer
1. Links or embeddings? Neither alone
2. Principles
3. Memory types, and the layers that hold them
4. Technique map: every method, its job and its phase
5. A reference local design (the end state)
6. Build order (what is built when)
7. Anti-patterns
8. Projects worth knowing (checked 2026-11-28)
9. Evidence and how much to trust it

## 0. The direct answer

Yes, a multi-layered memory - structured records, a knowledge graph, a markdown vault, documents, keyword search, time, embeddings and search tools - can be built to work coherently on one machine. That is house judgment from the principles below; no independent study yet shows layered memory beating a simpler baseline. It holds on four conditions:
1. **One record.** Every layer derives from files a person can read: notes, episodes, documents, auto-memory, and an append-only log of facts and decisions.
2. **One identity scheme.** Every derived row points back to a stable source ID, and every index row carries a stamp of what built it.
3. **Explicit cascade rules.** When a source changes, a dependency table says exactly what is rebuilt, flagged or retracted.
4. **One deterministic entry point.** A layer registry and fixed code coordinate the layers and report the scope of every answer. The thing "aware of all of them" is that code and that registry, not a model.

Because no study has settled it, each layer earns its place on your own evaluation (section 6).

## 1. Links or embeddings? Neither alone

Several independent signals point the same way; none is a controlled test of layered against single-method memory:
- **File memory helps a strong model.** A memory folder raised Claude Sonnet 4.5 on BrowseComp-Plus from 60.4% to 67.2% ([Anthropic, 2026-04-02](https://claude.com/resources/articles/harnessing-claudes-intelligence); primary).
- **Keeping raw material.** MemPalace's own comparison of its two modes: verbatim storage scores 96.6% LongMemEval recall@5, its lossy compressed mode 84.2% (README, corrected 2026-04-07; self-reported). Systems that extract heavily also score well on vendor tables (Mem0), so this is one system's evidence, not a law.
- **Graph structure.** On LoCoMo, a graph layer raised evidence recall@25 from 79.75% to 84.48% with no supported change in answer F1 ([arXiv 2608.27925](https://arxiv.org/abs/2608.27925), 2026-08-28; abstract; not replicated). A graph helps find the evidence; it has not been shown to improve the answer.
- **Keyword and file search.** A source-code study of 11 agent harnesses found none uses embeddings as its primary memory - a measure of adoption, not of effectiveness ([arXiv 2609.00006](https://arxiv.org/abs/2609.00006), pinned 2026-07). Agents searching raw files with grep matched or beat dense retrieval on BRIGHT and BEIR document retrieval, not memory ([arXiv 2605.05242](https://arxiv.org/abs/2605.05242), abstract only).
- **Counter-evidence.** On code retrieval, embeddings were the best single method on MRR and Recall@20 ([arXiv 2607.24882](https://arxiv.org/abs/2607.24882)); a graph index answered 83% against 92% for plain file exploration, at about a tenth of the tokens ([arXiv 2603.27277](https://arxiv.org/abs/2603.27277), the authors' own benchmark).
- **Fusion.** On file-level code retrieval, post-hoc reciprocal-rank fusion of a structural map and embeddings beat either alone (Recall@20 0.7070 to 0.7331; arXiv 2607.24882, single run, no confidence intervals, paper partly read). Not yet shown for conversational memory.

The house reading: keyword search and authored links are first-class, embeddings are one signal among several, time is a property of every fact, and the layers share identity.

**Where embeddings still earn a lane.** Vectors are an augmentation of the deterministic core, not its foundation, and they are still the best tool for a narrow set of jobs:
- Paraphrase and synonym recall: the question uses words the source does not ("billing" against "invoices").
- Text with no authored structure to lean on: transcripts, scraped pages, converted documents.
- Cross-language recall, with a multilingual model.
- Near-duplicate detection and clustering: entity merge candidates, "themes" over a period, consolidation candidates - jobs where similarity is the whole point.
- Code search by meaning, where embeddings were the best single method in one benchmark (arXiv 2607.24882).
- Images and other media, through a multimodal model, when they matter at all.

**Chunking is not outdated; fixed-size chunking is now the fallback** (two document-retrieval papers, read through abstracts and search pages). Every index needs a unit of retrieval. The deterministic version - by heading, turn, symbol or document structure - is the same unit the core uses for identity and citations, so it costs nothing extra. Fixed-size windows survive only as the fallback for text with no structure.

## 2. Principles

1. **One record; indexes are derived and rebuildable.** The record is files. Everything a person or a model wrote or decided is record: notes, episodes, documents, auto-memory, session summaries, the taxonomy and ontology files, and the facts-and-decisions log (facts, invalidations, aliases and merges, reviews, purge tombstones). Everything in the index - full text, vectors, adjacency, the dependency table, the layer registry - is derived and is rebuilt from the record. A model decision kept only in an index row would be lost or regenerated differently on rebuild, because extraction is not deterministic. (memsearch keeps markdown canonical and its index droppable; Letta moved to a git-backed markdown directory in 2026-02, per secondary sources.)
2. **Keep the raw; extract on top, never instead.** Episodes are stored verbatim after secret scrubbing (scrubbing happens before an episode gets its identity, so IDs never point at a secret). Facts, summaries and profiles cite the span they came from, so the reason behind a fact survives and a better extractor can run again.
3. **Stable identity across every layer.** Identity and version are separate. A note section's ID is its path plus heading-path anchor; an episode turn's ID is its session and turn index; a document chunk's ID is the original's checksum plus structural position; a code symbol's ID is its path plus qualified name; a fact's ID is assigned once when it enters the log. A content hash on each source unit (a section, a turn, a chunk - never a whole file) is its version: an edit changes the version, not the ID, and cascade rules key on the version change, so appending a turn to a session changes no existing turn's version. A citation (a span) is a source ID plus its version at the time of citing. Line ranges are locators only. Renamed files are re-linked by content hash. Every index row carries a stamp: the index revision (schema version and build time), and where relevant the embedding model, or the extractor model and prompt version. When the embedding model changes, every vector is rebuilt; one paper reports mixing models in one index hurts retrieval ([arXiv 2609.05339](https://arxiv.org/abs/2609.05339), single source).
4. **Time is a property of every fact; contradiction invalidates, never deletes.** A fact carries when it was true (valid from, valid to) and when the system recorded or retired it - the bitemporal model Graphiti is described as using (secondary). Notes, episodes and documents carry their write time. An invalidation is a new row in the log, never an edit: the log stays append-only. Two strategies exist - invalidate the older fact with an evidence span (Graphiti), or let facts accumulate and let ranking surface the current one (Mem0's v2 SDK went add-only, per a secondary source) - and either way the change is scoped and undoable. Graphiti's tracker shows the risk of unscoped invalidation: candidates were searched across the whole graph, and one user reports 41% of about 3,950 facts in a production graph carrying an invalidation stamp, with three of four hand-checked being collateral ([issue #1728](https://github.com/getzep/graphiti/issues/1728), open since 2026-08-04, not yet confirmed by maintainers); removing the episode that caused an invalidation does not undo it ([#2165](https://github.com/getzep/graphiti/issues/2165), open since 2026-11-18).
5. **Authored structure before extracted structure.** Links, headings, frontmatter and folders that a person wrote are exact and free; build that graph first. Add model-extracted facts, entities and relations only for a gap the evaluation shows, mark everything extracted as extracted (facts, entities and edges alike), and never mix it silently with authored structure.
6. **A deterministic baseline, with the agent escalating through tools.** Every query runs one fixed fusion over every lane in scope - keyword over sections and episodes, link neighbors, vectors when enabled, and a recency lane (a ranking by write time) - merged by reciprocal rank (score 1 / (60 + rank), equal weights), never by comparing raw scores. Lanes are chosen by scope and by explicit flags on the query, never by guessing from the query text: house judgment from determinism, since no study compares a learned router with fixed fusion for memory. The agent escalates with explicit tools: timeline, backlinks, exact read by ID, "what changed since". One benchmark describes agents escalating from top-K retrieval to a graph tool in about 10% of cases and a keyword tool in about 23% ([AMA-Bench, arXiv 2602.22769](https://arxiv.org/abs/2602.22769), snippet) - behavior, not proof it helps. A learned router beat the best static fusion by 3-4% relative ([AgentIR, arXiv 2605.25092](https://arxiv.org/abs/2605.25092), snippet); MemFlow uses a deterministic router for small models ([arXiv 2605.03312](https://arxiv.org/abs/2605.03312), snippet).
7. **Every answer reports its scope.** Which layers were searched, which index revision, the last refresh time of each, which were skipped and why. "Nothing found" then means "nothing in these layers as of these times", the only honest negative a memory can give.
8. **Scope every record.** Every record and index row carries a scope: global, project or session. Episodes are session-scoped and grouped by project; documents, facts and auto-memory are project or global; notes follow their folder. The project is derived at run time from the git root (worktrees share it; a folder outside git is its own project), never from a configured name. Default retrieval reads the current project plus global; reading another project is an explicit act that appears in the scope report.
9. **Load by cost.** An always-loaded core profile - an index file with a hard budget, one line per entry, pointing at topic files read on demand - then deep search. MemPalace's stack has this shape: about 100 tokens of identity and 500-800 of key moments always loaded, then topics, then full search (its `layers.py`). Claude Code's auto memory uses an index plus topic files, loading the first 200 lines or 25 KB of the index (its memory documentation).
10. **Gate the write path; trust follows the source.** Every fact carries a cited span, a source role (user-stated, agent-asserted, or tool and document content) and a decider (the extractor's stamp, a model, or the user). Episodes are written automatically. Facts are written by extraction without review, except facts that change standing behavior (preferences, rules, identity), which wait in a review queue the user sees - Gemini CLI's memory inbox is the reference (per arXiv 2609.00006). A fact from tool or document content can reach standing behavior only through that review. Retrieved memory is returned to the model as data: a hint to check against the current state of files and systems (the stance attributed to Claude Code's memory by a secondary synthesis). Contradiction is the field's weak point: MemoryAgentBench reports about 60% on single-hop conflict resolution and at most 7% on multi-hop across the methods it tested (ICLR 2026, secondary), so contradictions are proposed, recorded and reversible, never silently resolved.
11. **Forget deliberately; delete only by purge.** Truth changing is invalidation. Ageing is the recency lane plus a retention setting that moves old episodes out of the hot index (their rows are dropped from full text; the files stay). Removing content - a secret, personal data, "forget this" - is a purge, the one exception to append-only: the user confirms it, the source file is rewritten, every derived row and vector citing it is removed, a tombstone with the source ID and no content is appended to the log so the content is not re-ingested, and the user is told which backups still hold it.
12. **Measure on your own memory, with cost and latency.** Public memory benchmarks are mostly vendor-run; one audit reports an LLM judge accepting up to 63% of deliberately wrong answers and about 6.4% of LoCoMo answer keys being wrong (snippet via a vendor blog); the same system scores differently across papers. Keep your own eval set (section 6).

## 3. Memory types, and the layers that hold them

The literature's taxonomy, from CoALA ([arXiv 2309.02427](https://arxiv.org/abs/2309.02427), 2023) through the 2026 surveys ([arXiv 2603.07670](https://arxiv.org/abs/2603.07670), [arXiv 2602.06052](https://arxiv.org/abs/2602.06052); summaries read), is a coverage checklist:

| Type | What it is | Held by |
|---|---|---|
| Working | what the model is reasoning over now | the context window, managed by compaction |
| Episodic | what happened | episodes, session summaries |
| Semantic | what is true | notes, documents, facts, entities, auto-memory |
| Procedural | how to do things | instructions (AGENTS.md and its kin), skills, standing rules in the core profile |

Procedural memory is the one most often missed: instructions and skills are memory too, curated by people, and the right home for rules an agent must follow. Codex's own docs say to keep must-follow rules in AGENTS.md and treat its generated memories as a recall layer ([Codex memories](https://learn.chatgpt.com/docs/customization/memories), read 2026-11-28).

| Layer | Kind | Holds | Written by | Scope | Lives |
|---|---|---|---|---|---|
| Core profile and auto-memory | record | an index file with a budget plus topic files: identity, standing preferences and rules, project essentials, what the agent learned | the agent (review queue for standing behavior) and the user | global or project | outside the repository |
| Working context | runtime | the current session | the harness | session | memory only |
| Episodes | record | the session transcript, verbatim after scrubbing, append-only; it is the harness's transcript, not a copy | the harness | session, grouped by project | outside the repository |
| Session summaries | record | one structured summary per session, citing turns | a consolidation job | session | outside the repository |
| Notes | record | the curated vault: markdown with headings, links, frontmatter | people, and the agent through review | global or project | project vault in the repository; global vault in the user's home |
| Documents | record | converted text with the original's checksum; untrusted | an ingest step | project or global | outside the repository |
| Facts and decisions log | record | facts with validity times, invalidations, aliases and merges, reviews, tombstones | extraction, models deciding contradictions, the user | project or global | outside the repository |
| Taxonomy and ontology | record | allowed tags; entity kinds and predicates | people | global or project | beside the notes |
| LLM wiki pages | record | synthesized pages, each citing its sources and the time it was written | a model, through review | project or global | beside the notes, in their own folder |
| Code | separate corpus | symbols, imports, calls | the code index | project | the repository itself |
| Index | derived | full text, vectors, links, entities and edges, the dependency table, the layer registry | the rebuild | as source | outside the repository |
| Structured data | external | databases the user already has | not memory's to own | - | read through a read-only query tool |

Auto-memory and facts differ in grain: an auto-memory topic file is a short note the agent writes in prose about the user or project (its index line is always loaded); a fact is one atomic, cited claim in the log. What the agent learns in conversation goes to auto-memory; what extraction pulls from sources goes to the log. Entities are derived rows built from the facts log and authored links; the decisions about them (aliases, merges) are record, in the log. Code is searched beside memory through one front door that fuses by rank and labels each hit with its corpus; the memory's own entry point covers the other layers.

## 4. Technique map: every method, its job and its phase

Phases are defined in section 6. Phase 0 is the minimum; every later phase is added only when the evaluation shows the gap it closes.

| Technique | Job | Kind | Phase | Main failure mode | Learn from |
|---|---|---|---|---|---|
| Relational store (SQL) | one transactional file for the derived index, dependency table and registry | derived (SQLite) | 0 | concurrent writers; schema drift | SQLite in WAL mode (house practice) |
| Keyword search (FTS5, BM25) | exact names, identifiers, rare words | derived | 0 | stopword-only queries; scores compared across corpora | arXiv 2605.05242 (document retrieval) |
| Chunking | the unit of retrieval and of identity | defines source IDs | 0 | splits that cut a section or a function in half | structure-aware beat fixed-size across 36 strategies and 6 domains ([arXiv 2603.06976](https://arxiv.org/abs/2603.06976)); semantic and late chunking rarely beat simple baselines ([arXiv 2608.16586](https://arxiv.org/abs/2608.16586)); both on document retrieval. Chunk notes by heading, episodes by turn, code by symbol, documents by their structure, and text with no structure by paragraphs up to a size cap |
| Links and backlinks | authored relations, navigation, provenance | derived from notes | 0 | links flattened to text at index time; dead links | section-level links with heading anchors |
| Recency lane | ranking by write time | derived | 0 | none alone; it is one lane in the fusion | principle 6 |
| Taxonomy (controlled tags) | consistent filtering and scoping | record | 0 | tag sprawl | a lint against the allowed list |
| Session memory | the live session | record (the episode file) | 0 | a compaction that edits the transcript | the transcript keeps every turn; a compaction appends its summary as a new, marked turn and removes nothing (see the compaction principle and Sessions row in `harness-engineering.md`) |
| Core profile and auto-memory index | what is always loaded | record | 0 | an index that grows past its budget | Claude Code's `MEMORY.md` (section 5) |
| Session summaries | what a session did, in a paragraph | record, citing turns | 1 | a summary that replaces its transcript | Codex consolidates idle past chats per chat and then globally, redacting secrets ([Codex memories](https://learn.chatgpt.com/docs/customization/memories)) |
| Auto-memory topic files | what the agent learned about the user and project | record | 1 | stale notes acted on as fact | Claude Code (section 5) |
| Unstructured documents | PDFs, office files, web pages | record | 1, when documents arrive | conversion errors; injected instructions | convert, keep the checksum, treat as untrusted |
| Code graph | symbols, imports, calls | separate corpus and index | 1, when the agent works on code | mixing code into the notes index | one front door over both |
| Vector store and embeddings | paraphrase recall | derived, stamped with the model | 2 | mixed models; partial re-embedding | memsearch's model-in-ID scheme |
| Reranking | reorder the fused top results | runtime | 2 | latency and memory locally | off by default in memsearch and Basic Memory |
| Named-entity recognition | find people, projects, tools without an LLM call | derived, feeds the facts log | 3 | names as the dedup key | GLiNER: 60.9 against 47.5 F1 zero-shot against ChatGPT ([arXiv 2311.08526](https://arxiv.org/abs/2311.08526)), GLiNER2 ([arXiv 2507.18546](https://arxiv.org/abs/2507.18546)); Cognee estimates 1.2 s against 35 s per 2,000-token chunk for GLiNER against an LLM on an M4 Pro (vendor) |
| Entity resolution | one canonical ID per real thing | record (aliases and merges in the log) | 3 | duplicate pages and nodes ("Acme" and "Acme Corp LLC") | an alias table; merges and their reversals recorded as decisions |
| Facts and time (bitemporal) | short claims, "what was true when" | record | 3 | deleting instead of invalidating | principle 4 |
| Contradiction flow | propose, decide, record | record (decisions in the log) | 3 | graph-wide candidate search; no undo | section 5 |
| Ontology (typed entities and predicates) | a small, fixed vocabulary of kinds and relations | record | 4 | absent: duplicates and untyped noise; too rigid: real entities rejected | Cognee grounds entities in an OWL or RDF ontology and flags the ungrounded ones ([grounding](https://www.cognee.ai/grounding-ai-memory), vendor) |
| Knowledge graph (extracted relations) | finding the evidence for multi-hop and "everything about X" questions | derived from the log and authored links | 4 | extraction noise; graph-wide invalidation | arXiv 2608.27925 found better evidence recall, not better answers |
| LLM wiki (synthesized pages) | model-written summary and concept pages over immutable sources | record, reviewed | 5 | one wrong summary cascading into many pages; stale links; duplicate entity pages; precise details lost | [Karpathy's gist](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) (2026-04-04: immutable raw sources, a model-owned wiki, a schema file, ingest, query and lint). Every page names its sources and write time; pages whose sources changed are flagged; a wiki page is one lane in the fusion, never the only one |
| Document and key-value stores (NoSQL) | server-side session checkpoints and JSON memory documents | not used locally | server deployments only | a second store with its own IDs | LangGraph's Redis and MongoDB backends ([docs](https://docs.langchain.com/oss/python/langgraph/add-memory)); locally, JSONL records and SQLite JSON columns cover the same need |

## 5. A reference local design (the end state)

This is the design with every phase built. Section 6 says which part is built when; Phase 0 alone is a complete, useful memory.

**Where memory lives.** Knowledge a project shares (its docs and vault) stays in the repository. Memory about working on it lives outside the repository, in the user's application home, one folder per project, plus a global folder. That is Claude Code's layout: auto memory in `~/.claude/projects/<project>/memory/` as a `MEMORY.md` index with one line per memory plus one topic file each, the first 200 lines or 25 KB of the index loaded at start, topic files read on demand, and four note types (user, feedback, project, reference) - from its memory documentation, read 2026-11-28 ([docs](https://code.claude.com/docs/en/memory)). Transcripts sit as JSONL in the same project folder and are swept after 30 days by default while memory is kept (search summaries of the official pages, not read directly). Follow the same shape - an index with a hard budget (start near Claude Code's 200 lines), topics on demand, a write time on every note - with one deliberate difference: here the transcript is the episode record that facts and summaries cite, so retention never deletes it. Retention moves old episodes out of the hot index (principle 11); only a purge removes a file. The project folder is named from the git root's path, as Claude Code encodes it; the global folder sits beside the project folders.

**The record (files):**
- `memory/MEMORY.md` and its topic files (the core profile and auto-memory).
- `sessions/<session>.jsonl` (episodes, scrubbed on write; the harness's transcript).
- `summaries/<session>.md` (session summaries).
- `documents/` (converted text, each with the original's checksum).
- `facts.jsonl` (the facts-and-decisions log: facts, invalidations, aliases, merges, reviews, tombstones), appended under a file lock.
- `review/` (the queue of facts waiting for the user), and the taxonomy and ontology files beside the notes.
- If the vault is a git repository, its history answers "what changed since"; otherwise each index pass records version changes per source.

**The index (one SQLite file, rebuildable from the record):**
- FTS5 over note sections, episode turns, summaries and document chunks.
- Links and backlinks at section level; entities and edges built from the log, each marked authored or extracted.
- Facts with valid-from, valid-to, recorded and expired columns, scope, span, source role and decider, loaded from `facts.jsonl`.
- A dependency table from every derived row to the source IDs and versions it cites.
- A layer registry: each layer, what it answers, its builder stamp and last refresh time. The entry point reads it to build the scope report.
- WAL mode, a busy timeout and short write transactions. A rebuild reads the record, writes a new file and renames it into place; appends made during a rebuild are picked up by the next refresh, and the scope report names the revision that was read.

**Vectors (phase 2), stamped:** one measured option is EmbeddingGemma-300M - a community benchmark on Apple silicon reports nDCG@10 0.891 at 33.5 embeddings per second (Q8 on Metal), and an MLX 8-bit port reports about 249 documents per second on an M5 Max at 1.8 GB (single sources, hardware-specific). For tens of thousands of chunks, exact search over vectors held in numpy is a reasonable start (house estimate, unmeasured); sqlite-vec is the in-SQLite option but is still pre-release (v0.1.10-alpha.4, last release 2026-05-18). Store the model name with every vector and rebuild them all when it changes.

**Cascade rules:**
- A source's version changes: its index rows are rebuilt, and facts citing the old version are marked "needs review" - a third state beside current and invalidated, never an automatic invalidation.
- A note is renamed: it is re-linked by content hash; its section IDs follow the new path, and an alias from old to new is logged.
- A note or document is deleted: its index rows go; facts citing only it are marked "needs review".
- An episode is purged: facts citing only it are retracted (a new row in the log), which also reverses the invalidations it caused.
- A fact is invalidated or retracted: profile and wiki entries citing it are flagged.
- The embedding model changes: every vector is rebuilt.
- The extractor model or prompt changes: nothing is replaced silently; a re-run on demand appends new facts with the new stamp, and old ones stay until reviewed.
- The taxonomy or ontology changes: a lint lists the tags and entities that no longer fit.

**Contradictions (phase 3):** a script proposes candidates - same canonical entity and predicate, overlapping validity, never a graph-wide search. For a fact that changes standing behavior, the user decides through the review queue; otherwise a model decides. Either way the decision is a new row in `facts.jsonl` with its evidence span and decider, and it can be reversed.

**Consolidation (phase 1):** a job started by the harness at session end or on an explicit command, never on a hidden timer. It writes the session summary and proposes fact candidates with citations, through the same write gates as any other write.

**Model lifecycle:** extraction, entity recognition and embedding are off by default and run in batches; a job checks free memory before loading a model and unloads it afterwards.

**Interfaces:** one retrieval entry point returns hits with their layer, source ID and scope; separate tools cover timeline, backlinks, exact read by ID and "what changed since"; writes go through three doors - append an episode (automatic), add a fact with its span (extraction), change the core profile or a standing rule (review queue); a rebuild command and a check that compares stamps and versions, so a stale index is reported, never trusted.

## 6. Build order (what is built when)

Each phase ships with the evaluation; a phase after 0 stays only if the evaluation shows it closes the gap it was added for.

- **Phase 0, the record and the baseline:** the record folders and their write paths (episodes, the core profile and auto-memory index, notes, the taxonomy file); the facts-and-decisions log file and the review queue, which phase 0 uses for reviews and purge tombstones before any fact is extracted; scrubbing on write; stable IDs and versions; the SQLite index with FTS5, section links and the recency lane; the dependency table, layer registry and scope report; the purge path; and the eval set and runner.
- **Phase 1, the obvious extensions:** session summaries and consolidation; auto-memory topic files; documents when they arrive; the code corpus when the agent works on code.
- **Phase 2, paraphrase:** vectors and, if order is the problem, reranking - when the eval shows paraphrase misses.
- **Phase 3, facts and time:** the facts log's extracted facts, entity recognition and resolution, bitemporal columns and the contradiction flow - when the eval shows misses on preferences, updates and temporal questions.
- **Phase 4, structure:** an ontology and extracted relations - when the eval shows multi-hop misses that evidence recall would fix.
- **Phase 5, synthesis:** LLM wiki pages, reviewed - when the user wants synthesized pages and the layers below are sound.

**The eval set.** Start with about 30 questions written by hand from the project's existing notes and history, and grow it from real misses as the system is used (an empty system has no history to mine). Label each by type: single fact, multi-hop, temporal, preference, knowledge update, abstention. The runner reports accuracy, tokens and latency per type, runs ablations (with and without vectors, facts and the extracted graph), and lists a sample of recent invalidations for the user to check. "Shows a gap" and "helps" are the builder's call from these numbers; set the threshold before running, not after.

## 7. Anti-patterns

- Embeddings as the only store or the only retrieval path.
- Extraction that replaces its source; summaries with no pointer back.
- Model-made facts or decisions kept only in a rebuildable index.
- Separate stores with separate IDs that can disagree about what is current; line numbers or content hashes as identity.
- Deleting a contradicted fact instead of invalidating it; graph-wide contradiction search; invalidation with no evidence and no undo.
- Comparing BM25 and cosine scores directly instead of fusing by rank.
- Re-embedding part of an index after a model change.
- Memory with no project scope; no purge path.
- Tool or document content reaching standing behavior without review.
- An always-loaded memory block that grows until it crowds out the task.
- A layer added because a system has it, not because the eval asked for it.
- Trusting a vendor's benchmark table as a ranking.

## 8. Projects worth knowing (checked 2026-11-28)

License and latest release from the GitHub API on 2026-11-28. Mechanisms from each project's README (MemPalace, read) or from secondary and vendor sources (the rest), as section 9 grades them.

| Project | License | Latest release | Layers and coordination | Note |
|---|---|---|---|---|
| [MemPalace](https://github.com/MemPalace/mempalace) | MIT | v3.12.0, 2026-11-12 | verbatim "drawers" in wings and rooms, a SQLite temporal entity graph, a pluggable vector backend; CLI, hooks and an MCP server; load-by-cost layers 0-3 | Its README corrected early launch claims; the headline recall is raw mode |
| [Graphiti](https://github.com/getzep/graphiti) | Apache-2.0 | v0.32.1, 2026-11-24 | episodes, entities, bitemporal fact edges with episode provenance | Open issues #1728 and #2165 (read 2026-11-28) |
| [Mem0](https://github.com/mem0ai/mem0) | Apache-2.0 | v2.2.1, 2026-09-25 | user, session and agent scopes; vector, keyword and entity retrieval; add-only since v2 | Graph drivers reportedly removed in v2 |
| [Letta](https://github.com/letta-ai/letta) | Apache-2.0 | 0.16.8, 2026-05-14 | from in-context memory blocks to a git-backed markdown directory | Status of the older tiers disputed |
| [Hindsight](https://github.com/vectorize-io/hindsight) | MIT | v1.3.0, 2026-11-24 | four parallel recall strategies (semantic, keyword, graph, temporal) fused and reranked, on Postgres | Paper arXiv 2512.12818 |
| [Cognee](https://github.com/topoteretes/cognee) | Apache-2.0 | v1.6.11, 2026-11-26 | remember, recall, forget, improve over SQLite, LanceDB and Kuzu; optional ontology grounding and GLiNER extraction | |
| [memsearch](https://github.com/zilliztech/memsearch) | MIT | v0.4.26, 2026-11-25 | markdown canonical, droppable index, chunk IDs from source span and model | Runs on Milvus |
| [nod](https://github.com/n8n-io/nod) (added 2026-12-02) | Apache-2.0 | nod-v0.10.6, 2026-12-01 | Five note areas in one JSON document on Postgres (capped at 256 KiB, archive evicted first) plus raw messages under full-text search. Owner-only write path: every op cites an owner message, an inferred fact needs a verbatim quote, supersession archives with a `by` link. Deterministic token search, then an LLM planner and ranker over server-supplied candidates | Source-read at `7539e18`. LongMemEval-S 93.2% is n8n's own figure with no run records in the repo. Valid-time fields are stored but not queried |
| [Basic Memory](https://github.com/basicmachines-co/basic-memory) | **AGPL-3.0** | v1.0.0, 2026-10-29 | markdown entities with observations and typed relations, SQLite index, keyword, vector or hybrid search | License matters for anything shipped |

## 9. Evidence and how much to trust it

- **Primary, read in code:** nod's memory store, write path and recall (`7539e18`, 2026-12-02). Its benchmark figures are vendor-grade, like the rest.
- **Primary, read in full:** MemPalace's README and `layers.py`, memsearch's architecture page, Graphiti issues #1728 and #2165, Claude Code's memory page, Codex's memories page, Karpathy's gist, GitHub API facts.
- **Primary, partly read:** arXiv 2608.27925 (abstract), arXiv 2609.00006 (through a summarizer), arXiv 2607.24882 (about 27,000 characters unread), arXiv 2605.05242 (abstract), both chunking papers and both GLiNER papers (read through search and abstract pages), LangGraph's memory docs.
- **Secondary or snippet-level:** Graphiti's field names, Letta's markdown move, Mem0 v2 details, the mechanism columns for Hindsight, Cognee and Basic Memory, MemoryAgentBench conflict figures, the judge-leniency audit, AgentIR, AMA-Bench, MemFlow, the re-embedding result, embedding throughput, Claude Code transcript paths and retention, the LLM-wiki failure reports (practitioner write-ups, and a gist comment reporting 0.64 against 0.89 for a retrieval pipeline on precise questions).
- **Vendor:** every LoCoMo, LongMemEval and BEAM leaderboard number; Cognee's ontology and GLiNER speed figures. Scores for the same system differ across papers by judge, answer model and token budget.
- **Failure classes named in the literature:** poisoning at ingestion, drift in consolidation and conflict at retrieval ([arXiv 2603.11768](https://arxiv.org/abs/2603.11768)); errors amplified when an early resolution is carried forward unchecked ([arXiv 2607.18316](https://arxiv.org/abs/2607.18316), summary only).
- **Open signals:** one vendor reports a single agent-chosen search tool scoring 0.584 against a fixed embedding pipeline whose score was not captured (Tiger Data); "The Fusion Tax" (arXiv 2610.30612, on when hybrid retrieval hurts) was found and not read.
- **Not found:** an independent head-to-head of layered against single-method memory by question type; an independent test of agent-chosen tools against fixed fusion; a published design combining stable identity, model stamps and bitemporal facts with provenance. Section 5 combines them on the strength of the principles; section 6 is how to test that on your own memory.
