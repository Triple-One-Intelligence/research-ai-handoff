<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Installing on a new server

Fresh-server setup for the stack: typed Neo4j graph
(`:Person`/`:ResearchOutput`/`:Organization`/`:Topic`), gemma4 MoE chat,
qwen3-embedding vectors, host-level Ollama. The reference deployment is
researchaidemo (SURF, 86 GB RAM, NVIDIA A10 24 GB).

## 0. Prerequisites

- Linux host with rootful **podman** + systemd (quadlets) and `make`.
- **NVIDIA driver** working (`nvidia-smi`) for the A10.
- **Ollama** on the host, listening on the container-network gateway so containers
  reach it as `http://10.89.0.1:11434`:
  ```bash
  curl -fsSL https://ollama.com/install.sh | sh
  # /etc/systemd/system/ollama.service.d/override.conf
  #   [Service]
  #   Environment="OLLAMA_HOST=10.89.0.1:11434"
  #   Environment="OLLAMA_KEEP_ALIVE=30m"
  systemctl daemon-reload && systemctl restart ollama
  ```
- The repository: `git clone git@github.com:Triple-One-Intelligence/research-ai.git`

## 1. Pull the models

The three roles and why they are what they are: see `model-decisions.md`.

```bash
for m in gemma4:26b qwen3:1.7b qwen3-embedding:0.6b; do ollama pull "$m"; done
```

`qwen3-embedding:0.6b` is **mandatory**, not a preference — the graph's stored
vectors were embedded with it; any other embedder silently breaks vector search.

## 2. Environment file

```bash
cp kube/research-ai-prod.env.example kube/research-ai-prod.env
```

Fill in at minimum (any secret left as `CHANGE_ME` is replaced with a randomly
generated value on the first `make deploy`, so a fresh install never runs with
guessable credentials — the generated values land in `kube/research-ai-prod.env`):

| Var | Value | Why |
| --- | --- | --- |
| `CADDY_HOSTNAME` | public hostname | TLS/routing |
| `NEO4J_AUTH`, `REMOTE_NEO4J_PASS` | strong password (or leave `CHANGE_ME` to auto-generate) | DB auth (keep in sync) |
| `REMOTE_NEO4J_URL` | `bolt://research-ai-neo4j:7687` | API → DB |
| `AI_SERVICE_URL` | `http://10.89.0.1:11434` | API → host Ollama |
| `CHAT_MODEL` | `gemma4:26b` | chat |
| `HYDE_MODEL` | `qwen3:1.7b` | retrieval helper |
| `EMBED_MODEL` | `qwen3-embedding:0.6b` | must match stored vectors |
| `CHAT_CONTEXT_WINDOW` | `16384` | validated on A10 |
| `PIPELINE_DEBUG` | `true` | enables the per-answer debug SSE (UI has its own switch) |
| Harvest/Pure/ORCID keys | as available | only needed for re-harvesting |

## 3. Get the database

The graph is a **throwaway projection built offline from bronze** — you either load a
ready-made dump or rebuild it from bronze. Never harvest into it directly.

### Option A — load a dump (fastest)

Given `neo4j-staging.dump` (produced from a silver build):

```bash
mkdir -p ~/neo4j-dump && cp neo4j-staging.dump ~/neo4j-dump/neo4j.dump
podman volume create neo4j-data
podman run --rm -v neo4j-data:/data -v ~/neo4j-dump:/dump-dir:ro,z \
  docker.io/library/neo4j:5 \
  neo4j-admin database load neo4j --from-path=/dump-dir --overwrite-destination=true
```

The dump already contains all constraints and indexes (including the `output_embedding`
vector index and the `person_name`/`org_name`/`output_text` fulltext indexes); API
startup re-asserts them idempotently.

> Note: a dump predating the latest silver export misses the derived properties added
> during the migration (`search_ascii`, `display_name`, `search_hidden`,
> `is_uu_affiliated`, merged UU root). Queries degrade gracefully (coalesce
> fallbacks), but search recall and the internal/external split are better with a
> fresh export — prefer Option B or a recent dump.

### Option B — rebuild from bronze (build server)

On the machine holding `/var/lib/research-ai/bronze/bronze.sqlite`:

```bash
cd api && python3 -m app.scripts.silver.run_all     # extract → build → embed → export CSVs
sudo bash ../scripts/import_neo4j_staging.sh        # neo4j-admin import + indexes (bolt 7688)
podman exec research-ai-neo4j-staging neo4j-admin database dump neo4j --to-path=/dump-out
```

Ship the dump to the new server and continue with Option A. The export now emits all
derived properties and performs the UU-root merge automatically.

## 4. Deploy the stack

```bash
sudo make deploy
```

This builds the api + frontend images, installs the quadlets + env to
`/etc/containers/systemd` and `/etc/research-ai`, creates the network/volumes, and
restarts the services. Two caveats:

