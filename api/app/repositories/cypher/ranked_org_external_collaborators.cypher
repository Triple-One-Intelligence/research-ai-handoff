// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// External collaborators: people who co-authored with members of the organisation
// (including sub-units via PART_OF) but are not themselves members.
// CO_AUTHORED collapses the old member→DOI→person fan-out to one weighted hop;
// pairs are summed per external person across all members they collaborate with.
MATCH (org:Organization {id: $entityId})
MATCH (org)<-[:PART_OF*0..]-(unit:Organization)<-[:AFFILIATED_WITH]-(member:Person)
WITH collect(DISTINCT member) AS members
UNWIND members AS member
MATCH (member)-[c:CO_AUTHORED]-(other:Person)
WHERE NOT other IN members
WITH other, sum(c.n_outputs) AS sharedPubs, max(c.last_year) AS lastYear
ORDER BY sharedPubs DESC, lastYear DESC, other.name ASC
LIMIT $limit
OPTIONAL MATCH (other)-[xa:AFFILIATED_WITH]->(ext:Organization)
WHERE coalesce(xa.current, false)
WITH other, sharedPubs, lastYear, collect(DISTINCT ext.name)[0] AS external_org
RETURN other.id AS author_id, coalesce(other.display_name, other.name) AS rawName, sharedPubs,
       lastYear, external_org,
       coalesce(other.is_uu_staff, false) AS is_internal
ORDER BY sharedPubs DESC, lastYear DESC, rawName ASC
