.PHONY: all dev up down nuke labelSELinux watch wapi wui \
        deploy undeploy ci-deploy \
        logs logs-api logs-ui \
        harvest harvest-demo harvest-log fetch-enrichments \
        bronze-stats bronze-export \
        neo4j-backup neo4j-restore \
        tunnel \
        test test-unit test-dev test-deploy test-image \
        benchmark-chat-context

# Deployment target host; empty by default — set per invocation, e.g.
#   make tunnel REMOTE_SERVER=root@researchai.researchai.src.surf-hosted.nl
REMOTE_SERVER    ?=
NEO4J_BACKUP_DIR := /var/backups/research-ai

UNIT_TESTS   := tests/unit/
DEV_TESTS    := tests/integration/ tests/system/test_smoke_dev.py
DEPLOY_TESTS := tests/system/test_smoke_deploy.py


TEST_IMG := research-ai-test:dev
TEST_RUN := podman run --rm -t --network host -v ./api:/work:ro $(TEST_IMG)


all:
	@printf "Usage: make <target>\n\
\n\
dev\n\
  up            build and start the dev pod\n\
  down          stop the dev pod\n\
  tunnel        open SSH tunnel to $(REMOTE_SERVER) (blocking)\n\
  dev           up + tunnel\n\
  watch         tail all dev pod logs\n\
  wapi          tail api logs\n\
  wui           tail frontend logs\n\
  labelSELinux  relabel files for SELinux container access\n\
\n\
data\n\
  harvest            harvest all sources into the bronze raw store\n\
  harvest-demo       demo harvest (RSD + Yoda only)\n\
  fetch-enrichments  fetch ROR/ORCID payloads into bronze (after silver extract)\n\
  neo4j-backup     backup neo4j data to $(NEO4J_BACKUP_DIR)\n\
  neo4j-restore    restore neo4j data from $(NEO4J_BACKUP_DIR)\n\
\n\
prod\n\
  deploy        full production deploy (build, install, start, pull models)\n\
  ci-deploy     partial deploy for CI (api + frontend only)\n\
  undeploy      stop and remove all production services\n\
  logs          tail api + frontend logs\n\
  logs-api      tail api logs\n\
  logs-ui       tail frontend logs\n\
\n\
test\n\
  test          unit tests + dev integration tests\n\
  test-unit     unit tests only (no services needed)\n\
  test-dev      dev smoke + integration tests (requires: make dev)\n\
  test-deploy   prod deployment tests (run on prod server)\n\
  test-image    build test container images\n\
\n\
misc\n\
  nuke          wipe all containers, pods, volumes, and images\n"


# --- dev ---

up:
	podman build -t research-ai-api:dev -f ./api/Containerfile .
	mkdir -p .caddy/data .caddy/config
	set -a; . ./kube/research-ai-dev.env; set +a; \
	envsubst < kube/pod-dev.yaml | podman kube play -

down:
	set -a; . ./kube/research-ai-dev.env; set +a; \
	envsubst < kube/pod-dev.yaml | podman kube down - 2>/dev/null || true

tunnel:
	ssh -N \
	    -L 7687:localhost:7687 \
	    -L 7474:localhost:7474 \
	    -L 18080:localhost:8080 \
	    -L 3030:localhost:3030 \
	    -L 11434:localhost:11434 \
	    $(REMOTE_SERVER)

dev: up tunnel

labelSELinux:
	sudo chcon -R -t container_file_t -l s0 frontend api .
	sudo chcon -t container_file_t -l s0 caddy/Caddyfile.dev

watch:
	podman pod logs -f research-ai-dev

wapi:
	podman logs -f research-ai-dev-api

wui:
	podman logs -f research-ai-dev-frontend


# --- data ---

# `-it` allocates an interactive pseudo-TTY so the harvest's live dashboard
# renders (ANSI cursor-up codes need a TTY) and stdin is connected so the
# user can type "exit" or "quit" to gracefully stop the harvest.
# The harvest's only output is the bronze raw store at $(BRONZE_DIR) inside the
# container; the typed graph is rebuilt offline from bronze by the silver chain
# (see docs/harvest-pipeline.md). REFRESH=1 forces fresh fetches of cached urls.
# NOTE: /work/bronze persists across container *restarts*; to survive a full
# recreate (`make deploy`) enable the bronze Volume mount in
# kube/research-ai-api.container (then `make bronze-export` is optional).
# Layer naming (medallion pattern, see docs/harvest-pipeline.md):
#   bronze = raw API payloads exactly as received (replayable source of truth)
#   silver = parsed + deduplicated intermediate tables (staging parquet)
#   gold   = final node/edge tables + embeddings the app consumes (-> Neo4j)
BRONZE_DIR ?= /work/bronze
harvest:
	sudo podman exec -it -e BRONZE_DIR=$(BRONZE_DIR) \
	    $(if $(REFRESH),-e BRONZE_REFRESH=1,) \
	    research-ai-api python -m app.scripts.harvest_full $(ARGS)

