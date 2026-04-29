<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# AI Model Decisions

**Hardware:** NVIDIA A10 GPU (24 GB VRAM) on the production server.

**Requirements:** Response under 20 seconds, low hallucination, inline source citations.

## Current Models

| Role | Model | VRAM (Q4) | Config var |
| --- | --- | --- | --- |
| Chat / generation | `command-r:7b` | ~8–10 GB | `CHAT_MODEL` |
| Embeddings | `snowflake-arctic-embed2` | ~1.2 GB | `EMBED_MODEL` |

Both run via Ollama. Embeddings run on CPU (`EMBED_NUM_GPU=0`) to keep the GPU free for the chat model.

## Chat Model: Command R 7B

Command R is purpose-built for RAG with native inline citations (`[1]`, `[2]`). Citation support is trained in rather than prompted, which is the primary reason for choosing it over general-purpose models.

We started with `command-r:35b`. We switched to `7b` because:

| | command-r:35b | command-r:7b |
| --- | --- | --- |
| VRAM (Q4, 8K ctx) | ~21–24 GB | ~8–10 GB |
| Speed on A10 | ~15–25 tok/s | ~45–65 tok/s |
| 400-token response | 16–27s | 6–9s |

At 35b, total response time regularly exceeded 20 seconds. At 7b it comfortably meets it.

**Top alternative:** `Qwen 2.5 7B`. Higher general benchmarks but no native citations. Worth revisiting if citation formatting via prompting proves reliable enough.

**When to reconsider:**
- A10 upgraded to 48 GB → `command-r:35b` becomes viable again
- Citations no longer needed → general-purpose model becomes a simpler choice

## Embedding Model: Snowflake Arctic Embed 2

Required Dutch + English in the same vector space (cross-lingual retrieval). Arctic Embed 2 supports 74 languages with an 8192-token context window, long enough for full publication abstracts.

| Model | Retrieval (MTEB) | Languages | Max tokens |
| --- | --- | --- | --- |
| **snowflake-arctic-embed2** (current) | 0.556 | 74 | 8192 |
| nomic-embed-text v1.5 | ~0.49 | English only | 8192 |
| mxbai-embed-large | 0.544 | English only | 512 |
| multilingual-e5-large | ~0.51 | 94 | 512 |

The 512-token limit of the alternatives would truncate most abstracts.

Output dimensions: `1024` (`EMBED_DIMENSIONS`). Arctic Embed 2 supports Matryoshka reduction to 256 dimensions with ~1.5% quality loss if the vector index grows too large.

## Decision Log

| Decision | Reason |
| --- | --- |
| Command R family | Only open-weight model line with native RAG citations |
| Switched 35b → 7b | 35b too slow (~15–25 tok/s), VRAM too tight for concurrent embeddings |
| Arctic Embed 2 | Best multilingual retrieval + long context combination |
| `EMBED_NUM_GPU=0` | Keeps full GPU for the latency-critical chat model |
