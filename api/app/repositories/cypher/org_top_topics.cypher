// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Top research topics across an organisation's members (incl. sub-units via PART_OF).
MATCH (org:Organization {id: $entityId})
MATCH (org)<-[:PART_OF*0..]-(:Organization)<-[:AFFILIATED_WITH]-(:Person)
      -[:AUTHORED]->(o:ResearchOutput)-[h:HAS_TOPIC]->(t:Topic)
WHERE coalesce(o.is_research_output, true)
  AND ($yearFrom IS NULL OR o.year >= $yearFrom)
  AND ($yearTo IS NULL OR o.year <= $yearTo)
WITH t, o, h
ORDER BY h.score DESC, o.year DESC
WITH t, count(DISTINCT o) AS n_outputs, avg(h.score) AS relevance,
     collect(DISTINCT coalesce(o.doi, o.id))[0..$doisPerTopic] AS dois
RETURN t.name AS topic, n_outputs, relevance, dois
ORDER BY n_outputs DESC, relevance DESC, topic ASC
LIMIT $limit
