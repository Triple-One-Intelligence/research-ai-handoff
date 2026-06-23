<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Parity report: old ricgraph DB vs new typed DB

**Date:** 2026-06-10 · **Branch:** `new-database-demo` · **Method:** golden set of
5 UU staff (matched across DBs by ORCID) + 2 organisations (matched by name),
comparing the deterministic graph context both systems feed the LLM. Old DB
(bolt 7687) queried with the old cypher verbatim; new DB (staging, bolt 7688)
queried through the rewritten repository code.

## Persons (5/5 matched by ORCID)

| Check | Result |
|---|---|
| Profile `is_uu` | 5/5 correct (Pure-backed staff flagged internal) |
| Departments | Populated for all 5 (incl. most-recent fallback when no current Pure period) |
| Publication counts | New = 1.1–3.7× old — **expected**: old DB only contained DOI'd outputs; the new DB includes the ~156k legitimate no-DOI Pure outputs |
| Affiliations | Substantial overlap; new list is cleaner (canonical org nodes vs name-string nodes) |
| Top-10 collaborators (surname-level) | Mean overlap **7/10** |

Collaborator differences are explainable and favour the new DB:
- One old top-10 list contained the **person themself** (duplicate person-roots in
  ricgraph); the new merge ladder eliminates this class of error.
- Tussenvoegsel/format variants ("kik, marja j.l." vs "m.j.l. kik") are the same
  person — exact-string overlap underestimates true agreement.
- Ranking shifts come from counting no-DOI Pure outputs and excluding consortium
  papers (>50 authors) in `CO_AUTHORED` — both deliberate design decisions.

## Organisations

| Org | Members (old → new) | Note |
|---|---|---|
| Universiteit Utrecht | 15,850 → 28,485 | New rolls up sub-units via PART_OF and includes OpenAlex-derived affiliations |
| Faculteit Diergeneeskunde | 1,284 → 3,271 | Same rollup effect |

Related-orgs rankings are sane (UMC Utrecht, Hogeschool Utrecht, RIVM) after the
UU-root bridge fix (`puorg` tree root → `ror:04pp8hn57`).

## Verdict

Deterministic graph-context parity **passes**: every difference is either a
deliberate design improvement (no-DOI outputs, identity merging, sub-unit
rollups, consortium exclusion) or a name-format artifact. No data loss detected.

## Remaining before the prod switch

1. End-to-end pipeline runs (all 11) against the staging DB **with the Ollama AI
   service up** — the LLM layer could not be exercised on this box (no
   `research-ai-ai` container running). Spot-check answers for the golden set.
2. Re-point `REMOTE_NEO4J_URL` to the new database (or swap the neo4j volume)
   and `make deploy`. The updated prod env (qwen3 embedder, OLLAMA_KEEP_ALIVE)
   ships with the same deploy. Old DB stays untouched until then.
