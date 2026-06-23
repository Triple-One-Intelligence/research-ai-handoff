// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Organisation ids a person is affiliated with.
MATCH (person:Person {id: $personId})
OPTIONAL MATCH (person)-[:AFFILIATED_WITH]->(org:Organization)
WITH collect(DISTINCT org.id) AS vals
RETURN [v IN vals WHERE v IS NOT NULL] AS own_org_values
