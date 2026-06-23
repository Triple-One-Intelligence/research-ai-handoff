# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from app.repositories.cypher import load as load_cypher
from app.schemas.connections import NameSort, PublicationsSort

# Query fragment library
# ----------------------
# Each constant is a Cypher fragment that is assembled at call time by the builder
# functions at the bottom of this module. Fragments are separated so they can be
# mixed and matched for person vs. organisation queries while sharing the same
# deduplication, cursor, and sort logic.
#
# Schema: typed labels (:Person/:ResearchOutput/:Organization) with canonical
# properties — Person.name and Organization.name are authoritative, so the old
# FULL_NAME ranking and '#uuid' stripping are gone. Internal/external follows the
# Pure rule: Person.is_uu_staff / Organization.is_uu. Pure is authoritative for UU
# membership — a person absent from the Pure harvest is external even when OpenAlex
# shows a current UU affiliation (the OA-affiliation fallback mislabelled loosely-
# or previously-affiliated authors as internal).
#
# Cypher parameter names use camelCase (e.g. $rootValue, $cursorName) to match the
# Neo4j driver convention; Python-side parameters use snake_case and are mapped in
# the repository methods.

# Projects person rows for list queries. `personNode`, `external_org`, `sharedOutputs`
# and `lastCollabYear` must be bound by the match fragment (the latter two are 0 outside
# collaborator listings). sortName is the cursor sort key: lowercase, leading
# quote stripped so names like "'t Hart" sort under 't' not "'".
PEOPLE_PROJECTION = """/*cypher*/
WITH personNode.id AS author_id,
     coalesce(personNode.display_name, personNode.name) AS rawName,
     coalesce(personNode.is_uu_staff, false) AS is_internal,
     coalesce(personNode.n_outputs, 0) AS outputs,
     sharedOutputs, lastCollabYear, external_org
WITH author_id, rawName, is_internal, outputs, sharedOutputs, lastCollabYear, external_org,
     toLower(trim(coalesce(rawName, ''))) AS baseSortName
WITH author_id, rawName, is_internal, outputs, sharedOutputs, lastCollabYear, external_org,
     CASE
       WHEN baseSortName STARTS WITH "'" THEN substring(baseSortName, 1)
       ELSE baseSortName
     END AS sortName
"""

# Output-count sort reuses the string keyset machinery: the sort key becomes a
# zero-padded inverted count prefixed to the name, so ascending string order equals
# descending outputs (ties broken by name). The composite is returned as `sort_name`,
# which the cursor round-trips untouched — no wire or repo changes needed.
PEOPLE_OUTPUTS_SORT_KEY = """/*cypher*/
WITH author_id, rawName, is_internal, outputs, external_org,
     right('0000000' + toString(1000000 - outputs), 7) + '|' + sortName AS sortName
"""

# Same composite-key trick for collaborator-only sorts, driven by the CO_AUTHORED
# edge values carried as sharedOutputs / lastCollabYear (0 outside collaborator
# listings, where these sorts degrade to plain name order and the UI hides them).
PEOPLE_SHARED_SORT_KEY = """/*cypher*/
WITH author_id, rawName, is_internal, outputs, external_org,
     right('0000000' + toString(1000000 - sharedOutputs), 7) + '|' + sortName AS sortName
"""

PEOPLE_RECENT_COLLAB_SORT_KEY = """/*cypher*/
WITH author_id, rawName, is_internal, outputs, external_org,
     right('0000' + toString(9999 - lastCollabYear), 4) + '|' + sortName AS sortName
"""

PERSON_LABEL_QUERY = """/*cypher*/
MATCH (person:Person {id: $entityId})
RETURN coalesce(person.display_name, person.name) AS rawName LIMIT 1
"""

ORGANIZATION_LABEL_QUERY = """/*cypher*/
MATCH (org:Organization {id: $entityId})
RETURN org.name AS name LIMIT 1
"""

