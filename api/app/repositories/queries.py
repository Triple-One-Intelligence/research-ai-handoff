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
# Cypher parameter names use camelCase (e.g. $rootValue, $cursorName) to match the
# Neo4j driver convention; Python-side parameters use snake_case and are mapped in
# the repository methods.

PEOPLE_NAME_CANDIDATES = """/*cypher*/
MATCH (personNode)-[:LINKS_TO]-(fullNameNode:RicgraphNode)
WHERE fullNameNode.name IN ['FULL_NAME', 'FULL_NAME_ASCII']
WITH personNode.value AS author_id, fullNameNode.value AS name,
     CASE
       WHEN fullNameNode.value CONTAINS ',' THEN 3
       WHEN fullNameNode.value CONTAINS ' ' THEN 2
       ELSE 1
     END AS formatScore
"""

PEOPLE_NAME_SELECTION = """/*cypher*/
ORDER BY author_id, formatScore DESC, size(name) DESC, name ASC
WITH author_id, head(collect(name)) AS rawName
"""

# sortName is the cursor sort key: lowercase, leading quote stripped.
# Stripping leading quotes ensures names like "'t Hart" sort under 't' not "'".
PEOPLE_NAME_SORT_NORMALIZATION = """/*cypher*/
WITH author_id, rawName, toLower(trim(coalesce(rawName, ''))) AS baseSortName
WITH author_id, rawName,
     CASE
       WHEN baseSortName STARTS WITH "'" THEN substring(baseSortName, 1)
       ELSE baseSortName
     END AS sortName
"""

PEOPLE_NAME_RESOLUTION = PEOPLE_NAME_CANDIDATES + PEOPLE_NAME_SELECTION + PEOPLE_NAME_SORT_NORMALIZATION

# Anchors the name-candidate pipeline to a specific person-root node by entity_id,
# then runs the shared candidate/selection fragments to return the best display name.
PERSON_LABEL_QUERY = (
    "MATCH (personNode:RicgraphNode {value: $entityId, name: 'person-root'})\n"
    + PEOPLE_NAME_CANDIDATES
    + PEOPLE_NAME_SELECTION
    + "RETURN rawName LIMIT 1"
)

ORGANIZATION_LABEL_QUERY = """/*cypher*/
MATCH (org:RicgraphNode {value: $entityId, category: 'organization'})
RETURN org.value AS name LIMIT 1
"""

PUBLICATIONS_FILTER = """/*cypher*/
WHERE NOT coalesce(publication.category, '') IN $excludeCategories
WITH DISTINCT publication,
     trim(coalesce(publication.comment, '')) AS normalizedTitle,
     toInteger(publication.year) AS publicationYearInt
WHERE ($publicationYearFrom IS NULL AND $publicationYearTo IS NULL)
   OR (
      publicationYearInt IS NOT NULL
      AND ($publicationYearFrom IS NULL OR publicationYearInt >= $publicationYearFrom)
      AND ($publicationYearTo IS NULL OR publicationYearInt <= $publicationYearTo)
   )
"""

PUBLICATIONS_DEDUP_KEY = """/*cypher*/
WITH publication, normalizedTitle, coalesce(publicationYearInt, $dedupYearFallback) AS sortYear
WITH publication,
     sortYear,
     CASE
       WHEN normalizedTitle = '' THEN 'doi:' + publication.value
       ELSE 'title:' + toLower(normalizedTitle)
     END AS publicationKey
"""

# Group by publicationKey, sort by year DESC so head() picks the newest DOI as representative.
# All other entries in the group are collected as versions and surfaced in the API response.
PUBLICATIONS_REPRESENTATIVE = """/*cypher*/
ORDER BY publicationKey, sortYear DESC, publication.value ASC
WITH publicationKey, collect({
      doi: publication.value,
      title: publication.comment,
      year: publication.year,
      category: publication.category,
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
       versions AS versions,
       publicationSortKey AS sort_key,
       representativeYearGroup AS year_group
"""

