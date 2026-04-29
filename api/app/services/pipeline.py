# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import asyncio
import contextvars
import json
import logging
import time
from typing import Annotated

from fastapi import Depends
from fastapi.responses import StreamingResponse

from app.config import settings
from app.dependencies import ConnectionsRepoDep, PublicationsRepoDep
from app.prompts import (
    SYSTEM_PROMPT,
    SYSTEM_PROMPT_RANKED,
    get_labels,
    get_summary_system_prompt,
)
from app.schemas.ai import EntityRef
from app.schemas.connections import (
    DEFAULT_ORGANIZATIONS_SORT,
    DEFAULT_PEOPLE_SORT,
    PUBLICATION_YEAR_DEDUP_FALLBACK,
    PUBLICATION_YEAR_MISSING_FALLBACK_DESC,
)
from app.services.ai import AIService, build_llm_payload
from app.services.interfaces import AbstractPipelineService
from app.utils.budget import data_budget, fit_publications, fit_ranked_lines, tokens
from app.utils.formatters import clean_name, format_organizations, format_publications
from app.utils.streaming import iter_sse_payloads

log = logging.getLogger(__name__)

# AIServiceDep is defined here rather than in dependencies.py because moving it there
# would create a circular import: dependencies.py → services/ai.py → dependencies.py.
AIServiceDep = Annotated[AIService, Depends()]
SUMMARY_MAX_TOKENS = 300


async def _timed_coro(label: str, coro):
    """Await a coroutine and capture its wall time in both channels.

    Writes to the debug sink (surfaced in the DebugPanel's Timings table) and, when
    RAG_TIMING is enabled, also emits the structured rag_timing log line. `label`
    describes the step itself (e.g. "graph_fetch", "pub_fetch") — pick something that
    reads naturally as both a log phase and a DebugPanel timings key.
    """
    t0 = time.perf_counter()
    result = await coro
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if settings.RAG_TIMING:
        log.info("rag_timing phase=%s elapsed_ms=%.1f", label, elapsed_ms)
    record_timing(f"{label}_ms", elapsed_ms)
    return result


# Graph-first threshold for executive_summary/cv: entities with this many publications or
# fewer get the full graph set included in the prompt (lossless), skipping vector search.
# Above the threshold we fall back to vector search + HyDE to select the most relevant docs.
_GRAPH_FIRST_THRESHOLD = 10

# Number of recent publication titles passed to HyDE as vocabulary grounding.
# More than a few adds prompt size without improving the hypothetical abstract.
_HYDE_TITLE_SEED = 5

# Hard cap on recent_publications so the LLM never sees a long list of metadata-only
# entries — at low temperature it pattern-completes such lists into fabricated years.
_RECENT_PUBS_CAP = 15

# Pool cap for the initial publications fetch used by executive_summary/cv. The pool
# serves three purposes: (1) trigger the graph-first threshold check, (2) supply up to
# _HYDE_TITLE_SEED recent titles to HyDE, (3) feed graph-first mode when the count is
# at or below the threshold. Doubling the threshold gives headroom for the graph-first
# branch without bloating the prompt when vector search ends up selecting the docs.
_SUMMARY_PUB_POOL = max(_GRAPH_FIRST_THRESHOLD * 2, 20)

# Pool cap for the top_organizations / top_collaborators ranked lists. The prompts ask
# for ~5 entries; a 3× margin gives the LLM enough comparison context to handle close
# ties at the cutoff without flooding the prompt with long low-signal tails.
_RANKED_LIST_POOL = 15

# Upper bound on the collaborator/member list embedded in executive_summary prose context.
# Synthesis only needs a few concrete names to anchor sentences — beyond ~10 the extra
# names rarely appear in the output yet still cost prompt tokens and LLM decode time.
_GRAPH_SECTION_LIMIT = 10

# Per-abstract character cap applied when building publication blocks. Real abstracts
# can run 1500+ characters where the opening 500-800 carry nearly all the topical signal
# used for synthesis; the rest is usually dense method detail. Trimming keeps the gist
# while meaningfully cutting prompt size on retrieval-heavy pipelines.
_ABSTRACT_MAX_CHARS = 800


