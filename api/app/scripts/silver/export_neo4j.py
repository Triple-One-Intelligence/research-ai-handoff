# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Export gold parquet -> neo4j-admin import CSVs ("silver" step 5).

Writes SILVER_DIR/neo4j_csv/*.csv in neo4j-admin `database import full` format.
Embeddings ride along as a `;`-separated float[] column on the outputs CSV.
Newlines inside text fields are flattened so --multiline-fields isn't needed.

Run:  cd api && PYTHONPATH=. python3 -m app.scripts.silver.export_neo4j
"""
from __future__ import annotations

import array
import csv
import os
import time

import duckdb

SILVER = os.getenv("SILVER_DIR", "/var/lib/research-ai/silver")
GOLD, OUT = SILVER + "/gold", SILVER + "/neo4j_csv"


def clean_expr(col: str) -> str:
    """SQL: strip CR/LF/tab so neo4j-admin never sees multiline fields."""
    return (f"trim(regexp_replace(regexp_replace({col}, '[\\r\\n\\t]+', ' ', 'g'),"
            f" ' +', ' ', 'g'))")


# Invisible/format characters that pollute harvested author names (soft hyphen,
# zero-widths, bidi controls, BOM). They make good names sort as garbage at the top
# of member lists, so they are removed outright. RE2 \x{...} escapes (duckdb regex).
_NAME_INVISIBLES = r"[\x{00AD}\x{200B}-\x{200F}\x{202A}-\x{202E}\x{2066}-\x{2069}\x{FEFF}]"


def person_name_expr(col: str) -> str:
    """SQL: `clean_expr` plus harvested-name repairs.

    Decodes stray HTML entities ("&gt;Louis"), removes invisible bidi/zero-width
    characters, turns NBSP into a regular space and strips leading junk ("//", ">",
    stray digits, daggers) up to the first letter — while keeping leading apostrophes
    so Dutch names like "'t Hooft" survive. Mirrors the live-graph backfill in
    app/scripts/maintenance/clean_person_names.py; keep the two in sync.
    """
    decoded = (
        f"replace(replace(replace(replace(replace({col},"
        f" '&gt;', '>'), '&lt;', '<'), '&quot;', '\"'), '&#39;', ''''), '&amp;', '&')"
    )
    no_invis = f"regexp_replace({decoded}, '{_NAME_INVISIBLES}', '', 'g')"
    no_nbsp = f"replace({no_invis}, chr(160), ' ')"
    no_lead = f"regexp_replace({no_nbsp}, '^[^\\p{{L}}''\\x{{2019}}]+', '')"
    return clean_expr(no_lead)


def main():
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    db = duckdb.connect()
    db.execute(f"SET threads TO {os.cpu_count()}")

    # The uu-root-bridge edges (build.py) mark Pure tree roots that are the same
    # institution as a ROR node ('Universiteit Utrecht' == 'Utrecht University').
    # At export time the duplicate roots are MERGED into the ROR node: dropped from
    # node_org, edges repointed, names absorbed into search_ascii.
    db.execute(f"""
    CREATE TEMP TABLE uu_root_map AS
    SELECT child_id AS old_id, parent_id AS new_id
    FROM '{GOLD}/edge_part_of.parquet' WHERE source = 'uu-root-bridge'
    """)

    copies: list[tuple[str, str]] = [
        # ---- nodes -----------------------------------------------------------
        ("person", f"""
         SELECT id AS "id:ID(person)",
                {person_name_expr('name')} AS name,
                orcid, scopus_id, isni, dai, pure_uuid,
                {person_name_expr('oa_display_name')} AS oa_display_name,
                list_aggr(coalesce(oa_ids, []), 'string_agg', ';') AS "oa_ids:string[]",
                is_uu_staff AS "is_uu_staff:boolean",
                n_outputs AS "n_outputs:int",
                -- diacritic-folded search blob: 'grone' must find 'Gröne'
                -- (accent-folded recall column for search)
                lower(strip_accents(concat_ws(' ', {person_name_expr('name')}, {person_name_expr('oa_display_name')}))) AS search_ascii,
                -- consistent full display names: prefer the OpenAlex name when the
                -- Pure name is initials-style ("D.G.B.J. Dieks" -> "Dennis Dieks")
                -- or when the OA name is simply more complete
                CASE WHEN oa_display_name IS NOT NULL AND oa_display_name <> name
                          AND (length(oa_display_name) > length(coalesce(name, ''))
                               OR (regexp_matches(coalesce(name, ''), '[A-Z]\\.')
                                   AND NOT regexp_matches(oa_display_name, '[A-Z]\\.')))
                     THEN {person_name_expr('oa_display_name')} ELSE {person_name_expr('name')} END AS display_name,
                -- hide from search: zero-output staff, org-artifact "authors" and
                -- placeholder names with no letters at all ("_ _")
                (coalesce(n_outputs, 0) = 0
                 OR lower(name) SIMILAR TO '%(university|universiteit|library|laboratory|institute|department|faculty|centre for|center for|consortium|study group|working group)%'
                 OR NOT regexp_matches(coalesce(name, ''), '\\p{{L}}')
                ) AS "search_hidden:boolean",
                sources, 'Person' AS ":LABEL"
         FROM '{GOLD}/node_person.parquet'
        """),
        ("org", f"""
         SELECT o.id AS "id:ID(org)",
                {clean_expr('o.name')} AS name, o.ror, o.org_type, o.country, o.country_code,
                o.city, o.is_uu_internal AS "is_uu:boolean", o.sources,
                lower(strip_accents(concat_ws(' ', {clean_expr('o.name')}, merged.names))) AS search_ascii,
                'Organization' AS ":LABEL"
         FROM '{GOLD}/node_org.parquet' o
         LEFT JOIN (
             SELECT m.new_id, string_agg(r.name, ' ') AS names
             FROM uu_root_map m JOIN '{GOLD}/node_org.parquet' r ON r.id = m.old_id
             GROUP BY m.new_id
         ) merged ON merged.new_id = o.id
         WHERE o.id NOT IN (SELECT old_id FROM uu_root_map)
        """),
        ("topic", f"""
         SELECT id AS "id:ID(topic)", {clean_expr('name')} AS name, level,
                'Topic' AS ":LABEL"
         FROM '{GOLD}/node_topic.parquet'
        """),
        # ---- relationships ----------------------------------------------------
        ("authored", f"""
         SELECT person_id AS ":START_ID(person)", output_id AS ":END_ID(output)",
                seq AS "seq:int", corresponding AS "corresponding:boolean", position
         FROM '{GOLD}/edge_authored.parquet'
        """),
        ("affiliated", f"""
         SELECT person_id AS ":START_ID(person)",
                coalesce(m.new_id, org_id) AS ":END_ID(org)",
                from_date AS "from", to_date AS "to",
                current AS "current:boolean", n_works AS "n_works:int", source
         FROM '{GOLD}/edge_affiliated.parquet'
         LEFT JOIN uu_root_map m ON m.old_id = org_id
        """),
        ("part_of", f"""
         SELECT child_id AS ":START_ID(org)",
                coalesce(m.new_id, parent_id) AS ":END_ID(org)", source
         FROM '{GOLD}/edge_part_of.parquet'
         LEFT JOIN uu_root_map m ON m.old_id = parent_id
         WHERE source <> 'uu-root-bridge'
           AND child_id NOT IN (SELECT old_id FROM uu_root_map)
        """),
        ("has_topic", f"""
         SELECT output_id AS ":START_ID(output)", topic_id AS ":END_ID(topic)",
                score AS "score:float"
         FROM '{GOLD}/edge_has_topic.parquet'
        """),
        ("subfield_of", f"""
         SELECT id AS ":START_ID(topic)", parent_id AS ":END_ID(topic)"
         FROM '{GOLD}/node_topic.parquet' WHERE parent_id IS NOT NULL
        """),
        ("co_authored", f"""
         SELECT a AS ":START_ID(person)", b AS ":END_ID(person)",
                n_outputs AS "n_outputs:int", last_year AS "last_year:int"
         FROM '{GOLD}/edge_co_authored.parquet'
        """),
    ]
    for name, sql in copies:
        db.execute(f"COPY ({sql}) TO '{OUT}/{name}.csv' (FORMAT CSV, HEADER)")
        print(f"  {name}.csv written")

    # ---- outputs: python streaming so the binary vec becomes float[] ----------
    rows = db.execute(f"""
        SELECT o.id, o.doi, {clean_expr('o.title')}, o.year, o.type,
               o.is_research_output, {clean_expr('o.abstract')}, o.has_abstract,
               {clean_expr('o.venue')}, o.is_oa, o.oa_status, o.pure_uuid, o.oa_key,
               o.sources, e.vec, e.weak
        FROM '{GOLD}/node_output.parquet' o
        LEFT JOIN '{GOLD}/output_embedding.parquet' e ON e.output_id = o.id
    """)
    n = 0
    with open(f"{OUT}/output.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id:ID(output)", "doi", "title", "year:int", "type",
                    "is_research_output:boolean", "abstract", "has_abstract:boolean",
                    "venue", "is_oa:boolean", "oa_status", "pure_uuid", "oa_key",
                    "sources", "embedding:float[]", "weak_embedding:boolean", ":LABEL"])
        while True:
            batch = rows.fetchmany(10_000)
            if not batch:
                break
            for (oid, doi, title, year, typ, isr, abstract, hasab, venue, isoa,
                 oastat, puuid, oakey, sources, vec, weak) in batch:
                emb = ""
                if vec is not None:
                    emb = ";".join(f"{x:.6g}" for x in array.array("f", bytes(vec)))
                label = ("ResearchOutput;Dataset" if typ == "dataset"
                         else "ResearchOutput;Software" if typ == "software"
                         else "ResearchOutput;Publication")
                w.writerow([oid, doi, title, year, typ,
                            str(bool(isr)).lower(), abstract,
                            str(bool(hasab)).lower(), venue,
                            "" if isoa is None else str(bool(isoa)).lower(), oastat,
                            puuid, oakey, sources, emb,
                            "" if vec is None else str(bool(weak)).lower(), label])
                n += 1
    print(f"  output.csv written ({n:,} rows)")
    print(f"export done in {time.time() - t0:.1f}s -> {OUT}")


if __name__ == "__main__":
    main()