# The right-panel publications list is the complete record (CV view), so it only
# honours the caller's explicit type exclusions — is_research_output filtering
# belongs to ranking/retrieval queries, not here.
PUBLICATIONS_FILTER = """/*cypher*/
WITH DISTINCT publication
WHERE NOT coalesce(publication.type, '') IN $excludeCategories
WITH publication,
     trim(coalesce(publication.title, '')) AS normalizedTitle,
     toInteger(publication.year) AS publicationYearInt
WHERE (($publicationYearFrom IS NULL AND $publicationYearTo IS NULL)
   OR (
      publicationYearInt IS NOT NULL
      AND ($publicationYearFrom IS NULL OR publicationYearInt >= $publicationYearFrom)
      AND ($publicationYearTo IS NULL OR publicationYearInt <= $publicationYearTo)
   ))
  AND ($titleFilter IS NULL OR toLower(normalizedTitle) CONTAINS toLower($titleFilter))
"""

# Outputs are DOI-deduped upstream in the silver pipeline, but the same work can
# still appear under multiple DOIs (preprint vs. published version), so the
# title-grouping "versions" feature is kept. No-DOI outputs key on their internal id.
PUBLICATIONS_DEDUP_KEY = """/*cypher*/
WITH publication, normalizedTitle, coalesce(publicationYearInt, $dedupYearFallback) AS sortYear
WITH publication,
     sortYear,
     CASE
       WHEN normalizedTitle = '' THEN 'doi:' + coalesce(publication.doi, publication.id)
       ELSE 'title:' + toLower(normalizedTitle)
     END AS publicationKey
"""

# Group by publicationKey, sort by year DESC so head() picks the newest DOI as representative.
# All other entries in the group are collected as versions and surfaced in the API response.
PUBLICATIONS_REPRESENTATIVE = """/*cypher*/
ORDER BY publicationKey, sortYear DESC, publication.id ASC
WITH publicationKey, collect({
      doi: coalesce(publication.doi, publication.id),
      title: publication.title,
      year: publication.year,
      category: publication.type,
      venue: publication.venue,
      sortYear: sortYear
    }) AS entries
WITH entries, head(entries) AS representative
"""

# versions is null (not []) when there is only one entry for this publication key,
# so the API response omits the field rather than returning an empty array.
PUBLICATIONS_VERSIONS = """/*cypher*/
WITH representative, entries,
     CASE WHEN size(entries) > 1
          THEN [entry IN entries | {doi: entry.doi, year: entry.year, category: entry.category}]
          ELSE null
     END AS versions
"""

# publicationSortKey: "title:..." for titled pubs, "doi:..." for untitled.
#   Using the same key format as PUBLICATIONS_DEDUP_KEY ensures the cursor sort key
#   is consistent with the grouping key, so pagination never skips or repeats a group.
# representativeYearGroup: 1 if year is present, 0 if missing.
#   The ORDER BY always puts year=1 rows before year=0 rows (DESC), so the cursor
#   must carry this flag to correctly position the next page.
PUBLICATIONS_SORT_FIELDS = """/*cypher*/
WITH representative, versions,
     CASE
       WHEN trim(coalesce(representative.title, '')) = '' THEN 'doi:' + representative.doi
       ELSE 'title:' + toLower(trim(representative.title))
     END AS publicationSortKey,
     coalesce(toInteger(representative.year), $yearFallback) AS representativeSortYear,
     CASE WHEN toInteger(representative.year) IS NOT NULL THEN 1 ELSE 0 END AS representativeYearGroup
"""

# Full deduplication pipeline: groups publications by title (or DOI when untitled),
# selects the newest record as the representative, collects the rest as versions,
# and attaches sort fields for keyset pagination. Produces one row per logical publication.
PUBLICATIONS_DEDUP = (
    PUBLICATIONS_FILTER
    + PUBLICATIONS_DEDUP_KEY
    + PUBLICATIONS_REPRESENTATIVE
    + PUBLICATIONS_VERSIONS
    + PUBLICATIONS_SORT_FIELDS
)

PUBLICATIONS_RETURN = """/*cypher*/
RETURN representative.doi AS doi,
       representative.title AS title,
       representative.year AS year,
       representative.category AS category,
       representative.venue AS venue,
       versions AS versions,
       publicationSortKey AS sort_key,
       representativeYearGroup AS year_group
"""

