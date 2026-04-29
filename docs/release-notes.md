<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Release Notes: Research AI Assistant

## Realized Functionality

**Search**
- Autocomplete search for persons and organizations via Ricgraph
- Cross-lingual retrieval: Dutch and English queries work against the same index

**Connections**
- Per-entity overview of collaborators, publications, organizations, and members
- Pagination with load-more for all connection types
- Sort and filter for publications (by year, title)
- Sort by name for collaborators, members, and organizations
- DOI copy and open-in-new-tab per publication

**AI Prompts**
- Six AI prompts: Executive Summary, Narrative Profile, NWO Style CV (persons only), Top Collaborating Organizations, Top Collaboration Partners, Recent Publications
- Custom free-text prompt input
- Streamed output with inline source citations
- Stop button to cancel generation

**General**
- Dutch and English UI
- Resizable panels

## Known Issues

- **Desktop only.** The application is not optimized for mobile screens.
- **AI quality depends on data completeness.** Publications without abstracts are not included in AI context, which may result in incomplete summaries.
- **AI hallucination.** The language model may occasionally produce inaccurate statements despite prompt-level mitigations.
- **Search limited to harvested data.** Only entities present in the Ricgraph database are searchable. Data freshness depends on harvest frequency.
