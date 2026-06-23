# How this site works

Research AI Assistant is meant to help you explore colleagues, research groups, and publication context at Utrecht University. The underlying information comes from research records that have been combined into one dataset.

## Getting started

1. On the home page, use the search field to find a person or a research group.
2. Open a result to go to that profile.
3. On the profile page, prompts are grouped into categories in the main column at the center of the screen. Select a category to open it, choose a prompt, and the answer streams into that same column. Search stays in the page header. The Connections panel on the right shows structured lists from the records.

## Search

Start typing a name or group title in the search field. Suggestions appear as you refine the query. You can open either a person or an organization. The same search field stays in the header on profile pages so you can switch entities without going back to the home page first.

## Where the research records come from

- **Pure**, Utrecht University's research information system. It holds people, research groups, and publications as the university registers them.
- **OpenAlex**, a large open catalogue of scholarly works. This site uses it mainly for abstracts and additional publication metadata alongside Pure.
- **The harvest pipeline**, which collects metadata from Pure, OpenAlex, and other connected catalogues, links and deduplicates it, and loads the result into the live dataset the assistant reads.

## The language model

The answer text is produced by a large language model (LLM): software trained on broad text so it can write clear prose. For each request, the site sends only the excerpts it has just gathered for you, together with your button choice and settings. The model does not browse the open web.

It is instructed to stay within that material. If the records are silent on a topic, the answer should say so rather than fabricating detail.

## Layout

On a wide view you have a central column for the prompt categories and the assistant output, and Connections in a panel on the right. The search field stays in the header so you can move to another person or group without returning to the home page first.

On a phone or a narrow window the same elements are still available. Connections may open as a side sheet or sit behind a control, and the prompt strip can stay collapsed until you expand it. Only the layout changes.

Once you have generated at least one answer, the prompt row usually sits below the scrollable output in the main column. On smaller screens it appears as a compact tray in that position and may start folded so you can expand it when needed.

## The Connections panel

The right-hand panel is titled Connections. It is organised into sections you can expand or collapse.

- **Collaborators** on a person's page: split into **Internal colleagues** (UU staff) and **External collaborators** (co-authors outside the university), each with optional sorting.
- **Members** on a group's page: people linked to that group, with optional sorting.
- **Publications**: the publication list, with year range and sort order. Several prompts use the same year range you set here (see below).
- **Organizations**: split into **UU organizations** and **External organizations**, each with optional sorting.
- **Sources in text**: appears once the assistant has produced text. It lists people and organizations the model referred to by name in that output, with links to their profiles when the site can match them.

The figures in those lists come from the stored dataset, not from unsourced model output.

Long lists load in steps. Where you see the Load more control, use it to fetch additional rows for that section.

Under Publications you can sort by year or by title. Open the filter control on that section to set the year range and any other filter options offered there. Collaborators, members, and organizations can each be sorted by name (A to Z or the reverse).

Each publication row includes two actions for the DOI: one copies the DOI to the clipboard, and one opens the DOI in a new browser tab.

## When you press a prompt button

1. The site selects the relevant material from the dataset (co-authorship, titles linked to this profile, and so on). When someone has a very large publication set, the site may prioritise the items that best match your question and settings.
2. That material is sent, with fixed instructions, to an AI service on university systems that runs the model. The model may only use what was sent with your request.
3. The answer then streams into the same main column as it is produced.

Stop ends generation early if you no longer need the rest of the text.

## Prompt categories

Prompts are grouped into four categories. Select a category name to open it, then choose a prompt and run it.

- **Profiles & Summaries** — Narrative Profile, NWO Style CV.
- **Collaborations** — Top Collaborating Organizations, Top External Collaboration Partners, External Collaborations on Subject, Suggest External Partners.
- **Publications** — Recent Publications, Recent Publications on Topic, All Output on Subject, Top 5 Research Topics.
- **General** — Find Experts on Topic (organizations only).

Some prompts require a topic to be filled in before they can run; these are marked in the category panel.

## Optional topic line

Several prompts accept or require a topic (for example: heart disease, climate, education).

For **Narrative Profile**, the topic line shapes tone and emphasis. The text should reflect that theme where the publications support it, and state clearly when they do not. It should not suggest a link that the data do not support.

For **Recent Publications**, the topic line influences which papers are foregrounded before the model writes them up. If you also set a year range under Publications in Connections, that range narrows the pool.

