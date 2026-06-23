// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Maps scored output DOIs/ids to organisation members (incl. sub-units) who authored them.
// Each row in $rows must provide `doi` and `score` (from vector similarity on org-scoped pubs).
UNWIND $rows AS row
MATCH (pub:ResearchOutput)
WHERE (pub.doi = row.doi OR pub.id = row.doi)
  AND coalesce(pub.is_research_output, true)
MATCH (pub)<-[:AUTHORED]-(member:Person)-[:AFFILIATED_WITH]->(unit:Organization)-[:PART_OF*0..]->(org:Organization {id: $entityId})
RETURN DISTINCT member.id AS author_id,
       row.doi AS doi,
       toFloat(row.score) AS score,
       pub.title AS title
