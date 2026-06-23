<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Research-output type crosswalk (Pure ⇄ OpenAlex → unified)

The last substantive cleaning task before assembly: Pure and OpenAlex use different
type taxonomies, and the prompts rely on `excludeCategories`-style filters. Every
merged output gets **one unified `type`** + an **`is_research_output`** boolean.

Measured from bronze (2026-06-09): 280,007 Pure outputs (44 type values),
194,827 OpenAlex works (18 type values), 61,913 DOI-matched pairs for validation.

## Validation result

| Metric | Value |
|---|---|
| Pure type values covered | 44 / 44 |
| OpenAlex type values covered | 18 / 18 |
| DOI-pairs identical after crosswalk | **86.3 %** (53,424 / 61,913) |
| Resolved by precedence rule | 13.7 % (8,489) |

**Precedence rule:** when both sources have a record, **Pure wins** (institutional,
curated), with exactly one upgrade: Pure `article` + OA `review` → `review` (1,790
cases — OA detects review articles Pure typed generically). OA never *demotes* a
Pure type (Pure `article` + OA `preprint`/`letter` stays `article` — Nature-style
"Letters" are research articles, and OA preprint-typing on a published DOI is noise).
OA-only works use the OA map directly.

The disagreement profile confirms the rule: the big buckets are Pure being *more
specific* — 1,508 Book/Film/Article reviews OA typed `article`; 1,359 conference
papers OA typed `article`; 886 systematic/literature reviews OA typed `article`;
387 meeting abstracts OA typed `article`. In each, Pure is correct.

## Unified vocabulary (16 values)

| unified `type` | `is_research_output` | feeds embedding/HyDE |
|---|---|---|
| article | ✅ | ✅ |
| review | ✅ | ✅ |
| conference-paper | ✅ | ✅ |
| book | ✅ | ✅ |
| edited-book | ✅ | ✅ |
| book-chapter | ✅ | ✅ |
| report | ✅ | ✅ |
| dissertation | ✅ | ✅ |
| preprint | ✅ | ✅ |
| dataset | ✅ | ✅ |
| software | ✅ | ✅ |
| patent | ✅ | ✅ |
| case-note | ✅ (legal scholarship — real output for law faculty) | optional |
| abstract | ❌ (meeting abstracts, posters) | ❌ |
| editorial-material | ❌ (editorials, comments, letters, errata, book/film reviews) | ❌ |
| other | ❌ (web, performance, exhibition, inaugural speech, …) | ❌ |

`is_research_output=false` items stay in the graph (provenance, complete CVs) but are
excluded by default from rankings, topic aggregation, and vector retrieval.

## Pure map (44 values, labels fetched live from Pure API 524)

| Pure type URI tail | official label | n | unified |
|---|---|---|---|
| contributiontojournal/article | Article | 151,585 | article |
| contributiontobookanthology/chapter | Chapter | 33,644 | book-chapter |
| contributiontobookanthology/conference | Conference contribution | 15,886 | conference-paper |
| contributiontoconference/paper | Paper | 8,490 | conference-paper |
| bookanthology/commissioned | **Report** | 8,385 | report |
| thesis/doc1 | Doctoral thesis 1 (Research UU / Graduation UU) | 7,386 | dissertation |
| bookanthology/book | Book | 7,332 | book |
| contributiontoconference/abstract | Abstract | 7,206 | abstract |
| contributiontojournal/book | **Book/Film/Article review** (not a book!) | 6,218 | editorial-material |
| memorandum/academicmemorandum | **Case note** | 3,736 | case-note |
| bookanthology/anthology | Book editing | 3,417 | edited-book |
| nontextual/web | Web publication/site | 3,267 | other |
| othercontribution/other | Other contribution | 3,236 | other |
| contributiontoconference/poster | Poster | 3,136 | abstract |
| contributiontojournal/systematicreview | Review article | 2,701 | review |
| contributiontojournal/abstract | Meeting Abstract | 2,517 | abstract |
| thesis/doc2 | Doctoral thesis 2 | 1,391 | dissertation |
| contributiontojournal/editorial | Editorial | 1,278 | editorial-material |
| contributiontojournal/comment | Comment/Letter to the editor | 1,250 | editorial-material |
| workingpaper/preprint | Preprint | 1,192 | preprint |
| workingpaper/workingpaper | Working paper | 929 | preprint |
| contributiontobookanthology/entry | Entry for encyclopedia/dictionary | 667 | book-chapter |
| contributiontojournal/case_note | Case note | 572 | case-note |
| nontextual/digitalorvisualproducts | Digital or Visual Products | 529 | other |
| contributiontojournal/letter | Letter | 531 | editorial-material |
| contributiontojournal/special | Special issue | 486 | editorial-material |
| bookanthology/inaugural | Inaugural speech | 418 | other |
| contributiontoconference/other | Other | 410 | other |
| patent/patent | Patent | 356 | patent |
| nontextual/software | Software | 307 | software |
| thesis/doc3 | Doctoral thesis 3 | 283 | dissertation |
| contributiontojournal/conferencearticle | Conference article | 256 | conference-paper |
| contributiontojournal/shortsurvey | Short survey | 246 | review |
| contributiontojournal/scientific | **Literature review** | 210 | review |
| contributiontobookanthology/foreword | Foreword/postscript | 178 | editorial-material |
| nontextual/database | Data set/Database | 107 | dataset |
| nontextual/performance | Performance | 102 | other |
| thesis/doc4 | Doctoral thesis 4 | 81 | dissertation |
| workingpaper/discussionpaper | Discussion paper | 34 | preprint |
| nontextual/exhibition | Exhibition | 27 | other |
| contributiontobookanthology/case_note | Case note | 18 | case-note |
| bookanthology/registered_report | Registered Report | 4 | article |
| nontextual/design | Design | 2 | other |
| nontextual/artefact | Artefact | 1 | other |

## OpenAlex map (18 values)

| OA type | n | unified |
|---|---|---|
| article | 152,313 | article |
| book-chapter | 13,000 | book-chapter |
| review | 8,912 | review |
| preprint | 8,674 | preprint |
| dataset | 2,768 | dataset |
| letter | 1,917 | editorial-material |
| other | 1,801 | other |
| peer-review | 1,586 | editorial-material |
| book | 1,352 | book |
| editorial | 730 | editorial-material |
| erratum | 595 | editorial-material |
| dissertation | 490 | dissertation |
| paratext | 358 | other |
| report | 260 | report |
| reference-entry | 50 | book-chapter |
| standard | 8 | other |
| supplementary-materials | 7 | other |
| retraction | 6 | editorial-material |

## Notes / edge cases

- **87 Pure `preprint` + OA `article` on the same DOI** — Pure record likely never
  updated after publication. Kept as `preprint` (Pure wins); Pure usually carries a
  separate `article` record with the journal DOI, so upgrading would risk collisions.
- Yoda datasets → `dataset`, RSD entries → `software` (their sources are unambiguous).
- The crosswalk lives in the DuckDB assembly as two literal mapping tables joined in
  at staging; the validation script is `scratch/type_crosswalk_validate.py`.
