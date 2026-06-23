# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Person clustering ("silver" step 2): merge ladder + ID veto.

Entities: Pure persons (pure:<uuid>) and OpenAlex authors (oa:<author_id>).

Ladder (per session decisions):
  1. Strong IDs always merge: same ORCID / Scopus / DAI / ISNI — modelled as hub
     nodes in the union-find graph. Pure Scopus/DAI ids are bridged to ORCID via
     the ORCID external-id table when the mapping is unambiguous.
  2. Fuzzy Pure<->OA: surname-core exact + first-initial exact + >=2 shared DOIs.
     VETO: both sides carry an ORCID and they differ -> never merge.
  3. No fuzzy OA<->OA merging (same-name co-authors are a real false-merge risk).

Output: staging/person_cluster.parquet (entity_id, canonical_id) + stats.
Run:  PYTHONPATH=api python3 -m app.scripts.silver.cluster
"""
from __future__ import annotations

import os
import re
import time
import unicodedata

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

ST = os.getenv("SILVER_DIR", "/var/lib/research-ai/silver") + "/staging"

TUSS = {
    "van", "von", "de", "der", "den", "ter", "ten", "te", "la", "le", "du", "da",
    "di", "del", "della", "dos", "das", "do", "op", "het", "'t", "in", "aan",
    "bij", "vande", "vander", "vanden", "vd", "v.d.", "el", "al", "ben", "und",
    "zu", "zur", "auf", "im", "y", "e", "dello", "delle", "dal", "dalla",
}


def _deaccent(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


def surname_core(last: str | None) -> str | None:
    """Last non-tussenvoegsel token of the family name, lowercased, deaccented."""
    if not last:
        return None
    s = _deaccent(last.lower()).replace(".", " ").replace(",", " ")
    toks = [t for t in re.split(r"\s+", s) if t and t not in TUSS]
    return toks[-1] if toks else None


def split_display(name: str | None) -> tuple[str | None, str | None]:
    """'Lukas van Dee' / 'Dee, Lukas van' -> (given-part, family-part)."""
    if not name:
        return None, None
    name = name.strip().rstrip(".")
    if "," in name:
        fam, _, giv = name.partition(",")
        return giv.strip() or None, fam.strip() or None
    toks = name.split()
    if len(toks) == 1:
        return None, toks[0]
    # family = trailing block: last token plus any tussenvoegsels before it
    i = len(toks) - 1
    while i - 1 > 0 and _deaccent(toks[i - 1].lower()) in TUSS:
        i -= 1
    return " ".join(toks[:i]) or None, " ".join(toks[i:]) or None


def initial(given: str | None) -> str | None:
    if not given:
        return None
    for ch in _deaccent(given.lower()):
        if ch.isalpha():
            return ch
    return None


def main():
    t0 = time.time()
    db = duckdb.connect()
    db.execute(f"SET threads TO {os.cpu_count()}")

    # ---- strong-ID bridges: Pure scopus/DAI -> ORCID (unambiguous only) -----
    db.execute(f"""
    CREATE TEMP TABLE bridge AS
    WITH ext AS (
        SELECT CASE
                 WHEN id_type = 'Scopus Author ID' THEN 'scopus'
                 WHEN id_type IN ('Digital author ID','Digital Author ID') THEN 'dai'
                 WHEN id_type = 'ISNI' THEN 'isni'
               END AS kind, value, orcid
        FROM '{ST}/src_orcid_extid.parquet'
        WHERE id_type IN ('Scopus Author ID','Digital author ID','Digital Author ID','ISNI')
    )
    SELECT kind, value, MIN(orcid) AS orcid
    FROM ext GROUP BY kind, value HAVING COUNT(DISTINCT orcid) = 1
    """)

    # ---- Pure entities with effective ORCID ---------------------------------
    pure = db.execute(f"""
    WITH pid AS (
        SELECT person_uuid,
               MAX(CASE WHEN id_type='scopusauthor' THEN value END) AS scopus,
               MAX(CASE WHEN id_type='digitalauthor' THEN value END) AS dai,
               MAX(CASE WHEN id_type='isni' THEN replace(value,' ','') END) AS isni
        FROM '{ST}/src_pure_person_id.parquet' GROUP BY person_uuid
    )
    SELECT p.uuid, p.first_name, p.last_name,
           COALESCE(p.orcid, bs.orcid, bd.orcid) AS orcid,
           pid.scopus, pid.dai, pid.isni
    FROM '{ST}/src_pure_person.parquet' p
    LEFT JOIN pid ON pid.person_uuid = p.uuid
    LEFT JOIN bridge bs ON bs.kind='scopus' AND bs.value = pid.scopus
    LEFT JOIN bridge bd ON bd.kind='dai'    AND bd.value = pid.dai
    """).fetchall()

    # ---- OA author entities (mode display name, any orcid) ------------------
    # OpenAlex sometimes mints "author" records for group/institutional
    # authorship ("Utrecht University", "Research Software Lab, Centre for
    # Digital Humanities"). Those are organizations, not people: filter any
    # ORCID-less author whose display name contains an institutional keyword,
    # so neither the person node nor its edges are ever built.
    oa = db.execute(f"""
    SELECT author_id, orcid, display_name FROM (
        SELECT author_id,
               MAX(orcid) AS orcid,
               arg_max(display_name, cnt) AS display_name
        FROM (
            SELECT author_id, orcid, display_name, COUNT(*) AS cnt
            FROM '{ST}/src_oa_authorship.parquet'
            WHERE author_id IS NOT NULL
            GROUP BY author_id, orcid, display_name
        ) GROUP BY author_id
    )
    WHERE orcid IS NOT NULL
       OR NOT regexp_matches(lower(coalesce(display_name, '')),
           '\\b(university|universiteit|universit(ä|é|a)t?|department|faculty|faculteit|institute|instituut|laboratory|library|foundation|hospital|centre|center|collaboration|collaborators|committee|society|association|network|group|team|publishing)\\b|consortium|on[- ]behalf[- ]of')
    """).fetchall()

    # ---- entity index --------------------------------------------------------
    ents: list[str] = []
    eidx: dict[str, int] = {}
    meta: dict[str, tuple] = {}   # entity -> (surname_core, initial, orcid)

    def add(eid: str, sc, init, orcid):
        eidx[eid] = len(ents)
        ents.append(eid)
        meta[eid] = (sc, init, orcid)

    for uuid, fn, ln, orcid, scopus, dai, isni in pure:
        add(f"pure:{uuid}", surname_core(ln), initial(fn), orcid)
    for author_id, orcid, dn in oa:
        giv, fam = split_display(dn)
        add(f"oa:{author_id}", surname_core(fam), initial(giv), orcid)

    n_real = len(ents)
    print(f"entities: {n_real:,} ({len(pure):,} pure + {len(oa):,} oa)")

    # ---- edges: strong-ID hubs ----------------------------------------------
    # Lesson from the legacy strict-mode dedup: an ID value claimed by entities with *conflicting*
    # ORCIDs is untrustworthy (typo / mislabeling in a source) — drop that hub
    # entirely instead of letting it chain two different people together.
    members: dict[str, list[str]] = {}

    def link(eid: str, key: str):
        members.setdefault(key, []).append(eid)

    for uuid, fn, ln, orcid, scopus, dai, isni in pure:
        eid = f"pure:{uuid}"
        if orcid:
            link(eid, f"orcid:{orcid}")
        if scopus:
            link(eid, f"scopus:{scopus}")
        if dai:
            link(eid, f"dai:{dai}")
        if isni:
            link(eid, f"isni:{isni}")
    for author_id, orcid, dn in oa:
        if orcid:
            link(f"oa:{author_id}", f"orcid:{orcid}")

    hubs: dict[str, int] = {}
    rows: list[int] = []
    cols: list[int] = []
    n_hub_veto = 0
    for key, eids in members.items():
        if not key.startswith("orcid:"):
            orcids = {meta[e][2] for e in eids if meta[e][2]}
            if len(orcids) > 1:
                n_hub_veto += 1
                continue
        hubs[key] = n_real + len(hubs)
        for e in eids:
            rows.append(eidx[e])
            cols.append(hubs[key])
    print(f"strong-ID edges: {len(rows):,} via {len(hubs):,} ID hubs "
          f"({n_hub_veto} hubs dropped: conflicting ORCIDs)")

    # ---- fuzzy Pure<->OA pairs: >=2 shared DOIs ------------------------------
    cand = db.execute(f"""
    WITH pure_doi AS (
        SELECT DISTINCT a.person_uuid, o.doi
        FROM '{ST}/src_pure_authorship.parquet' a
        JOIN '{ST}/src_pure_output.parquet' o ON o.uuid = a.output_uuid
        WHERE a.person_uuid IS NOT NULL AND o.doi IS NOT NULL
    ),
    oa_doi AS (
        SELECT DISTINCT a.author_id, w.doi
        FROM '{ST}/src_oa_authorship.parquet' a
        JOIN '{ST}/src_oa_work.parquet' w ON w.key = a.work_key
        WHERE a.author_id IS NOT NULL AND w.doi IS NOT NULL
    )
    SELECT p.person_uuid, o.author_id, COUNT(*) AS shared
    FROM pure_doi p JOIN oa_doi o ON o.doi = p.doi
    GROUP BY 1, 2 HAVING COUNT(*) >= 2
    """).fetchall()
    print(f"fuzzy candidates (>=2 shared DOIs): {len(cand):,}")

    n_fuzzy = n_veto = n_name_rej = 0
    for person_uuid, author_id, shared in cand:
        a, b = f"pure:{person_uuid}", f"oa:{author_id}"
        (sa, ia, oa_a), (sb, ib, oa_b) = meta[a], meta[b]
        if oa_a and oa_b:        # both have strong IDs: hubs already decided;
            if oa_a != oa_b:     # conflicting -> veto regardless of names
                n_veto += 1
            continue
        if not sa or not sb or sa != sb or not ia or not ib or ia != ib:
            n_name_rej += 1
            continue
        rows.append(eidx[a])
        cols.append(eidx[b])
        n_fuzzy += 1
    print(f"fuzzy merges: {n_fuzzy:,} | ORCID-veto: {n_veto:,} | name-reject: {n_name_rej:,}")

    # ---- connected components ------------------------------------------------
    n_total = n_real + len(hubs)
    g = coo_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)),
                   shape=(n_total, n_total))
    n_comp, labels = connected_components(g, directed=False)

    # canonical id per cluster: prefer a Pure uuid, else the OA author id
    canon: dict[int, str] = {}
    for i, eid in enumerate(ents):
        c = labels[i]
        cur = canon.get(c)
        if cur is None or (eid.startswith("pure:") and not cur.startswith("pure:")) \
           or (eid.startswith("pure:") == cur.startswith("pure:") and eid < cur):
            canon[c] = eid

    out = pa.Table.from_pylist(
        [{"entity_id": eid, "canonical_id": canon[labels[i]]} for i, eid in enumerate(ents)],
        schema=pa.schema([("entity_id", pa.string()), ("canonical_id", pa.string())]))
    pq.write_table(out, f"{ST}/person_cluster.parquet", compression="zstd")

    sizes = {}
    for i in range(n_real):
        sizes[labels[i]] = sizes.get(labels[i], 0) + 1
    n_clusters = len(sizes)
    merged = sum(1 for v in sizes.values() if v > 1)
    biggest = sorted(sizes.values(), reverse=True)[:10]
    print(f"clusters: {n_clusters:,} (from {n_real:,} entities; {merged:,} multi-entity)")
    print(f"largest cluster sizes: {biggest}")
    print(f"done in {time.time() - t0:.1f}s -> {ST}/person_cluster.parquet")


if __name__ == "__main__":
    main()
