// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Returns organizations that collaborators of the given person belong to,
// excluding the person's own organizations, ranked by shared publication count.
MATCH (root:RicgraphNode {value: $rootValue})
OPTIONAL MATCH (root)-[:LINKS_TO]-(own_org:RicgraphNode {category: 'organization'})
WITH root, collect(own_org) AS own_orgs
MATCH (root)-[:LINKS_TO]-(pub:RicgraphNode {name: 'DOI'})
      -[:LINKS_TO]-(other:RicgraphNode {name: 'person-root'})
      -[:LINKS_TO]-(org:RicgraphNode {category: 'organization'})
WHERE other <> root
  AND NOT org IN own_orgs
  AND NOT coalesce(pub.category, '') IN $excludeCategories
WITH DISTINCT org, count(DISTINCT pub) AS sharedPubs
RETURN org.value AS name, sharedPubs
ORDER BY sharedPubs DESC
LIMIT $limit
