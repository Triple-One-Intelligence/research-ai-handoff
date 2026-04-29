# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import re

_LUCENE_SPECIAL = re.compile(r'([+\-&|!(){}\[\]^"~*?:\\/])')


def escape_lucene(term: str) -> str:
    return _LUCENE_SPECIAL.sub(r"\\\1", term)


# Example: ["henk", "boer"] -> "henk* AND boer*"
def build_lucene_query(keywords: list[str]) -> str:
    return " AND ".join(f"{escape_lucene(kw)}*" for kw in keywords)


# Splits on punctuation to match how the fulltext index analyzer tokenises text.
def normalize_query_for_index(user_query: str) -> str:
    return re.sub(r"[^\w\s]", " ", user_query)
