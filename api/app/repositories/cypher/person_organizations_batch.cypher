// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Affiliations for many persons at once (topic-experts batch lookup).
UNWIND $authorIds AS aid
MATCH (person:Person {id: aid})-[:AFFILIATED_WITH]->(org:Organization)
RETURN DISTINCT aid AS author_id,
       org.id AS organization_id,
       org.name AS name
