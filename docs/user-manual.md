<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# User Manual: Research AI Assistant

## Overview

Research AI Assistant is a web application for exploring researchers and organizations at Utrecht University. It combines data from Ricgraph with an AI language model to provide summaries, profiles, and connection overviews.

The interface has three panels: search and prompts on the left, AI output in the middle, and connections on the right.

## Search

Type a name in the search bar. Suggestions appear as you type. Click one to select it. Both persons and organizations are searchable.

## AI Prompts

Select a person or organization, then choose a prompt from the left panel:

| Person | Organization |
| --- | --- |
| Executive Summary | Executive Summary |
| Narrative Profile | Narrative Profile |
| NWO Style CV | — |
| Top 5 Collaborating Organizations | Related Organizations |
| Top Collaboration Partners | Top Collaborating People |
| Recent Publications | Recent Publications |

Click **Ask the LLM** to generate output. Click **Stop** to cancel. You can also type a custom question in the text field and click **Ask the LLM**.

Generated output appears in the middle panel. The **Sources in text** section below the output lists which database entries were used.

## Connections

The right panel shows connections for the selected entity.

**Person:** Collaborators, Publications, Organizations

**Organization:** Members, Publications, Organizations

Click **Load more** to load additional results.

### Sorting and Filtering

Publications can be sorted by year or title, and filtered by year range. Use the filter icon on the Publications tab to expand these options.

Collaborators, members, and organizations can be sorted by name (A–Z or Z–A).

### DOI Links

Each publication has two icon buttons: one copies the DOI to clipboard and one opens it in a new tab.

## Language

Both Dutch and English search queries are supported. Results include publications in any language.
