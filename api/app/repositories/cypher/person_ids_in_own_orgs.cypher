// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Among candidate persons, return those affiliated with at least one organisation
// in $ownOrgValues (i.e. not "external" to that org set).
UNWIND $candidateIds AS cid
MATCH (person:Person {id: cid})-[:AFFILIATED_WITH]->(org:Organization)
WHERE org.id IN $ownOrgValues
RETURN DISTINCT person.id AS internal_id
