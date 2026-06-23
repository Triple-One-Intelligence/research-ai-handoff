// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Organizations that collaborators of the given person belong to, excluding the
// person's own organizations, ranked by summed pairwise co-authored output count.
MATCH (root:Person {id: $rootValue})
OPTIONAL MATCH (root)-[:AFFILIATED_WITH]->(own:Organization)
WITH root, collect(DISTINCT own) AS ownOrgs
MATCH (root)-[c:CO_AUTHORED]-(other:Person)-[:AFFILIATED_WITH]->(org:Organization)
WHERE NOT org IN ownOrgs
WITH org, sum(c.n_outputs) AS sharedPubs, max(c.last_year) AS lastYear
RETURN org.name AS name, org.id AS organization_id,
       coalesce(org.is_uu, false) AS is_internal, sharedPubs
ORDER BY sharedPubs DESC, lastYear DESC, name ASC
LIMIT $limit
