// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Vector similarity search scoped to publications linked to a specific person.
// Resolves to person-root, collects all linked publication nodes once, then runs the
// vector index and keeps only hits that appear in that set (avoids repeating EXISTS /
// path checks for every vector candidate).
MATCH (start:RicgraphNode {value: $entityId})
OPTIONAL MATCH (start)-[:LINKS_TO]-(pr:RicgraphNode {name: 'person-root'})
WITH CASE WHEN start.name = 'person-root' THEN start ELSE pr END AS root
WHERE root IS NOT NULL
MATCH (root)-[:LINKS_TO]-(allowedPub)
WITH collect(DISTINCT allowedPub) AS rawPubs
WITH [p IN rawPubs WHERE p IS NOT NULL] AS personPublications
CALL db.index.vector.queryNodes($indexName, $searchK, $prompt_embedding)
YIELD node AS pub, score
WHERE pub IN personPublications
RETURN pub.value    AS doi,
       pub.comment  AS title,
       pub.year     AS year,
       pub.category AS category,
       pub.abstract AS abstract,
       score
ORDER BY score DESC
LIMIT $limit
