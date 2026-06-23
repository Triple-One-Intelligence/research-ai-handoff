// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Lexical leg of hybrid retrieval: BM25 over the output_text fulltext index
// (title + abstract). Fused with vector hits via RRF in AIService.
CALL db.index.fulltext.queryNodes('output_text', $luceneQuery)
YIELD node AS pub, score
WHERE coalesce(pub.is_research_output, true)
RETURN coalesce(pub.doi, pub.id) AS doi,
       pub.title    AS title,
       pub.year     AS year,
       pub.type     AS category,
       pub.venue    AS venue,
       pub.abstract AS abstract,
       coalesce(pub.has_abstract, false) AS has_abstract,
       score
ORDER BY score DESC
LIMIT $limit
