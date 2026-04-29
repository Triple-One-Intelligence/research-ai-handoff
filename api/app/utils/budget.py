# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from app.config import settings
from app.prompts import SYSTEM_PROMPT
from app.schemas.ai import EntityRef

# Total context window minus the space reserved for the model's reply = space available for input.
# This is computed once at import time because the settings are fixed for the process lifetime.
INPUT_BUDGET = settings.CHAT_CONTEXT_WINDOW - settings.CHAT_MAX_TOKENS


# Rough approximation: ~4 chars per token for English text.
# A proper tokeniser would be more accurate but adds a heavyweight dependency for marginal gain —
# the budget is intentionally conservative so overshooting by a few percent is acceptable.
def tokens(text: str) -> int:
    return len(text) // 4


# Calculates how many tokens remain for variable data after accounting for the fixed parts
# of every prompt: the system rules, the entity context line, and the user's prompt text.
def data_budget(entity: EntityRef, prompt: str) -> int:
    fixed = tokens(SYSTEM_PROMPT) + tokens(entity.context_text()) + tokens(prompt)
    return INPUT_BUDGET - fixed


# Two-stage degradation strategy for fitting publications into the token budget:
#   Stage 1 — strip abstracts from the least important entries (tail) first.
#              This preserves the core bibliographic data (DOI, title, year) for more entries.
#   Stage 2 — if stripping all abstracts is still not enough, drop entire entries from the tail.
#
# pubs_data is a list of (core_text, abstract_text) tuples ordered most-important first,
# so degradation always removes or trims the least relevant entries.
def fit_publications(pubs_data: list[tuple[str, str]], budget: int) -> list[str]:
    def joined(core: str, abstract: str) -> str:
        return core + ("\n" + abstract if abstract else "")

    def total(data: list[tuple[str, str]]) -> int:
        return sum(tokens(joined(c, a)) for c, a in data)

    if budget <= 0:
        return []
    if total(pubs_data) <= budget:
        return [joined(c, a) for c, a in pubs_data]

    data = list(pubs_data)
    running = total(data)

    # Stage 1: remove abstracts from the tail, tracking the running token count incrementally
    # to avoid recomputing the total on every iteration.
    for i in range(len(data) - 1, -1, -1):
        if data[i][1]:
            running -= tokens(joined(data[i][0], data[i][1])) - tokens(data[i][0])
            data[i] = (data[i][0], "")
            if running <= budget:
                return [joined(c, a) for c, a in data]

    # Stage 2: drop whole entries from the tail until we fit.
    while data and running > budget:
        running -= tokens(data[-1][0])
        data.pop()

    return [joined(c, a) for c, a in data]


# Greedy line fitter for ranked lists (collaborators, organisations).
# Stops at the first line that would push the total over budget, preserving order.
def fit_ranked_lines(lines: list[str], budget: int) -> list[str]:
    result, used = [], 0
    for line in lines:
        t = tokens(line)
        if used + t > budget:
            break
        result.append(line)
        used += t
    return result
