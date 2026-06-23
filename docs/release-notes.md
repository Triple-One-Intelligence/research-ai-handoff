<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Release Notes: Research AI Assistant

## Realized Functionality

**Search**
- Autocomplete search for persons and organizations (typed Neo4j graph with fulltext + vector indexes)
- Cross-lingual retrieval: Dutch and English queries work against the same index

**Connections**
- Per-entity overview of collaborators, publications, organizations, and members
- Pagination with load-more for all connection types
- Sort and filter for publications (by year, title)
- Sort and filter by name for collaborators, members, and organizations
- Internal/external split for collaborators and organizations (UU vs non-UU)
- DOI copy and open-in-new-tab per publication
- Publication detail panel: abstract, authors, category

**AI Prompts**
- Eleven AI pipelines: Executive Summary, NWO Style CV (persons only), Top Collaborating Organizations, Top Collaborators, Recent Publications, Recent Publications by Topic, Output Matching on Subject, Top Research Topics, Top External Collaborations on Subject, External Collaboration Partners, Topic Experts (organizations only)
- Topic input for topic-focused pipelines
- Streamed output with inline source citations
- Stop button to cancel generation
- Thinking mode (chain-of-thought, default on for narrative pipelines)
- Hybrid retrieval: vector search RRF-fused with BM25 fulltext for better short-query recall

**Developer / Demo**
- Debug panel per answer: timings, retrieval audit (vector/fulltext `match_type`), exact prompt
- Model picker and thinking toggle in demo mode (`DEMO_MODE=true`)
- `PIPELINE_DEBUG` flag to stream retrieval internals over SSE

**General**
- Dutch and English UI
- Resizable panels
- Bronze/silver/gold data pipeline: typed Neo4j graph built offline from a raw HTTP+embedding cache

## Known Issues

- **Desktop only.** The application is not optimized for mobile screens.
- **AI quality depends on data completeness.** Publications without abstracts are down-weighted in retrieval; title-only items are marked `weak_embedding=true`.
- **AI hallucination.** The language model may occasionally produce inaccurate statements despite prompt-level mitigations.
- **Search limited to harvested data.** Only entities present in the graph are searchable. Data freshness depends on harvest and silver rebuild frequency.