# CO_AUTHORED is materialized once per pair and queried undirected, so collaborator
# listing is one hop. The current external affiliation is resolved here (not in the
# shared projection) because members of an org are internal by construction and
# should not pay for the extra OPTIONAL MATCH.
PERSON_COLLABORATORS_MATCH = """/*cypher*/
MATCH (rootPerson:Person {id: $rootValue})-[coAuth:CO_AUTHORED]-(other:Person)
WITH other AS personNode,
     max(coalesce(coAuth.n_outputs, 0)) AS sharedOutputs,
     max(coalesce(coAuth.last_year, 0)) AS lastCollabYear
OPTIONAL MATCH (personNode)-[xa:AFFILIATED_WITH]->(ext:Organization {is_uu: false})
WHERE coalesce(xa.current, false)
WITH personNode, sharedOutputs, lastCollabYear, collect(DISTINCT ext.name)[0] AS external_org
"""

# Members of an organisation include people affiliated with any of its sub-units
# (PART_OF*0.. walks dept → faculty → university from a single stored edge).
# On UU orgs, only internal people count as members: OpenAlex-derived *past*
# affiliations also produce AFFILIATED_WITH edges, and listing those people as
# members contradicts the "not in the university database" notice their profile
# shows. Letterless placeholder authors ("_ _") are artifacts, never members.
#
# TODO(demo-feedback): current-affiliation scoping. AFFILIATED_WITH still carries
# *past* periods, so someone who once worked at a unit is counted as a current
# member of it (and their work is attributed to it — see ORG_PUBLICATIONS_MATCH).
# Restrict the membership/authorship rollups to `aff.current = true` so only
# present staff/output count. Tracked alongside the member-count discrepancy
# (e.g. 'Multidisciplinary Economics' shows 237 here vs 125 on the research portal)
# — reconcile against the portal once current-only scoping is in.
ORG_MEMBERS_MATCH = """/*cypher*/
MATCH (organization:Organization {id: $entityId})
MATCH (organization)<-[:PART_OF*0..]-(:Organization)<-[:AFFILIATED_WITH]-(member:Person)
WHERE member.name =~ '(?s).*\\\\p{L}.*'
  AND (NOT coalesce(organization.is_uu, false)
       OR coalesce(member.is_uu_staff, false))
WITH DISTINCT member AS personNode, 0 AS sharedOutputs, 0 AS lastCollabYear,
     null AS external_org
"""

PERSON_PUBLICATIONS_MATCH = """/*cypher*/
MATCH (rootPerson:Person {id: $rootValue})-[:AUTHORED]->(publication:ResearchOutput)
"""

# TODO(demo-feedback): this attributes a publication to the org whenever ANY
# (past or present) affiliate authored it — so a paper from someone who briefly
# worked here inflates the org's output. Gate the AFFILIATED_WITH hop on
# `current = true` (and ideally on the publication year falling within the
# affiliation period) once current-affiliation scoping lands for members above.
ORG_PUBLICATIONS_MATCH = """/*cypher*/
MATCH (organization:Organization {id: $entityId})
MATCH (organization)<-[:PART_OF*0..]-(:Organization)<-[:AFFILIATED_WITH]-(:Person)
      -[:AUTHORED]->(publication:ResearchOutput)
"""

# Affiliations may repeat per period; isCurrent survives the dedup as an aggregate.
# relation is only meaningful on org pages (hierarchy direction); null here.
PERSON_ORGANIZATIONS_MATCH = """/*cypher*/
MATCH (rootPerson:Person {id: $rootValue})-[aff:AFFILIATED_WITH]->(organization:Organization)
WITH organization,
     max(CASE WHEN coalesce(aff.current, false) THEN 1 ELSE 0 END) AS isCurrent,
     null AS relation
"""

# Organisations shown on an org page: its own structure first (direct sub-units
# and parent — internal, clickable, so faculties are explorable from the UU page)
# plus the external partner orgs its members also belong to.
# Each branch tags the hierarchy direction so the UI can say which way the user
# would be navigating: 'subunit' = listed org sits inside this one, 'parent' =
# this one sits inside the listed org, 'partner' = connected via shared researchers.
ORG_RELATED_ORGS_MATCH = """/*cypher*/
MATCH (organization:Organization {id: $entityId})
CALL (organization) {
  MATCH (organization)<-[:PART_OF]-(rel:Organization)
  RETURN rel, 'subunit' AS relation
  UNION
  MATCH (organization)-[:PART_OF]->(rel:Organization)
  RETURN rel, 'parent' AS relation
  UNION
  MATCH (organization)<-[:AFFILIATED_WITH]-(:Person)-[:AFFILIATED_WITH]->(rel:Organization)
  WHERE rel <> organization
    AND NOT (rel)-[:PART_OF*1..]->(organization)
    AND NOT (organization)-[:PART_OF*1..]->(rel)
  RETURN rel, 'partner' AS relation
}
WITH DISTINCT rel AS organization, relation, 0 AS isCurrent
"""

