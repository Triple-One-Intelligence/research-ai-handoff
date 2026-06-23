# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Shared fragments for optional ``debug`` SSE payloads (PIPELINE_DEBUG)."""

from __future__ import annotations

from app.config import hyde_model, settings


def debug_embedding_model_eligible(debug: dict) -> bool:
    """Return whether the embedding model participated (HyDE path or ``vector_hyde`` strategy)."""

    hyde_used = bool(debug.get("hyde_used"))
    retrieval_strategy = debug.get("retrieval_strategy")
    return hyde_used or retrieval_strategy == "vector_hyde"


def debug_models_payload(*, hyde_used: bool, embedding_eligible: bool) -> dict:
    """Build the ``models`` object for pipeline debug JSON."""

    return {
        "final_answer": settings.CHAT_MODEL,
        "hyde": hyde_model() if hyde_used else None,
        "embedding": settings.EMBED_MODEL if embedding_eligible else None,
    }