# Per-request debug sink. The router sets this to a dict when PIPELINE_DEBUG is on; the
# context builders write retrieval internals into it. A ContextVar keeps concurrent
# requests isolated without threading an extra argument through every helper.
_debug_sink: contextvars.ContextVar[dict | None] = contextvars.ContextVar("pipeline_debug_sink", default=None)


def set_debug_sink(sink: dict | None) -> contextvars.Token:
    return _debug_sink.set(sink)


def reset_debug_sink(token: contextvars.Token) -> None:
    _debug_sink.reset(token)


def _dbg(key: str, value) -> None:
    sink = _debug_sink.get()
    if sink is not None:
        sink[key] = value


# Public alias so other services (ai.py) can write to the same sink without reaching
# into a private name. Same semantics as _dbg.
record_debug = _dbg


def record_timing(key: str, elapsed_ms: float) -> None:
    """Record a named stage duration into the debug sink's `timings` bucket.

    Independent of RAG_TIMING: that flag controls structured log.info lines; this writes
    into the SSE `debug` frame so the DebugPanel's Timings table picks it up. Public so
    `services.ai` can call through (lazy import at call-site to avoid circular loading).
    No-op when the sink is not set.
    """
    sink = _debug_sink.get()
    if sink is None:
        return
    timings = sink.setdefault("timings", {})
    # Round to 1dp — sub-ms precision is noise across a networked pipeline.
    timings[key] = round(float(elapsed_ms), 1)


def _summary_pub_kwargs(year_from: int | None, year_to: int | None) -> dict:
    """Keyword args for the full-publications fetch used by executive_summary/cv.

    Uses year_desc sort so the HyDE title-seed picks the most recent titles,
    which carry the strongest signal for current research focus.
    """
    return dict(
        sort="year_desc",
        limit=_SUMMARY_PUB_POOL,
        dedup_year_fallback=PUBLICATION_YEAR_DEDUP_FALLBACK,
        year_fallback=PUBLICATION_YEAR_MISSING_FALLBACK_DESC,
        year_from=year_from,
        year_to=year_to,
        cursor_has_year=None,
        cursor_year=None,
        cursor_key=None,
        cursor_doi=None,
    )


# Assembles the full system prompt sent to the LLM: base rules + entity context + data sections.
# Sections are joined with double newlines so the LLM sees clean paragraph breaks between blocks.
# None/empty sections are filtered out so the LLM never sees blank headings with no content.
# `system_prompt` defaults to SYSTEM_PROMPT; graph-only pipelines pass SYSTEM_PROMPT_RANKED
# to skip citation/DOI/Sources rules that do not apply to their output.
def _build(entity: EntityRef, *sections: str, system_prompt: str = SYSTEM_PROMPT) -> str:
    return "\n\n".join([system_prompt, entity.context_text(), *filter(None, sections)])


# Formats fitted publication strings as numbered Document blocks that the LLM can cite by index.
# The numbering matches the citation format in SYSTEM_PROMPT: (Source: [1]), (Source: [2]), etc.
def _pub_blocks(fitted: list[str]) -> str:
    return "\n\n".join(f"Document [{i + 1}]\n{block}" for i, block in enumerate(fitted))


# Annotates a ranked-section label with the actual entry count. The SYSTEM_PROMPT_RANKED
# "RANKED LIST RULES" rely on this: when the LLM sees "(complete list: 3 entries)" it can't
# claim a fuller list than what's present, and won't pad to meet a requested "top N".
def _ranked_header(label: str, n: int) -> str:
    return f"{label} (complete list: {n} {'entry' if n == 1 else 'entries'})"


