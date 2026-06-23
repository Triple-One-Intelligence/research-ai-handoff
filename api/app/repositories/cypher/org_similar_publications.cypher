// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Vector similarity search scoped to an organisation's outputs (via members of the
// org and its sub-units). Same membership-filter pattern as person_similar_publications.
MATCH (org:Organization {id: $entityId})
MATCH (org)<-[:PART_OF*0..]-(unit:Organization)<-[:AFFILIATED_WITH]-(member:Person)-[:AUTHORED]->(allowed:ResearchOutput)
WHERE coalesce(allowed.is_research_output, true)
WITH collect(DISTINCT allowed) AS orgPublications
CALL db.index.vector.queryNodes($indexName, $searchK, $prompt_embedding)
YIELD node AS pub, score
WHERE pub IN orgPublications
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
