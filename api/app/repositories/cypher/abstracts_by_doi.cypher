// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

MATCH (pub:RicgraphNode {name: 'DOI'})
WHERE pub.value IN $dois AND pub.abstract IS NOT NULL
RETURN pub.value AS doi, pub.abstract AS abstract