- **Neo4j backup auto-restore**: if `/var/backups/research-ai/neo4j-data` exists,
  deploy wipes the `neo4j-data` volume and restores from it. On a fresh server with a
  freshly loaded dump, make sure that path does **not** exist (or contains the right
  data) before deploying.
- The generated AI quadlet (`research-ai-ai.container`) is unnecessary when Ollama
  runs on the host — it is harmless if it fails, but you can mask the service.

## 5. Smoke checks

```bash
# DB shape
podman exec research-ai-neo4j cypher-shell -u neo4j -p "$PASS" \
  "MATCH (n) RETURN labels(n)[0], count(*) ORDER BY count(*) DESC LIMIT 5"
# expect ResearchOutput ~387k, Person ~381k, Organization ~30k, Topic ~4.2k

# API + search + retrieval
curl -s "http://localhost:3000/api/autocomplete?query=vermeulen&limit=3"
curl -s "http://localhost:3000/api/models"          # supports_thinking flags
curl -sN -X POST "http://localhost:3000/api/pipeline/topresearchtopics" \
  -H "Content-Type: application/json" \
  -d '{"entity": {"id": "<a pure:… id from autocomplete>", "type": "person", "label": "x"}}' | head
```

In the browser: search a name, open the person, flip the header **Debug** switch and
run a prompt — the panel under the answer shows timings, the retrieval audit
(vector/fulltext `match_type`), and the exact prompt.

## 6. Updating the data later

Re-harvest feeds **bronze** only; the graph is rebuilt offline:

```bash
make harvest                                  # build server: all sources → bronze
cd api && python3 -m app.scripts.silver.extract   # staging parquet (fast)
make fetch-enrichments                        # ROR/ORCID payloads for new identifiers
cd api && python3 -m app.scripts.silver.run_all   # full rebuild
sudo bash scripts/import_neo4j_staging.sh
# verify on bolt 7688, then dump → load into the prod volume (step 3A) and restart neo4j+api
```

Embedding is delta-only via the bronze embed cache, so a rebuild after a harvest is
cheap unless the embedding recipe or model changed (then ~2.5h GPU for a full
re-embed — and remember `EMBED_MODEL` must follow).

## 7. GPU in the AI container

The AI service (`research-ai-ai.container`, generated by
`scripts/generate-ai-quadlet.sh` during `make deploy`) runs Ollama in a podman
container with the GPU passed through via CDI. This is namespace isolation, not
virtualisation: performance is native.

```bash
sudo bash scripts/generate-cdi-spec.sh    # writes /etc/cdi/nvidia.yaml
```

Two pitfalls the script handles for you:

- **podman 4.x only parses CDI spec versions up to 0.5.0**, while current
  `nvidia-ctk` emits 0.7.0 with an `additionalGids` field podman rejects. A spec
  podman cannot parse makes *all* `nvidia.com/gpu` devices "unresolvable" — the
  container then crash-loops with exit 126. The script downgrades the version
  and strips the field.
- The spec hardcodes driver file paths, so **re-run the script after every
  NVIDIA driver update** (and after VM re-provisioning, which changes the GPU
  UUID).

To reuse an existing host model store instead of pulling models into the
`ai-data` volume: `OLLAMA_STORE=/usr/share/ollama/.ollama make deploy`.

## 8. Security checklist (any internet-facing deployment)

The API has **no authentication of its own** — protection lives in the reverse
proxy in front of it. The stack uses **Caddy** as the container-level reverse
proxy (see `caddy/Caddyfile`); on the SURF deployment Caddy itself sits behind
a host-level nginx that terminates TLS.

Before exposing a server:

- **Never publish internal ports.** Only the reverse proxy (80/443) may listen
  publicly; the frontend (3000), Ollama (11434) and Neo4j (7474/7687) must stay
  on 127.0.0.1 (the shipped quadlets already do this).
- **Gate the app at the proxy** — basic auth for demos, SSO for production. In
  a Caddyfile this looks like:

  ```caddy
  basicauth /* {
      admin $2a$14$...  # bcrypt hash, generate with `caddy hash-password`
  }
  ```

- **Restrict who may burn GPU.** `/api/pipeline/*` is the expensive surface
  (each call occupies the GPU for tens of seconds). Add an IP allowlist and
  rate limit in Caddy:

  ```caddy
  @pipeline path /api/pipeline/*
  handle @pipeline {
      rate_limit {remote_host} 6r/m
      reverse_proxy research-ai-api:8000
  }
  ```

- **Set `PIPELINE_DEBUG=false`** in production: when true, every pipeline call
  streams retrieval internals (system prompt, retrieved documents) to the
  caller.
- **Keep `CORS_ORIGINS` exact** (scheme + host), no wildcards.
- Keep fail2ban on SSH and the env file root-readable only
  (`chmod 600 /etc/research-ai/research-ai-prod.env` — it holds the Neo4j
  password and Pure API key).
