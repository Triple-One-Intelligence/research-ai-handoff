// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

MATCH (org:RicgraphNode {value: $entityId})
      -[:LINKS_TO]-(root:RicgraphNode {name: 'person-root'})
      -[:LINKS_TO]-(other:RicgraphNode {category: 'organization'})
WHERE other <> org
WITH DISTINCT other, count(DISTINCT root) AS sharedMembers
RETURN other.value AS name, sharedMembers
ORDER BY sharedMembers DESC
LIMIT $limit
