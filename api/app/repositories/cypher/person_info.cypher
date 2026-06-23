// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Profile info for a person:
//   departments  — names of UU units the person is currently affiliated with; when no
//                  affiliation is current (Pure period ended), falls back to the most
//                  recently ended UU units so the profile is not empty for known staff.
//   is_uu        — Pure-backed UU staff flag (drives the internal/external split).
//   external_organization — current non-UU affiliation name, if any.
//   orcids / openalex_ids / scopus_id / isni — identifier properties.
//   name_variant — OpenAlex display name when it differs from the canonical (Pure
//                  stores initials); shown as "also known as" enrichment.
//   affiliations — per-period history (org, from/to, current) for the profile card.
MATCH (person:Person {id: $entityId})
OPTIONAL MATCH (person)-[aff:AFFILIATED_WITH]->(org:Organization)
WITH person, aff, org
// Order: current first, then ended periods newest-first; affiliations without
// any dates can't be verified as ongoing, so they sort last (alphabetically).
// (Pure encodes "still employed" as a missing end date — those are already
// current=true upstream, so date-less here means OpenAlex-derived/unverified.)
ORDER BY coalesce(aff.current, false) DESC,
         CASE WHEN aff.to IS NULL AND aff.from IS NULL THEN 1 ELSE 0 END ASC,
         coalesce(aff.to, aff.from, '') DESC,
         org.name ASC
WITH person,
     collect(CASE WHEN org IS NULL THEN NULL ELSE {
       name: org.name,
       is_uu: coalesce(org.is_uu, false),
       // The institution root ("Utrecht University") is the organization, not a
       // department — only real sub-units count for the department line.
       is_root: NOT exists((org)-[:PART_OF]->(:Organization)),
       from: aff.from,
       to: aff.to,
       current: coalesce(aff.current, false)
     } END) AS affsRaw
WITH person, [a IN affsRaw WHERE a IS NOT NULL] AS affs
WITH person, affs,
     [a IN affs WHERE a.current AND a.is_uu AND NOT a.is_root | a.name] AS currentUnits,
     reduce(m = '', a IN [x IN affs WHERE x.is_uu AND NOT x.is_root] |
       CASE WHEN coalesce(a.to, '') > m THEN coalesce(a.to, '') ELSE m END) AS latestUuTo
WITH person, affs,
     CASE
       WHEN size(currentUnits) > 0 THEN currentUnits
       ELSE [a IN affs WHERE a.is_uu AND NOT a.is_root AND coalesce(a.to, '') = latestUuTo | a.name]
     END AS departments,
     [a IN affs WHERE a.current AND NOT a.is_uu | a.name][0] AS external_organization
RETURN departments,
       coalesce(person.is_uu_staff, false) AS is_uu,
       external_organization,
       [v IN [person.orcid] WHERE v IS NOT NULL] AS orcids,
       coalesce(person.oa_ids, []) AS openalex_ids,
       CASE
         WHEN person.display_name IS NOT NULL AND person.display_name <> person.name
         THEN person.name ELSE NULL
       END AS name_variant,
       person.n_outputs AS n_outputs,
       person.scopus_id AS scopus_id,
       person.isni AS isni,
       affs[0..8] AS affiliations
LIMIT 1
