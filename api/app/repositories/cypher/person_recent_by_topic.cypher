// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Recent outputs of a person on a canonical OpenAlex topic (exact, case-insensitive
// name match). Empty result means the subject is off-taxonomy — callers fall back
// to vector retrieval.
MATCH (t:Topic)
WHERE toLower(t.name) = toLower($topic)
MATCH (person:Person {id: $entityId})-[:AUTHORED]->(pub:ResearchOutput)-[:HAS_TOPIC]->(t)
WHERE coalesce(pub.is_research_output, true)
  AND ($yearFrom IS NULL OR pub.year >= $yearFrom)
  AND ($yearTo IS NULL OR pub.year <= $yearTo)
RETURN DISTINCT coalesce(pub.doi, pub.id) AS doi,
       pub.title AS title, pub.year AS year, pub.type AS category,
       pub.venue AS venue
ORDER BY year DESC, title ASC
LIMIT $limit
