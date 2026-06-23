// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// $dois may contain normalized DOIs or internal output ids (pure:<uuid>/oa:<hash>)
// for the ~156k legitimate no-DOI outputs, so match on either key.
MATCH (pub:ResearchOutput)
WHERE (pub.doi IN $dois OR pub.id IN $dois) AND pub.abstract IS NOT NULL
RETURN coalesce(pub.doi, pub.id) AS doi, pub.abstract AS abstract
