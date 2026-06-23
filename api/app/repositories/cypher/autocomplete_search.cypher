// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Names are canonical properties now (Person.name / Organization.name), so the old
// FULL_NAME/#uuid-stripping and person-root resolution are gone. External entities
// are searchable but ranked below internal (UU) ones via $internalWeight, and the
// response carries is_internal so the UI can mark them.
//
// Matching runs over the canonical name AND the OpenAlex display name (Pure stores
// initials — "X. Lu" — while users search the full "Xixi Lu"); the variant that
// matched is shown. Popularity (person output count / org member count) breaks
// ties so the busiest entities surface first.
// Step 1: query both fulltext indexes, keep the best candidates by Lucene score.
CALL () {
  CALL db.index.fulltext.queryNodes('person_name', $luceneQuery)
  YIELD node, score
  WHERE node:Person AND NOT coalesce(node.search_hidden, false)
  RETURN node.id AS id,
         coalesce(node.display_name, node.name) AS canonicalName,
         coalesce(node.oa_display_name, '') AS altName,
         coalesce(node.search_ascii, '') AS searchAscii,
         'person' AS type,
         score AS ftScore,
         coalesce(node.n_outputs, 0) AS popularity,
         coalesce(node.is_uu_staff, false) AS isInternal
  UNION ALL
  CALL db.index.fulltext.queryNodes('org_name', $luceneQuery)
  YIELD node, score
  WHERE node:Organization
  RETURN node.id AS id,
         node.name AS canonicalName,
         '' AS altName,
         coalesce(node.search_ascii, '') AS searchAscii,
         'organization' AS type,
         score AS ftScore,
         COUNT { (node)<-[:AFFILIATED_WITH]-(:Person) } AS popularity,
         coalesce(node.is_uu, false) AS isInternal
}
WITH id, canonicalName, altName, searchAscii, type, ftScore, popularity, isInternal
ORDER BY ftScore DESC, size(canonicalName) ASC
LIMIT $fulltextCandidateLimit

// Step 2: normalise both name variants to lowercase with punctuation as spaces.
WITH id, canonicalName, altName, searchAscii, type, ftScore, popularity, isInternal,
     toLower(
       reduce(s = canonicalName, ch IN [',', '.', '-', '(', ')', '[', ']', '{', '}', ':', ';', '/', '\\', '&', '+', '!', '?', '"', "'", '#', '@'] |
         replace(s, ch, ' '))
     ) AS cleanCanonical,
     toLower(
       reduce(s = altName, ch IN [',', '.', '-', '(', ')', '[', ']', '{', '}', ':', ';', '/', '\\', '&', '+', '!', '?', '"', "'", '#', '@'] |
         replace(s, ch, ' '))
     ) AS cleanAlt

// Step 3: require every keyword in the canonical name, the alternate name, OR the
// diacritic-folded search_ascii blob (keywords arrive ascii-folded from the service,
// so 'grone' finds 'Gröne'). The matching name variant becomes the display name.
// Short tokens (1-2 chars, usually a surname's first letters or 't/van) must
// match at a word start — substring matches inside other words are noise.
WITH id, canonicalName, altName, searchAscii, type, ftScore, popularity, isInternal, cleanCanonical, cleanAlt,
     all(k IN $keywords WHERE
       CASE WHEN size(k) <= 2
            THEN cleanCanonical STARTS WITH k OR cleanCanonical CONTAINS (' ' + k)
            ELSE cleanCanonical CONTAINS k END) AS canonicalMatches,
     (altName <> '' AND all(k IN $keywords WHERE
       CASE WHEN size(k) <= 2
            THEN cleanAlt STARTS WITH k OR cleanAlt CONTAINS (' ' + k)
            ELSE cleanAlt CONTAINS k END)) AS altMatches,
     (searchAscii <> '' AND all(k IN $keywords WHERE
       CASE WHEN size(k) <= 2
            THEN searchAscii STARTS WITH k OR searchAscii CONTAINS (' ' + k)
            ELSE searchAscii CONTAINS k END)) AS asciiMatches
WHERE canonicalMatches OR altMatches OR asciiMatches
WITH id, type, ftScore, popularity, isInternal,
     CASE
       WHEN canonicalMatches THEN canonicalName
       WHEN altMatches THEN altName
       ELSE canonicalName
     END AS name,
     CASE
       WHEN canonicalMatches THEN cleanCanonical
       WHEN altMatches THEN cleanAlt
       ELSE searchAscii
     END AS dbCleanName

// Step 4: weighted relevance — full-query intent first (exact > prefix > contains),
// then token-boundary quality, the Lucene score, and a logarithmic popularity
// boost so well-connected entities outrank sparse ones at equal text relevance.
WITH id, name, type, ftScore, dbCleanName, isInternal,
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
     log10(1.0 + toFloat(popularity)) * $popularityWeight AS popularityScore,
     CASE WHEN isInternal THEN $internalWeight ELSE 0.0 END AS internalScore
RETURN id, name AS displayName, type, isInternal AS is_internal,
       (fullQueryScore + firstTokenAtStartScore + keywordQualityScore + ftScore * $ftScoreMultiplier + popularityScore + internalScore) AS relevanceScore
ORDER BY relevanceScore DESC, displayName ASC
LIMIT $limit