# Ranked pipeline queries — loaded from individual .cypher files.
# These are complete standalone queries used by the pipelines to build LLM context.
PERSON_COLLABORATORS_RANKED = load_cypher("ranked_person_collaborators.cypher")
PERSON_COLLAB_ORGANIZATIONS = load_cypher("ranked_person_collab_organizations.cypher")
ORG_RELATED_ORGS_RANKED = load_cypher("ranked_org_related_orgs.cypher")
ORG_EXTERNAL_COLLABORATORS_RANKED = load_cypher("ranked_org_external_collaborators.cypher")

# Profile info for a person: current departments, UU flag, ORCID/OpenAlex ids.
PERSON_INFO_QUERY = load_cypher("person_info.cypher")

# Person organisation ids and membership checks for external-partner topic ranking.
PERSON_OWN_ORG_VALUES = load_cypher("person_own_org_values.cypher")
PERSON_IDS_IN_OWN_ORGS = load_cypher("person_ids_in_own_orgs.cypher")


def _name_sort_ascending(sort: NameSort) -> bool:
    """Return whether the provided name sort order is ascending.

    Raises:
        AssertionError: If an unsupported `NameSort` literal reaches this branch.
    """
    if sort == "name_asc":
        return True
    if sort == "name_desc":
        return False
    if sort in ("outputs_desc", "shared_desc", "recent_desc"):
        # The composite sort keys (PEOPLE_*_SORT_KEY) invert the count/year,
        # so ascending string order already means most/newest-first.
        return True
    # All NameSort values are covered above; this branch should never be reached.
    # AssertionError is appropriate here because this is a programming bug, not a runtime error.
    raise AssertionError(f"unexpected NameSort: {sort!r}")


# Strips each Cypher fragment, drops blanks, and joins them into one query string.
# The trailing newline ensures the final LIMIT clause is on its own line when viewed in logs.
def _assemble(*parts: str) -> str:
    return "\n".join(part.strip() for part in parts if part.strip()) + "\n"


# Generates a Cypher WHERE clause for keyset pagination on name-sorted collections.
# A null cursor param ($cursorName IS NULL) matches the first page with no lower bound.
# Both the sort column and the id column are compared so ties in sort value are broken
# deterministically by the unique id, preventing duplicate or skipped rows across pages.
# `prefix_condition` is ANDed before the cursor condition so callers can embed an extra
# filter (e.g. name search) without introducing a second bare WHERE clause.
def _keyset_cursor(
    sort: NameSort,
    *,
    sort_col: str,
    id_col: str,
    sort_param: str,
    id_param: str,
    prefix_condition: str = "",
) -> str:
    op = ">" if _name_sort_ascending(sort) else "<"
    cursor_cond = (
        f"{sort_param} IS NULL\n"
        f"   OR {sort_col} {op} {sort_param}\n"
        f"   OR ({sort_col} = {sort_param} AND {id_col} {op} {id_param})"
    )
    if prefix_condition:
        return f"WHERE ({prefix_condition})\n  AND ({cursor_cond})"
    return f"WHERE {cursor_cond}"


def _keyset_order(sort: NameSort, *, sort_col: str, id_col: str) -> str:
    direction = "ASC" if _name_sort_ascending(sort) else "DESC"
    return f"ORDER BY {sort_col} {direction}, {id_col} {direction}"


def _publications_cursor(sort: PublicationsSort) -> str:
    """Build the keyset WHERE clause for publications pagination.

    Raises:
        AssertionError: If an unsupported `PublicationsSort` literal is provided.
    """
    if sort in ("title_asc", "title_desc"):
        return _publications_cursor_title(sort)
    if sort in ("year_asc", "year_desc"):
        return _publications_cursor_year(sort)
    raise AssertionError(f"unexpected PublicationsSort: {sort!r}")


