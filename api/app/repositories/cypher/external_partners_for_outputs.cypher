// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Real external collaboration partners on a set of outputs: co-authors of the
// given outputs who are not UU staff (Pure rule: from Pure = internal). Ranked by
// shared outputs within the set; current affiliation is shown as enrichment.
UNWIND $dois AS key
MATCH (pub:ResearchOutput)
WHERE pub.doi = key OR pub.id = key
MATCH (pub)<-[:AUTHORED]-(partner:Person)
WHERE partner.id <> $entityId
  AND NOT coalesce(partner.is_uu_staff, false)
WITH partner, count(DISTINCT pub) AS sharedPubs
ORDER BY sharedPubs DESC, partner.name ASC
LIMIT $limit
OPTIONAL MATCH (partner)-[xa:AFFILIATED_WITH]->(ext:Organization)
WHERE coalesce(xa.current, false)
WITH partner, sharedPubs, collect(DISTINCT ext.name)[0] AS external_org
RETURN partner.id AS author_id, coalesce(partner.display_name, partner.name) AS rawName,
       sharedPubs, external_org
ORDER BY sharedPubs DESC, rawName ASC
