// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Organizations sharing members with the given org (and its sub-units via PART_OF).
// Both descendants and ancestors of the org are excluded — "Universiteit Utrecht is
// related to its own faculty" carries no information.
MATCH (org:Organization {id: $entityId})
MATCH (org)<-[:PART_OF*0..]-(unit:Organization)<-[:AFFILIATED_WITH]-(member:Person)
WITH org, collect(DISTINCT member) AS members
UNWIND members AS member
MATCH (member)-[:AFFILIATED_WITH]->(other:Organization)
WHERE other <> org
  AND NOT (other)-[:PART_OF*1..]->(org)
  AND NOT (org)-[:PART_OF*1..]->(other)
WITH other, count(DISTINCT member) AS sharedMembers
RETURN other.name AS name, other.id AS organization_id,
       coalesce(other.is_uu, false) AS is_internal, sharedMembers
ORDER BY sharedMembers DESC, name ASC
LIMIT $limit
