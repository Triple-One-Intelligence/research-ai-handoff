# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Dry-run validation of the gold tables before any Neo4j import.

Hard assertions (exit 1 on failure) + a human-eyeball section with sample
merged person profiles.

Run:  cd api && PYTHONPATH=. python3 -m app.scripts.silver.validate
"""
from __future__ import annotations

import os
import sys

import duckdb

GOLD = os.getenv("SILVER_DIR", "/var/lib/research-ai/silver") + "/gold"
failures = 0


def check(name: str, sql: str, db, expect_zero: bool = True):
    global failures
    n = db.execute(sql).fetchone()[0]
    ok = (n == 0) if expect_zero else (n > 0)
    print(f"  [{'OK' if ok else 'FAIL'}] {name}: {n:,}")
    if not ok:
        failures += 1


def main():
    db = duckdb.connect()
    db.execute(f"SET threads TO {os.cpu_count()}")
    for t in ("node_output", "node_person", "node_org", "node_topic",
              "edge_authored", "edge_affiliated", "edge_part_of",
              "edge_has_topic", "edge_co_authored", "embed_input"):
        db.execute(f"CREATE VIEW {t} AS SELECT * FROM '{GOLD}/{t}.parquet'")

    print("== assertions ==")
    check("duplicate DOIs in node_output",
          "SELECT count(*) FROM (SELECT doi FROM node_output WHERE doi IS NOT NULL "
          "GROUP BY doi HAVING count(*) > 1)", db)
    check("duplicate ids in node_output",
          "SELECT count(*) FROM (SELECT id FROM node_output GROUP BY id HAVING count(*) > 1)", db)
    check("duplicate ORCIDs in node_person",
          "SELECT count(*) FROM (SELECT orcid FROM node_person WHERE orcid IS NOT NULL "
          "GROUP BY orcid HAVING count(*) > 1)", db)
    check("duplicate ids in node_person",
          "SELECT count(*) FROM (SELECT id FROM node_person GROUP BY id HAVING count(*) > 1)", db)
    check("duplicate ids in node_org",
          "SELECT count(*) FROM (SELECT id FROM node_org GROUP BY id HAVING count(*) > 1)", db)
    check("edge_authored orphan persons",
          "SELECT count(*) FROM edge_authored e LEFT JOIN node_person p ON p.id = e.person_id "
          "WHERE p.id IS NULL", db)
    check("edge_authored orphan outputs",
          "SELECT count(*) FROM edge_authored e LEFT JOIN node_output o ON o.id = e.output_id "
          "WHERE o.id IS NULL", db)
    check("edge_affiliated orphan orgs",
          "SELECT count(*) FROM edge_affiliated e LEFT JOIN node_org o ON o.id = e.org_id "
          "WHERE o.id IS NULL", db)
    check("edge_affiliated orphan persons",
          "SELECT count(*) FROM edge_affiliated e LEFT JOIN node_person p ON p.id = e.person_id "
          "WHERE p.id IS NULL", db)
    check("edge_co_authored orphan persons",
          "SELECT count(*) FROM edge_co_authored e LEFT JOIN node_person p ON p.id = e.a "
          "LEFT JOIN node_person q ON q.id = e.b WHERE p.id IS NULL OR q.id IS NULL", db)
    check("edge_part_of orphan parents",
          "SELECT count(*) FROM edge_part_of e LEFT JOIN node_org o ON o.id = e.parent_id "
          "WHERE o.id IS NULL", db)
    check("edge_has_topic orphan topics",
          "SELECT count(*) FROM edge_has_topic e LEFT JOIN node_topic t ON t.id = e.topic_id "
          "WHERE t.id IS NULL", db)
    check("outputs without title",
          "SELECT count(*) FROM node_output WHERE title IS NULL OR title = ''", db)
    check("persons without name",
          "SELECT count(*) FROM node_person WHERE name IS NULL OR trim(name) = ''", db)

    print("\n== coverage ==")
    for label, sql in [
        ("outputs with DOI", "SELECT count(*) FROM node_output WHERE doi IS NOT NULL"),
        ("outputs with abstract", "SELECT count(*) FROM node_output WHERE has_abstract"),
        ("research outputs", "SELECT count(*) FROM node_output WHERE is_research_output"),
        ("UU staff persons", "SELECT count(*) FROM node_person WHERE is_uu_staff"),
        ("persons with ORCID", "SELECT count(*) FROM node_person WHERE orcid IS NOT NULL"),
        ("UU staff with ORCID",
         "SELECT count(*) FROM node_person WHERE is_uu_staff AND orcid IS NOT NULL"),
        ("merged pure+oa persons",
         "SELECT count(*) FROM node_person WHERE sources = 'pure,openalex'"),
        ("weak embeddings (no abstract)", "SELECT count(*) FROM embed_input WHERE weak"),
    ]:
        print(f"  {label:32s} {db.execute(sql).fetchone()[0]:>10,}")

    print("\n== sample merged profiles (top UU staff by outputs, pure+oa merged) ==")
    rows = db.execute("""
        SELECT id, name, orcid, scopus_id, n_outputs, oa_display_name
        FROM node_person
        WHERE is_uu_staff AND sources = 'pure,openalex'
        ORDER BY n_outputs DESC LIMIT 10
    """).fetchall()
    for pid, name, orcid, scopus, n, oa_name in rows:
        affs = db.execute("""
            SELECT o.name FROM edge_affiliated e JOIN node_org o ON o.id = e.org_id
            WHERE e.person_id = ? AND e.source='pure' ORDER BY e.current DESC LIMIT 3
        """, [pid]).fetchall()
        cols = db.execute("""
            SELECT p.name, c.n_outputs FROM edge_co_authored c
            JOIN node_person p ON p.id = CASE WHEN c.a = ? THEN c.b ELSE c.a END
            WHERE ? IN (c.a, c.b) ORDER BY c.n_outputs DESC LIMIT 3
        """, [pid, pid]).fetchall()
        recent = db.execute("""
            SELECT o.title, o.year, o.type FROM edge_authored e
            JOIN node_output o ON o.id = e.output_id
            WHERE e.person_id = ? AND o.is_research_output
            ORDER BY o.year DESC NULLS LAST LIMIT 2
        """, [pid]).fetchall()
        print(f"\n  {name}  (oa: {oa_name})")
        print(f"    orcid={orcid} scopus={scopus} outputs={n}")
        print(f"    affil: {'; '.join(a[0] or '?' for a in affs)}")
        print(f"    co-authors: {', '.join(f'{c[0]} ({c[1]})' for c in cols)}")
        for t, y, ty in recent:
            print(f"    {y} [{ty}] {(t or '')[:90]}")

    print("\n== biggest person clusters (eyeball for false merges) ==")
    rows = db.execute("""
        SELECT name, oa_display_name, orcid, len(oa_ids) AS n_oa, n_outputs
        FROM node_person WHERE oa_ids IS NOT NULL
        ORDER BY len(oa_ids) DESC LIMIT 8
    """).fetchall()
    for name, oa_name, orcid, n_oa, n in rows:
        print(f"  {n_oa:3d} oa-ids | {name} (oa: {oa_name}) orcid={orcid} outputs={n}")

    print(f"\n{'ALL CHECKS PASSED' if failures == 0 else f'{failures} CHECKS FAILED'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
