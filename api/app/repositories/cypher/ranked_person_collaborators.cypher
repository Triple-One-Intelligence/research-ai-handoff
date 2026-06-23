// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Top collaborators for LLM context. CO_AUTHORED is materialized once per pair
// (queried undirected), so this is ONE hop instead of person→DOI→person.
// Ranking: shared-output count first, then recency tiebreak (product decision 2026-06-10).
MATCH (root:Person {id: $rootValue})-[c:CO_AUTHORED]-(other:Person)
RETURN other.id AS author_id,
       coalesce(other.display_name, other.name) AS rawName,
       c.n_outputs AS sharedPubs,
       c.last_year AS lastYear,
       coalesce(other.is_uu_staff, false) AS is_internal
ORDER BY sharedPubs DESC, lastYear DESC, rawName ASC
LIMIT $limit
