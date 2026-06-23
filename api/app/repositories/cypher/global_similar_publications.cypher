// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Global vector similarity over all research outputs (no person/org scope).
// Rankings/retrieval filter on is_research_output (case-notes, CVs-only types stay out).
// weak_embedding hits (title-only, no abstract) are down-weighted by $weakPenalty
// so abstract-backed evidence outranks them at equal raw similarity.
CALL db.index.vector.queryNodes($indexName, $searchK, $prompt_embedding)
YIELD node AS pub, score
WHERE coalesce(pub.is_research_output, true)
  AND NOT coalesce(pub.doi, pub.id) IN $excludeDois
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
