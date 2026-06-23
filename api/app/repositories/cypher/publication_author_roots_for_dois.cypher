// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Batch-resolve authors (id + canonical name) for many outputs at once.
// "author roots" is legacy naming kept for the callers: authors are plain :Person now.
UNWIND $dois AS doi
MATCH (pub:ResearchOutput)
WHERE pub.doi = doi OR pub.id = doi
MATCH (pub)<-[a:AUTHORED]-(person:Person)
RETURN doi, person.id AS author_id, coalesce(person.display_name, person.name) AS rawName
ORDER BY doi, a.seq ASC