# Publication cursor logic for title-based sorts.
# The year_group tier comes first because the ORDER BY always places has-year rows (1)
# before no-year rows (0). Without this tier, a cursor at the boundary between the two
# groups would incorrectly include rows from the wrong group on the next page.
# Condition breakdown (evaluated in order):
#   1. No cursor → first page, match everything.
#   2. year_group < cursor year_group → this row is in the no-year tier; always include it.
#   3. Same year_group, sort key further in the sort direction → include.
#   4. Same year_group, same sort key, DOI further → tiebreak by DOI.
def _publications_cursor_title(sort: PublicationsSort) -> str:
    op = ">" if sort == "title_asc" else "<"
    return (
        "WHERE $cursorHasYear IS NULL\n"
        "   OR representativeYearGroup < toInteger($cursorHasYear)\n"
        f"   OR (representativeYearGroup = toInteger($cursorHasYear) AND publicationSortKey {op} $cursorKey)\n"
        f"   OR (representativeYearGroup = toInteger($cursorHasYear) AND publicationSortKey = $cursorKey\n"
        f"       AND representative.doi {op} $cursorDoi)"
    )


# Publication cursor logic for year-based sorts. Adds a sort-year tier between the
# year_group tier and the title-key tier. Within-year tiebreakers (publicationSortKey, doi)
# always use > because _publications_order fixes their direction to ASC regardless of
# the overall year sort direction — so the tiebreak order is always ascending by title/doi.
def _publications_cursor_year(sort: PublicationsSort) -> str:
    year_op = ">" if sort == "year_asc" else "<"
    return (
        "WHERE $cursorHasYear IS NULL\n"
        "   OR representativeYearGroup < toInteger($cursorHasYear)\n"
        f"   OR (representativeYearGroup = toInteger($cursorHasYear) AND representativeSortYear {year_op} toInteger($cursorYear))\n"
        "   OR (representativeYearGroup = toInteger($cursorHasYear)"
        " AND representativeSortYear = toInteger($cursorYear)\n"
        "       AND publicationSortKey > $cursorKey)\n"
        "   OR (representativeYearGroup = toInteger($cursorHasYear)"
        " AND representativeSortYear = toInteger($cursorYear)\n"
        "       AND publicationSortKey = $cursorKey\n"
        "       AND representative.doi > $cursorDoi)"
    )


# For year sorts, the title and DOI tiebreakers are always ASC so the overall order
# is stable and the cursor conditions above (which always use >) remain correct.
def _publications_order(sort: PublicationsSort) -> str:
    """Build ORDER BY for publication result sets, including stable tie-breakers.

    Raises:
        AssertionError: If an unsupported `PublicationsSort` literal is provided.
    """
    if sort in ("title_asc", "title_desc"):
        direction = "ASC" if sort == "title_asc" else "DESC"
        return f"ORDER BY representativeYearGroup DESC, publicationSortKey {direction}, representative.doi {direction}"
    if sort in ("year_asc", "year_desc"):
        direction = "ASC" if sort == "year_asc" else "DESC"
        return (
            f"ORDER BY representativeYearGroup DESC, representativeSortYear {direction}, "
            "publicationSortKey ASC, representative.doi ASC"
        )
    raise AssertionError(f"unexpected PublicationsSort: {sort!r}")


_PEOPLE_SORT_KEYS: dict[str, str] = {
    "outputs_desc": PEOPLE_OUTPUTS_SORT_KEY,
    "shared_desc": PEOPLE_SHARED_SORT_KEY,
    "recent_desc": PEOPLE_RECENT_COLLAB_SORT_KEY,
}


def _build_people_query(match_clause: str, sort: NameSort) -> str:
    return _assemble(
        match_clause,
        PEOPLE_PROJECTION,
        _PEOPLE_SORT_KEYS.get(sort, ""),
        _keyset_cursor(
            sort,
            sort_col="sortName",
            id_col="author_id",
            sort_param="$cursorName",
            id_param="$cursorAuthorId",
            prefix_condition=(
                "($nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter))\n"
                "   AND ($internalFilter IS NULL OR is_internal = $internalFilter)"
            ),
        ),
        "RETURN author_id, rawName, sortName AS sort_name, is_internal, external_org",
        _keyset_order(sort, sort_col="sortName", id_col="author_id"),
        "LIMIT $limit",
    )


