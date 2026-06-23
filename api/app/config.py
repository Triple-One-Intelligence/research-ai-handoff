# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="forbid", env_ignore_empty=True)

    # Required — no defaults, so startup fails immediately if these are missing.
    REMOTE_NEO4J_URL: str
    REMOTE_NEO4J_USER: str
    REMOTE_NEO4J_PASS: str
    AI_SERVICE_URL: str

    # Product default since the new-database migration (docs/model-decisions.md);
    # deployments still set it explicitly in their env file.
    CHAT_MODEL: str = "gemma4:26b"
    CHAT_MAX_TOKENS: int = 2048
    # Must be >= CHAT_MAX_TOKENS + the size of the largest prompt we send.
    CHAT_CONTEXT_WINDOW: int = 32768

    # MUST match the model the silver pipeline used to embed the stored vectors —
    # HyDE query embeddings are only comparable to stored embeddings from the same model.
    EMBED_MODEL: str = "qwen3-embedding:0.6b"
    # Must match the dimensionality of EMBED_MODEL; changing this after indexing requires rebuilding the vector index.
    EMBED_DIMENSIONS: int = 1024
    # Ollama embed: at least one GPU layer when a GPU is available (0 = CPU-only, e.g. to reserve GPU for chat).
    EMBED_NUM_GPU: int = 1

    # In-memory embed cache: identical prompt + model hits RAM instead of Ollama. Set TTL to 0 to disable.
    EMBED_CACHE_TTL_SECONDS: int = 300
    EMBED_CACHE_MAX_ENTRIES: int = 512

    # In-memory HyDE-output cache: keyed by (entity, prompt, language, HYDE_MODEL, context_titles).
    # Skips the HyDE LLM call entirely on repeat (~0.5–1.5s savings per hit). The per-pipeline
    # default prompts are fixed strings, so the same default exec-summary request for the same
    # entity hits 100% after the first call. Custom user prompts still miss first time.
    # Larger max than embed cache because each entry is ~400 bytes vs ~8KB for an embedding.
    HYDE_CACHE_TTL_SECONDS: int = 900
    HYDE_CACHE_MAX_ENTRIES: int = 2048

    # T1 topic-extraction JSON cache: keyed by batch content hash + language.
    TOPIC_EXTRACTION_CACHE_TTL_SECONDS: int = 900
    TOPIC_EXTRACTION_CACHE_MAX_ENTRIES: int = 2048

    # Top-research-topics: env-tunable caps.
    TOPIC_MINING_ORG_POOL_LIMIT: int = 300
    TOPIC_MINING_ORG_YEAR_BUCKETS: int = 5
    TOPIC_MINING_ORG_FETCH_LIMIT: int = 300
    TOPIC_MINING_RESULT_CACHE_TTL_SECONDS: int = 3600
    TOPIC_MINING_RESULT_CACHE_MAX_ENTRIES: int = 256
    TOPIC_EXTRACTION_PARALLEL_BATCHES: int = 6
    TOPIC_EMBED_PARALLEL: int = 8

    # In-memory cache for ConnectionsRepository results. Targets the "right panel loads
    # → user clicks pipeline" pattern where both consumers fetch the same entity within
    # seconds. A 60s window stays well under the harvester's update cadence. Set TTL to 0
    # to disable (useful during harvester integration tests).
    CONNECTIONS_CACHE_TTL_SECONDS: int = 60
    CONNECTIONS_CACHE_MAX_ENTRIES: int = 256

    # When true, log rag_timing lines (ms) for embed vs Neo4j vs pipeline phases — set RAG_TIMING=1 to profile.
    RAG_TIMING: bool = False

    # HyDE uses a smaller/faster model to generate a hypothetical abstract for vector search.
    # Empty string means "use CHAT_MODEL" — resolved at read-time by hyde_model().
    HYDE_MODEL: str = ""

    # Cosine-similarity floor applied to vector-search hits. Below this, the retrieved
    # publication is treated as off-topic and dropped before the LLM sees it.
    VECTOR_SIMILARITY_THRESHOLD: float = 0.3

    # Multiplier applied to the similarity score of weak_embedding hits (title-only,
    # no abstract) so abstract-backed evidence outranks them at equal raw similarity.
    # They stay retrievable and are shown with a "no abstract" marker (product decision).
    WEAK_EMBEDDING_SCORE_FACTOR: float = 0.93

    # Hybrid retrieval: RRF-fuse vector hits with output_text fulltext (BM25) hits for
    # short topic-like queries. Lexical matches anchor results when the HyDE
    # hypothetical drifts off-domain. Set to false to fall back to vector-only.
    HYBRID_RETRIEVAL: bool = True

    # When true, /pipeline/* emits an SSE `debug` event with retrieval internals
    # (system prompt, retrieved publications, HyDE text, models, llm_opts) before the token stream.
    # The frontend only shows its debug panel when this is enabled AND VITE_DEBUG is set.
    PIPELINE_DEBUG: bool = False

    # Abuse protection (see app/utils/security.py). Per-client sliding-window
    # request budgets per minute; 0 disables a bucket. The pipeline budget is
    # tight because each call occupies the GPU for tens of seconds.
    RATE_LIMIT_GENERAL_PER_MINUTE: int = 240
    RATE_LIMIT_PIPELINE_PER_MINUTE: int = 10
    # Max pipeline streams running at once (0 = unlimited). The GPU serves one
    # request per model, so a deep queue only creates doomed waiting.
    PIPELINE_MAX_CONCURRENT: int = 3
    # All legitimate request bodies are small JSON documents.
    MAX_REQUEST_BODY_BYTES: int = 65536

    # Demo deployments expose tester controls in the UI header (model picker, thinking
    # toggle, debug-panel switch). Off by default: regular installs run the configured
    # server defaults and end users never see those knobs. Read by the frontend via
    # GET /config.
    DEMO_MODE: bool = False
    # Set while a re-harvest is rebuilding the graph: the UI shows an "offline
    # for harvesting" banner instead of the demo notice. Flip back off (and
    # restart the API) once the new graph is imported.
    HARVESTING: bool = False
    # Comma-separated allow-list of prompt (use-case) types shown in the UI tray.
    # Empty = every prompt is enabled (the default). Set it to curate which use
    # cases a deployment exposes without a frontend rebuild — e.g. the demo
    # subset: ENABLED_PROMPTS=laymansummary,externalcollaborationpartners,
    # recentpublications,topresearchtopics,topicexperts. Read by the frontend via
    # GET /config; valid values: laymansummary, cv, toporganizations,
    # topcollaborators, externalcollaborationpartners, recentpublications,
    # outputmatchingonsubject, topresearchtopics, topicexperts.
    ENABLED_PROMPTS: str = ""
    # Whether the prompt popup shows the free-text "topic keyword" field. On by
    # default; set TOPIC_KEYWORD_ENABLED=false to hide it deployment-wide without
    # a frontend rebuild (read by the frontend via GET /config). With it hidden,
    # topic-aware prompts run unfocused, so curate ENABLED_PROMPTS to drop the
    # ones that require a topic (outputmatchingonsubject, topicexperts).
    TOPIC_KEYWORD_ENABLED: bool = True

    LOGLEVEL: str = "INFO"
    CORS_ORIGINS: str = "http://localhost:5173,https://localhost:3000"
    OPENALEX_MAILTO: str = ""

    # Pure API — only used by the harvesters (bronze), not by the API server.
    PURE_URL: str = ""
    PURE_API_KEY: str = ""

    # Max Neo4j fulltext rows fetched before keyword filter and ranking (raw env).
    # Effective value is clamped in AutocompleteService: at least max(50, API limit), at most 2000.
    # 1000 (was 300): common first names ("gerard") have 400+ index hits and raw
    # Lucene scores are a poor pre-ranking — popular matches landed below the old
    # cutoff and vanished from the dropdown entirely.
    AUTOCOMPLETE_FULLTEXT_CANDIDATE_LIMIT: int = 1000
    # Strong boost when normalized candidate equals the full normalized query.
    AUTOCOMPLETE_FULL_QUERY_EXACT_WEIGHT: float = 120.0
    # High boost when candidate starts with the full normalized query.
    AUTOCOMPLETE_FULL_QUERY_PREFIX_WEIGHT: float = 70.0
    # Moderate boost when full normalized query appears anywhere in candidate.
    AUTOCOMPLETE_FULL_QUERY_CONTAINS_WEIGHT: float = 25.0
    # Boost when candidate starts with the first query token.
    AUTOCOMPLETE_FIRST_TOKEN_PREFIX_WEIGHT: float = 20.0
    # Per-token boost for token starts at start/word-boundary position.
    AUTOCOMPLETE_KEYWORD_BOUNDARY_WEIGHT: float = 14.0
    # Per-token fallback boost for generic substring token matches.
    AUTOCOMPLETE_KEYWORD_CONTAINS_WEIGHT: float = 5.0
    # Slight preference for "Surname, Given" style display names.
    AUTOCOMPLETE_FORMAT_COMMA_WEIGHT: float = 1.5
    # Slight preference for multi-word names over single token values.
    AUTOCOMPLETE_FORMAT_SPACE_WEIGHT: float = 1.0
    # Small bonus for concise names (<=20 chars) to avoid noisy long labels.
    AUTOCOMPLETE_BREVITY_SHORT_WEIGHT: float = 2.0
    # Smaller bonus for medium names (<=40 chars).
    AUTOCOMPLETE_BREVITY_MEDIUM_WEIGHT: float = 1.0
    # Scales Lucene/Neo4j ftScore before adding it to other ranking signals.
    AUTOCOMPLETE_FT_SCORE_MULTIPLIER: float = 8.0
    # Scales log10(1 + popularity) — person output count / org member count — so
    # busy entities (e.g. Universiteit Utrecht) outrank sparse ones at equal text
    # relevance without overriding exact-match intent (exact weight is 120).
    AUTOCOMPLETE_POPULARITY_WEIGHT: float = 8.0
    # Flat bonus for internal (UU) entities so they rank above external namesakes
    # while externals stay findable further down the list.
    AUTOCOMPLETE_INTERNAL_WEIGHT: float = 25.0

    @field_validator("LOGLEVEL")
    @classmethod
    def _validate_loglevel(cls, v: str) -> str:
        """Normalize and validate configured log level.

        Raises:
            ValueError: If the provided log level is not one of the supported values.
        """
        valid = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in valid:
            raise ValueError(f"LOGLEVEL must be one of {valid}, got {v!r}")
        return upper

    # Accepts 1 / true / yes from environment for profiling toggles.
    @field_validator("RAG_TIMING", mode="before")
    @classmethod
    def _validate_rag_timing(cls, v: object) -> bool:
        if v is None or v == "":
            return False
        if isinstance(v, bool):
            return v
        return str(v).lower() in ("1", "true", "yes")


settings = Settings()


def hyde_model() -> str:
    """Returns the model used for HyDE, falling back to CHAT_MODEL when unset."""
    return settings.HYDE_MODEL or settings.CHAT_MODEL


# Per-pipeline LLM option presets merged into the Ollama `options` field on chat requests.
# Kept as module-level constants (not env-driven) because they are internal tuning knobs
# rather than deployment-varying configuration.
LLM_OPTS_SYNTHESIS: dict = {"temperature": 0.3, "top_k": 40, "top_p": 0.9, "repeat_penalty": 1.1}
LLM_OPTS_FACTUAL_LIST: dict = {"temperature": 0.0, "top_k": 10, "top_p": 0.8, "repeat_penalty": 1.15}
# temperature 0.1 (not 0.0) prevents the model from pattern-completing fake entries when real
# publications have sparse abstracts — at true 0.0, once it sees "Title, Year=2011" it will
# often continue "Title, Year=2010" even if no such paper was given in context.
LLM_OPTS_FACTUAL_PROSE: dict = {"temperature": 0.1, "top_k": 20, "top_p": 0.85, "repeat_penalty": 1.15}
LLM_OPTS_HYDE: dict = {"temperature": 0.3, "top_k": 40, "top_p": 0.9}
