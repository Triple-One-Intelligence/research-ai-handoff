// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Lexical leg of hybrid retrieval scoped to an organisation's outputs (incl. sub-units).
MATCH (org:Organization {id: $entityId})
MATCH (org)<-[:PART_OF*0..]-(unit:Organization)<-[:AFFILIATED_WITH]-(member:Person)-[:AUTHORED]->(allowed:ResearchOutput)
WHERE coalesce(allowed.is_research_output, true)
WITH collect(DISTINCT allowed) AS orgPublications
CALL db.index.fulltext.queryNodes('output_text', $luceneQuery)
YIELD node AS pub, score
WHERE pub IN orgPublications
RETURN coalesce(pub.doi, pub.id) AS doi,
       pub.title    AS title,
       pub.year     AS year,
       pub.type     AS category,
       pub.venue    AS venue,
       pub.abstract AS abstract,
       coalesce(pub.has_abstract, false) AS has_abstract,
       score
ORDER BY score DESC
LIMIT $limit
