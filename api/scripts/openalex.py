# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

# OpenAlex API client — fetches and reconstructs publication abstracts.
import logging

import httpx

from app.config import settings

log = logging.getLogger(__name__)


# OpenAlex stores abstracts as an inverted index: {word: [positions]}.
# This reconstructs the plain-text abstract by sorting words by position.
def reconstruct_abstract(inverted_index: dict) -> str:
    if not inverted_index:
        return ""
    word_positions = []
    for word, positions in inverted_index.items():
        for pos in positions:
            word_positions.append((pos, word))
    word_positions.sort()
    return " ".join(w for _, w in word_positions)


# Fetches the abstract for a DOI from the OpenAlex API.
# Returns None if the DOI is not found or has no abstract.
def fetch_abstract(doi: str, client: httpx.Client) -> str | None:
    url = f"https://api.openalex.org/works/doi:{doi}"
    params = {}
    if settings.OPENALEX_MAILTO:
        params["mailto"] = settings.OPENALEX_MAILTO

    try:
        resp = client.get(url, params=params, timeout=15.0)
        if resp.status_code == 404:
            log.warning("Could not find the given DOI: %s", doi)
            return None
        resp.raise_for_status()
        data = resp.json()

        inv_idx = data.get("abstract_inverted_index")
        if inv_idx:
            return reconstruct_abstract(inv_idx)

        log.warning("Abstract was not in the inverted index format, DOI: %s", doi)
        return None
    except httpx.HTTPError as e:
        log.exception("Error fetching %s: %s", doi, e)
        return None
