# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Normalization helpers for the topic-experts pipeline keyword (HyDE + vector retrieval)."""

import re
import unicodedata

from app.pipelines.constants import MAX_TOPIC_KEYWORD_CHARS


def preprocess_topic_keyword(raw: str) -> str:
    """Return a cleaned topic phrase for retrieval, HyDE, and the experts SSE payload.

    Steps (order matters):
    1. Unicode NFKC so full-width digits/punctuation and compatibility forms match typical Latin input.
    2. Collapse all runs of whitespace to a single ASCII space and strip ends.
    3. Remove common list/bullet prefixes and wrapping quotes/brackets/punctuation from the ends.
    4. Truncate to ``MAX_TOPIC_KEYWORD_CHARS`` on a word boundary when possible.

    If every step would yield an empty string but the caller already trimmed non-empty input,
    returns the whitespace-collapsed trim so retrieval still has a signal (e.g. rare symbols-only).
    """
    # Step 1 — compatibility normalization (full-width characters, ligatures, etc.)
    if not raw:
        return raw
    fallback = " ".join(unicodedata.normalize("NFKC", raw).split()).strip()
    s = fallback

    # Step 2 — already applied via split/join above; strip decorative wrapping
    strip_surround = ' "\'`´()[]{}.,;:!?，。'
    s = s.strip(strip_surround)
    # Step 3 — leading bullet or dash list markers (common paste from markdown or slides)
    s = re.sub(r"^[-–—*•]+\s*", "", s)
    s = s.strip(strip_surround)

    # Step 4 — length cap; prefer breaking at last space inside the budget
    if len(s) > MAX_TOPIC_KEYWORD_CHARS:
        chunk = s[:MAX_TOPIC_KEYWORD_CHARS]
        sp = chunk.rfind(" ")
        s = chunk[:sp] if sp > 0 else chunk

    if not s:
        return fallback
    return s
