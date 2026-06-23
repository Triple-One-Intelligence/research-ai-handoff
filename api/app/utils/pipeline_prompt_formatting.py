# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Pure helpers for assembling pipeline user prompts and publication blocks.

These functions used to live on the legacy ``PipelineService`` module; they
are retained here so unit tests and any future callers can validate formatting
rules without importing the removed service.
"""

from app.pipelines.constants import ABSTRACT_MAX_CHARS
from app.prompts import LANGUAGE_ADJECTIVES, LANGUAGE_PROMPT
from app.schemas.ai import EntityRef


def build_pipeline_user_message(
    entity: EntityRef, pipeline_prompt: str, language: str = "en", *sections: str
) -> str:
    """Assemble entity context, optional sections, pipeline instruction, and language clause."""
    language_adjective = LANGUAGE_ADJECTIVES.get(language, "english")
    language_prompt = LANGUAGE_PROMPT.format(language=language_adjective)
    return "\n\n".join([entity.context_text(), *filter(None, sections), pipeline_prompt, language_prompt])


def format_numbered_document_blocks(fitted: list[str]) -> str:
    """Format fitted publication strings as ``Document [N]`` blocks for LLM citation."""
    return "\n\n".join(f"Document [{i + 1}]\n{block}" for i, block in enumerate(fitted))


def format_ranked_section_header(label: str, n: int) -> str:
    """Annotate a ranked-section label with the exact entry count (ranked-list pipelines)."""
    return f"{label} (complete list: {n} {'entry' if n == 1 else 'entries'})"


def format_publication_entry(
    doi: str,
    title: str | None,
    year: int | None,
    category: str | None,
    abstract: str,
    authors: list[str] | None = None,
) -> tuple[str, str]:
    """Split a publication into (core_text, abstract_line) for budget fitting."""
    if abstract and len(abstract) > ABSTRACT_MAX_CHARS:
        cut = abstract.rfind(" ", 0, ABSTRACT_MAX_CHARS)
        abstract = (abstract[: cut if cut > 0 else ABSTRACT_MAX_CHARS]).rstrip() + "…"
    return (
        "\n".join(
            filter(
                None,
                [
                    f"DOI: {doi}",
                    f"Title: {title}" if title else None,
                    f"Year: {year}" if year else None,
                    f"Category: {category}" if category else None,
                    f"Authors: {'; '.join(authors)}" if authors else None,
                ],
            )
        ),
        f"Abstract: {abstract}" if abstract else "",
    )


def resolve_abstract_for_publication(pub, abstracts: dict[str, str]) -> str:
    """Resolve abstract text for a publication row, checking version DOIs when needed."""
    if pub.doi in abstracts:
        return abstracts[pub.doi]
    for v in pub.versions or []:
        if v.get("doi") in abstracts:
            return abstracts[v["doi"]]
    return ""
