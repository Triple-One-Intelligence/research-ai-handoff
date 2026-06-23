# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Harvest sink: counts what the harvesters parsed; bronze is the real artifact.

The harvest pipeline's durable output is the **bronze raw store** (see
``raw_store.py``): every upstream HTTP payload is captured transparently at the
fetcher level, and the silver chain (``app/scripts/silver/run_all.py``) builds
the typed graph from bronze offline. Nothing is written to a live database
during a harvest anymore.

Harvesters still parse their payloads into :class:`NodePair` lists — that
parsing doubles as payload validation and feeds the live progress counters —
but the sink simply tallies and discards them. The pair converters
(``persons_to_pairs`` & co.) are retained so harvester code is unchanged from
the legacy graph-writing pipeline, minus the graph-writing machinery.
"""

import logging
from dataclasses import dataclass

log = logging.getLogger("harvest.sink")


# ---------------------------------------------------------------------------
# Dataclass for a parsed node-pair (legacy shape, kept for harvester stability)
# ---------------------------------------------------------------------------

@dataclass
class NodePair:
    """One pair of related identifiers a harvester parsed from a payload."""
    name1: str
    category1: str
    value1: str
    name2: str
    category2: str
    value2: str
    # Optional additional properties (suffixed with 1/2)
    url_main1: str = ""
    url_other1: str = ""
    year1: str = ""
    license1: str = ""
    access1: str = ""
    comment1: str = ""
    source_event1: str = ""
    history_event1: str = ""
    url_main2: str = ""
    url_other2: str = ""
    year2: str = ""
    license2: str = ""
    access2: str = ""
    comment2: str = ""
    source_event2: str = ""
    history_event2: str = ""


class HarvestSink:
    """Tallies parsed pairs per source; all writes are no-ops.

    Keeps the async interface of the legacy batch graph writer (``add_many`` /
    ``flush`` / ``close``) so harvesters don't care what they're connected to.
    """

    def __init__(self):
        self.total_pairs = 0

    async def add_many(self, pairs: list[NodePair]):
        self.total_pairs += len(pairs)

    async def flush(self):
        return None

    async def close(self):
        log.info("harvest parsed %d node pairs (bronze holds the raw payloads)",
                 self.total_pairs)


# ---------------------------------------------------------------------------
# DataFrame -> NodePair converters (validation + progress counting)
# ---------------------------------------------------------------------------

def _to_records(df) -> list[dict]:
    """Convert DataFrame to list of dicts (10-100x faster than iterrows)."""
    return df.fillna("").astype(str).to_dict(orient="records")


def persons_to_pairs(df, harvest_source: str) -> list[NodePair]:
    """Convert a person-identifiers DataFrame to NodePairs.

    Mirrors the legacy strict anti-mislink rule: for identifier/identifier
    pairings (neither column FULL_NAME), rows whose value occurs more than once
    in the projection are dropped — an identifier claimed by two people is
    ambiguous. FULL_NAME is exempt (same name may belong to multiple people).
    """
    pairs = []
    cols = list(df.columns)
    src = harvest_source

    # For each unordered pair of columns, project + dedupe + strict-drop.
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            c1, c2 = cols[i], cols[j]
            sub = df[[c1, c2]].copy()
            # Normalize: empty/NaN-equivalent → drop.
            sub = sub.fillna("").astype(str)
            sub[c1] = sub[c1].str.strip()
            sub[c2] = sub[c2].str.strip()
            sub = sub[(sub[c1] != "") & (sub[c2] != "")]
            if sub.empty:
                continue
            sub = sub.drop_duplicates()
            if c1 != "FULL_NAME" and c2 != "FULL_NAME":
                sub = sub.drop_duplicates(subset=c1, keep=False)
                sub = sub.drop_duplicates(subset=c2, keep=False)
            for val1, val2 in zip(sub[c1].tolist(), sub[c2].tolist()):
                pairs.append(NodePair(
                    name1=c1, category1="person", value1=val1,
                    name2=c2, category2="person", value2=val2,
                    source_event1=src, source_event2=src,
                ))
    return pairs


def dois_to_pairs(df, harvest_source: str) -> list[NodePair]:
    """Convert a research-results DataFrame to NodePairs."""
    pairs = []
    cols = list(df.columns)
    id_col = cols[0]
    src = harvest_source

    for rec in _to_records(df):
        id_val = rec.get(id_col, "").strip()
        doi = rec.get("DOI", "").strip()
        if not id_val or not doi:
            continue

        pairs.append(NodePair(
            name1=id_col, category1="person", value1=id_val,
            name2="DOI",
            category2=rec.get("CATEGORY", "").strip() or "other contribution",
            value2=doi,
            source_event1=src, source_event2=src,
            year2=rec.get("YEAR", "").strip(),
            license2=rec.get("LICENSE", "").strip(),
            access2=rec.get("ACCESS", "").strip(),
            url_other2=rec.get("URL_OTHER", "").strip(),
            comment2=rec.get("TITLE", "").strip(),
        ))
    return pairs


def entities_to_pairs(df, harvest_source: str, entity_type: str = "organization") -> list[NodePair]:
    """Convert an entities DataFrame to NodePairs."""
    pairs = []
    cols = list(df.columns)
    id_col = cols[0]
    entity_col = cols[1]
    src = harvest_source

    _entity_map = {
        "ORGANIZATION_NAME": ("ORGANIZATION_NAME", "organization"),
        "EXPERTISE_AREA": ("EXPERTISE_AREA", "competence"),
        "RESEARCH_AREA": ("RESEARCH_AREA", "competence"),
        "SKILL": ("SKILL", "competence"),
    }
    entity_name, entity_cat = _entity_map.get(entity_col, (entity_col, entity_type))

    for rec in _to_records(df):
        id_val = rec.get(id_col, "").strip()
        ent_val = rec.get(entity_col, "").strip()
        if not id_val or not ent_val:
            continue

        pairs.append(NodePair(
            name1=id_col, category1="person", value1=id_val,
            name2=entity_name, category2=entity_cat, value2=ent_val,
            source_event1=src, source_event2=src,
        ))
    return pairs


def rors_to_pairs(df, harvest_source: str) -> list[NodePair]:
    """Convert a ROR DataFrame to NodePairs."""
    pairs = []
    src = harvest_source

    for rec in _to_records(df):
        ror = rec.get("ROR", "").strip()
        org_name = rec.get("ORGANIZATION_NAME", "").strip()
        if not ror or not org_name:
            continue

        pairs.append(NodePair(
            name1="ROR", category1="organization", value1=ror,
            name2="ORGANIZATION_NAME", category2="organization", value2=org_name,
            source_event1=src, source_event2=src,
        ))
    return pairs
