# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Topic experts for an organisation: rank members by semantic match to a topic.

This pipeline does not use the normal F3 LLM stream for the main body. It
builds prose in code, then streams it like other pipelines so the client still
gets ``sources``, ``entity_mentions``, and Markdown tokens.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import ClassVar

from fastapi.responses import StreamingResponse

from app.config import hyde_model, settings
from app.pipelines.base import PipelineKind, PipelineRunState
from app.pipelines.constants import (
    G1_DEFAULT_VECTOR_TOP_K,
    HYDE_CONTEXT_TITLE_SEED,
    TOPIC_EXPERTS_HYDE_NUM_PREDICT,
    TOPIC_EXPERTS_MAX_EVIDENCE,
    TOPIC_EXPERTS_MAX_EXPERTS,
    TOPIC_EXPERTS_ORG_PUB_SEED_LIMIT,
    TOPIC_EXPERTS_VECTOR_SEARCH_MULTIPLIER,
)
from app.pipelines.pipelines.base_pipeline import BasePipeline
from app.prompts import PipelineName
from app.schemas.ai import PipelineRequest
from app.schemas.connections import (
    PUBLICATION_YEAR_DEDUP_FALLBACK,
    PUBLICATION_YEAR_MISSING_FALLBACK_DESC,
)
from app.services.pipeline_instrumentation import record_timing
from app.utils.budget import tokens
from app.utils.formatters import format_publications
from app.utils.topic_experts import aggregate_topic_experts_for_payload, build_topic_experts_prose_stream
from app.utils.topic_keyword import preprocess_topic_keyword

