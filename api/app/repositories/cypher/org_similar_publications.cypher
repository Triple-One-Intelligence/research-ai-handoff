// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Vector similarity search scoped to an organisation's publications (via members).
// Collects all publication nodes linked through the org's person-roots once, then
// filters vector index hits by membership (same pattern as person_similar_publications).
MATCH (org:RicgraphNode {value: $entityId})
OPTIONAL MATCH (org)-[:LINKS_TO]-(:RicgraphNode {name: 'person-root'})-[:LINKS_TO]-(allowedPub)
WITH collect(DISTINCT allowedPub) AS rawPubs
WITH [p IN rawPubs WHERE p IS NOT NULL] AS orgPublications
CALL db.index.vector.queryNodes($indexName, $searchK, $prompt_embedding)
YIELD node AS pub, score
WHERE pub IN orgPublications
RETURN pub.value    AS doi,
       pub.comment  AS title,
       pub.year     AS year,
       pub.category AS category,
       pub.abstract AS abstract,
       score
ORDER BY score DESC
LIMIT $limit