# Splits a publication into (core_text, abstract_text) so the budget fitter can strip
# abstracts before dropping whole entries when the context window is tight.
# Fields are omitted entirely when None/empty rather than emitting "Title: None" noise.
# Abstracts exceeding _ABSTRACT_MAX_CHARS are truncated at a word boundary with an
# ellipsis marker — the opening carries the topical signal used for synthesis, and the
# dense method tail mostly inflates prompt tokens.
def _pub_entry(
    doi: str,
    title: str | None,
    year: int | None,
    category: str | None,
    abstract: str,
) -> tuple[str, str]:
    if abstract and len(abstract) > _ABSTRACT_MAX_CHARS:
        cut = abstract.rfind(" ", 0, _ABSTRACT_MAX_CHARS)
        abstract = (abstract[: cut if cut > 0 else _ABSTRACT_MAX_CHARS]).rstrip() + "…"
    return (
        "\n".join(
            filter(
                None,
                [
                    f"DOI: {doi}",
                    f"Title: {title}" if title else None,
                    f"Year: {year}" if year else None,
                    f"Category: {category}" if category else None,
                ],
            )
        ),
        f"Abstract: {abstract}" if abstract else "",
    )


# The graph deduplication logic picks the newest DOI as the representative, but abstracts are
# stored on individual DOI nodes. A representative may lack an abstract while one of its merged
# versions has one, so we check all version DOIs before giving up.
def _find_abstract(pub, abstracts: dict[str, str]) -> str:
    if pub.doi in abstracts:
        return abstracts[pub.doi]
    for v in pub.versions or []:
        if v.get("doi") in abstracts:
            return abstracts[v["doi"]]
    return ""


