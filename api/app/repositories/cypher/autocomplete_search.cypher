// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Step 1: fulltext search — fetch up to $fulltextCandidateLimit candidates ranked by relevance score.
CALL db.index.fulltext.queryNodes($indexName, $luceneQuery)
YIELD node AS candidateNode, score AS ftScore
WHERE candidateNode.category IN ['person', 'organization']
AND candidateNode.name IN ['FULL_NAME', 'FULL_NAME_ASCII', 'ORGANIZATION_NAME']
WITH candidateNode, ftScore
ORDER BY ftScore DESC, size(candidateNode.value) ASC
LIMIT $fulltextCandidateLimit

// Step 2: clean the raw node value — strip internal identifiers after '#' and leading commas.
WITH candidateNode, ftScore, trim(split(candidateNode.value, '#')[0]) AS rawClean
WITH candidateNode, ftScore, CASE WHEN rawClean STARTS WITH ',' THEN trim(substring(rawClean, 1)) ELSE rawClean END AS name

// Step 3: normalise to lowercase with punctuation replaced by spaces for keyword matching.
WITH candidateNode, ftScore, name,
     toLower(
       reduce(s = name, ch IN [',', '.', '-', '(', ')', '[', ']', '{', '}', ':', ';', '/', '\\', '&', '+', '!', '?', '"', "'", '#', '@'] |
         replace(s, ch, ' '))
     ) AS dbCleanName

// Step 4: require every keyword to appear in the normalised name; reject numeric-only strings.
WHERE all(k IN $keywords WHERE dbCleanName CONTAINS k)
AND NOT name =~ '^[0-9xX-]+$'

// Step 5: resolve person nodes to their person-root so deduplication works across name variants.
OPTIONAL MATCH (candidateNode:RicgraphNode {category: 'person'})-[:LINKS_TO]-(linkedPersonRoot:RicgraphNode {name: 'person-root'})
WITH candidateNode, ftScore, name, dbCleanName, linkedPersonRoot,
     CASE
       WHEN candidateNode.category = 'person' AND linkedPersonRoot IS NOT NULL THEN linkedPersonRoot
       ELSE candidateNode
     END AS resolvedRootNode

// Step 6: compute weighted relevance score with exactness, token quality, ftScore, and light tie-breakers.
// Ranking contract:
// - Full-query intent has top priority (exact > prefix > contains).
// - Token-boundary matches outrank generic token contains matches.
// - ftScore is blended with a multiplier, but does not replace explicit intent signals.
// - Format and brevity weights are intentionally small and only break close ties.
// Notes:
// - Matching uses dbCleanName (lowercased with punctuation normalized to spaces), so
//   punctuation differences in user input and stored names are intentionally de-emphasized.
WITH candidateNode, resolvedRootNode, name, dbCleanName, ftScore,
     CASE
        WHEN dbCleanName = $cleanQuery THEN $fullQueryExactWeight
        WHEN dbCleanName STARTS WITH $cleanQuery THEN $fullQueryPrefixWeight
        WHEN dbCleanName CONTAINS $cleanQuery THEN $fullQueryContainsWeight
        ELSE 0.0
     END AS fullQueryScore,
     CASE
        WHEN dbCleanName STARTS WITH $firstKeyword THEN $firstTokenPrefixWeight
        ELSE 0.0
     END AS firstTokenAtStartScore,
     reduce(tokenScore = 0.0, k IN $keywords |
       tokenScore +
       CASE
         WHEN dbCleanName STARTS WITH k OR dbCleanName CONTAINS (' ' + k) THEN $keywordBoundaryWeight
         WHEN dbCleanName CONTAINS k THEN $keywordContainsWeight
         ELSE 0.0
       END
     ) AS keywordQualityScore,
     CASE
        WHEN name CONTAINS ',' THEN $formatCommaWeight
        WHEN name CONTAINS ' ' THEN $formatSpaceWeight
        ELSE 0.0
     END AS formatScore,
     CASE
        WHEN size(name) <= 20 THEN $brevityShortWeight
        WHEN size(name) <= 40 THEN $brevityMediumWeight
        ELSE 0.0
     END AS brevityScore
WITH resolvedRootNode, name,
     (
        fullQueryScore +
        firstTokenAtStartScore +
        keywordQualityScore +
        (ftScore * $ftScoreMultiplier) +
        formatScore +
        brevityScore
     ) AS relevanceScore

// Step 7: deduplicate by root node and explicitly select the display name from a deterministic in-group ordering.
WITH resolvedRootNode,
     max(relevanceScore) AS bestScore,
     collect({
        name: name,
        relevanceScore: relevanceScore,
        hasComma: CASE WHEN name CONTAINS ',' THEN 1 ELSE 0 END,
        hasSpace: CASE WHEN name CONTAINS ' ' THEN 1 ELSE 0 END
     }) AS nameCandidates
UNWIND nameCandidates AS candidate
WITH resolvedRootNode, bestScore, candidate
ORDER BY
    resolvedRootNode.value ASC,
    candidate.relevanceScore DESC,
    candidate.hasComma DESC,
    candidate.hasSpace DESC,
    size(candidate.name) ASC,
    candidate.name ASC
WITH resolvedRootNode.value AS id, resolvedRootNode, bestScore, collect(candidate.name)[0] AS displayName
RETURN id, displayName, resolvedRootNode.category AS type
ORDER BY bestScore DESC, displayName ASC
LIMIT $limit
