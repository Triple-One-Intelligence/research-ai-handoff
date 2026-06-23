# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""One-shot live-graph backfill: repair junk in harvested person names.

Harvested (mostly OpenAlex) author names sometimes carry HTML entities
("&gt;Louis"), invisible bidi/zero-width characters, NBSPs, or leading junk
("//jfsteiner", "298800829 Peraino", "† Le"). Those pollute member/collaborator
lists — punctuation-first names sort to the very top. This script cleans
``name``, ``oa_display_name`` and ``display_name`` in place, re-derives
``search_ascii`` and hides letterless placeholder names ("_ _") from search.

The same rules run at export time (``silver/export_neo4j.py:person_name_expr``),
so a graph rebuilt from bronze stays clean without this script. Keep both in sync.

Run inside the API container::

    python -m app.scripts.maintenance.clean_person_names           # report + write
    python -m app.scripts.maintenance.clean_person_names --dry-run # report only
"""

from __future__ import annotations

import argparse
import re
import unicodedata

from neo4j import GraphDatabase

from app.config import settings

# Soft hyphen, zero-widths, bidi controls, BOM — removed outright.
_INVISIBLES = re.compile("[\\u00ad\\u200b-\\u200f\\u202a-\\u202e\\u2066-\\u2069\\ufeff]")
# Apostrophe variants that legitimately start Dutch names ("'t Hooft").
_LEADING_KEEP = "'’ʼ"
_HTML_ENTITIES = (
    ("&gt;", ">"), ("&lt;", "<"), ("&quot;", '"'), ("&#39;", "'"), ("&amp;", "&"),
)


def clean_name(raw: str | None) -> str | None:
    """Apply the same repairs as the silver export's ``person_name_expr``."""
    if not raw:
        return raw
    s = raw
    for entity, char in _HTML_ENTITIES:
        s = s.replace(entity, char)
    s = _INVISIBLES.sub("", s).replace("\u00a0", " ")
    i = 0
    while i < len(s) and not (s[i].isalpha() or s[i] in _LEADING_KEEP):
        i += 1
    s = s[i:]
    return re.sub(r"\s+", " ", s).strip()


def fold_ascii(text: str) -> str:
    """Diacritic fold matching the export's ``lower(strip_accents(...))``."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


# Only names that can contain the junk classes above — cheap pre-filter so the
# scan touches thousands of rows, not all ~380k.
_CANDIDATES_QUERY = """
MATCH (p:Person)
WHERE p.name =~ '(?s).*[\\u00ad\\u200b-\\u200f\\u202a-\\u202e\\u2066-\\u2069\\ufeff\\u00a0].*'
   OR NOT p.name =~ "(?s)^[\\\\p{L}'\\u2019\\u02bc].*"
   OR p.name CONTAINS '&'
   OR coalesce(p.oa_display_name, '') =~ '(?s).*[\\u00ad\\u200b-\\u200f\\u202a-\\u202e\\u2066-\\u2069\\ufeff\\u00a0].*'
RETURN p.id AS id, p.name AS name, p.oa_display_name AS oa_display_name,
       p.display_name AS display_name
"""

_UPDATE_QUERY = """
UNWIND $rows AS row
MATCH (p:Person {id: row.id})
SET p.name = row.name,
    p.oa_display_name = row.oa_display_name,
    p.display_name = row.display_name,
    p.search_ascii = row.search_ascii,
    p.search_hidden = CASE WHEN row.hide THEN true ELSE p.search_hidden END
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="report, no writes")
    args = parser.parse_args()

    driver = GraphDatabase.driver(
        settings.REMOTE_NEO4J_URL,
        auth=(settings.REMOTE_NEO4J_USER, settings.REMOTE_NEO4J_PASS),
    )
    with driver.session() as session:
        candidates = list(session.run(_CANDIDATES_QUERY))
        rows = []
        for rec in candidates:
            name = clean_name(rec["name"])
            oa_name = clean_name(rec["oa_display_name"])
            display = clean_name(rec["display_name"])
            if (name, oa_name, display) == (
                rec["name"], rec["oa_display_name"], rec["display_name"]
            ):
                continue
            # A name with no letters left is a placeholder ("_ _"): keep the original
            # text but hide the node from search.
            hide = not any(c.isalpha() for c in (name or ""))
            rows.append({
                "id": rec["id"],
                "name": name or rec["name"],
                "oa_display_name": oa_name,
                "display_name": display or name or rec["display_name"],
                "search_ascii": fold_ascii(" ".join(filter(None, [name, oa_name]))),
                "hide": hide,
            })

        print(f"candidates scanned: {len(candidates)}, to update: {len(rows)}")
        for row in rows[:20]:
            print(f"  {row['id']}: {row['name']!r}" + ("  [hidden]" if row["hide"] else ""))
        if args.dry_run or not rows:
            return
        session.run(_UPDATE_QUERY, rows=rows)
        print("updated.")
    driver.close()


if __name__ == "__main__":
    main()
