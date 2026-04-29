// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// External collaborators: people who have co-authored with org members but are not
// themselves members of the organisation. Ranked by number of shared publications.
MATCH (org:RicgraphNode {value: $entityId})
      -[:LINKS_TO]-(member:RicgraphNode {name: 'person-root'})
      -[:LINKS_TO]-(pub:RicgraphNode {name: 'DOI'})
      -[:LINKS_TO]-(other:RicgraphNode {name: 'person-root'})
WHERE other <> member
  AND NOT (org)-[:LINKS_TO]-(other)
  AND NOT coalesce(pub.category, '') IN $excludeCategories
WITH other, count(DISTINCT pub) AS sharedPubs
MATCH (other)-[:LINKS_TO]-(fn:RicgraphNode)
WHERE fn.name IN ['FULL_NAME', 'FULL_NAME_ASCII']
WITH other.value AS author_id, fn.value AS name, sharedPubs,
     CASE
       WHEN fn.value CONTAINS ',' THEN 3
       WHEN fn.value CONTAINS ' ' THEN 2
       ELSE 1
     END AS formatScore
ORDER BY author_id, formatScore DESC, size(fn.value) DESC
WITH author_id, head(collect(name)) AS rawName, sharedPubs
RETURN author_id, rawName, sharedPubs
ORDER BY sharedPubs DESC, rawName
LIMIT $limit
