<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# AI Model Decisions

**Hardware:** NVIDIA A10 GPU (24 GB VRAM) on the production server.

**Requirements:** Response under 20 seconds, low hallucination, inline source citations,
Dutch + English in one vector space. Truthfulness is the first priority.

## Current Models (since the new-database migration, 2026-06)

| Role | Model | Config var | Notes |
| --- | --- | --- | --- |
| Chat / generation | `gemma4:26b` | `CHAT_MODEL` | MoE; supports thinking; product default |
| HyDE (retrieval helper) | `qwen3:1.7b` | `HYDE_MODEL` | tiny, co-resident on the A10 |
| Embeddings | `qwen3-embedding:0.6b` | `EMBED_MODEL` | **must match the silver pipeline embedder** |

All three run via Ollama and fit the 24 GB A10 together. The frontend model picker
offers every non-embedding model Ollama has pulled; `/pipeline/models` reports a
`supports_thinking` flag per model (read from Ollama `/api/show` capabilities) that
drives the thinking toggle in the header.

## Chat model: Gemma 4 26B (MoE)

Replaced `command-r:7b`. Why:

- **MoE economics** — only a fraction of the 26B parameters are active per token, so
  it generates at small-model speed while answering at large-model quality. It meets
  the same <20s target the 7B dense model was chosen for.
- **Thinking** — Gemma 4 supports the Ollama `think` option (chain-of-thought streamed
  separately from the answer). The UI exposes this as the header toggle, default ON
  for new users; `_THINKING_TOKEN_HEADROOM` grants extra `num_predict` so the answer
  still has room after the reasoning.
- **Citations via prompting** — Command R's selling point was trained-in citations.
  The prompt-engineered citation rules (see `app/prompts.py`) have proven reliable on
  Gemma, and the frontend sanitizes the residual failure modes (non-numeric bracket
  tags, raw HTML, `[summary]` artifacts) at render time.

`CHAT_CONTEXT_WINDOW` defaults to `32768` in code; the install guide recommends
setting it to `16384` for the A10, which was validated for that GPU. Do not raise
above what the hardware comfortably fits without re-running
`python -m scripts.benchmark_chat_context` (see the benchmark table below).

## HyDE model: Qwen3 1.7B

HyDE generates a ~100-word *hypothetical abstract* whose embedding replaces the raw
query in vector search. The output is consumed only by the embedder, never shown to
the user, so quality requirements are modest and latency matters most:

- 1.7B co-resides on the GPU next to gemma4 + the embedder.
- Thinking is force-disabled for HyDE (`think=false` + `<think>` stripping) so
  reasoning text never pollutes the embedding query.
- Empty `HYDE_MODEL` falls back to `CHAT_MODEL` — set it explicitly in prod so a chat
  model swap can't silently change retrieval behavior.

## Embedding model: Qwen3-Embedding 0.6B

**This is not a free choice at deploy time.** The graph's stored vectors
(`ResearchOutput.embedding`, 1024-d cosine) are produced offline by the silver
pipeline; the API embeds queries with `EMBED_MODEL` and compares against those
vectors. Query and document embeddings are only comparable from the **same model** —
deploying a different `EMBED_MODEL` makes vector search silently meaningless (same
dimensionality, different space; nothing errors).

Chosen over the previous `snowflake-arctic-embed2` for the full re-embed of the new
database: comparable multilingual retrieval quality (Dutch + English in one space),
smaller footprint, and one model family with the HyDE model. Embedding text recipe =
title + abstract (≤4k chars) + topic names + venue; `weak_embedding=true` marks
title-only items, which retrieval down-weights (`WEAK_EMBEDDING_SCORE_FACTOR`).

Changing the embedder means re-running the silver embed stage (~2.5h GPU) and
re-importing the graph — never just the env var.

## Retrieval extras (not models, but tuned with them)

- **Hybrid retrieval** (`HYBRID_RETRIEVAL=true`): vector hits are RRF-fused with BM25
  hits from the `output_text` fulltext index for short topic-like queries, anchoring
  results when the HyDE hypothetical drifts off-domain.
- **Similarity floor** `VECTOR_SIMILARITY_THRESHOLD=0.3` still gates cosine hits;
  fulltext-only hits pass on their exact keyword match instead.

## Context window benchmark

```bash
cd api
AI_SERVICE_URL=http://10.89.0.1:11434 CHAT_MODEL=gemma4:26b \
  python -m scripts.benchmark_chat_context
```

| Signal | Acceptable for prod |
| --- | --- |
| ~400-token reply latency | Under ~20 seconds (product target) |
| `nvidia-smi` used VRAM | Leave headroom for OS + Ollama overhead on 24 GB A10 |
| Errors at higher `num_ctx` | Stay at the largest size that succeeds |

## Decision log

| Decision | Reason |
| --- | --- |
| command-r:35b → 7b (2025) | 35b too slow (~15–25 tok/s), VRAM too tight |
| command-r:7b → gemma4:26b MoE (2026-06) | Large-model quality at small-model latency; thinking support; prompted citations proved reliable |
| snowflake-arctic-embed2 → qwen3-embedding:0.6b (2026-06) | New database re-embedded with it; multilingual, smaller, same family as HyDE model |
| Dedicated `HYDE_MODEL=qwen3:1.7b` | Decouples retrieval from chat-model swaps; tiny + fast |
| `OLLAMA_KEEP_ALIVE=30m` | Embed model stays warm — no cold-load on every search |
| Thinking default ON, capability-gated | Gemma4/Qwen3 support it; toggle grays out via Ollama `/api/show` capabilities |

## Superseded: Command R + Arctic Embed rationale

Kept for history — see the git log of this file for the full comparison tables.
Command R was picked for trained-in citations when prompted citations were unproven;
Arctic Embed 2 for multilingual long-context embeddings before the silver pipeline
pinned the embedder to the stored vectors.