class PipelineService(AbstractPipelineService):
    def __init__(
        self,
        repo: ConnectionsRepoDep,
        publications: PublicationsRepoDep,
        ai: AIServiceDep,
    ):
        self.repo = repo
        self.publications = publications
        self.ai = ai

    # asyncio.gather runs both repo calls concurrently to minimise latency. Each call uses
    # asyncio.to_thread because the Neo4j driver is synchronous — to_thread offloads the
    # blocking call to a thread pool so it does not stall the async event loop.

    # Fetches affiliations and top collaborators for a person entity.
    # These form the "graph context" section of the executive summary prompt —
    # structured data about who the person works with, separate from their publications.
    async def _person_graph_sections(self, entity_id: str, language: str) -> list[str]:
        affiliations_rows, collabs = await asyncio.gather(
            asyncio.to_thread(
                self.repo.get_person_organizations,
                entity_id,
                sort=DEFAULT_ORGANIZATIONS_SORT,
                limit=_GRAPH_SECTION_LIMIT,
                cursor_name=None,
                cursor_org_id=None,
            ),
            asyncio.to_thread(
                self.repo.get_person_collaborators_ranked,
                entity_id,
                limit=_GRAPH_SECTION_LIMIT,
            ),
        )
        labels = get_labels(language)
        sections = []
        if affiliations_rows:
            affiliations = format_organizations(affiliations_rows)
            sections.append(
                labels.section_affiliations + "\n" + "\n".join(f"  - {org.name}" for org in affiliations if org.name)
            )
        if collabs:
            sections.append(
                labels.section_top_collaborators
                + "\n"
                + "\n".join(f"  - {clean_name(r['rawName'])} ({r['sharedPubs']} shared publications)" for r in collabs)
            )
        return sections

    # Fetches members and related organisations for an organisation entity.
    # Equivalent to _person_graph_sections but for the organisation graph context.
    async def _org_graph_sections(self, entity_id: str, language: str) -> list[str]:
        members_rows, orgs = await asyncio.gather(
            asyncio.to_thread(
                self.repo.get_org_members,
                entity_id,
                sort=DEFAULT_PEOPLE_SORT,
                limit=_GRAPH_SECTION_LIMIT,
                cursor_name=None,
                cursor_author_id=None,
            ),
            asyncio.to_thread(
                self.repo.get_org_related_orgs_ranked,
                entity_id,
                limit=_GRAPH_SECTION_LIMIT,
            ),
        )
        labels = get_labels(language)
        sections = []
        if members_rows:
            sections.append(
                labels.section_members
                + "\n"
                + "\n".join(f"  - {clean_name(r.get('rawName'))}" for r in members_rows if r.get("rawName"))
            )
        if orgs:
            sections.append(
                labels.section_related_orgs
                + "\n"
                + "\n".join(f"  - {r['name']} ({r['sharedMembers']} shared members)" for r in orgs)
            )
        return sections

    async def executive_summary_context(
        self,
        entity: EntityRef,
        prompt: str,
        language: str = "en",
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> str:
        """Graph-first for few-pub entities; vector search + HyDE otherwise.

        Small entities (≤ _GRAPH_FIRST_THRESHOLD publications) benefit from having their
        complete publication list in context — vector search would drop relevant docs with
        no upside. Larger entities need vector search to select the top-k most relevant,
        and HyDE (a generated hypothetical abstract) improves that selection's recall.
        year_from/year_to mirror the right-panel filter so the LLM only sees publications
        the user would currently be viewing.
        """
        t_pipeline0 = time.perf_counter()
        # Kick off the full-publications fetch and graph sections concurrently so HyDE
        # can start as soon as the titles are known.
        pub_method = self.repo.get_person_publications if entity.type == "person" else self.repo.get_org_publications
        pub_task = asyncio.create_task(
            _timed_coro("pub_fetch", asyncio.to_thread(pub_method, entity.id, **_summary_pub_kwargs(year_from, year_to)))
        )
        graph_fetch_coro = (
            self._person_graph_sections(entity.id, language) if entity.type == "person" else self._org_graph_sections(entity.id, language)
        )
        graph_task = asyncio.create_task(_timed_coro("graph_fetch", graph_fetch_coro))

        raw_pub_rows = await pub_task
        publications = format_publications(raw_pub_rows)

        # If we'll need vector search, launch HyDE now (in parallel with graph_sections).
        # Seeding with recent titles lets the hypothetical abstract land in the right vocabulary.
        hyde_task: asyncio.Task[str] | None = None
        if len(publications) > _GRAPH_FIRST_THRESHOLD:
            context_titles = [pub.title for pub in publications[:_HYDE_TITLE_SEED] if pub.title]
            hyde_task = asyncio.create_task(
                self.ai.generate_hypothetical_document(prompt, entity, context_titles=context_titles)
            )

        graph_sections = await graph_task
        if settings.RAG_TIMING:
            log.info(
                "rag_timing phase=executive_summary total_setup_ms=%.1f entity_type=%s",
                (time.perf_counter() - t_pipeline0) * 1000.0,
                entity.type,
            )
        graph_text = "\n\n".join(graph_sections)
        # Reserve tokens for the graph text first, then give the remainder to publications.
        # This ensures the structured graph context always fits, and publications fill what's left.
        pubs_budget = max(0, data_budget(entity, prompt) - tokens(graph_text))

        _dbg("pipeline", "executive_summary")
        _dbg("entity", {"id": entity.id, "type": entity.type, "label": entity.label})
        _dbg("year_filter", {"from": year_from, "to": year_to})
        _dbg("graph_pub_count", len(publications))
        _dbg("graph_first_threshold", _GRAPH_FIRST_THRESHOLD)

        if len(publications) <= _GRAPH_FIRST_THRESHOLD:
            # Graph-first: include every publication the entity has, with abstracts resolved.
            _dbg("retrieval_strategy", "graph_first")
            _dbg("hyde_used", False)
            _dbg(
                "hyde_reason",
                f"skipped: {len(publications)} publications ≤ threshold {_GRAPH_FIRST_THRESHOLD} "
                "(graph-first is lossless on small sets)",
            )
            all_dois = [pub.doi for pub in publications]
            for pub in publications:
                if pub.versions:
                    all_dois.extend(v["doi"] for v in pub.versions if v.get("doi"))
            t_abs0 = time.perf_counter()
            abstracts = await asyncio.to_thread(self.publications.find_abstracts_by_doi, all_dois)
            record_timing("abstracts_fetch_ms", (time.perf_counter() - t_abs0) * 1000.0)
            pubs_data = [
                _pub_entry(pub.doi, pub.title, pub.year, pub.category, _find_abstract(pub, abstracts))
                for pub in publications
            ]
            _dbg("publications", [
                {
                    "doi": pub.doi, "title": pub.title, "year": pub.year, "category": pub.category,
                    "abstract_present": bool(_find_abstract(pub, abstracts)),
                }
                for pub in publications
            ])
        else:
            # Vector search + HyDE: select top-10 most semantically relevant documents.
            _dbg("retrieval_strategy", "vector_hyde")
            _dbg("hyde_used", True)
            _dbg(
                "hyde_reason",
                f"used: {len(publications)} publications > threshold {_GRAPH_FIRST_THRESHOLD} "
                "(vector + HyDE selects top-k)",
            )
            t_hyde0 = time.perf_counter()
            hyde_text = await hyde_task if hyde_task else None
            record_timing("hyde_generation_ms", (time.perf_counter() - t_hyde0) * 1000.0)
            _dbg("hyde_text", hyde_text)
            similar = await self.ai.get_similar_publications(
                prompt, entity, top_k=10,
                hyde_text=hyde_text,
                year_from=year_from,
                year_to=year_to,
            )
            pubs_data = [
                _pub_entry(
                    pub["doi"],
                    pub.get("title"),
                    pub.get("year"),
                    pub.get("category"),
                    pub.get("abstract") or "",
                )
                for pub in similar
            ]
            _dbg("publications", [
                {
                    "doi": d.get("doi"), "title": d.get("title"), "year": d.get("year"),
                    "category": d.get("category"), "abstract_present": bool(d.get("abstract")),
                    "score": d.get("score"),
                }
                for d in similar
            ])

        t_fit0 = time.perf_counter()
        fitted = fit_publications(pubs_data, pubs_budget)
        if settings.RAG_TIMING:
            log.info(
                "rag_timing phase=executive_summary budget_fit_ms=%.1f pubs_in=%d blocks_out=%d",
                (time.perf_counter() - t_fit0) * 1000.0,
                len(pubs_data),
                len(fitted),
            )
        _dbg("pubs_stripped_from_budget", max(0, len(pubs_data) - len(fitted)))
        labels = get_labels(language)
        return _build(
            entity,
            graph_text,
            _pub_blocks(fitted) if fitted else labels.fallback_no_abstracts,
        )

    async def cv_context(
        self,
        entity: EntityRef,
        prompt: str,
        language: str = "en",
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> str:
        """CV uses the same retrieval context as the executive summary."""
        return await self.executive_summary_context(entity, prompt, language, year_from, year_to)

    async def layman_summary_context(
        self,
        entity: EntityRef,
        prompt: str,
        language: str = "en",
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> str:
        """Layman summary uses the same retrieval context as the executive summary."""
        return await self.executive_summary_context(entity, prompt, language, year_from, year_to)

    async def top_organizations_context(self, entity: EntityRef, prompt: str, language: str = "en") -> str:
        """Graph only — orgs ranked by shared publications (person) or shared members (org)."""
        _dbg("pipeline", "top_organizations")
        _dbg("entity", {"id": entity.id, "type": entity.type, "label": entity.label})
        _dbg("retrieval_strategy", "graph_ranked")
        _dbg("hyde_used", False)
        _dbg("hyde_reason", "not applicable: ranked-list pipeline (no vector search)")
        budget = data_budget(entity, prompt)
        labels = get_labels(language)
        t0 = time.perf_counter()
        if entity.type == "person":
            # For a person: organisations they have co-published with, ranked by shared pub count.
            orgs = await asyncio.to_thread(
                self.repo.get_person_collab_organizations,
                entity.id,
                limit=_RANKED_LIST_POOL,
            )
            fitted = fit_ranked_lines(
                [f"{i + 1}. {r['name']} ({r['sharedPubs']} shared publications)" for i, r in enumerate(orgs)],
                budget,
            )
            section = (
                _ranked_header(labels.section_collab_orgs_ranked, len(fitted)) + "\n" + "\n".join(fitted)
                if fitted else labels.fallback_no_collab_orgs
            )
        else:
            # For an organisation: other organisations that share members, ranked by shared member count.
            orgs = await asyncio.to_thread(
                self.repo.get_org_related_orgs_ranked,
                entity.id,
                limit=_RANKED_LIST_POOL,
            )
            fitted = fit_ranked_lines(
                [f"{i + 1}. {r['name']} ({r['sharedMembers']} shared members)" for i, r in enumerate(orgs)],
                budget,
            )
            section = (
                _ranked_header(labels.section_related_orgs_ranked, len(fitted)) + "\n" + "\n".join(fitted)
                if fitted else labels.fallback_no_related_orgs
            )
        record_timing("graph_fetch_ms", (time.perf_counter() - t0) * 1000.0)
        _dbg("ranked_list_count", len(fitted))
        return _build(entity, section, system_prompt=SYSTEM_PROMPT_RANKED)

    async def top_collaborators_context(self, entity: EntityRef, prompt: str, language: str = "en") -> str:
        """Graph only — co-authors ranked by shared pubs (person) or external collaborators (org)."""
        _dbg("pipeline", "top_collaborators")
        _dbg("entity", {"id": entity.id, "type": entity.type, "label": entity.label})
        _dbg("retrieval_strategy", "graph_ranked")
        _dbg("hyde_used", False)
        _dbg("hyde_reason", "not applicable: ranked-list pipeline (no vector search)")
        budget = data_budget(entity, prompt)
        labels = get_labels(language)
        t0 = time.perf_counter()
        if entity.type == "person":
            # Co-authors ranked by the number of publications they share with this person.
            collabs = await asyncio.to_thread(
                self.repo.get_person_collaborators_ranked,
                entity.id,
                limit=_RANKED_LIST_POOL,
            )
            fitted = fit_ranked_lines(
                [
                    f"{i + 1}. {clean_name(r['rawName'])} ({r['sharedPubs']} shared publications)"
                    for i, r in enumerate(collabs)
                ],
                budget,
            )
            section = (
                _ranked_header(labels.section_collaborators_ranked, len(fitted)) + "\n" + "\n".join(fitted)
                if fitted else labels.fallback_no_collaborators
            )
        else:
            # External collaborators: people who co-authored with org members but are not
            # themselves members of the organisation, ranked by shared publication count.
            collabs = await asyncio.to_thread(
                self.repo.get_org_external_collaborators_ranked,
                entity.id,
                limit=_RANKED_LIST_POOL,
            )
            fitted = fit_ranked_lines(
                [
                    f"{i + 1}. {clean_name(r['rawName'])} ({r['sharedPubs']} shared publications)"
                    for i, r in enumerate(collabs)
                ],
                budget,
            )
            section = (
                _ranked_header(labels.section_external_collabs_ranked, len(fitted)) + "\n" + "\n".join(fitted)
                if fitted else labels.fallback_no_external_collabs
            )
        record_timing("graph_fetch_ms", (time.perf_counter() - t0) * 1000.0)
        _dbg("ranked_list_count", len(fitted))
        return _build(entity, section, system_prompt=SYSTEM_PROMPT_RANKED)

    async def recent_publications_context(
        self,
        entity: EntityRef,
        prompt: str,
        language: str = "en",
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> str:
        """Graph sorted by year DESC + abstract lookup by DOI. Honours the right-panel year filter.

        Hard-capped at _RECENT_PUBS_CAP: beyond that, the LLM starts pattern-completing long
        metadata-only lists into fabricated year sequences (especially at low temperature).
        Titles are deduplicated (normalised) because preprint/journal versions of the same
        paper otherwise reach the prompt as separate entries with slightly different years,
        which again invites fabrication.
        """
        _pub_kwargs = dict(
            sort="year_desc",
            limit=_RECENT_PUBS_CAP,
            dedup_year_fallback=PUBLICATION_YEAR_DEDUP_FALLBACK,
            year_fallback=PUBLICATION_YEAR_MISSING_FALLBACK_DESC,
            year_from=year_from,
            year_to=year_to,
            cursor_has_year=None,
            cursor_year=None,
            cursor_key=None,
            cursor_doi=None,
        )
        pub_method = self.repo.get_person_publications if entity.type == "person" else self.repo.get_org_publications
        t_pub0 = time.perf_counter()
        raw_rows = await asyncio.to_thread(pub_method, entity.id, **_pub_kwargs)
        record_timing("pub_fetch_ms", (time.perf_counter() - t_pub0) * 1000.0)
        publications = format_publications(raw_rows)

        # Deduplicate by normalised title so the LLM does not receive near-duplicate entries.
        seen_titles: set[str] = set()
        deduped = []
        for pub in publications:
            key = (pub.title or "").strip().lower()
            if key and key in seen_titles:
                continue
            if key:
                seen_titles.add(key)
            deduped.append(pub)
        publications = deduped

        # Collect all DOIs including version DOIs so the abstract lookup has the widest
        # possible chance of finding an abstract for each representative publication.
        all_dois = [pub.doi for pub in publications]
        for pub in publications:
            if pub.versions:
                all_dois.extend(v["doi"] for v in pub.versions if v.get("doi"))
        t_abs0 = time.perf_counter()
        abstracts = await asyncio.to_thread(self.publications.find_abstracts_by_doi, all_dois)
        record_timing("abstracts_fetch_ms", (time.perf_counter() - t_abs0) * 1000.0)

        pubs_data = [
            _pub_entry(pub.doi, pub.title, pub.year, pub.category, _find_abstract(pub, abstracts))
            for pub in publications
        ]
        t_fit0 = time.perf_counter()
        fitted = fit_publications(pubs_data, data_budget(entity, prompt))
        record_timing("budget_fit_ms", (time.perf_counter() - t_fit0) * 1000.0)

        _dbg("pipeline", "recent_publications")
        _dbg("entity", {"id": entity.id, "type": entity.type, "label": entity.label})
        _dbg("year_filter", {"from": year_from, "to": year_to})
        _dbg("retrieval_strategy", "graph_recent")
        _dbg("hyde_used", False)
        _dbg("hyde_reason", "not applicable: recent-publications is graph-ordered, not semantic")
        _dbg("publications", [
            {
                "doi": pub.doi, "title": pub.title, "year": pub.year, "category": pub.category,
                "abstract_present": bool(_find_abstract(pub, abstracts)),
            }
            for pub in publications
        ])

        labels = get_labels(language)
        return _build(entity, _pub_blocks(fitted) if fitted else labels.fallback_no_publications)

    def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        extra_options: dict | None = None,
        initial_event: dict | None = None,
    ) -> StreamingResponse:
        return self.ai.streaming_chat(
            build_llm_payload(system_prompt, user_prompt, extra_options=extra_options),
            initial_event=initial_event,
        )

    def stream_two_phase(
        self,
        system_prompt: str,
        user_prompt: str,
        language: str = "en",
        extra_options: dict | None = None,
        initial_event: dict | None = None,
    ) -> StreamingResponse:
        """Stream the full answer first, then a short language-matched summary.

        `extra_options` and `initial_event` are forwarded to the first phase only —
        the summary phase has its own num_predict cap and never carries debug payloads.
        """

        async def generate():
            full_tokens: list[str] = []

            full_stream = self.stream(
                system_prompt,
                user_prompt,
                extra_options=extra_options,
                initial_event=initial_event,
            )
            async for payload in iter_sse_payloads(full_stream):
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue

                if data.get("error"):
                    yield f"data: {json.dumps(data)}\n\n"
                    yield "data: [DONE]\n\n"
                    return

                token = data.get("token")
                if token:
                    full_tokens.append(token)
                    yield f"data: {json.dumps({'token': token})}\n\n"
                else:
                    # Pass through non-token payloads (e.g. the debug initial_event).
                    yield f"data: {json.dumps(data)}\n\n"

            yield f"data: {json.dumps({'phase_change': True})}\n\n"

            summary_stream = self.ai.streaming_chat(
                build_llm_payload(
                    get_summary_system_prompt(language),
                    "".join(full_tokens),
                    num_predict=SUMMARY_MAX_TOKENS,
                )
            )
            async for payload in iter_sse_payloads(summary_stream):
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue

                if data.get("error"):
                    yield f"data: {json.dumps(data)}\n\n"
                    yield "data: [DONE]\n\n"
                    return

                token = data.get("token")
                if token:
                    yield f"data: {json.dumps({'token': token})}\n\n"

            yield "data: [DONE]\n\n"

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
