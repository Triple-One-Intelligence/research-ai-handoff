# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""D-series steps (D1–D10): token budgets, numbered documents, and ranked lists.

D1–D4 shrink and number publication evidence. D5–D8 read ranked rows from Neo4j.
D9–D10 fit ranked lines to the token budget and add a clear section header.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from app.pipelines.base import PipelineStep, SyncPipelineStep
from app.pipelines.constants import RANKED_LIST_CONTEXT_MAX_ROWS, TRIM_RANKED_BASELINE_RANK
from app.pipelines.models import EvidenceTuple
from app.repositories.connections import ConnectionsRepository
from app.schemas.ai import EntityRef
from app.utils.budget import data_budget, fit_publications, fit_ranked_lines, tokens
from app.utils.formatters import clean_name


@dataclass(frozen=True)
class PublicationFitResult:
    """D3 output: fitted publication blocks plus how many inputs were dropped."""

    blocks: list[str]
    input_count: int
    output_count: int

    @property
    def pubs_stripped_from_budget(self) -> int:
        """Publications removed entirely because they did not fit the token budget."""
        return max(0, self.input_count - self.output_count)


class ComputeDataBudget(SyncPipelineStep):
    """D1 — computeDataBudget.

    Wraps `app.utils.budget.data_budget` so prompt-budget calculations live
    inside an injectable class.
    """

    code = "D1"
    name = "computeDataBudget"

    def _run(self, *, entity: EntityRef, pipeline_instruction: str) -> int:
        return data_budget(entity, pipeline_instruction)


class ReserveBudgetForGraphSections(SyncPipelineStep):
    """D2 — reserveBudgetForGraphSections.

    Subtracts the token cost of the rendered graph sections from the total
    data budget, returning the remainder for publication blocks. Mirrors the
    inline ``pubs_budget = max(0, data_budget(...) - tokens(graph_text))``
    expression from the historical summary-pipeline code path.
    """

    code = "D2"
    name = "reserveBudgetForGraphSections"

    def _run(self, *, total_budget_tokens: int, graph_sections_text: str) -> int:
        # Negative remainders are clipped to zero so D3 receives a non-negative
        # budget regardless of how big the graph block ends up being.
        return max(0, total_budget_tokens - tokens(graph_sections_text))


class FitPublicationsToBudget(SyncPipelineStep):
    """D3 — fitPublicationsToBudget.

    Wraps `fit_publications`. Accepts the `EvidenceTuple` model and emits
    the joined strings that D4 wants. Doing the unpacking here means the
    pipeline does not have to know about the legacy tuple shape.
    """

    code = "D3"
    name = "fitPublicationsToBudget"

    def _run(self, *, evidence: list[EvidenceTuple], budget_tokens: int) -> PublicationFitResult:
        legacy_tuples = [item.as_tuple() for item in evidence]
        blocks = fit_publications(legacy_tuples, budget_tokens)
        return PublicationFitResult(
            blocks=blocks,
            input_count=len(evidence),
            output_count=len(blocks),
        )


class BuildNumberedDocumentBlocks(SyncPipelineStep):
    """D4 — buildNumberedDocumentBlocks.

    Numbers documents `Document [1]`, `Document [2]`, ... so the system prompt
    can ask the LLM to cite them inline by index. Output matches the legacy
    `_pub_blocks` helper byte-for-byte: blocks joined by double newlines.
    """

    code = "D4"
    name = "buildNumberedDocumentBlocks"

    def _run(self, fitted_blocks: list[str]) -> str:
        if not fitted_blocks:
            return ""
        return "\n\n".join(
            f"Document [{i + 1}]\n{block}" for i, block in enumerate(fitted_blocks)
        )


