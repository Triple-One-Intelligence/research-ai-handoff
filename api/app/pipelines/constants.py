# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Numeric limits and tuning knobs for pipelines, steps, and pipeline prompt formatting.

Fixed pipeline caps live here so implementations stay aligned (layman, ranked lists,
topic experts, retrieval steps, etc.). Env-overridable deployment knobs — cache TTLs,
org topic-mining pool sizes, T1/T2 concurrency — live in ``app.config.Settings`` only.
"""

from __future__ import annotations

# --- Cross-pipeline retrieval and topic filtering ---------------------------------

# Max publications loaded from the graph (year_desc) before G1 vector or rule-based topic
# filtering. A large pool improves recall when on-topic papers are buried deep in long
# careers; cost is mainly the Neo4j read and in-memory list until G1 narrows the set.
TOPIC_FILTER_CANDIDATE_POOL = 500_000

# Max publications for T1/T2 mining and layman wide-pool evidence (no-topic, count > 60).
PUBLICATION_POOL_LIMIT = 1000

# Default top_k for G1 topic filtering vector intersect over TOPIC_FILTER_CANDIDATE_POOL. Fifty hits give
# enough breadth for topic filtering without flooding later budget steps.
G1_DEFAULT_VECTOR_TOP_K = 50

# Max rows from a ranked graph list (collaborators, orgs, partners) passed into the LLM
# after elbow/tie trimming. Twenty rows fits a 16K+ context window while still showing
# meaningful plateaus (see also TRIM_RANKED_BASELINE_RANK).
RANKED_LIST_CONTEXT_MAX_ROWS = 20

# Newest publication titles injected into HyDE prompts as vocabulary anchors. Five titles
# give enough detail for the LLM to infer the entity's field and vocabulary.
HYDE_CONTEXT_TITLE_SEED = 5

# Hard cap on user input topic keywords before HyDE/embed. Four hundred characters blocks pasted
# essays while leaving room for normal multi-word research-area phrases.
MAX_TOPIC_KEYWORD_CHARS = 400

# When publication count exceeds this, evidence fetch uses titles only instead of titles and abstracts.
# This is to limit the amount of tokens used for the prompt.
TITLES_ONLY_PROMPT_THRESHOLD = 100

# Character cap per abstract in evidence blocks and prompt formatting. Eight hundred chars
# (~120–150 tokens each) keeps many papers in context without one huge abstract dominating.
ABSTRACT_MAX_CHARS = 800

# Default "top N" rank for tie-inclusive trimming in trim_ranked_rows_for_llm_context.
# Five aligns with product copy ("top 5" topics/collaborators) so tied scores are not split.
TRIM_RANKED_BASELINE_RANK = 5

# --- Summary pipelines (layman summary + NWO CV) ----------------------------------

# Graph fetch cap (year_desc) on the no-topic path. Forty publications cover typical careers
# for graph-first retrieval where every fetched row can reach the LLM after budgeting.
SUMMARY_PUB_POOL = 60

# Passed to C1: at or below this count, use graph-first (no HyDE/vector). Same as
# SUMMARY_PUB_POOL so the strategy matches what was actually loaded from the graph.
GRAPH_FIRST_THRESHOLD = SUMMARY_PUB_POOL

# After G1 topic filter on the layman topic path: max publications forwarded to budgeting.
# Fifty is a modest increase for 16K+ prod context; the summary prompt also carries
# graph sections (affiliations, collaborators) so D2 still reserves space before D3.
SUMMARY_TOPIC_FILTER_TOP_K = 50

# Max rows per graph subsection (affiliations, collaborators, org members) in the prompt.
# Ten bullets per section keeps narrative context without crowding publication evidence.
SUMMARY_GRAPH_SECTION_LIMIT = 20

# Vector path only (career larger than SUMMARY_PUB_POOL, no topic): max similar publications.
# Fifteen hits ≈ 3k tokens of evidence blocks — comfortably inside the 16K prod
# context after instruction + graph sections, and the D3 budget fitter still trims
# under pressure. Raised from ten with the new database (richer per-doc metadata,
# hybrid retrieval improves precision of the marginal hits).
SUMMARY_VECTOR_TOP_K = 15

# Recent publications (title + abstract when available) fed into HyDE before vector retrieval
# on the layman/CV no-topic large-set path. Twenty papers give broader vocabulary grounding
# than the generic title-only seed used elsewhere.
SUMMARY_HYDE_CONTEXT_PUB_SEED = 20

# --- Topic experts pipeline -------------------------------------------------------

# Recent org publications fetched only to title-seed HyDE (not the final evidence set).
# Forty matches SUMMARY_PUB_POOL — enough recent titles to anchor domain vocabulary.
TOPIC_EXPERTS_ORG_PUB_SEED_LIMIT = 40

# Neo4j vector index over-fetch factor before entity/top_k filtering for topic experts.
# Ten (vs repository default 25) limits latency on org-scoped search where many candidates
# are discarded after the org filter anyway.
TOPIC_EXPERTS_VECTOR_SEARCH_MULTIPLIER = 10

# Token cap for the topic-experts HyDE hypothetical abstract. One hundred twenty tokens
# (~80–120 words in the product doc) is shorter than the generic HyDE default in AIService.
TOPIC_EXPERTS_HYDE_NUM_PREDICT = 120

# Authors returned in the ranked expert list. Twenty-five gives a scrollable panel without
# an unbounded author join from large organisations.
TOPIC_EXPERTS_MAX_EXPERTS = 25

# Supporting papers shown per expert in the prose output. Three citations balance proof
# vs readability in the handcrafted stream.
TOPIC_EXPERTS_MAX_EVIDENCE = 3

# --- External collaboration partners pipeline -------------------------------------

# Person-anchor publication pool before vector similarity. Eighty recent works capture
# topic breadth for embedding without matching TOPIC_FILTER_CANDIDATE_POOL scale.
EXTERNAL_PARTNERS_PERSON_PUBLICATION_POOL = 80

# Max characters concatenated for the person-anchor embedding corpus. Sixteen thousand
# chars stay below typical embed API limits while covering dozens of titles/abstracts.
EXTERNAL_PARTNERS_EMBED_CORPUS_MAX_CHARS = 16_000

# Vector index fan-out (top_k) for global similarity from the anchor embedding.
EXTERNAL_PARTNERS_VECTOR_POOL_TOP_K = 200

# Hard fetch limit on vector rows before DOI dedupe and author aggregation. Four hundred
# allows filtering down to TOPIC_EXPERTS-scale author lists after score thresholding.
EXTERNAL_PARTNERS_VECTOR_FETCH_LIMIT = 400

# Max distinct DOIs whose author lists are resolved in one batch query. Two hundred fifty
# caps Neo4j batch size after vector filtering.
EXTERNAL_PARTNERS_MAX_DOIS_FOR_AUTHORS = 250

# --- Top research topics pipeline -------------------------------------------------

# Batch size for T1 per-publication topic extraction LLM calls.
TOPIC_EXTRACTION_BATCH_SIZE = 20

# Max short topic labels assigned to one publication during T1 extraction.
TOPIC_EXTRACTION_MAX_TOPICS_PER_PUB = 2

# Cosine-similarity floor when merging raw labels into one canonical topic (T2).
TOPIC_CANONICAL_SIMILARITY = 0.82

# Jaccard token-overlap floor for lexical label merging during T2 canonicalization.
TOPIC_LEXICAL_OVERLAP_THRESHOLD = 0.5

# When picking the top-N ranked topics, skip a candidate if its supporting-document set
# overlaps an already-selected topic by at least this Jaccard coefficient (T3 diversity).
TOPIC_RANKED_CITATION_OVERLAP = 0.5

# Max supporting Document [N] citations appended to each ranked topic line.
TOPIC_RANKED_MAX_CITATIONS = 5

# Hard cap on ranked topic rows passed to the final LLM formatting step.
TOPIC_RANKED_LIST_MAX_ROWS = 5

# Drop canonical topics supported by fewer than this many publications before ranking.
TOPIC_MIN_PUBLICATION_COUNT = 2

# Max example publication titles shown on each pre-ranked topic line.
TOPIC_RANKED_MAX_EXAMPLE_TITLES = 3

# When the mining pool exceeds this count, T1 uses settings.TOPIC_EXTRACTION_PARALLEL_BATCHES
# as the floor even if the caller passed a lower explicit parallel_batches value.
TOPIC_EXTRACTION_LARGE_POOL_THRESHOLD = 200

# --- Pipeline steps (LLM streaming) ------------------------------------------------

# Hard num_predict cap for the optional second-phase summary stream (see
# prompts.SUMMARY_SYSTEM_PROMPT_DEFAULT). Three hundred tokens fit a short preview paragraph.
SUMMARY_MAX_TOKENS = 300
