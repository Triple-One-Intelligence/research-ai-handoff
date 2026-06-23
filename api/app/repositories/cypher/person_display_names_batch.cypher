// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Person.name is canonical — the FULL_NAME format-ranking dance is gone.
UNWIND $authorIds AS aid
MATCH (person:Person {id: aid})
RETURN aid AS author_id, coalesce(person.display_name, person.name) AS rawName
