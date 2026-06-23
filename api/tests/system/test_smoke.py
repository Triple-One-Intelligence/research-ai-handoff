# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import os
import socket

import httpx
import pytest

BASE = "http://localhost:3000"
# Person-root ``value`` for ``test_connections_entity``; must exist in Neo4j for a strict 200.
SMOKE_CONNECTIONS_ENTITY_ID = os.environ.get("SMOKE_CONNECTIONS_ENTITY_ID", "test-1")
TIMEOUT = 10.0
client = httpx.Client(verify=False, timeout=TIMEOUT, follow_redirects=True)

pytestmark = pytest.mark.smoke


def _neo4j_url() -> str:
    # Unit tests seed REMOTE_NEO4J_URL with this placeholder for import-time settings.
    # Smoke tests should still target the local SSH tunnel unless a real URL is provided.
    url = os.environ.get("REMOTE_NEO4J_URL", "")
    return "bolt://localhost:7687" if url in ("", "bolt://test") else url


def _port_open(port: int) -> bool:
    for host in ("localhost", "127.0.0.1", "::1"):
        try:
            with socket.create_connection((host, port), timeout=2.0):
                return True
        except (ConnectionRefusedError, TimeoutError, OSError):
            continue
    return False


class TestPorts:
    def test_caddy(self):
        if not _port_open(3000):
            pytest.fail("Port 3000 (Caddy) not open — is the app running?")

    def test_neo4j_bolt(self):
        if not _port_open(7687):
            pytest.skip("Port 7687 (Neo4j Bolt) not open — SSH tunnel running?")

    def test_ollama(self):
        if not _port_open(11434):
            pytest.skip("Port 11434 (Ollama) not open — SSH tunnel running?")


class TestApp:
    def test_frontend_serves_html(self):
        resp = client.get(f"{BASE}/")
        assert resp.status_code == 200, f"Frontend returned {resp.status_code}"
        assert "text/html" in resp.headers.get("content-type", "")

    def test_api_health(self):
        resp = client.get(f"{BASE}/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["service"] == "Research-AI API"

    # Verifies the full frontend → Caddy → API → Neo4j path.
    def test_autocomplete(self):
        resp = client.get(f"{BASE}/api/autocomplete", params={"query": "utrecht", "limit": 5})
        assert resp.status_code in (200, 503), f"Unexpected {resp.status_code}: {resp.text[:200]}"
        if resp.status_code == 200:
            data = resp.json()
            assert "suggestions" in data
            assert isinstance(data["suggestions"], list)

    def test_connections_entity(self):
        resp = client.get(
            f"{BASE}/api/connections/entity",
            params={
                "entity_id": SMOKE_CONNECTIONS_ENTITY_ID,
                "entity_type": "person",
            },
        )
        if resp.status_code == 500:
            pytest.skip(
                "Connections returned 500 (Neo4j query failed). "
                "Check API logs. Set SMOKE_CONNECTIONS_ENTITY_ID to a valid person-root "
                f"if {SMOKE_CONNECTIONS_ENTITY_ID!r} is wrong for this graph. "
                f"Response: {resp.text[:300]}"
            )
        assert resp.status_code == 200, f"Unexpected {resp.status_code}: {resp.text[:200]}"
        data = resp.json()
        assert data["entity_id"] == SMOKE_CONNECTIONS_ENTITY_ID
        assert data["entity_type"] == "person"
        assert "collaborators" in data
        assert "publications" in data


class TestOllama:
    def test_responds(self):
        if not _port_open(11434):
            pytest.skip("SSH tunnel not active")
        resp = httpx.get("http://127.0.0.1:11434/api/tags", timeout=TIMEOUT)
        assert resp.status_code == 200
        assert "models" in resp.json()


class TestNeo4j:
    def test_bolt_reachable(self):
        if not _port_open(7687):
            pytest.skip("SSH tunnel not active")

        from neo4j import GraphDatabase

        driver = GraphDatabase.driver(
            _neo4j_url(),
            auth=(os.environ.get("REMOTE_NEO4J_USER", "neo4j"), os.environ.get("REMOTE_NEO4J_PASS", "")),
        )
        try:
            driver.verify_connectivity()
        except Exception as e:
            if "authentication" not in str(e).lower():
                pytest.fail(f"Neo4j not responding to Bolt: {e}")
        finally:
            driver.close()