class FetchRankedCollaboratingOrganizationsForPerson(PipelineStep):
    """D5 — for a person, list organisations they co-published with (ranked).

    Each row includes a display name and a ``sharedPubs`` count used later for
    numbered lines and token budgeting.
    """

    code = "D5"
    name = "fetchRankedCollaboratingOrganizationsForPerson"

    def __init__(self, connections: ConnectionsRepository):
        self.connections = connections

    async def run(
        self,
        *,
        person_id: str,
        limit: int,
        exclude_categories: tuple[str, ...] = (),
    ) -> list[dict[str, Any]]:
        """Return ranked organisation rows from Neo4j (blocking call runs in a thread)."""
        return await asyncio.to_thread(
            self.connections.get_person_collab_organizations,
            person_id,
            limit=limit,
            exclude_categories=exclude_categories,
        )


class FetchRankedRelatedOrganizationsForOrganization(PipelineStep):
    """D6 — for an organisation, list other organisations that share many members.

    Rows include ``sharedMembers`` for ranking and display.
    """

    code = "D6"
    name = "fetchRankedRelatedOrganizationsForOrganization"

    def __init__(self, connections: ConnectionsRepository):
        self.connections = connections

    async def run(self, *, organization_id: str, limit: int) -> list[dict[str, Any]]:
        """Return ranked related-organisation rows from Neo4j."""
        return await asyncio.to_thread(
            self.connections.get_org_related_orgs_ranked,
            organization_id,
            limit=limit,
        )


class FetchRankedCoauthorsForPerson(PipelineStep):
    """D7 — for a person, list top co-authors ranked by shared publication count."""

    code = "D7"
    name = "fetchRankedCoauthorsForPerson"

    def __init__(self, connections: ConnectionsRepository):
        self.connections = connections

    async def run(
        self,
        *,
        person_id: str,
        limit: int,
        exclude_categories: tuple[str, ...] = (),
    ) -> list[dict[str, Any]]:
        """Return ranked co-author rows (``rawName`` + ``sharedPubs``) from Neo4j."""
        return await asyncio.to_thread(
            self.connections.get_person_collaborators_ranked,
            person_id,
            limit=limit,
            exclude_categories=exclude_categories,
        )


class FetchRankedExternalCollaboratorsForOrganization(PipelineStep):
    """D8 — for an organisation, list people outside it who co-publish most often.

    ``sharedPubs`` counts joint publications with the organisation.
    """

    code = "D8"
    name = "fetchRankedExternalCollaboratorsForOrganization"

    def __init__(self, connections: ConnectionsRepository):
        self.connections = connections

    async def run(
        self,
        *,
        organization_id: str,
        limit: int,
        exclude_categories: tuple[str, ...] = (),
    ) -> list[dict[str, Any]]:
        """Return ranked external-collaborator rows from Neo4j."""
        return await asyncio.to_thread(
            self.connections.get_org_external_collaborators_ranked,
            organization_id,
            limit=limit,
            exclude_categories=exclude_categories,
        )


class FitRankedLinesToBudget(SyncPipelineStep):
    """D9 — fitRankedLinesToBudget.

    Wraps `fit_ranked_lines`. Returns the longest line-prefix that still fits
    inside `budget_tokens` so partial entries never reach the LLM.
    """

    code = "D9"
    name = "fitRankedLinesToBudget"

    def _run(self, *, lines: list[str], budget_tokens: int) -> list[str]:
        return fit_ranked_lines(lines, budget_tokens)


class WrapRankedSectionWithHeader(SyncPipelineStep):
    """D10 — wrapRankedSectionWithHeader.

    Emits a header that names the section and the exact number of entries
    present so the LLM never invents extra items to hit the user's requested
    "top N". When `fitted_lines` is empty the caller normally substitutes a
    pipeline-specific fallback sentence; this step still emits the header in
    that case (with `0 entries`) for tests that explicitly check the wording.
    """

    code = "D10"
    name = "wrapRankedSectionWithHeader"

    def _run(self, *, section_label: str, fitted_lines: list[str]) -> str:
        n = len(fitted_lines)
        # Tiny English plurality switch matches the legacy `_ranked_header` output.
        header = f"{section_label} (complete list: {n} {'entry' if n == 1 else 'entries'})"
        if not fitted_lines:
            return header
        return header + "\n" + "\n".join(fitted_lines)