def _build_publications_query(match_clause: str, sort: PublicationsSort) -> str:
    return _assemble(
        match_clause,
        PUBLICATIONS_DEDUP,
        _publications_cursor(sort),
        PUBLICATIONS_RETURN,
        _publications_order(sort),
        "LIMIT $limit",
    )


# include_hierarchy adds the PART_OF ancestor chain (unit → faculty → university) and
# org metadata so the UI can show where an affiliation sits, not just its name. Only
# enabled for the per-person organisations list, where the row count is small enough
# that the per-row path lookup is negligible.
def _build_organizations_query(
    match_clause: str,
    sort: NameSort,
    *,
    include_hierarchy: bool = False,
    group_by_relation: bool = False,
) -> str:
    hierarchy_fragment = ""
    extra_fields = ""
    if include_hierarchy:
        hierarchy_fragment = (
            # The uu-root-bridge edge links the Pure tree root to the ROR institution
            # node for rollups/dedup; following it in the display chain would show
            # both 'Universiteit Utrecht' and 'Utrecht University', so the chain stops
            # at the last node whose only parent edge (if any) is the bridge.
            "OPTIONAL MATCH path = (organization)-[:PART_OF*1..]->(top:Organization)\n"
            "WHERE none(rel IN relationships(path) WHERE rel.source = 'uu-root-bridge')\n"
            "  AND NOT EXISTS {\n"
            "    MATCH (top)-[parentEdge:PART_OF]->(:Organization)\n"
            "    WHERE coalesce(parentEdge.source, '') <> 'uu-root-bridge'\n"
            "  }\n"
            "WITH organization, sortName, isCurrent, relation, is_internal, path\n"
            "ORDER BY length(path) DESC\n"
            "WITH organization, sortName, isCurrent, relation, is_internal,\n"
            "     collect(path)[0] AS longestPath\n"
            "WITH organization, sortName, isCurrent, relation, is_internal,\n"
            "     CASE WHEN longestPath IS NULL THEN []\n"
            "          ELSE [ancestor IN tail(nodes(longestPath)) | ancestor.name] END AS parents"
        )
        extra_fields = (
            ", isCurrent = 1 AS is_current, relation, parents,"
            " organization.org_type AS org_type, organization.country AS country"
        )
    name_expr = "toLower(coalesce(organization.name, ''))"
    if group_by_relation:
        # Hierarchy first: parents, then sub-units, then partners, names ordered
        # within each block. The rank is prefixed into the keyset string (same trick
        # as PEOPLE_OUTPUTS_SORT_KEY); for name_desc the rank is inverted so the
        # block order stays fixed while names flip.
        rank = (
            "CASE relation WHEN 'parent' THEN '0' WHEN 'subunit' THEN '1' ELSE '2' END"
            if _name_sort_ascending(sort)
            else "CASE relation WHEN 'parent' THEN '2' WHEN 'subunit' THEN '1' ELSE '0' END"
        )
        name_expr = f"{rank} + '|' + {name_expr}"
    return _assemble(
        match_clause,
        "WITH organization, isCurrent, relation,"
        " coalesce(organization.is_uu, false) AS is_internal,"
        f" {name_expr} AS sortName",
        _keyset_cursor(
            sort,
            sort_col="sortName",
            id_col="organization.id",
            sort_param="$cursorName",
            id_param="$cursorOrganizationId",
            prefix_condition=(
                "($nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter))\n"
                "   AND ($internalFilter IS NULL OR is_internal = $internalFilter)"
            ),
        ),
        hierarchy_fragment,
        "RETURN organization.id AS organization_id, organization.name AS name,"
        " sortName AS sort_name, is_internal" + extra_fields,
        _keyset_order(sort, sort_col="sortName", id_col="organization_id"),
        "LIMIT $limit",
    )


def person_collaborators_query(sort: NameSort) -> str:
    return _build_people_query(PERSON_COLLABORATORS_MATCH, sort)


def org_members_query(sort: NameSort) -> str:
    return _build_people_query(ORG_MEMBERS_MATCH, sort)


def person_publications_query(sort: PublicationsSort) -> str:
    return _build_publications_query(PERSON_PUBLICATIONS_MATCH, sort)


def org_publications_query(sort: PublicationsSort) -> str:
    return _build_publications_query(ORG_PUBLICATIONS_MATCH, sort)