class TopicExpertsPipeline(BasePipeline):
    """Special-case pipeline: custom ``run`` instead of the usual LLM answer phase.

    ``BasePipeline.__init__`` still wires F1–F3 objects, but this class bypasses
    ``_stream`` and emits a handcrafted SSE stream after vector retrieval.
    """

    # Registry metadata used by the pipeline router and response shaping.
    name: ClassVar[PipelineName] = PipelineName.topicExperts
    kind: ClassVar[PipelineKind] = "ranked_list"

    async def build_user_prompt(self, req: PipelineRequest, state: PipelineRunState) -> str:
        """Unused for the real response; ``run`` bypasses the normal LLM path.

        Kept only so the abstract ``Pipeline.build_user_prompt`` contract stays satisfied
        if anything calls it directly during refactors or tests.
        """
        del state
        return f"Find organisation members most aligned with the topic: {req.topic or ''}".strip()

    async def run(self, req: PipelineRequest, state: PipelineRunState) -> StreamingResponse:
        """Run retrieval + joins, then stream prose (no chat model for the main text)."""
        # --- Normalise the topic string (synonyms, casing) -------------------------------
        keyword = preprocess_topic_keyword((req.topic or "").strip())
        # Debug flags mirror other vector+HyDE pipelines so tooling can compare runs.
        state.debug["hyde_used"] = True
        state.debug["hyde_reason"] = "HyDE hypothetical abstract embedded before vector search"
        state.debug["retrieval_strategy"] = "vector_hyde"

        # --- Seed publications from the organisation (recent slice) --------------------
        # We do not use these rows as the final evidence set; they only give HyDE
        # a few real titles from this org so the hypothetical abstract stays on-domain.
        t_seed0 = time.perf_counter()
        raw_pub_rows = await asyncio.to_thread(
            self.connections.get_org_publications,
            req.entity.id,
            sort="year_desc",
            limit=TOPIC_EXPERTS_ORG_PUB_SEED_LIMIT,
            exclude_categories=(),
            dedup_year_fallback=PUBLICATION_YEAR_DEDUP_FALLBACK,
            year_fallback=PUBLICATION_YEAR_MISSING_FALLBACK_DESC,
            year_from=req.publication_year_from,
            year_to=req.publication_year_to,
            cursor_has_year=None,
            cursor_year=None,
            cursor_key=None,
            cursor_doi=None,
        )
        record_timing("topic_experts_pub_seed_ms", (time.perf_counter() - t_seed0) * 1000.0)

        seed_pubs = format_publications(raw_pub_rows)
        hyde_context_titles = [p.title for p in seed_pubs[:HYDE_CONTEXT_TITLE_SEED] if p.title]
        state.debug["topic_experts_hyde_title_seed"] = hyde_context_titles

        # --- Vector search scoped to this organisation ---------------------------------
        # HyDE writes a fake abstract from the keyword (+ optional title seed), embeds
        # it, and returns publications similar to that vector within req.entity.
        t_vec0 = time.perf_counter()
        publications = await self.ai.get_similar_publications(
            keyword,
            req.language,
            req.entity,
            top_k=G1_DEFAULT_VECTOR_TOP_K,
            use_hyde=True,
            year_from=req.publication_year_from,
            year_to=req.publication_year_to,
            hyde_prompt_kind="topic_keyword",
            vector_search_multiplier=TOPIC_EXPERTS_VECTOR_SEARCH_MULTIPLIER,
            hyde_num_predict=TOPIC_EXPERTS_HYDE_NUM_PREDICT,
            hyde_context_titles=hyde_context_titles or None,
        )
        record_timing("topic_experts_vector_ms", (time.perf_counter() - t_vec0) * 1000.0)
        state.debug["publications"] = publications

        # --- Join vector hits to org members and aggregate scores ----------------------
        # Flow: publication DOI + similarity score → author edges in this org →
        # roll up per author (sum scores, pick top evidence pubs) → ranked experts.
        experts: list[dict] = []

        # A publication can reach the pool without a similarity score (graph-side
        # merges); it cannot be ranked, so it is skipped instead of crashing.
        scored_rows = [{"doi": p["doi"], "score": float(p["score"])}
                       for p in publications
                       if p.get("doi") and p.get("score") is not None]
        if scored_rows:
            # Graph lookup: which org-affiliated authors wrote these DOIs?
            t_edge0 = time.perf_counter()
            edges = await asyncio.to_thread(
                self.publications.find_org_topic_expert_edges,
                req.entity.id,
                scored_rows,
                exclude_categories=(),
            )
            record_timing("topic_experts_edges_ms", (time.perf_counter() - t_edge0) * 1000.0)

            if edges:
                author_ids = list({e["author_id"] for e in edges})
                t_names0 = time.perf_counter()
                names_by_id = await asyncio.to_thread(
                    self.publications.find_display_names_batch,
                    author_ids,
                )
                record_timing("topic_experts_names_ms", (time.perf_counter() - t_names0) * 1000.0)

                # Third arg is optional extra metadata per author; unused here.
                experts = aggregate_topic_experts_for_payload(
                    edges,
                    names_by_id,
                    {},
                    max_experts=TOPIC_EXPERTS_MAX_EXPERTS,
                    max_evidence=TOPIC_EXPERTS_MAX_EVIDENCE,
                    context_organization_id=req.entity.id,
                )

        # --- Build the SSE stream (sources, mentions, body, optional debug) ------------
        # Empty experts is valid: the prose builder still returns a friendly message.
        state.debug["ranked_list_count"] = len(experts)
        return self._stream_topic_experts_prose(req, state, keyword, experts)

    def _build_initial_debug_event(
        self,
        req: PipelineRequest,
        state: PipelineRunState,
        *,
        user_prompt_line: str,
    ) -> dict | None:
        """Shape a debug payload compatible with LLM pipelines."""
        if not settings.PIPELINE_DEBUG:
            return None
        hyde_used = bool(state.debug.get("hyde_used"))
        retrieval_strategy = state.debug.get("retrieval_strategy")
        vector_used = hyde_used or retrieval_strategy == "vector_hyde"
        if state.request_start is not None:
            state.debug.setdefault("timings", {}).setdefault(
                "context_build_total_ms",
                round((time.perf_counter() - state.request_start) * 1000.0, 1))
        # Token counts are synthetic: there is no system/user prompt sent to F3.
        sys_tokens = tokens("")
        user_tokens = tokens(user_prompt_line)
        return {
            **state.debug,
            "prompt_type": str(self.name),
            "language": req.language,
            "entity": {"id": req.entity.id, "type": str(req.entity.type),
                       "label": req.entity.label},
            "year_filter": {"from": req.publication_year_from,
                            "to": req.publication_year_to},
            "topic": state.debug.get("topic", req.topic),
            "user_prompt": user_prompt_line,
            "system_prompt": "",
            "models": {
                "final_answer": settings.CHAT_MODEL,
                "hyde": hyde_model() if hyde_used else None,
                "embedding": settings.EMBED_MODEL if vector_used else None,
            },
            "llm_opts": {},
            "publications_found": len(state.debug.get("publications") or []),
            "token_counts": {
                "system_prompt": sys_tokens,
                "user_prompt": user_tokens,
                "total_input": sys_tokens + user_tokens,
                "context_window": settings.CHAT_CONTEXT_WINDOW,
                "reply_budget": settings.CHAT_MAX_TOKENS,
            },
        }

    def _stream_topic_experts_prose(
        self,
        req: PipelineRequest,
        state: PipelineRunState,
        keyword: str,
        experts: list[dict],
    ) -> StreamingResponse:
        """Emit ``sources``, ``entity_mentions``, Markdown ``token``, optional ``debug``, then ``[DONE]``."""
        # Format citations, linkable author mentions, and the Markdown answer body.
        sources_event, entity_mentions, body = build_topic_experts_prose_stream(
            experts,
            keyword=keyword,
            language=req.language,
        )
        user_prompt_line = f"Topic keyword: {keyword}"
        initial = self._build_initial_debug_event(req, state, user_prompt_line=user_prompt_line)

        async def generate():
            # Same SSE event order as BasePipeline._stream so the UI needs no fork.
            yield f"data: {json.dumps({'sources': sources_event})}\n\n"
            yield f"data: {json.dumps({'entity_mentions': entity_mentions})}\n\n"
            # Full body in one token event (not chunked like an LLM stream).
            yield f"data: {json.dumps({'token': body})}\n\n"
            if initial is not None:
                yield f"data: {json.dumps({'debug': initial})}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
