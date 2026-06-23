#!/usr/bin/env bash
# Import the silver gold CSVs into a FRESH staging Neo4j (prod untouched).
# Usage: sudo bash scripts/import_neo4j_staging.sh
set -euo pipefail

CSV="${SILVER_CSV:-/var/lib/research-ai/silver/neo4j_csv}"
VOL=neo4j-staging-data
NAME=research-ai-neo4j-staging
IMAGE=docker.io/library/neo4j:5

# Credential for the staging container — never hardcoded here, this file is in
# version control. Defaults to the server's NEO4J_AUTH so staging is a drop-in
# swap target for the API; override with NEO4J_STAGING_AUTH="neo4j/<password>".
ENV_FILE=/etc/research-ai/research-ai-prod.env
AUTH="${NEO4J_STAGING_AUTH:-$([ -r "$ENV_FILE" ] && grep -oP '^NEO4J_AUTH=\K.*' "$ENV_FILE" || true)}"
if [ -z "$AUTH" ]; then
  echo "error: set NEO4J_STAGING_AUTH=neo4j/<password> (or provide NEO4J_AUTH in $ENV_FILE)" >&2
  exit 1
fi

# The container is systemd-managed (kube/research-ai-neo4j-staging.container);
# stop the unit before destroying the volume, fall back to raw podman if the
# quadlet isn't installed.
systemctl stop "$NAME.service" 2>/dev/null || true
podman rm -f "$NAME" 2>/dev/null || true
podman volume rm -f "$VOL" 2>/dev/null || true
podman volume create "$VOL" >/dev/null

echo "== neo4j-admin database import full =="
podman run --rm -v "$VOL":/data -v "$CSV":/import:ro,z "$IMAGE" \
  neo4j-admin database import full neo4j --overwrite-destination \
  --nodes=/import/person.csv \
  --nodes=/import/output.csv \
  --nodes=/import/org.csv \
  --nodes=/import/topic.csv \
  --relationships=AUTHORED=/import/authored.csv \
  --relationships=AFFILIATED_WITH=/import/affiliated.csv \
  --relationships=PART_OF=/import/part_of.csv \
  --relationships=HAS_TOPIC=/import/has_topic.csv \
  --relationships=SUBFIELD_OF=/import/subfield_of.csv \
  --relationships=CO_AUTHORED=/import/co_authored.csv

echo "== starting $NAME on bolt 7688 / http 7475 =="
# NEO4J_AUTH is only read on first start with a fresh volume (which this is);
# the quadlet's env file is the single place the staging credential lives.
install -m 0600 /dev/null /etc/research-ai/neo4j-staging.env
echo "NEO4J_AUTH=$AUTH" > /etc/research-ai/neo4j-staging.env
if systemctl start "$NAME.service" 2>/dev/null; then
  echo "(via systemd unit $NAME.service)"
else
  echo "(quadlet not installed - falling back to podman run)"
  podman run -d --name "$NAME" --network research-ai-net \
    -p 127.0.0.1:7688:7687 -p 127.0.0.1:7475:7474 \
    -e NEO4J_AUTH="$AUTH" \
    -e NEO4J_server_memory_heap_max__size=4G \
    -e NEO4J_server_memory_pagecache_size=4G \
    -v "$VOL":/data "$IMAGE" >/dev/null
fi

echo -n "waiting for bolt"
for i in $(seq 1 60); do
  if podman exec "$NAME" cypher-shell -u neo4j -p "${AUTH#*/}" "RETURN 1" >/dev/null 2>&1; then
    echo " up"; break
  fi
  echo -n "."; sleep 2
done

echo "== constraints + indexes =="
podman exec -i "$NAME" cypher-shell -u neo4j -p "${AUTH#*/}" <<'CYPHER'
CREATE CONSTRAINT person_id IF NOT EXISTS FOR (p:Person) REQUIRE p.id IS UNIQUE;
CREATE CONSTRAINT output_id IF NOT EXISTS FOR (o:ResearchOutput) REQUIRE o.id IS UNIQUE;
CREATE CONSTRAINT org_id IF NOT EXISTS FOR (o:Organization) REQUIRE o.id IS UNIQUE;
CREATE CONSTRAINT topic_id IF NOT EXISTS FOR (t:Topic) REQUIRE t.id IS UNIQUE;
CREATE INDEX person_orcid IF NOT EXISTS FOR (p:Person) ON (p.orcid);
CREATE INDEX output_doi IF NOT EXISTS FOR (o:ResearchOutput) ON (o.doi);
CREATE INDEX output_year IF NOT EXISTS FOR (o:ResearchOutput) ON (o.year);
CREATE INDEX output_type IF NOT EXISTS FOR (o:ResearchOutput) ON (o.type);
CREATE INDEX org_ror IF NOT EXISTS FOR (o:Organization) ON (o.ror);
CREATE FULLTEXT INDEX person_name IF NOT EXISTS FOR (p:Person) ON EACH [p.name, p.oa_display_name, p.search_ascii];
CREATE FULLTEXT INDEX org_name IF NOT EXISTS FOR (o:Organization) ON EACH [o.name, o.search_ascii];
CREATE FULLTEXT INDEX output_text IF NOT EXISTS FOR (o:ResearchOutput) ON EACH [o.title, o.abstract];
CREATE VECTOR INDEX output_embedding IF NOT EXISTS FOR (o:ResearchOutput) ON (o.embedding)
OPTIONS {indexConfig: {`vector.dimensions`: 1024, `vector.similarity_function`: 'cosine'}};
CYPHER

echo "== smoke counts =="
podman exec "$NAME" cypher-shell -u neo4j -p "${AUTH#*/}" --format plain \
  "MATCH (n) RETURN labels(n)[0] AS label, count(*) ORDER BY count(*) DESC LIMIT 6;
   MATCH ()-[r]->() RETURN type(r), count(*) ORDER BY count(*) DESC;"
echo "staging Neo4j ready: bolt://localhost:7688  http://localhost:7475"