For **NWO Style CV**, the topic line is ignored so the CV stays aligned with the same broad publication set as the profile.

For **Top Collaborating Organizations** and **Top External Collaboration Partners** (and their organization equivalents), the topic line does not affect ranking. Rankings come from stored counts; the model's role is mainly to turn that fixed order into readable prose.

The following prompts require a topic and will not run without one:

- **Recent Publications on Topic** — filters to publications matching the topic.
- **All Output on Subject** — lists all relevant output across the entity's catalogue.
- **Top 5 Research Topics** — identifies the top research areas from publications on the topic.
- **External Collaborations on Subject** — ranks external partners by shared publications on the topic.
- **Find Experts on Topic** — finds organization members who work on the topic (organizations only).

## Choosing years for papers

Under Publications in Connections you can set a year range. That range is applied to the narrative profile, the CV, and recent publications. It does not change the prompts that rank collaborators and organizations, because those rank people and organizations rather than publication years.

## What each button asks for

Button labels may look similar for a person and for a group, but the lists behind them follow different rules, by design. In each case the sentences you read are generated by the model from the facts the site attached to your choice.

### Narrative Profile

An accessible overview of the research focus, notable papers where the records list them, institutional context, and collaboration patterns, written in plain language for a general audience. Small markers in the text may point to publication titles collected at the bottom. Available for a person or an organization.

### NWO Style CV

A CV-style layout with sections such as research lines, selected publications, workplaces, and collaborations. Offered for a person only, not for a group.

### Top Collaborating Organizations / Related Organizations

For a person, **Top Collaborating Organizations**: institutions with shared publications, ordered by the number of shared papers in the dataset.

For an organization, **Related Organizations**: other groups that share people with yours, ordered by the number of shared people the dataset shows.

The order is determined by those counts. The model should not add partners or change the ranking.

### Top External Collaboration Partners / Top External Collaborating People

For a person, **Top External Collaboration Partners**: co-authors ranked by how many shared papers appear in the dataset.

For an organization, **Top External Collaborating People**: people outside the group who publish with members of the group, ranked in the same way.

The numbers reflect what the dataset stores. The model is expected to preserve them.

### Recent Publications

A compact overview of recent work: titles, years, authors, and short blurbs when an abstract exists in the records. With a topic in the line, papers that fit the theme are emphasized; with the line empty, newer work is preferred. Available for a person or an organization.

### Recent Publications on Topic

Lists recent publications that match the topic you enter, sorted newest first. Use this when you want a focused view of recent work on a specific subject. Requires a topic. Available for a person or an organization.

### All Output on Subject

Lists every publication in the entity's catalogue that is relevant to the topic you enter. Use this when you want a broad overview of everything on a subject rather than just the most recent items. Requires a topic. Available for a person or an organization.

### Top 5 Research Topics

Identifies the five research areas this entity is most active in, based on publication titles and abstracts in the dataset. Requires a topic. Available for a person or an organization.

### External Collaborations on Subject

Lists and ranks external collaboration partners by the number of shared publications on the topic you enter. Requires a topic. Available for a person or an organization.

### Suggest External Partners

For a person, suggests external researchers whose publications cover similar topics. For an organization, lists external people who co-publish most often with members of the group. Available for a person or an organization.

### Find Experts on Topic

Finds members of the selected organization who work most closely on the topic you enter, based on their publications in the dataset. Requires a topic. Available for organizations only.

## Reading the answer safely

The model is guided to stay within the retrieved material. When there is too little to work with, the answer should say so rather than padding with speculation.

An output may include references to publication titles. When the model uses numbered citations, the list at the bottom links those numbers to the records they refer to. When an answer is finished, you will see that source list under the output; you can click entries for more detail.

In the generated text, highlighted names of people or groups are usually links, so you can open another profile without a new search.

Each finished answer block includes a delete button if you wish to remove that turn.

## Language and search

You can search in Dutch or in English. Publication titles and other metadata in Connections may appear in any language, depending on how they were registered in the source systems.

## When the details matter

Even a carefully constrained model can miss a nuance or misstate a small fact. Please treat these answers as a draft to support your reading, not as a substitute for your own judgement. Where outcomes matter (grants, committees, communications about people's work, or similar), it is worth double-checking important names, numbers, and claims against the original sources, as you would outside this tool.