harvest-demo:
	sudo podman exec -it -e BRONZE_DIR=$(BRONZE_DIR) \
	    research-ai-api python -m app.scripts.harvest_full --demo

# Tail the live harvest log (Ctrl-C stops watching; the job keeps running).
harvest-log:
	sudo podman exec research-ai-api tail -f /work/harvest.log

# Fetch ROR + ORCID payloads for every identifier the harvest discovered into
# bronze. Run after `silver.extract` (it reads the staging parquet for id lists);
# see app/scripts/fetch_enrichments.py. ARGS=--dry-run / --skip-orcid / --limit N.
fetch-enrichments:
	sudo podman exec -it -e BRONZE_DIR=$(BRONZE_DIR) \
	    research-ai-api python -m app.scripts.fetch_enrichments $(ARGS)

# Summarise the raw store (counts per source, embeddings, file size).
bronze-stats:
	sudo podman exec -e BRONZE_DIR=$(BRONZE_DIR) \
	    research-ai-api python -m app.scripts.bronze stats

# Copy the raw store out of the container to ./bronze on the host.
bronze-export:
	mkdir -p ./bronze
	sudo podman cp research-ai-api:$(BRONZE_DIR)/. ./bronze/
	@echo "Bronze raw store exported to ./bronze"

neo4j-backup:
	@TS=$$(date +%Y-%m-%d_%H%M); \
	sudo sh -c 'mkdir -p $(NEO4J_BACKUP_DIR) && systemctl stop research-ai-neo4j.service 2>/dev/null || true'; \
	echo "=== Backing up neo4j-data to $(NEO4J_BACKUP_DIR) (timestamp $$TS) ==="; \
	sudo podman run --rm --entrypoint sh \
	    -v neo4j-data:/data:ro \
	    -v $(NEO4J_BACKUP_DIR):/backup \
	    --security-opt label=disable \
	    docker.io/library/neo4j:5 \
	    -c "rm -rf /backup/neo4j-data && cp -a /data /backup/neo4j-data && cp -a /data /backup/neo4j-data-$$TS"
	@sudo systemctl start research-ai-neo4j.service 2>/dev/null || true
	@echo "=== Backup complete ==="
	@sudo du -sh $(NEO4J_BACKUP_DIR)/* 2>/dev/null || true

neo4j-restore:
	@if [ ! -d $(NEO4J_BACKUP_DIR)/neo4j-data ]; then \
	    echo "No backup found at $(NEO4J_BACKUP_DIR)/neo4j-data/"; exit 1; \
	fi
	sudo systemctl stop research-ai-neo4j.service 2>/dev/null || true
	sudo podman run --rm --entrypoint sh \
	    -v neo4j-data:/data \
	    -v $(NEO4J_BACKUP_DIR):/backup:ro \
	    --security-opt label=disable \
	    docker.io/library/neo4j:5 \
	    -c "rm -rf /data/* && cp -a /backup/neo4j-data/. /data/"
	sudo systemctl start research-ai-neo4j.service


# --- prod ---

deploy:
	# Replace CHANGE_ME placeholders with generated secrets so a fresh install
	# never runs with guessable credentials. Only placeholders are touched, so
	# this is a no-op on an already-configured server. NEO4J_AUTH and
	# REMOTE_NEO4J_PASS get the SAME password (the API logs into that DB), and
	# Neo4j only reads NEO4J_AUTH on first start with a fresh volume - if the
	# neo4j-data volume already exists, change the DB password manually first.
	@if grep -q 'CHANGE_ME' kube/research-ai-prod.env; then \
	    NEO4J_PW=$$(openssl rand -hex 16); \
	    sed -i \
	        -e "s|^NEO4J_AUTH=neo4j/CHANGE_ME$$|NEO4J_AUTH=neo4j/$$NEO4J_PW|" \
	        -e "s|^REMOTE_NEO4J_PASS=CHANGE_ME$$|REMOTE_NEO4J_PASS=$$NEO4J_PW|" \
	        -e "s|^JWT_SECRET=CHANGE_ME$$|JWT_SECRET=$$(openssl rand -hex 32)|" \
	        -e "s|^SERVER_AUTH_USER=CHANGE_ME$$|SERVER_AUTH_USER=admin-$$(openssl rand -hex 3)|" \
	        -e "s|^SERVER_AUTH_PASS=CHANGE_ME$$|SERVER_AUTH_PASS=$$(openssl rand -hex 12)|" \
	        kube/research-ai-prod.env; \
	    chmod 600 kube/research-ai-prod.env; \
	    echo "generated random secrets for CHANGE_ME placeholders in kube/research-ai-prod.env"; \
	    if podman volume exists neo4j-data 2>/dev/null; then \
	        echo "WARNING: neo4j-data volume already exists - the generated Neo4j"; \
	        echo "password will NOT match the database. Set it via cypher-shell:"; \
	        echo "  ALTER USER neo4j SET PASSWORD '<REMOTE_NEO4J_PASS value>'"; \
	    fi; \
	fi
	podman build -t research-ai-api:prod -f ./api/Containerfile .
	set -a; . ./kube/research-ai-prod.env; set +a; \
	podman build -t research-ai-frontend:prod --build-arg CADDYFILE=caddy/Caddyfile.prod -f ./frontend/Containerfile .

	# Generate AI container quadlet based on detected GPU
	./scripts/generate-ai-quadlet.sh > kube/research-ai-ai.container
	# Refresh the NVIDIA CDI spec so the GPU resolves inside the container
	# (podman 4.x needs the downgraded spec; required again after driver updates).
	@if command -v nvidia-ctk >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then \
	    bash scripts/generate-cdi-spec.sh; \
	else echo "no NVIDIA GPU/toolkit detected - skipping CDI spec"; fi

	mkdir -p /etc/containers/systemd /etc/research-ai
	install -m 0644 kube/research-ai-net.network         /etc/containers/systemd/
	install -m 0644 kube/research-ai-frontend.container  /etc/containers/systemd/
	install -m 0644 kube/research-ai-api.container       /etc/containers/systemd/
	install -m 0644 kube/research-ai-neo4j.container     /etc/containers/systemd/
	install -m 0644 kube/research-ai-neo4j-staging.container /etc/containers/systemd/
	install -m 0644 kube/research-ai-ai.container        /etc/containers/systemd/
	# 0600: this file holds the Neo4j password and Pure API key
	install -m 0600 kube/research-ai-prod.env            /etc/research-ai/

	# Append [Install] so containers auto-start on boot
	# The staging quadlet needs its env file to exist (created/filled by
	# scripts/import_neo4j_staging.sh; empty placeholder until the first import).
	@[ -f /etc/research-ai/neo4j-staging.env ] || install -m 0600 /dev/null /etc/research-ai/neo4j-staging.env
	@for q in research-ai-frontend research-ai-api research-ai-neo4j research-ai-neo4j-staging research-ai-ai; do \
	    printf '\n[Install]\nWantedBy=multi-user.target\n' \
	        | tee -a /etc/containers/systemd/$$q.container >/dev/null; \
	done

	podman network create research-ai-net --subnet=10.89.0.0/24 --gateway=10.89.0.1 2>/dev/null || true
	podman volume create caddy-data   2>/dev/null || true
	podman volume create caddy-config 2>/dev/null || true
	podman volume create neo4j-data   2>/dev/null || true
	podman volume create ai-data      2>/dev/null || true

	systemctl daemon-reload
	systemctl restart --now research-ai-neo4j.service
	systemctl restart --now research-ai-neo4j-staging.service
	systemctl restart --now research-ai-ai.service
	systemctl restart --now research-ai-api.service
	systemctl restart --now research-ai-frontend.service

	# Wait for Ollama to come up, then pull the embed and chat models listed in the env file
	@set -a; . ./kube/research-ai-prod.env; set +a; \
	for i in 1 2 3 4 5; do curl -sf http://127.0.0.1:11434/api/tags >/dev/null && break || sleep 5; done; \
	for model in $$EMBED_MODEL $$CHAT_MODEL; do \
	    echo "  pulling $$model..."; \
	    curl -sf http://127.0.0.1:11434/api/pull -d "{\"name\":\"$$model\"}" | tail -1; \
	done

	# Restore Neo4j backup if available, otherwise tell the user to harvest
	@if [ -d $(NEO4J_BACKUP_DIR)/neo4j-data ]; then \
	    echo ""; \
	    echo "=== Found Neo4j backup at $(NEO4J_BACKUP_DIR), restoring... ==="; \
	    systemctl stop research-ai-neo4j.service 2>/dev/null || true; \
	    podman run --rm --entrypoint sh \
	        -v neo4j-data:/data \
	        -v $(NEO4J_BACKUP_DIR):/backup:ro \
	        --security-opt label=disable \
	        docker.io/library/neo4j:5 \
	        -c "rm -rf /data/* && cp -a /backup/neo4j-data/. /data/" && \
	    systemctl start research-ai-neo4j.service && \
	    echo "=== Neo4j data restored. ==="; \
	else \
	    echo ""; \
	    echo "=== No Neo4j backup found at $(NEO4J_BACKUP_DIR). ==="; \
	    echo "Load a graph dump built by the silver chain (see docs/install-new-server.md)."; \
	    echo ""; \
	fi

ci-deploy:
	podman build -t research-ai-api:prod -f ./api/Containerfile .
	set -a; . ./kube/research-ai-prod.env; set +a; \
	podman build -t research-ai-frontend:prod --build-arg CADDYFILE=caddy/Caddyfile.prod -f ./frontend/Containerfile .
	sudo install -m 0644 kube/research-ai-frontend.container /etc/containers/systemd/
	sudo install -m 0644 kube/research-ai-api.container      /etc/containers/systemd/
	sudo systemctl daemon-reload
	sudo systemctl restart research-ai-api.service
	sudo systemctl restart research-ai-frontend.service

undeploy:
	-systemctl stop research-ai-frontend.service 2>/dev/null || true
	-systemctl stop research-ai-api.service 2>/dev/null || true
	-systemctl stop research-ai-neo4j.service 2>/dev/null || true
	-systemctl stop research-ai-ai.service 2>/dev/null || true
	-systemctl stop research-ai-net-network.service 2>/dev/null || true
	rm -f /etc/research-ai/research-ai-prod.env
	rm -f /etc/containers/systemd/research-ai-net.network
	rm -f /etc/containers/systemd/research-ai-frontend.container
	rm -f /etc/containers/systemd/research-ai-api.container
	rm -f /etc/containers/systemd/research-ai-neo4j.container
	rm -f /etc/containers/systemd/research-ai-ai.container
	systemctl daemon-reload

logs:
	journalctl -f \
	    -u research-ai-api.service \
	    -u research-ai-frontend.service

logs-api:
	journalctl -u research-ai-api.service -f

logs-ui:
	journalctl -u research-ai-frontend.service -f


# --- test ---

test-image:
	podman build -t research-ai-api:dev -f ./api/Containerfile . -q
	podman build -t $(TEST_IMG) -f ./api/Containerfile.test . -q

test-unit: test-image
	$(TEST_RUN) python -m pytest $(UNIT_TESTS) -v --tb=short

test-dev: test-image
	$(TEST_RUN) python -m pytest $(DEV_TESTS) -v --tb=long

test-deploy: test-image
	set -a; . ./kube/research-ai-prod.env; set +a; \
	podman run --rm -t --network host -v ./api:/work:ro \
	    -e CADDY_HOSTNAME=$$CADDY_HOSTNAME -e VERIFY_SSL=false \
	    -e REMOTE_NEO4J_USER=$$REMOTE_NEO4J_USER -e REMOTE_NEO4J_PASS=$$REMOTE_NEO4J_PASS \
	    $(TEST_IMG) python -m pytest $(DEPLOY_TESTS) -v --tb=short

test: test-unit
	@echo ""
	@echo "=== Unit tests passed. Running dev integration tests... ==="
	@echo "(tests will skip automatically if the dev pod is not running)"
	@echo ""
	$(TEST_RUN) python -m pytest $(DEV_TESTS) -v --tb=long


# Benchmark Ollama chat latency/VRAM at 8K/16K/32K context (run on prod A10 host).
benchmark-chat-context: test-image
	podman run --rm -t --network host \
	    -e AI_SERVICE_URL=$${AI_SERVICE_URL:-http://host.containers.internal:11434} \
	    -e CHAT_MODEL=$${CHAT_MODEL:-command-r:7b} \
	    -v ./api:/work:ro research-ai-test:dev \
	    python -m scripts.benchmark_chat_context


# --- misc ---

nuke:
	-podman ps -aq | xargs -r podman rm -f
	-podman pod ps -q | xargs -r podman pod rm -f
	-podman volume ls -q | xargs -r podman volume rm -f
	-podman images -aq | xargs -r podman rmi -f
	podman system prune -a -f --volumes