PERSON_COLLABORATORS_MATCH = """/*cypher*/
MATCH (rootPerson:RicgraphNode {value: $rootValue})-[:LINKS_TO]-(publication:RicgraphNode {name: 'DOI'})
      -[:LINKS_TO]-(otherPerson:RicgraphNode {name: 'person-root'})
WHERE otherPerson <> rootPerson
  AND NOT coalesce(publication.category, '') IN $excludeCategories
WITH DISTINCT otherPerson AS personNode
"""

ORG_MEMBERS_MATCH = """/*cypher*/
MATCH (organization:RicgraphNode {value: $entityId})-[:LINKS_TO]-(personRoot:RicgraphNode {name: 'person-root'})
WITH DISTINCT personRoot AS personNode
"""

PERSON_PUBLICATIONS_MATCH = """/*cypher*/
MATCH (rootPerson:RicgraphNode {value: $rootValue})-[:LINKS_TO]-(publication:RicgraphNode {name: 'DOI'})
"""

ORG_PUBLICATIONS_MATCH = """/*cypher*/
MATCH (organization:RicgraphNode {value: $entityId})-[:LINKS_TO]-(:RicgraphNode {name: 'person-root'})
      -[:LINKS_TO]-(publication:RicgraphNode {name: 'DOI'})
"""

PERSON_ORGANIZATIONS_MATCH = """/*cypher*/
MATCH (rootPerson:RicgraphNode {value: $rootValue})-[:LINKS_TO]-(organization:RicgraphNode {category: 'organization'})
WITH DISTINCT organization
"""

ORG_RELATED_ORGS_MATCH = """/*cypher*/
MATCH (organization:RicgraphNode {value: $entityId})-[:LINKS_TO]-(:RicgraphNode {name: 'person-root'})
      -[:LINKS_TO]-(relatedOrganization:RicgraphNode {category: 'organization'})
WHERE relatedOrganization <> organization
WITH DISTINCT relatedOrganization AS organization
"""

# Ranked pipeline queries — loaded from individual .cypher files.
# These are complete standalone queries used by PipelineService to build LLM context.
PERSON_COLLABORATORS_RANKED = load_cypher("ranked_person_collaborators.cypher")
PERSON_COLLAB_ORGANIZATIONS = load_cypher("ranked_person_collab_organizations.cypher")
ORG_RELATED_ORGS_RANKED = load_cypher("ranked_org_related_orgs.cypher")
ORG_EXTERNAL_COLLABORATORS_RANKED = load_cypher("ranked_org_external_collaborators.cypher")


def _name_sort_ascending(sort: NameSort) -> bool:
    """Return whether the provided name sort order is ascending.

    Raises:
        AssertionError: If an unsupported `NameSort` literal reaches this branch.
    """
    if sort == "name_asc":
        return True
    if sort == "name_desc":
        return False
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
def _keyset_cursor(
    sort: NameSort,
    *,
    sort_col: str,
    id_col: str,
    sort_param: str,
    id_param: str,
) -> str:
    op = ">" if _name_sort_ascending(sort) else "<"
    return (
        f"WHERE {sort_param} IS NULL\n"
        f"   OR {sort_col} {op} {sort_param}\n"
        f"   OR ({sort_col} = {sort_param} AND {id_col} {op} {id_param})"
    )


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


def _build_people_query(match_clause: str, sort: NameSort) -> str:
    return _assemble(
        match_clause,
        PEOPLE_NAME_RESOLUTION,
        _keyset_cursor(
            sort,
            sort_col="sortName",
            id_col="author_id",
            sort_param="$cursorName",
            id_param="$cursorAuthorId",
        ),
        "RETURN author_id, rawName, sortName AS sort_name",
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


def _build_organizations_query(match_clause: str, sort: NameSort) -> str:
    return _assemble(
        match_clause,
        "WITH organization, toLower(organization.value) AS sortName",
        _keyset_cursor(
            sort,
            sort_col="sortName",
            id_col="organization.value",
            sort_param="$cursorName",
            id_param="$cursorOrganizationId",
        ),
        "RETURN organization.value AS organization_id, organization.value AS name",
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
    return _build_organizations_query(PERSON_ORGANIZATIONS_MATCH, sort)


def org_related_orgs_query(sort: NameSort) -> str:
    return _build_organizations_query(ORG_RELATED_ORGS_MATCH, sort)
