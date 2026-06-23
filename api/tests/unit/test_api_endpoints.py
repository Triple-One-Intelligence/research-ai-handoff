# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.autocomplete import AutocompleteService


@pytest.fixture
def app():
    with patch("app.repositories.driver.startup"):
        with patch("app.repositories.driver.shutdown"):
            from app.main import app as fastapi_app
            from app.repositories.driver import get_driver

            fastapi_app.dependency_overrides[get_driver] = lambda: MagicMock()
            yield fastapi_app
            fastapi_app.dependency_overrides.clear()


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient

    with TestClient(app) as c:
        yield c


@contextmanager
def _mock_autocomplete(app, **method_returns):
    mock = MagicMock()
    for method, val in method_returns.items():
        getattr(mock, method).return_value = val
    app.dependency_overrides[AutocompleteService] = lambda: mock
    try:
        yield mock
    finally:
        app.dependency_overrides.pop(AutocompleteService, None)


class TestHealthEndpoint:
    def test_health_returns_ok(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == "Research-AI API"
        assert "time" in data

    # In unit tests no real Neo4j or AI service is running — should report degraded.
    def test_ready_degraded_when_deps_unavailable(self, client):
        response = client.get("/ready")
        assert response.status_code == 503
        data = response.json()
        assert data["status"] == "degraded"
        assert data["service"] == "Research-AI API"
        assert "dependencies" in data
        assert "neo4j" in data["dependencies"]
        assert "ai_service" in data["dependencies"]

    # When both dependencies respond, /ready should return 200.
    def test_ready_ok_when_deps_healthy(self, client, app):
        from app.repositories import driver as driver_module

        mock_driver = MagicMock()
        mock_driver.verify_connectivity.return_value = None

        mock_response = AsyncMock()
        mock_response.raise_for_status = MagicMock()
        mock_http_client = AsyncMock()
        mock_http_client.get.return_value = mock_response

        # app.state.http_client is set during lifespan (before the test body runs),
        # so we overwrite it here rather than patching the AsyncClient constructor.
        app.state.http_client = mock_http_client

        with patch.object(driver_module, "get_driver", return_value=mock_driver):
            response = client.get("/ready")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["dependencies"]["neo4j"] == "ok"
        assert data["dependencies"]["ai_service"] == "ok"


class TestAutocompleteEndpoint:
    def test_autocomplete_success(self, client, app):
        from app.schemas.entities import AutocompleteSuggestion, Suggestions

        with _mock_autocomplete(
            app,
            get_suggestions=Suggestions(
                suggestions=[AutocompleteSuggestion(id="p1", type="person", name="John Doe")],
            ),
        ):
            response = client.get("/autocomplete", params={"query": "john"})
        assert response.status_code == 200
        data = response.json()
        assert len(data["suggestions"]) == 1
        assert data["suggestions"][0]["name"] == "John Doe"
        assert data["suggestions"][0]["type"] == "person"

    def test_autocomplete_with_limit(self, client, app):
        from app.schemas.entities import Suggestions

        with _mock_autocomplete(app, get_suggestions=Suggestions(suggestions=[])) as mock:
            response = client.get("/autocomplete", params={"query": "test", "limit": 5})
        assert response.status_code == 200
        mock.get_suggestions.assert_called_once_with("test", 5)

    def test_autocomplete_preserves_service_suggestion_order(self, client, app):
        from app.schemas.entities import AutocompleteSuggestion, Suggestions

        with _mock_autocomplete(
            app,
            get_suggestions=Suggestions(
                suggestions=[
                    AutocompleteSuggestion(id="o1", type="organization", name="Alpha Org"),
                    AutocompleteSuggestion(id="p1", type="person", name="Alpha Person"),
                ]
            ),
        ):
            response = client.get("/autocomplete", params={"query": "alpha"})

        assert response.status_code == 200
        data = response.json()
        assert [(s["id"], s["type"]) for s in data["suggestions"]] == [
            ("o1", "organization"),
            ("p1", "person"),
        ]

    def test_autocomplete_missing_query(self, client):
        response = client.get("/autocomplete")
        assert response.status_code == 422

    def test_autocomplete_limit_too_high(self, client):
        response = client.get("/autocomplete", params={"query": "test", "limit": 200})
        assert response.status_code == 422

    def test_autocomplete_limit_too_low(self, client):
        response = client.get("/autocomplete", params={"query": "test", "limit": 0})
        assert response.status_code == 422

    def test_autocomplete_db_error_returns_503(self, client, app):
        from neo4j.exceptions import ServiceUnavailable

        with _mock_autocomplete(app) as mock:
            mock.get_suggestions.side_effect = ServiceUnavailable("db down")
            response = client.get("/autocomplete", params={"query": "test"})
        assert response.status_code == 503

    def test_autocomplete_runtime_error_returns_503(self, client, app):
        with _mock_autocomplete(app) as mock:
            mock.get_suggestions.side_effect = RuntimeError("not initialized")
            response = client.get("/autocomplete", params={"query": "test"})
        assert response.status_code == 503

    def test_autocomplete_invalid_query_returns_400(self, client, app):
        from app.exceptions import InvalidQueryError

        with _mock_autocomplete(app) as mock:
            mock.get_suggestions.side_effect = InvalidQueryError("at least 2 characters")
            response = client.get("/autocomplete", params={"query": "test"})
        assert response.status_code == 400

    def test_autocomplete_error_returns_500(self, client, app):
        from app.exceptions import AutocompleteError

        with _mock_autocomplete(app) as mock:
            mock.get_suggestions.side_effect = AutocompleteError("something failed")
            response = client.get("/autocomplete", params={"query": "test"})
        assert response.status_code == 500

    def test_autocomplete_unexpected_exception_returns_500(self, client, app):
        with _mock_autocomplete(app) as mock:
            mock.get_suggestions.side_effect = TypeError("something unexpected")
            response = client.get("/autocomplete", params={"query": "test"})
        assert response.status_code == 500


# Builds a mock session whose run() dispatches to canned results keyed by Cypher
# substring. Routes that issue multiple queries per request need this — the
# ConnectionsService overrides used elsewhere in this file bypass the DB layer
# entirely, but /entity/info uses SessionDep directly with two consecutive queries.
def _mock_session_with_queries(query_results: dict[str, list[dict]]):
    mock_session = MagicMock()

    def run(query, **_kwargs):
        result = MagicMock()
        for fragment, rows in query_results.items():
            if fragment in query:
                result.data.return_value = rows
                return result
        result.data.return_value = []
        return result

    mock_session.run.side_effect = run
    return mock_session


class TestEntityInfoEndpoint:
    def _request(self, client, app, label_rows, info_rows, entity_id="p1", entity_type="person"):
        # Override get_session because SessionDep resolves to it. Overriding get_driver
        # alone (as the module-level `app` fixture does) does not intercept the session
        # path — get_session() calls get_driver() as a plain function, not via Depends.
        from app.repositories.driver import get_session

        session = _mock_session_with_queries(
            {"AS rawName": label_rows, "AS departments": info_rows}
        )
        app.dependency_overrides[get_session] = lambda: session
        try:
            return client.get(
                "/entity/info",
                params={"entity_id": entity_id, "entity_type": entity_type},
            )
        finally:
            app.dependency_overrides.pop(get_session, None)

    def test_returns_uu_person_with_department(self, client, app):
        response = self._request(
            client,
            app,
            label_rows=[{"rawName": "Doe, J."}],
            info_rows=[
                {
                    "departments": ["Dep Filosofie en Religiewetenschap (F&R)"],
                    "is_uu": True,
                    "orcids": ["0000-0001-2345-6789"],
                    "openalex_ids": ["A123"],
                }
            ],
        )
        assert response.status_code == 200
        data = response.json()
        assert data["author_id"] == "p1"
        assert data["name"] == "Doe, J."
        assert data["departments"] == ["Dep Filosofie en Religiewetenschap (F&R)"]
        assert "faculty" not in data
        assert data["organization"] is None
        assert data["orcid"] == "0000-0001-2345-6789"
        assert data["openalex_id"] == "A123"

    def test_returns_multiple_departments_sorted(self, client, app):
        response = self._request(
            client,
            app,
            label_rows=[{"rawName": "Doe, J."}],
            info_rows=[
                {
                    "departments": ["Dep Earth Simulation Lab", "Dep Aardwetenschappen"],
                    "is_uu": True,
                    "orcids": [],
                    "openalex_ids": [],
                }
            ],
        )
        assert response.status_code == 200
        data = response.json()
        assert data["departments"] == ["Dep Aardwetenschappen", "Dep Earth Simulation Lab"]
        assert data["organization"] is None
        assert data["orcid"] is None

    def test_non_uu_person_without_openalex_has_no_organization(self, client, app):
        response = self._request(
            client,
            app,
            label_rows=[{"rawName": "Smith, A."}],
            info_rows=[
                {
                    "departments": [],
                    "is_uu": False,
                    "orcids": ["0000-0002-9802-2683"],
                    "openalex_ids": [],
                }
            ],
        )
        assert response.status_code == 200
        data = response.json()
        assert data["departments"] == []
        assert "faculty" not in data
        assert data["organization"] is None

    def test_404_when_person_not_found(self, client, app):
        response = self._request(client, app, label_rows=[], info_rows=[])
        assert response.status_code == 404

    def test_422_for_organization_entity_type(self, client, app):
        response = self._request(
            client,
            app,
            label_rows=[{"rawName": "ignored"}],
            info_rows=[],
            entity_type="organization",
        )
        assert response.status_code == 422

    def test_500_on_unexpected_db_error(self, client, app):
        from app.repositories.driver import get_session

        mock_session = MagicMock()
        mock_session.run.side_effect = RuntimeError("db down")
        app.dependency_overrides[get_session] = lambda: mock_session
        try:
            response = client.get(
                "/entity/info", params={"entity_id": "p1", "entity_type": "person"}
            )
        finally:
            app.dependency_overrides.pop(get_session, None)
        assert response.status_code == 500
