// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Vector similarity search scoped to outputs authored by a specific person.
// Collects the person's outputs once, then filters vector index hits by membership.
MATCH (person:Person {id: $entityId})-[:AUTHORED]->(allowed:ResearchOutput)
WHERE coalesce(allowed.is_research_output, true)
WITH collect(allowed) AS personPublications
CALL db.index.vector.queryNodes($indexName, $searchK, $prompt_embedding)
YIELD node AS pub, score
WHERE pub IN personPublications
WITH pub, score * CASE WHEN coalesce(pub.weak_embedding, false) THEN $weakPenalty ELSE 1.0 END AS score
RETURN coalesce(pub.doi, pub.id) AS doi,
       pub.title    AS title,
       pub.year     AS year,
       pub.type     AS category,
       pub.abstract AS abstract,
       pub.venue    AS venue,
       coalesce(pub.has_abstract, false) AS has_abstract,
       score
ORDER BY score DESC
LIMIT $limit