def person_organizations_query(sort: NameSort) -> str:
    return _build_organizations_query(PERSON_ORGANIZATIONS_MATCH, sort, include_hierarchy=True)


def org_related_orgs_query(sort: NameSort) -> str:
    # Hierarchy chains on org pages show where each unit sits (sub-unit › … › UU).
    # group_by_relation lists parents first, then sub-units, then partners.
    return _build_organizations_query(
        ORG_RELATED_ORGS_MATCH, sort, include_hierarchy=True, group_by_relation=True
    )


# Section count queries — return the number of distinct items capped at $countCap.
# The cap is enforced via `LIMIT $countCap` *before* count() so Neo4j short-circuits the
# match enumeration. Caller compares (count == cap) to decide between exact and "X+".
#
# Publications counts ignore the title-based dedup — counting by output overcounts by the
# number of versioned duplicates, which is typically negligible. The badge is a rough
# size indicator, not a precise total; users wanting precision page through the list.
_PUBLICATIONS_COUNT_FILTER = """/*cypher*/
WITH DISTINCT publication
WHERE NOT coalesce(publication.type, '') IN $excludeCategories
WITH publication,
     trim(coalesce(publication.title, '')) AS normalizedTitle,
     toInteger(publication.year) AS publicationYearInt
WHERE ($publicationYearFrom IS NULL AND $publicationYearTo IS NULL)
   OR (
      publicationYearInt IS NOT NULL
      AND ($publicationYearFrom IS NULL OR publicationYearInt >= $publicationYearFrom)
      AND ($publicationYearTo IS NULL OR publicationYearInt <= $publicationYearTo)
   )
WITH publication, normalizedTitle
WHERE $titleFilter IS NULL OR toLower(normalizedTitle) CONTAINS toLower($titleFilter)
"""


def _build_count_query(match_clause: str, distinct_var: str, where_clause: str = "") -> str:
    """Cap-then-count: LIMIT before count() lets Neo4j short-circuit the match enumeration."""
    return _assemble(
        match_clause,
        where_clause,
        f"WITH DISTINCT {distinct_var} LIMIT $countCap",
        f"RETURN count({distinct_var}) AS total",
    )


def person_collaborators_count_query() -> str:
    return _assemble(
        PERSON_COLLABORATORS_MATCH,
        PEOPLE_PROJECTION,
        "WHERE ($nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter))",
        "  AND ($internalFilter IS NULL OR is_internal = $internalFilter)",
        "WITH DISTINCT author_id LIMIT $countCap",
        "RETURN count(author_id) AS total",
    )


def org_members_count_query() -> str:
    return _assemble(
        ORG_MEMBERS_MATCH,
        PEOPLE_PROJECTION,
        "WHERE ($nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter))",
        "  AND ($internalFilter IS NULL OR is_internal = $internalFilter)",
        "WITH DISTINCT author_id LIMIT $countCap",
        "RETURN count(author_id) AS total",
    )


def person_organizations_count_query() -> str:
    return _build_count_query(
        PERSON_ORGANIZATIONS_MATCH,
        "organization",
        "WITH organization, coalesce(organization.is_uu, false) AS is_internal,"
        " toLower(coalesce(organization.name, '')) AS sortName\n"
        "WHERE ($nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter))\n"
        "  AND ($internalFilter IS NULL OR is_internal = $internalFilter)",
    )


def org_related_orgs_count_query() -> str:
    return _build_count_query(
        ORG_RELATED_ORGS_MATCH,
        "organization",
        "WITH organization, coalesce(organization.is_uu, false) AS is_internal,"
        " toLower(coalesce(organization.name, '')) AS sortName\n"
        "WHERE ($nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter))\n"
        "  AND ($internalFilter IS NULL OR is_internal = $internalFilter)",
    )


def person_publications_count_query() -> str:
    return _assemble(
        PERSON_PUBLICATIONS_MATCH,
        _PUBLICATIONS_COUNT_FILTER,
        "WITH publication LIMIT $countCap",
        "RETURN count(publication) AS total",
    )


def org_publications_count_query() -> str:
    return _assemble(
        ORG_PUBLICATIONS_MATCH,
        _PUBLICATIONS_COUNT_FILTER,
        "WITH publication LIMIT $countCap",
        "RETURN count(publication) AS total",
    )
