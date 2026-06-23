// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// $doi may be a normalized DOI or an internal output id (no-DOI Pure outputs).
MATCH (pub:ResearchOutput)
WHERE pub.doi = $doi OR pub.id = $doi
RETURN coalesce(pub.doi, pub.id) AS doi, pub.title AS title, pub.year AS year,
       pub.type AS category, pub.abstract AS abstract, pub.venue AS venue,
       pub.has_abstract AS has_abstract, pub.is_oa AS is_oa
LIMIT 1