# Helpers used by ranked-list pipelines to format raw rows into the canonical
# "1. **<Name>** — <count> <metric>" line shape. Kept as small module-level
# functions because they are pure string assembly and have no dependencies.


def _ranked_metric_int(row: dict[str, Any], metric_key: str) -> int:
    """Parse a non-negative integer metric from a ranked row for cutoff logic."""
    raw = row.get(metric_key)
    try:
        value = int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0
    return max(0, value)


def _significant_metric_drop(previous: int, current: int) -> bool:
    """Detect a sharp score fall so a lower tier should not be merged with the leading plateau.

    Heuristic: either the next value is at most two-fifths of the previous one, or the
    absolute gap is large relative to the size of the previous plateau.
    """
    if current >= previous:
        return False
    if previous > 0 and (current * 5) <= (previous * 2):
        return True
    gap = previous - current
    return gap >= max(4, (previous * 3 + 4) // 5)


def trim_ranked_rows_for_llm_context(
    rows: list[dict[str, Any]],
    metric_key: str,
    *,
    baseline_rank_one_indexed: int = TRIM_RANKED_BASELINE_RANK,
    max_rows: int = RANKED_LIST_CONTEXT_MAX_ROWS,
) -> list[dict[str, Any]]:
    """Return a prefix of a descending ranked list suitable for LLM context.

    Three rules are combined:
    1. Elbow / significant drop — stop before the first row whose metric falls sharply compared
       to the row above (e.g. many organisations at 7 shared publications, then a long tail at 1).
    2. Tie-inclusive baseline rank — once there are at least ``baseline_rank_one_indexed`` rows,
       keep every row that ties the metric of that k-th row (so a fixed "top 5" never splits a
       plateau of equal scores).
    3. Hard cap — never return more than ``max_rows`` rows so token budgets stay predictable.

    When fewer than ``baseline_rank_one_indexed`` rows exist, only the elbow rule applies so
    short tails with one weak outlier are still trimmed.
    """
    if not rows:
        return []
    n = len(rows)
    metrics = [_ranked_metric_int(row, metric_key) for row in rows]

    # Rule 1: first index where the list steps down to a clearly weaker tier.
    elbow_end = n
    for i in range(1, n):
        if _significant_metric_drop(metrics[i - 1], metrics[i]):
            elbow_end = i
            break

    # Rule 2: only when the list is long enough for a meaningful k-th place threshold.
    if n < baseline_rank_one_indexed:
        combined_end = elbow_end
    else:
        anchor_index = baseline_rank_one_indexed - 1
        plateau_value = metrics[anchor_index]
        tie_end = anchor_index + 1
        while tie_end < n and metrics[tie_end] == plateau_value:
            tie_end += 1
        combined_end = max(elbow_end, tie_end)

    # Rule 3 plus safety clip to the available rows.
    end = min(combined_end, max_rows, n)
    return rows[:end]


def format_ranked_org_lines(rows: list[dict[str, Any]], metric_key: str, metric_label: str) -> list[str]:
    """Format `[{name, <metric_key>}, ...]` rows into 1-based numbered lines."""
    return [
        f"{i + 1}. {row['name']} ({row[metric_key]} {metric_label})"
        for i, row in enumerate(rows)
    ]


def format_ranked_person_lines(rows: list[dict[str, Any]], metric_key: str, metric_label: str) -> list[str]:
    """Format collaborator/coauthor rows (raw names) into numbered lines."""
    return [
        f"{i + 1}. {clean_name(row['rawName'])} ({row[metric_key]} {metric_label})"
        for i, row in enumerate(rows)
        if row.get("rawName")
    ]
