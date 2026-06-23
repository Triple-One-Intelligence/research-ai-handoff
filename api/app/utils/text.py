# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import html
import re

# Crossref/OpenAlex abstracts embed formulas twice: a TeX form ("$$...$$")
# immediately followed by the same formula as a MathML element. The MathML is
# unreadable as text and bloats the LLM context, so it is dropped entirely (the
# TeX twin stays). Non-greedy is safe: mml:math elements never nest.
_MML_RE = re.compile(r"<mml:math\b.*?</mml:math>", re.S)
# Remaining markup (jats:p, sup, italics, ...) keeps its inner text.
_TAG_RE = re.compile(r"</?[A-Za-z][^>]*>")
_WS_RE = re.compile(r"\s+")
# Source abstracts often start with a literal "Abstract" heading that the UI
# already renders as a section title.
_LEADING_ABSTRACT_RE = re.compile(r"^(abstract[\s:.—-]+)", re.I)


def clean_markup(raw: str | None) -> str | None:
    """Strip inline markup from short fields (titles, venues): publisher metadata
    embeds <sub>/<sup>/<i> formatting and escaped entities. Tags are removed
    without padding so chemical formulas stay intact (Eu<sub>2</sub>O -> Eu2O)."""
    if not raw:
        return raw
    text = _TAG_RE.sub("", raw)
    text = html.unescape(text)
    text = _WS_RE.sub(" ", text).strip()
    return text or None


def clean_abstract(raw: str | None) -> str | None:
    """Make a harvested abstract readable: drop MathML twins, strip markup,
    unescape entities, collapse whitespace. Returns None for empty results."""
    if not raw:
        return raw
    text = _MML_RE.sub(" ", raw)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = _WS_RE.sub(" ", text).strip()
    text = _LEADING_ABSTRACT_RE.sub("", text)
    return text or None
