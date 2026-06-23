<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Research AI

A research publication discovery platform with AI-powered semantic search. It harvests research metadata (Pure, OpenAlex, RSD, Yoda, ROR, ORCID) into a raw "bronze" store, builds a typed Neo4j graph from it offline, and exposes a search API with a web frontend and grounded AI prompts.

## Architecture

```
┌──────────────┐    ┌──────────────┐    ┌──────────────┐
│   Frontend   │◄──►│     API      │◄──►│    Neo4j     │
│  (React/Vite)│    │   (FastAPI)  │    │ (typed graph)│
└──────────────┘    └──────┬───────┘    └──────▲───────┘
                           │                   │ offline import
                    ┌──────▼───────┐    ┌──────┴───────┐
                    │    Ollama    │    │ bronze+silver│
                    │   (AI/LLM)   │    │  (harvest)   │
                    └──────────────┘    └──────────────┘
```

- **Frontend** — React SPA for searching and browsing researchers and publications
- **API** — FastAPI backend handling search queries, autocomplete, and AI chat (streamed via SSE)
- **Neo4j** — Typed graph (`:Person`, `:ResearchOutput`, `:Organization`, `:Topic`) with fulltext + vector indexes
- **Bronze + silver** — Harvesters capture raw API payloads into bronze; the silver chain rebuilds the graph from it deterministically (see [docs/harvest-pipeline.md](docs/harvest-pipeline.md))
- **Ollama** — Local AI service for embeddings, retrieval helpers and the chat model

### Data Pipeline

1. **Harvest** — all sources are fetched into the bronze raw store (incremental, side-effect-free)
2. **Silver rebuild** — bronze → staging → gold → embeddings → `neo4j-admin import` CSVs
3. **Search** — the API combines fulltext search, vector similarity (HyDE-assisted) and graph queries

## Quick Start

### 1. Get the environment file

The dev environment connects to the production server via an SSH tunnel. You need an env file with the server address and credentials.

```bash
cp kube/research-ai-dev.env.example kube/research-ai-dev.env
```

Edit `kube/research-ai-dev.env` and set at least:
- `REMOTE_SERVER` — SSH user@host for the production server
- `REMOTE_NEO4J_PASS` — Neo4j password (ask a team member)

All environment variables (logging, AI models, embeddings) are documented in the example file.

### 2. Verify SSH access

```bash
ssh root@<server-ip> echo ok
```

### 3. Start the dev environment

```bash
make dev
```

This builds the containers, opens an SSH tunnel to the remote services, and serves the app at **http://localhost:3000**.

See [docs/development.md](docs/development.md) for the full development guide, WSL setup, Makefile reference, and deployment workflow. Additional docs:
- **End-user documentation (“How it works”)** — Open **`/docs`** in the running web app (for example after `make dev`: `http://localhost:3000/docs`). The same page is linked from the app. Source copy: [frontend/src/pages/documentation/how-it-works.en.md](frontend/src/pages/documentation/how-it-works.en.md) and [how-it-works.nl.md](frontend/src/pages/documentation/how-it-works.nl.md).
- [docs/release-notes.md](docs/release-notes.md) — Release notes
- [docs/api-reference.md](docs/api-reference.md) — API endpoint reference
- [docs/model-decisions.md](docs/model-decisions.md) — AI model choices and trade-offs
- [docs/testing.md](docs/testing.md) — Test structure and how to run tests
