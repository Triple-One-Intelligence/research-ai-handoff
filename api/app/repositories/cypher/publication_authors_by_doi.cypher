// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// One row per author in manuscript order (AUTHORED.seq). Person.name is canonical,
// so no FULL_NAME ranking or '#uuid' stripping is needed anymore.
MATCH (pub:ResearchOutput)
WHERE pub.doi = $doi OR pub.id = $doi
MATCH (pub)<-[a:AUTHORED]-(person:Person)
RETURN coalesce(person.display_name, person.name) AS author
ORDER BY a.seq ASC, person.name ASC
