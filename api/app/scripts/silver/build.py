# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Gold tables ("silver" step 3): merged, deduped node/edge tables for Neo4j.

Reads staging Parquet + person_cluster.parquet, applies the type crosswalk and
output dedup (DOI primary, validated title+year+surname fallback for no-DOI
Pure records), and writes gold Parquet under SILVER_DIR/gold/:

  node_output, node_person, node_org, node_topic,
  edge_authored, edge_affiliated, edge_part_of, edge_has_topic,
  edge_co_authored, embed_input

Run:  cd api && PYTHONPATH=. python3 -m app.scripts.silver.build
"""
from __future__ import annotations

import os
import time

import duckdb

from app.scripts.silver.crosswalk import OA_TYPE_MAP, PURE_TYPE_MAP

SILVER = os.getenv("SILVER_DIR", "/var/lib/research-ai/silver")
ST, GOLD = SILVER + "/staging", SILVER + "/gold"
UU_ROR = "04pp8hn57"
COAUTHOR_MAX_TEAM = 50   # skip consortium papers for CO_AUTHORED derivation


def main():
    t0 = time.time()
    os.makedirs(GOLD, exist_ok=True)
    db = duckdb.connect()
    db.execute(f"SET threads TO {os.cpu_count()}")

    # ---- crosswalk as tables -------------------------------------------------
    db.execute("CREATE TEMP TABLE xw_pure(tail VARCHAR, unified VARCHAR, is_research BOOLEAN)")
    db.executemany("INSERT INTO xw_pure VALUES (?,?,?)",
                   [(k, v[0], v[1]) for k, v in PURE_TYPE_MAP.items()])
    db.execute("CREATE TEMP TABLE xw_oa(oa_type VARCHAR, unified VARCHAR, is_research BOOLEAN)")
    db.executemany("INSERT INTO xw_oa VALUES (?,?,?)",
                   [(k, v[0], v[1]) for k, v in OA_TYPE_MAP.items()])

    # ---- title normalization for the no-DOI fallback matcher ------------------
    db.execute(r"""
    CREATE TEMP MACRO norm_title(t) AS
      trim(regexp_replace(regexp_replace(strip_accents(lower(
            regexp_replace(coalesce(t,''), '<[^>]+>', '', 'g'))),
          '[^a-z0-9 ]', ' ', 'g'), ' +', ' ', 'g'))
    """)

    # ---- 1. match no-DOI Pure outputs to OA works (hidden dupes) --------------
    db.execute(f"""
    CREATE TEMP TABLE pure_out AS
    SELECT p.*, x.unified AS u_type, x.is_research
    FROM '{ST}/src_pure_output.parquet' p LEFT JOIN xw_pure x ON x.tail = p.type_tail
    """)
    db.execute(f"""
    CREATE TEMP TABLE oa_work AS
    SELECT w.*, x.unified AS u_type, x.is_research
    FROM '{ST}/src_oa_work.parquet' w LEFT JOIN xw_oa x ON x.oa_type = w.type
    """)
    # precompute normalized titles once -> two equi-joins (hash joins), never
    # a nested-loop join with per-row regexes
    db.execute("""
    CREATE TEMP TABLE pure_norm AS
    SELECT uuid, year, norm_title(title) AS nt,
           CASE WHEN length(split_part(title, ':', 1)) >= 25
                THEN norm_title(split_part(title, ':', 1)) END AS nt_colon
    FROM pure_out
    WHERE doi IS NULL AND title IS NOT NULL AND length(norm_title(title)) >= 15
    """)
    db.execute("""
    CREATE TEMP TABLE oa_norm AS
    SELECT key, year, norm_title(title) AS nt,
           CASE WHEN length(split_part(title, ':', 1)) >= 25
                THEN norm_title(split_part(title, ':', 1)) END AS nt_colon
    FROM oa_work WHERE title IS NOT NULL
    """)
    db.execute(f"""
    CREATE TEMP TABLE hidden_match AS
    WITH pure_surname AS (
        SELECT output_uuid, list(DISTINCT norm_title(last_name)) AS surnames
        FROM '{ST}/src_pure_authorship.parquet' WHERE last_name IS NOT NULL
        GROUP BY output_uuid
    ),
    oa_surname AS (
        SELECT work_key,
               list(DISTINCT norm_title(regexp_extract(display_name, '(\\S+)$', 1))) AS surnames
        FROM '{ST}/src_oa_authorship.parquet' WHERE display_name IS NOT NULL
        GROUP BY work_key
    ),
    title_pairs AS (
        SELECT p.uuid AS pure_uuid, w.key AS oa_key, p.year AS p_year, w.year AS w_year
        FROM pure_norm p JOIN oa_norm w ON w.nt = p.nt
        UNION
        SELECT p.uuid, w.key, p.year, w.year
        FROM pure_norm p JOIN oa_norm w ON w.nt_colon = p.nt_colon
        WHERE p.nt_colon IS NOT NULL
    ),
    cand AS (
        SELECT tp.pure_uuid, tp.oa_key,
               row_number() OVER (PARTITION BY tp.pure_uuid ORDER BY tp.w_year) AS rn
        FROM title_pairs tp
        JOIN pure_surname ps ON ps.output_uuid = tp.pure_uuid
        JOIN oa_surname  ws ON ws.work_key = tp.oa_key
        WHERE abs(coalesce(tp.p_year, 0) - coalesce(tp.w_year, 0)) <= 1
          AND len(list_intersect(ps.surnames, ws.surnames)) >= 1
    )
    SELECT pure_uuid, oa_key FROM cand WHERE rn = 1
    """)

    # ---- 2. node_output: DOI groups + hidden matches + leftovers --------------
    # canonical output id: doi | oa:<hash> | pure:<uuid>
    db.execute(f"""
    CREATE TEMP TABLE out_map AS      -- (source, src_key, output_id)
    WITH pure_eff AS (                -- pure uuid -> effective merge key
        SELECT p.uuid,
               COALESCE(p.doi, w.key, 'pure:' || p.uuid) AS output_id
        FROM pure_out p
        LEFT JOIN hidden_match hm ON hm.pure_uuid = p.uuid
        LEFT JOIN oa_work w ON w.key = hm.oa_key
    )
    SELECT 'pure' AS source, uuid AS src_key, output_id FROM pure_eff
    UNION ALL
    SELECT 'oa', key, key FROM oa_work
    UNION ALL
    SELECT 'yoda', doi, doi FROM '{ST}/src_yoda.parquet' WHERE doi IS NOT NULL
    UNION ALL
    SELECT 'rsd', slug, COALESCE(concept_doi, 'rsd:' || slug) FROM '{ST}/src_rsd.parquet'
    UNION ALL
    SELECT 'pure_dataset', uuid, COALESCE(doi, 'pure:' || uuid)
    FROM '{ST}/src_pure_dataset.parquet'
    """)

    db.execute(f"""
    CREATE TEMP TABLE node_output AS
    WITH pure_side AS (
        SELECT m.output_id,
               arg_max(p.title, p.n_authors) AS title,
               max(p.year) AS year,
               arg_max(p.u_type, p.is_research) AS u_type,
               bool_or(coalesce(p.is_research, false)) AS is_research,
               count(*) AS n_pure,
               min(p.uuid) AS pure_uuid
        FROM out_map m JOIN pure_out p ON m.source='pure' AND m.src_key = p.uuid
        GROUP BY m.output_id
    ),
    oa_side AS (
        SELECT m.output_id,
               max(w.title) AS title, max(w.year) AS year,
               max(w.u_type) AS u_type, bool_or(coalesce(w.is_research, false)) AS is_research,
               max(w.abstract) AS abstract, max(w.venue) AS venue,
               max(w.venue_type) AS venue_type,
               bool_or(w.is_oa) AS is_oa, max(w.oa_status) AS oa_status,
               max(w.topic_id) AS topic_id, max(w.topic_score) AS topic_score,
               min(w.key) AS oa_key
        FROM out_map m JOIN oa_work w ON m.source='oa' AND m.src_key = w.key
        GROUP BY m.output_id
    ),
    yoda_side AS (
        SELECT m.output_id, max(y.title) AS title, max(y.year) AS year,
               max(y.abstract) AS abstract
        FROM out_map m JOIN '{ST}/src_yoda.parquet' y
          ON m.source='yoda' AND m.src_key = y.doi
        GROUP BY m.output_id
    ),
    rsd_side AS (
        SELECT m.output_id, max(r.brand_name) AS title, max(r.first_year) AS year
        FROM out_map m JOIN '{ST}/src_rsd.parquet' r ON m.source='rsd' AND m.src_key = r.slug
        GROUP BY m.output_id
    ),
    pure_ds_side AS (
        SELECT m.output_id, max(d.title) AS title, max(d.year) AS year
        FROM out_map m JOIN '{ST}/src_pure_dataset.parquet' d
          ON m.source='pure_dataset' AND m.src_key = d.uuid
        GROUP BY m.output_id
    ),
    ids AS (SELECT DISTINCT output_id FROM out_map)
    SELECT i.output_id AS id,
           CASE WHEN i.output_id LIKE 'pure:%' OR i.output_id LIKE 'oa:%'
                     OR i.output_id LIKE 'rsd:%' THEN NULL
                ELSE i.output_id END AS doi,
           -- Pure truncates subtitles at ':' -> prefer the OA title when longer.
           -- Same markup cleaning as abstracts below (publisher metadata embeds
           -- <sub>/<i> tags + escaped entities in ~2% of titles); tags removed
           -- without padding so chemical formulas stay intact (Eu<sub>2</sub>O -> Eu2O).
           nullif(trim(regexp_replace(
               replace(replace(replace(replace(
                   regexp_replace(
                       CASE WHEN oa.title IS NOT NULL
                                 AND length(oa.title) > coalesce(length(p.title), 0)
                            THEN oa.title
                            ELSE coalesce(p.title, oa.title, y.title, r.title, pd.title) END,
                       '</?[A-Za-z][^>]*>', '', 'g'),
                   '&lt;', '<'), '&gt;', '>'), '&quot;', '"'), '&amp;', '&'),
               '\\s+', ' ', 'g')), '') AS title,
           coalesce(p.year, oa.year, y.year, r.year, pd.year) AS year,
           -- crosswalk precedence: Pure wins; OA review upgrades Pure article
           CASE
             WHEN y.output_id IS NOT NULL OR pd.output_id IS NOT NULL THEN 'dataset'
             WHEN r.output_id IS NOT NULL THEN 'software'
             WHEN p.u_type = 'article' AND oa.u_type = 'review' THEN 'review'
             ELSE coalesce(p.u_type, oa.u_type, 'other') END AS type,
           CASE
             WHEN y.output_id IS NOT NULL OR pd.output_id IS NOT NULL
                  OR r.output_id IS NOT NULL THEN true
             WHEN p.output_id IS NOT NULL THEN p.is_research
             ELSE coalesce(oa.is_research, false) END AS is_research_output,
           -- Clean harvested abstracts at the merge point: Crossref/OpenAlex embed
           -- each formula twice (TeX "$$...$$" + a MathML twin); drop the MathML
           -- element, strip remaining markup keeping inner text, unescape entities,
           -- collapse whitespace. Mirrors app/utils/text.py::clean_abstract — keep
           -- the two in sync (changing this re-embeds affected outputs on rebuild).
           nullif(regexp_replace(trim(regexp_replace(
               replace(replace(replace(replace(
                   regexp_replace(
                       regexp_replace(coalesce(oa.abstract, y.abstract),
                                      '<mml:math.*?</mml:math>', ' ', 'gs'),
                       '</?[A-Za-z][^>]*>', ' ', 'g'),
                   '&lt;', '<'), '&gt;', '>'), '&quot;', '"'), '&amp;', '&'),
               '\\s+', ' ', 'g')), '(?i)^abstract[\\s:.—-]+', ''), '') AS abstract,
           coalesce(oa.abstract, y.abstract) IS NOT NULL AS has_abstract,
           nullif(trim(regexp_replace(
               replace(replace(replace(replace(
                   regexp_replace(oa.venue, '</?[A-Za-z][^>]*>', '', 'g'),
                   '&lt;', '<'), '&gt;', '>'), '&quot;', '"'), '&amp;', '&'),
               '\\s+', ' ', 'g')), '') AS venue,
           oa.is_oa, oa.oa_status,
           oa.topic_id, oa.topic_score,
           p.pure_uuid, oa.oa_key,
           concat_ws(',', CASE WHEN p.output_id IS NOT NULL THEN 'pure' END,
                          CASE WHEN oa.output_id IS NOT NULL THEN 'openalex' END,
                          CASE WHEN y.output_id IS NOT NULL THEN 'yoda' END,
                          CASE WHEN pd.output_id IS NOT NULL THEN 'pure' END,
                          CASE WHEN r.output_id IS NOT NULL THEN 'rsd' END) AS sources
    FROM ids i
    LEFT JOIN pure_side p USING (output_id)
    LEFT JOIN oa_side oa USING (output_id)
    LEFT JOIN yoda_side y USING (output_id)
    LEFT JOIN rsd_side r USING (output_id)
    LEFT JOIN pure_ds_side pd USING (output_id)
    """)
    n_dropped = db.execute(
        "DELETE FROM node_output WHERE title IS NULL OR trim(title) = ''").fetchone()[0]
    print(f"dropped {n_dropped} title-less outputs")
    db.execute(f"COPY node_output TO '{GOLD}/node_output.parquet' (COMPRESSION zstd)")

    # ---- 3. person map: entity -> canonical -----------------------------------
    db.execute(f"""
    CREATE TEMP TABLE pmap AS
    SELECT entity_id, canonical_id FROM '{ST}/person_cluster.parquet'
    """)

    # orcid -> canonical (for Yoda/RSD contributor resolution)
    db.execute(f"""
    CREATE TEMP TABLE orcid_canon AS
    WITH e AS (
        SELECT 'pure:' || p.uuid AS entity_id, p.orcid
        FROM '{ST}/src_pure_person.parquet' p WHERE p.orcid IS NOT NULL
        UNION ALL
        SELECT DISTINCT 'oa:' || author_id, orcid
        FROM '{ST}/src_oa_authorship.parquet' WHERE orcid IS NOT NULL
    )
    SELECT e.orcid, min(m.canonical_id) AS canonical_id
    FROM e JOIN pmap m USING (entity_id) GROUP BY e.orcid
    """)

    # ---- 4. edge_authored ------------------------------------------------------
    db.execute(f"""
    CREATE TEMP TABLE edge_authored AS
    WITH raw AS (
        SELECT m.canonical_id AS person_id, om.output_id,
               a.seq, a.corresponding, NULL AS position
        FROM '{ST}/src_pure_authorship.parquet' a
        JOIN pmap m ON m.entity_id = 'pure:' || a.person_uuid
        JOIN out_map om ON om.source = 'pure' AND om.src_key = a.output_uuid
        WHERE a.person_uuid IS NOT NULL
        UNION ALL
        SELECT m.canonical_id, om.output_id, a.seq, a.corresponding, a.position
        FROM '{ST}/src_oa_authorship.parquet' a
        JOIN pmap m ON m.entity_id = 'oa:' || a.author_id
        JOIN out_map om ON om.source = 'oa' AND om.src_key = a.work_key
        UNION ALL
        SELECT oc.canonical_id, om.output_id, NULL, NULL, NULL
        FROM '{ST}/src_yoda_person.parquet' y
        JOIN orcid_canon oc ON oc.orcid = y.orcid
        JOIN out_map om ON om.source = 'yoda' AND om.src_key = y.doi
        UNION ALL
        SELECT oc.canonical_id, om.output_id, NULL, NULL, NULL
        FROM '{ST}/src_rsd_person.parquet' r
        JOIN orcid_canon oc ON oc.orcid = r.orcid
        JOIN out_map om ON om.source = 'rsd' AND om.src_key = r.slug
        UNION ALL
        SELECT m.canonical_id, om.output_id, a.seq, NULL, NULL
        FROM '{ST}/src_pure_dataset_person.parquet' a
        JOIN pmap m ON m.entity_id = 'pure:' || a.person_uuid
        JOIN out_map om ON om.source = 'pure_dataset' AND om.src_key = a.dataset_uuid
        WHERE a.person_uuid IS NOT NULL
    )
    SELECT person_id, output_id,
           min(seq) AS seq,
           bool_or(coalesce(corresponding, false)) AS corresponding,
           max(position) AS position
    FROM raw GROUP BY person_id, output_id
    """)
    db.execute("DELETE FROM edge_authored WHERE output_id NOT IN (SELECT id FROM node_output)")
    db.execute(f"COPY edge_authored TO '{GOLD}/edge_authored.parquet' (COMPRESSION zstd)")

    # ---- 5. node_person (only people with >=1 edge or UU staff) ----------------
    db.execute(f"""
    CREATE TEMP TABLE node_person AS
    WITH pure_m AS (
        SELECT m.canonical_id,
               max(p.first_name) AS pure_first, max(p.last_name) AS pure_last,
               max(p.orcid) AS orcid, min(p.uuid) AS pure_uuid, count(*) AS n_pure
        FROM '{ST}/src_pure_person.parquet' p
        JOIN pmap m ON m.entity_id = 'pure:' || p.uuid
        GROUP BY m.canonical_id
    ),
    pure_ids AS (
        SELECT m.canonical_id,
               max(CASE WHEN i.id_type='scopusauthor' THEN i.value END) AS scopus_id,
               max(CASE WHEN i.id_type='isni' THEN replace(i.value,' ','') END) AS isni,
               max(CASE WHEN i.id_type='digitalauthor' THEN i.value END) AS dai
        FROM '{ST}/src_pure_person_id.parquet' i
        JOIN pmap m ON m.entity_id = 'pure:' || i.person_uuid
        GROUP BY m.canonical_id
    ),
    oa_m AS (
        SELECT m.canonical_id,
               arg_max(a.display_name, a.cnt) AS oa_name,
               max(a.orcid) AS orcid,
               list(DISTINCT a.author_id) AS oa_ids
        FROM (
            SELECT author_id, orcid, display_name, count(*) AS cnt
            FROM '{ST}/src_oa_authorship.parquet'
            WHERE author_id IS NOT NULL
            GROUP BY 1, 2, 3
        ) a
        JOIN pmap m ON m.entity_id = 'oa:' || a.author_id
        GROUP BY m.canonical_id
    ),
    stats AS (
        SELECT person_id AS canonical_id, count(*) AS n_outputs
        FROM edge_authored GROUP BY 1
    )
    SELECT c.canonical_id AS id,
           -- Name priority: Pure (authoritative HR record for UU staff), then
           -- ORCID when it has BOTH given+family (self-maintained by the
           -- researcher: proper casing, full given names), then OpenAlex's most
           -- frequent display_name (publisher-derived: initials, diacritic loss,
           -- spelling variants). A family-only ORCID name never wins.
           -- For staff, the family name alone is upgraded to ORCID's when that
           -- is a strictly fuller form of the same name (HR can lag hyphenated
           -- or double-barrelled names: Pure "Hulpuş" vs ORCID
           -- "Karnstedt-Hulpuş"). The containment guard makes a swap to a
           -- different person's or publisher-mangled name impossible.
           -- The given name is upgraded too, but ONLY when Pure stores bare
           -- initials ("I.R.") and ORCID has a fuller given name with the
           -- same first letter (~20% of staff records); the first letter is
           -- re-capitalised because ORCID self-entries are sometimes
           -- lowercase ("nienke").
           CASE WHEN p.pure_last IS NOT NULL
                THEN concat_ws(' ',
                     CASE WHEN n.given IS NOT NULL
                               AND regexp_matches(trim(p.pure_first), '^([A-Za-z]\\.\\s?)+$')
                               AND len(trim(n.given)) > len(trim(p.pure_first))
                               AND lower(strip_accents(left(trim(n.given), 1)))
                                   = lower(strip_accents(left(trim(p.pure_first), 1)))
                          THEN concat(upper(left(trim(n.given), 1)), substr(trim(n.given), 2))
                          ELSE p.pure_first END,
                     CASE WHEN n.family IS NOT NULL
                               AND len(trim(n.family)) > len(trim(p.pure_last))
                               AND contains(strip_accents(lower(trim(n.family))),
                                            strip_accents(lower(trim(p.pure_last))))
                          THEN trim(n.family) ELSE p.pure_last END)
                ELSE coalesce(
                    CASE WHEN n.given IS NOT NULL AND n.family IS NOT NULL
                         THEN n.given || ' ' || n.family END,
                    o.oa_name,
                    n.given || ' ' || n.family) END AS name,
           p.pure_last IS NOT NULL AS is_uu_staff,
           coalesce(p.orcid, o.orcid) AS orcid,
           pi.scopus_id, pi.isni, pi.dai,
           p.pure_uuid, o.oa_ids,
           o.oa_name AS oa_display_name,
           coalesce(s.n_outputs, 0) AS n_outputs,
           concat_ws(',', CASE WHEN p.canonical_id IS NOT NULL THEN 'pure' END,
                          CASE WHEN o.canonical_id IS NOT NULL THEN 'openalex' END) AS sources
    FROM (SELECT DISTINCT canonical_id FROM pmap) c
    LEFT JOIN pure_m p USING (canonical_id)
    LEFT JOIN pure_ids pi USING (canonical_id)
    LEFT JOIN oa_m o USING (canonical_id)
    LEFT JOIN stats s USING (canonical_id)
    -- src_orcid_person has ~20 duplicate ORCID rows; dedupe so the join can't fan out
    LEFT JOIN (SELECT orcid, max(given) AS given, max(family) AS family
               FROM '{ST}/src_orcid_person.parquet' GROUP BY orcid) n
           ON n.orcid = coalesce(p.orcid, o.orcid)
    WHERE p.canonical_id IS NOT NULL OR coalesce(s.n_outputs, 0) > 0
    """)
    db.execute(f"COPY node_person TO '{GOLD}/node_person.parquet' (COMPRESSION zstd)")

    # ---- 6. node_org + edge_part_of -------------------------------------------
    db.execute(f"""
    CREATE TEMP TABLE node_org AS
    -- UU-internal units from Pure (keyed by pure uuid)
    SELECT 'puorg:' || uuid AS id, name, type_label AS org_type,
           NULL AS ror, 'NL' AS country_code, NULL AS country, NULL AS city,
           true AS is_uu_internal, 'pure' AS sources
    FROM '{ST}/src_pure_org.parquet'
    UNION ALL
    -- external orgs from ROR (covers all OA institutions with a ROR + lineage)
    SELECT 'ror:' || ror, name, org_type, ror, country_code, country, city,
           ror = '{UU_ROR}', 'ror'
    FROM '{ST}/src_ror.parquet'
    UNION ALL
    -- OA institutions without ROR
    SELECT DISTINCT 'oaorg:' || inst_id, arg_max(inst_name, cnt), max(inst_type),
           NULL, max(country), NULL, NULL, false, 'openalex'
    FROM (
        SELECT inst_id, inst_name, inst_type, country, count(*) AS cnt
        FROM '{ST}/src_oa_author_inst.parquet'
        WHERE ror IS NULL AND inst_id IS NOT NULL
        GROUP BY 1, 2, 3, 4
    ) GROUP BY inst_id
    UNION ALL
    -- OA institutions whose ROR id is missing from the ROR harvest (withdrawn/new)
    SELECT 'ror:' || ror, arg_max(inst_name, cnt), max(inst_type),
           ror, max(country), NULL, NULL, false, 'openalex'
    FROM (
        SELECT i.ror, i.inst_name, i.inst_type, i.country, count(*) AS cnt
        FROM '{ST}/src_oa_author_inst.parquet' i
        WHERE i.ror IS NOT NULL
          AND i.ror NOT IN (SELECT ror FROM '{ST}/src_ror.parquet')
        GROUP BY 1, 2, 3, 4
    ) GROUP BY ror
    """)
    db.execute(f"COPY node_org TO '{GOLD}/node_org.parquet' (COMPRESSION zstd)")

    db.execute(f"""
    CREATE TEMP TABLE edge_part_of AS
    SELECT 'puorg:' || uuid AS child_id, 'puorg:' || parent_uuid AS parent_id, 'pure' AS source
    FROM '{ST}/src_pure_org.parquet' WHERE parent_uuid IS NOT NULL
    UNION
    SELECT 'ror:' || CASE WHEN rel_type = 'parent' THEN ror ELSE other_ror END,
           'ror:' || CASE WHEN rel_type = 'parent' THEN other_ror ELSE ror END,
           'ror'
    FROM '{ST}/src_ror_rel.parquet' WHERE rel_type IN ('parent', 'child')
    UNION
    -- Bridge the two UU roots: the Pure org tree root (no ROR, no parent) is the
    -- internal-subdivision view of the canonical ROR institution that OpenAlex
    -- affiliations point at. Without this edge, PART_OF rollups and ancestor
    -- exclusion treat 'Universiteit Utrecht' (puorg) and 'Utrecht University'
    -- (ror:{UU_ROR}) as unrelated organisations.
    SELECT 'puorg:' || uuid, 'ror:{UU_ROR}', 'uu-root-bridge'
    FROM '{ST}/src_pure_org.parquet' WHERE parent_uuid IS NULL
    """)
    db.execute("""
    DELETE FROM edge_part_of
    WHERE parent_id NOT IN (SELECT id FROM node_org)
       OR child_id  NOT IN (SELECT id FROM node_org)
    """)
    db.execute(f"COPY edge_part_of TO '{GOLD}/edge_part_of.parquet' (COMPRESSION zstd)")

    # ---- 7. edge_affiliated -----------------------------------------------------
    db.execute(f"""
    CREATE TEMP TABLE edge_affiliated AS
    SELECT m.canonical_id AS person_id, 'puorg:' || a.org_uuid AS org_id,
           min(a.start_date) AS from_date, max(a.end_date) AS to_date,
           bool_or(a.end_date IS NULL) AS current, 'pure' AS source,
           NULL AS n_works
    FROM '{ST}/src_pure_person_affil.parquet' a
    JOIN pmap m ON m.entity_id = 'pure:' || a.person_uuid
    GROUP BY 1, 2
    UNION ALL
    SELECT m.canonical_id,
           CASE WHEN i.ror IS NOT NULL THEN 'ror:' || i.ror ELSE 'oaorg:' || i.inst_id END,
           cast(min(w.year) AS VARCHAR), cast(max(w.year) AS VARCHAR),
           max(w.year) >= year(current_date) - 2, 'openalex', count(DISTINCT i.work_key)
    FROM '{ST}/src_oa_author_inst.parquet' i
    JOIN '{ST}/src_oa_authorship.parquet' a
      ON a.work_key = i.work_key AND a.seq = i.seq
    JOIN '{ST}/src_oa_work.parquet' w ON w.key = i.work_key
    JOIN pmap m ON m.entity_id = 'oa:' || a.author_id
    WHERE i.inst_id IS NOT NULL
    GROUP BY 1, 2
    """)
    # persons can drop out of node_person (e.g. their only outputs were
    # title-less); their affiliation edges must drop with them
    db.execute("DELETE FROM edge_affiliated "
               "WHERE person_id NOT IN (SELECT id FROM node_person)")
    db.execute(f"COPY edge_affiliated TO '{GOLD}/edge_affiliated.parquet' (COMPRESSION zstd)")

    # ---- 8. node_topic + edge_has_topic + topic tree ----------------------------
    db.execute(f"""
    CREATE TEMP TABLE node_topic AS
    SELECT topic_id AS id, max(topic_name) AS name, 'topic' AS level,
           max(subfield_id) AS parent_id
    FROM '{ST}/src_oa_work.parquet' WHERE topic_id IS NOT NULL GROUP BY topic_id
    UNION ALL
    SELECT subfield_id, max(subfield_name), 'subfield', max(field_id)
    FROM '{ST}/src_oa_work.parquet' WHERE subfield_id IS NOT NULL GROUP BY subfield_id
    UNION ALL
    SELECT field_id, max(field_name), 'field', max(domain_id)
    FROM '{ST}/src_oa_work.parquet' WHERE field_id IS NOT NULL GROUP BY field_id
    UNION ALL
    SELECT domain_id, max(domain_name), 'domain', NULL
    FROM '{ST}/src_oa_work.parquet' WHERE domain_id IS NOT NULL GROUP BY domain_id
    """)
    db.execute(f"COPY node_topic TO '{GOLD}/node_topic.parquet' (COMPRESSION zstd)")

    db.execute("""
    CREATE TEMP TABLE edge_has_topic AS
    SELECT id AS output_id, topic_id, topic_score AS score
    FROM node_output WHERE topic_id IS NOT NULL
    """)
    db.execute(f"COPY edge_has_topic TO '{GOLD}/edge_has_topic.parquet' (COMPRESSION zstd)")

    # ---- 9. edge_co_authored (skip consortium papers) ---------------------------
    db.execute(f"""
    CREATE TEMP TABLE edge_co_authored AS
    WITH team AS (
        SELECT output_id, count(*) AS n FROM edge_authored GROUP BY output_id
    ),
    ok AS (
        SELECT a.person_id, a.output_id, o.year
        FROM edge_authored a
        JOIN team t USING (output_id)
        JOIN node_output o ON o.id = a.output_id
        WHERE t.n <= {COAUTHOR_MAX_TEAM}
    )
    SELECT a.person_id AS a, b.person_id AS b,
           count(*) AS n_outputs, max(a.year) AS last_year
    FROM ok a JOIN ok b ON a.output_id = b.output_id AND a.person_id < b.person_id
    GROUP BY 1, 2
    """)
    db.execute(f"COPY edge_co_authored TO '{GOLD}/edge_co_authored.parquet' (COMPRESSION zstd)")

    # ---- 10. embed_input ----------------------------------------------------------
    db.execute("""
    CREATE TEMP TABLE embed_input AS
    SELECT id AS output_id,
           concat_ws('. ',
             title,
             CASE WHEN abstract IS NOT NULL THEN substr(abstract, 1, 4000) END,
             (SELECT 'Topics: ' || string_agg(DISTINCT t.name, '; ')
              FROM edge_has_topic ht JOIN node_topic t ON t.id = ht.topic_id
              WHERE ht.output_id = node_output.id),
             CASE WHEN venue IS NOT NULL THEN 'Published in ' || venue END
           ) AS text,
           NOT has_abstract AS weak
    FROM node_output
    WHERE title IS NOT NULL AND is_research_output
    """)
    db.execute(f"COPY embed_input TO '{GOLD}/embed_input.parquet' (COMPRESSION zstd)")

    # ---- report -------------------------------------------------------------------
    print(f"gold build done in {time.time() - t0:.1f}s -> {GOLD}")
    for tbl in ("node_output", "node_person", "node_org", "node_topic",
                "edge_authored", "edge_affiliated", "edge_part_of",
                "edge_has_topic", "edge_co_authored", "embed_input"):
        n = db.execute(f"SELECT count(*) FROM {tbl}").fetchone()[0]
        print(f"  {tbl:22s} {n:>12,}")
    print("\nhidden no-DOI Pure->OA matches:",
          db.execute("SELECT count(*) FROM hidden_match").fetchone()[0])
    print("output type distribution:")
    for t, c in db.execute(
        "SELECT type, count(*) FROM node_output GROUP BY 1 ORDER BY 2 DESC LIMIT 20"
    ).fetchall():
        print(f"  {c:8,}  {t}")


if __name__ == "__main__":
    main()
