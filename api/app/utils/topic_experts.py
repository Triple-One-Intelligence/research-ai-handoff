# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Pure helpers for topic-experts aggregation (ranked members + evidence for SSE JSON)."""

from __future__ import annotations

from collections import defaultdict

from app.prompts import get_topic_experts_context_labels
from app.utils.formatters import clean_name


def prioritize_context_org_affiliations(
    affs: list[dict[str, str]], context_org_id: str | None
) -> list[dict[str, str]]:
    """Reorder affiliations so the context organisation appears first; keep stable order within groups."""
    if not context_org_id or not affs:
        return list(affs)
    matches: list[dict[str, str]] = []
    others: list[dict[str, str]] = []
    for row in affs:
        if row.get("organization_id") == context_org_id:
            matches.append(row)
        else:
            others.append(row)
    return matches + others


def affiliations_by_author_rows(rows: list[dict]) -> dict[str, list[dict[str, str]]]:
    """Convert flat author–organisation rows into one deduplicated affiliation list per author."""
    out: dict[str, list[dict[str, str]]] = {}
    seen: dict[str, set[str]] = {}
    for row in rows:
        aid = row["author_id"]
        oid = row["organization_id"]
        out.setdefault(aid, [])
        seen.setdefault(aid, set())
        if oid not in seen[aid]:
            seen[aid].add(oid)
            out[aid].append({"organization_id": oid, "name": row["name"]})
    return out


def aggregate_topic_experts_for_payload(
    edges: list[dict],
    names_by_id: dict[str, str],
    affiliations_by_id: dict[str, list[dict[str, str]]],
    *,
    max_experts: int,
    max_evidence: int,
    context_organization_id: str | None = None,
) -> list[dict]:
    """Transform scored member–publication edges into ranked expert dicts for SSE JSON.

    Steps:
      1. Group edges by `author_id` and compute each author's best retrieval score across edges.
      2. Sort authors by that score and keep the top `max_experts`.
      3. Per author, dedupe evidence by DOI (keep highest score per DOI), sort by score, cap at
         `max_evidence`, and attach cleaned display name plus affiliation rows (context org first
         when `context_organization_id` is set).
    """
    by_author: dict[str, list[dict]] = defaultdict(list)
    for edge in edges:
        by_author[edge["author_id"]].append(edge)

    ranked: list[tuple[str, float]] = []
    for author_id, author_edges in by_author.items():
        max_score = max(float(e["score"]) for e in author_edges)
        ranked.append((author_id, max_score))
    ranked.sort(key=lambda t: t[1], reverse=True)
    ranked = ranked[:max_experts]

    experts: list[dict] = []
    for author_id, max_score in ranked:
        author_edges = by_author[author_id]
        best_by_doi: dict[str, dict] = {}
        for e in author_edges:
            doi = e["doi"]
            sc = float(e["score"])
            if doi not in best_by_doi or sc > float(best_by_doi[doi]["score"]):
                best_by_doi[doi] = e
        evidence_sources = sorted(best_by_doi.values(), key=lambda x: float(x["score"]), reverse=True)
        evidence_sources = evidence_sources[:max_evidence]
        evidence = [
            {
                "doi": e["doi"],
                "title": e.get("title"),
                "score": round(float(e["score"]), 4),
            }
            for e in evidence_sources
        ]
        raw_aff = affiliations_by_id.get(author_id, [])
        ordered_aff = prioritize_context_org_affiliations(raw_aff, context_organization_id)
        experts.append(
            {
                "author_id": author_id,
                "name": clean_name(names_by_id.get(author_id, author_id)),
                "relevance_score": round(float(max_score), 4),
                "affiliations": ordered_aff,
                "evidence": evidence,
            }
        )
    return experts


def escape_markdown_inline(value: str) -> str:
    """Escape characters that would break CommonMark inline parsing in plain text runs."""
    out: list[str] = []
    for ch in value:
        if ch in "\\*_[]`":
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def build_topic_experts_prose_stream(
    experts: list[dict],
    *,
    keyword: str,
    language: str,
) -> tuple[list[dict], list[dict], str]:
    """Build ``sources`` rows, ``entity_mentions``, and Markdown with ``[n]`` citations (no affiliations).

    Prose is topic-first: person name plus publication titles only; organisation names are not
    repeated in the body because the UI already shows the selected organisation context.
    """
    labels = get_topic_experts_context_labels(language or "en")
    untitled = labels["untitled_publication"]
    if not experts:
        return [], [], f"{labels['prose_empty']}\n"

    doi_to_n: dict[str, int] = {}
    sources_event: list[dict] = []
    entity_mentions: list[dict] = []
    seen_person: set[str] = set()

    for ex in experts:
        aid = ex.get("author_id") or ""
        name = (ex.get("name") or "").strip() or aid
        if aid and aid not in seen_person:
            seen_person.add(aid)
            entity_mentions.append({"id": aid, "type": "person", "label": name})
        for ev in ex.get("evidence") or []:
            doi = (ev.get("doi") or "").strip()
            if not doi:
                continue
            if doi in doi_to_n:
                continue
            n = len(doi_to_n) + 1
            doi_to_n[doi] = n
            raw_title = (ev.get("title") or "").strip()
            title = raw_title or untitled
            sources_event.append({"n": n, "title": title, "doi": doi, "year": ev.get("year")})

    kw_esc = escape_markdown_inline((keyword or "").strip() or "—")
    intro = labels["prose_intro"].format(keyword=kw_esc)

    lines: list[str] = [intro]
    for ex in experts:
        name = (ex.get("name") or "").strip() or (ex.get("author_id") or "")
        name_esc = escape_markdown_inline(name)
        parts: list[str] = []
        for ev in ex.get("evidence") or []:
            doi = (ev.get("doi") or "").strip()
            if not doi:
                continue
            n = doi_to_n.get(doi)
            if n is None:
                continue
            raw_title = (ev.get("title") or "").strip()
            title_disp = escape_markdown_inline(raw_title or untitled)
            parts.append(f"{title_disp} [{n}]")
        if not parts:
            continue
        # One top-level bullet per person; each publication is its own nested line for readability.
        lines.append(f"- **{name_esc}**")
        for part in parts:
            lines.append(f"  - {part}")

    body = "\n".join(lines).rstrip() + "\n"
    return sources_event, entity_mentions, body
