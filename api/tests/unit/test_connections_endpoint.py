# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.exceptions import ConnectionsError, InvalidCursorError, InvalidEntityTypeError, InvalidSortError, PublicationsError
from app.repositories.publications import PublicationsRepository
from app.schemas.entities import Member, Organization, Person, Publication
from app.services.connections import ConnectionsService
from app.utils.pagination import decode_cursor, encode_cursor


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
    with TestClient(app) as c:
        yield c


# Override ConnectionsService DI with a mock, then restore.
#
# get_connections is async on the real service (parallel sub-fetches via asyncio.to_thread),
# so the mock must be an AsyncMock or the router's `await` blows up with "dict can't be awaited".
# Other methods stay sync MagicMock.
@contextmanager
def _mock_publications_repo(app, **method_returns):
    mock = MagicMock()
    for method, val in method_returns.items():
        getattr(mock, method).return_value = val
    app.dependency_overrides[PublicationsRepository] = lambda: mock
    try:
        yield mock
    finally:
        app.dependency_overrides.pop(PublicationsRepository, None)


@contextmanager
def _mock_service(app, **method_returns):
    mock = MagicMock()
    mock.get_connections = AsyncMock()
    mock.get_counts = AsyncMock()
    for method, val in method_returns.items():
        getattr(mock, method).return_value = val
    app.dependency_overrides[ConnectionsService] = lambda: mock
    try:
        yield mock
    finally:
        app.dependency_overrides.pop(ConnectionsService, None)


class TestCountsEndpoint:
    def test_returns_section_counts(self, client, app):
        with _mock_service(app) as mock:
            mock.get_counts.return_value = {
                "collaborators": {"count": 47, "capped": False},
                "publications": {"count": 500, "capped": True},
                "organizations": {"count": 3, "capped": False},
                "members": {"count": 0, "capped": False},
            }
            resp = client.get(
                "/connections/counts",
                params={"entity_id": "p1", "entity_type": "person"},
            )
        assert resp.status_code == 200
        body = resp.json()
        assert body["collaborators"] == {"count": 47, "capped": False}
        assert body["publications"] == {"count": 500, "capped": True}
        assert body["organizations"] == {"count": 3, "capped": False}
        assert body["members"] == {"count": 0, "capped": False}

    def test_forwards_year_filter_to_service(self, client, app):
        with _mock_service(app) as mock:
            mock.get_counts.return_value = {
                "collaborators": {"count": 0, "capped": False},
                "publications": {"count": 12, "capped": False},
                "organizations": {"count": 0, "capped": False},
                "members": {"count": 0, "capped": False},
            }
            client.get(
                "/connections/counts",
                params={
                    "entity_id": "p1",
                    "entity_type": "person",
                    "publication_year_from": 2020,
                    "publication_year_to": 2024,
                },
            )
        mock.get_counts.assert_awaited_once_with(
            entity_id="p1",
            entity_type="person",
            publication_year_from=2020,
            publication_year_to=2024,
            people_name_filter=None,
            publications_title_filter=None,
            organizations_name_filter=None,
        )

    def test_forwards_count_filters_to_service(self, client, app):
        with _mock_service(app) as mock:
            mock.get_counts.return_value = {
                "collaborators": {"count": 2, "capped": False},
                "publications": {"count": 1, "capped": False},
                "organizations": {"count": 3, "capped": False},
                "members": {"count": 0, "capped": False},
            }
            client.get(
                "/connections/counts",
                params={
                    "entity_id": "p1",
                    "entity_type": "person",
                    "people_name_filter": "ada",
                    "publications_title_filter": "graph",
                    "organizations_name_filter": "uu",
                },
            )
        mock.get_counts.assert_awaited_once_with(
            entity_id="p1",
            entity_type="person",
            publication_year_from=None,
            publication_year_to=None,
            people_name_filter="ada",
            publications_title_filter="graph",
            organizations_name_filter="uu",
        )

    def test_invalid_year_bounds_returns_400(self, client):
        resp = client.get(
            "/connections/counts",
            params={
                "entity_id": "p1",
                "entity_type": "person",
                "publication_year_from": 2025,
                "publication_year_to": 2020,
            },
        )
        assert resp.status_code == 400


class TestConnectionsEndpoint:
    def test_entity_publication_year_bounds_invalid_returns_400(self, client):
        resp = client.get(
            "/connections/entity",
            params={
                "entity_id": "p1",
                "entity_type": "person",
                "publication_year_from": 2025,
                "publication_year_to": 2020,
            },
        )
        assert resp.status_code == 400
        assert resp.json()["detail"] == "publication_year_from must be less than or equal to publication_year_to"

    def test_publications_publication_year_bounds_invalid_returns_400(self, client):
        resp = client.get(
            "/connections/publications",
            params={
                "entity_id": "p1",
                "entity_type": "person",
                "publication_year_from": 2025,
                "publication_year_to": 2020,
            },
        )
        assert resp.status_code == 400
        assert resp.json()["detail"] == "publication_year_from must be less than or equal to publication_year_to"

    def test_collaborators_invalid_sort_returns_422(self, client):
        resp = client.get(
            "/connections/collaborators",
            params={
                "entity_id": "p1",
                "entity_type": "person",
                "sort": "not_a_valid_sort",
            },
        )
        assert resp.status_code == 422

    def test_entity_invalid_sort_publications_returns_422(self, client):
        resp = client.get(
            "/connections/entity",
            params={
                "entity_id": "p1",
                "entity_type": "person",
                "sort_publications": "not_a_valid_sort",
            },
        )
        assert resp.status_code == 422

    def test_person_entity(self, client, app):
        with _mock_service(
            app,
            get_connections={
                "collaborators": [],
                "publications": [],
                "organizations": [],
                "members": [],
                "publications_cursor": None,
            },
        ):
            resp = client.get(
                "/connections/entity",
                params={
                    "entity_id": "person-1",
                    "entity_type": "person",
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["entity_id"] == "person-1"
        assert data["entity_type"] == "person"

    def test_organization_entity(self, client, app):
        with _mock_service(
            app,
            get_connections={
                "collaborators": [],
                "publications": [],
                "organizations": [],
                "members": [],
                "publications_cursor": None,
            },
        ):
            resp = client.get(
                "/connections/entity",
                params={
                    "entity_id": "org-1",
                    "entity_type": "organization",
                },
            )
        assert resp.status_code == 200
        assert resp.json()["entity_type"] == "organization"

    @pytest.mark.parametrize(
        "endpoint",
        [
            "/connections/entity",
            "/connections/collaborators",
            "/connections/publications",
            "/connections/organizations",
            "/connections/members",
        ],
    )
    def test_invalid_entity_type_returns_422(self, client, endpoint):
        resp = client.get(endpoint, params={"entity_id": "x", "entity_type": "robot"})
        assert resp.status_code == 422

    def test_connections_error_returns_500(self, client, app):
        with _mock_service(app) as mock:
            mock.get_connections.side_effect = ConnectionsError("db error")
            resp = client.get(
                "/connections/entity",
                params={
                    "entity_id": "x",
                    "entity_type": "person",
                },
            )
        assert resp.status_code == 500
        assert resp.json()["detail"] == "Connections query failed."

    def test_invalid_cursor_returns_400(self, client, app):
        with _mock_service(app) as mock:
            mock.get_connections.side_effect = InvalidCursorError("bad cursor")
            resp = client.get(
                "/connections/entity",
                params={
                    "entity_id": "x",
                    "entity_type": "person",
                },
            )
        assert resp.status_code == 400
        assert "bad cursor" in resp.json()["detail"]

    def test_http_exception_passthrough(self, client, app):
        with _mock_service(app) as mock:
            mock.get_connections.side_effect = HTTPException(status_code=409, detail="conflict")
            resp = client.get(
                "/connections/entity",
                params={
                    "entity_id": "x",
                    "entity_type": "person",
                },
            )
        assert resp.status_code == 409
        assert resp.json()["detail"] == "conflict"

    def test_unexpected_exception_returns_500(self, client, app):
        with _mock_service(app) as mock:
            mock.get_connections.side_effect = RuntimeError("boom")
            resp = client.get(
                "/connections/entity",
                params={
                    "entity_id": "x",
                    "entity_type": "person",
                },
            )
        assert resp.status_code == 500
        assert resp.json()["detail"] == "Connections query failed."

    def test_missing_entity_id(self, client):
        resp = client.get("/connections/entity", params={"entity_type": "person"})
        assert resp.status_code == 422

    def test_missing_entity_type(self, client):
        resp = client.get("/connections/entity", params={"entity_id": "p1"})
        assert resp.status_code == 422

    def test_limit_params_passed_through(self, client, app):
        with _mock_service(
            app,
            get_connections={
                "collaborators": [],
                "publications": [],
                "organizations": [],
                "members": [],
                "publications_cursor": None,
            },
        ) as mock:
            client.get(
                "/connections/entity",
                params={
                    "entity_id": "p1",
                    "entity_type": "person",
                    "max_publications": 10,
                    "max_collaborators": 20,
                    "max_organizations": 30,
                    "max_members": 40,
                    "publication_year_from": 2010,
                    "publication_year_to": 2020,
                },
            )
        call_kwargs = mock.get_connections.call_args.kwargs
        assert call_kwargs["max_publications"] == 11
        assert call_kwargs["max_collaborators"] == 21
        assert call_kwargs["max_organizations"] == 31
        assert call_kwargs["max_members"] == 41
        assert call_kwargs["publication_year_from"] == 2010
        assert call_kwargs["publication_year_to"] == 2020

    def test_entity_endpoint_forwards_all_sort_params(self, client, app):
        with _mock_service(
            app,
            get_connections={
                "collaborators": [],
                "publications": [],
                "organizations": [],
                "members": [],
                "publications_cursor": None,
            },
        ) as mock:
            client.get(
                "/connections/entity",
                params={
                    "entity_id": "p1",
                    "entity_type": "person",
                    "sort_collaborators": "name_desc",
                    "sort_publications": "title_desc",
                    "sort_organizations": "name_desc",
                    "sort_members": "name_desc",
                },
            )
        call_kwargs = mock.get_connections.call_args.kwargs
        assert call_kwargs["collaborators_sort"] == "name_desc"
        assert call_kwargs["publications_sort"] == "title_desc"
        assert call_kwargs["organizations_sort"] == "name_desc"
        assert call_kwargs["members_sort"] == "name_desc"

    def test_limit_validation_too_high(self, client):
        resp = client.get(
            "/connections/entity",
            params={
                "entity_id": "p1",
                "entity_type": "person",
                "max_publications": 999,
            },
        )
        assert resp.status_code == 422

    def test_limit_validation_too_low(self, client):
        resp = client.get(
            "/connections/entity",
            params={
                "entity_id": "p1",
                "entity_type": "person",
                "max_publications": 0,
            },
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize(
        "param_name",
        [
            "max_collaborators",
            "max_organizations",
            "max_members",
        ],
    )
    def test_entity_limit_validation_too_high_for_other_limits(self, client, param_name):
        resp = client.get(
            "/connections/entity",
            params={
                "entity_id": "p1",
                "entity_type": "person",
                param_name: 999,
            },
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize(
        "param_name",
        [
            "max_collaborators",
            "max_organizations",
            "max_members",
        ],
    )
    def test_entity_limit_validation_too_low_for_other_limits(self, client, param_name):
        resp = client.get(
            "/connections/entity",
            params={
                "entity_id": "p1",
                "entity_type": "person",
                param_name: 0,
            },
        )
        assert resp.status_code == 422

    def test_entity_connections_trims_and_sets_cursors(self, client, app):
        with _mock_service(
            app,
            get_connections={
                "collaborators": [
                    Person(author_id="a1", name="A One", sort_name="one,a"),
                    Person(author_id="a2", name="A Two", sort_name="two,a"),
                ],
                "publications": [
                    Publication(doi="10.1/a", title="Paper A", year=2023, category="article"),
                    Publication(doi="10.1/b", title="Paper B", year=2024, category="article"),
                ],
                "organizations": [
                    Organization(organization_id="o1", name="Org One"),
                    Organization(organization_id="o2", name="Org Two"),
                ],
                "members": [
                    Member(author_id="m1", name="Member One", sort_name="member,one"),
                    Member(author_id="m2", name="Member Two", sort_name="member,two"),
                ],
                "publications_cursor": "pre-extracted-pub-cursor",
            },
        ):
            resp = client.get(
                "/connections/entity",
                params={
                    "entity_id": "root-1",
                    "entity_type": "person",
                    "max_collaborators": 1,
                    "max_publications": 1,
                    "max_organizations": 1,
                    "max_members": 1,
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["collaborators"]) == 1
        assert len(data["publications"]) == 1
        assert len(data["organizations"]) == 1
        assert len(data["members"]) == 1
        assert data["collaborators_cursor"] is not None
        assert data["publications_cursor"] == "pre-extracted-pub-cursor"
        assert data["organizations_cursor"] is not None
        assert data["members_cursor"] is not None

    def test_person_collaborators_endpoint_passes_limit(self, client, app):
        with _mock_service(
            app,
            get_collaborators=[
                Person(author_id="p2", name="Example Coauthor", sort_name="coauthor,example"),
                Person(author_id="p3", name="Second Coauthor", sort_name="coauthor,second"),
            ],
        ) as mock:
            resp = client.get(
                "/connections/collaborators",
                params={
                    "entity_id": "person-1",
                    "entity_type": "person",
                    "limit": 1,
                    "cursor": "cur-1",
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["entity_id"] == "person-1"
        assert data["entity_type"] == "person"
        assert data["collaborators"] == [{
            "author_id": "p2", "name": "Example Coauthor",
            "is_internal": None, "external_organization": None,
            "shared_outputs": None, "last_collaboration_year": None,
        }]
        assert data["cursor"] == encode_cursor({"name": "coauthor,example", "author_id": "p2"})
        call_kwargs = mock.get_collaborators.call_args.kwargs
        assert call_kwargs["max_collaborators"] == 2
        assert call_kwargs["cursor"] == "cur-1"

    def test_organization_members_endpoint_passes_limit(self, client, app):
        with _mock_service(
            app,
            get_members=[
                Member(author_id="p1", name="Member Example", sort_name="member,example"),
                Member(author_id="p2", name="Member Example 2", sort_name="member,example2"),
            ],
        ) as mock:
            resp = client.get(
                "/connections/members",
                params={
                    "entity_id": "org-1",
                    "entity_type": "organization",
                    "limit": 1,
                    "cursor": "cur-2",
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["entity_id"] == "org-1"
        assert data["entity_type"] == "organization"
        assert data["members"] == [{"author_id": "p1", "name": "Member Example"}]
        assert data["cursor"] == encode_cursor({"name": "member,example", "author_id": "p1"})
        call_kwargs = mock.get_members.call_args.kwargs
        assert call_kwargs["max_members"] == 2
        assert call_kwargs["cursor"] == "cur-2"

    def test_person_publications_endpoint_passes_limit(self, client, app):
        with _mock_service(
            app,
            get_publications={
                "publications": [
                    Publication(doi="10.1/a", title="Paper A", year=2024, category="article"),
                    Publication(doi="10.1/b", title="Paper B", year=2025, category="article"),
                ],
                "cursor": encode_cursor({"sort_has_year": "1", "sort_key": "title:paper a", "doi": "10.1/a"}),
            },
        ) as mock:
            resp = client.get(
                "/connections/publications",
                params={
                    "entity_id": "person-1",
                    "entity_type": "person",
                    "limit": 1,
                    "cursor": "cur-3",
                    "sort": "title_asc",
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["entity_id"] == "person-1"
        assert data["entity_type"] == "person"
        assert data["publications"][0]["doi"] == "10.1/a"
        assert data["cursor"] == encode_cursor({"sort_has_year": "1", "sort_key": "title:paper a", "doi": "10.1/a"})
        call_kwargs = mock.get_publications.call_args.kwargs
        assert call_kwargs["fetch_limit"] == 2
        assert call_kwargs["cursor"] == "cur-3"
        assert call_kwargs["publication_year_from"] is None
        assert call_kwargs["publication_year_to"] is None

    def test_publications_endpoint_cursor_shape_follows_sort_mode(self, client, app):
        year_cursor = encode_cursor(
            {
                "sort_has_year": "1",
                "sort_year": "2024",
                "sort_key": "title:paper a",
                "doi": "10.1/a",
            }
        )
        title_cursor = encode_cursor({"sort_has_year": "1", "sort_key": "title:paper a", "doi": "10.1/a"})

        with _mock_service(
            app,
            get_publications={
                "publications": [
                    Publication(doi="10.1/a", title="Paper A", year=2024, category="article"),
                    Publication(doi="10.1/b", title="Paper B", year=2025, category="article"),
                ],
                "cursor": year_cursor,
            },
        ):
            year_resp = client.get(
                "/connections/publications",
                params={
                    "entity_id": "person-1",
                    "entity_type": "person",
                    "limit": 1,
                    "sort": "year_desc",
                },
            )
        assert year_resp.status_code == 200
        year_payload = decode_cursor(
            year_resp.json()["cursor"],
            ("sort_has_year", "sort_year", "sort_key", "doi"),
        )
        assert year_payload["sort_has_year"] == "1"
        assert year_payload["sort_year"] == "2024"
        assert year_payload["sort_key"] == "title:paper a"

        with _mock_service(
            app,
            get_publications={
                "publications": [
                    Publication(doi="10.1/a", title="Paper A", year=2024, category="article"),
                    Publication(doi="10.1/b", title="Paper B", year=2025, category="article"),
                ],
                "cursor": title_cursor,
            },
        ):
            title_resp = client.get(
                "/connections/publications",
                params={
                    "entity_id": "person-1",
                    "entity_type": "person",
                    "limit": 1,
                    "sort": "title_asc",
                },
            )
        assert title_resp.status_code == 200
        title_payload = decode_cursor(
            title_resp.json()["cursor"],
            ("sort_has_year", "sort_key", "doi"),
        )
        assert title_payload["sort_has_year"] == "1"
        assert title_payload["sort_key"] == "title:paper a"
        with pytest.raises(InvalidCursorError):
            decode_cursor(
                title_resp.json()["cursor"],
                ("sort_has_year", "sort_year", "sort_key", "doi"),
            )

    def test_person_publications_endpoint_passes_year_bounds(self, client, app):
        with _mock_service(
            app,
            get_publications={
                "publications": [
                    Publication(doi="10.1/a", title="Paper A", year=2020, category="article"),
                ],
                "cursor": None,
            },
        ) as mock:
            resp = client.get(
                "/connections/publications",
                params={
                    "entity_id": "person-1",
                    "entity_type": "person",
                    "limit": 1,
                    "publication_year_from": 2010,
                    "publication_year_to": 2020,
                },
            )
        assert resp.status_code == 200
        call_kwargs = mock.get_publications.call_args.kwargs
        assert call_kwargs["publication_year_from"] == 2010
        assert call_kwargs["publication_year_to"] == 2020

    def test_person_organizations_endpoint_passes_limit(self, client, app):
        with _mock_service(
            app,
            get_organizations=[
                Organization(organization_id="org-2", name="Example Org"),
                Organization(organization_id="org-3", name="Another Org"),
            ],
        ) as mock:
            resp = client.get(
                "/connections/organizations",
                params={
                    "entity_id": "person-1",
                    "entity_type": "person",
                    "limit": 1,
                    "cursor": "cur-4",
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["entity_id"] == "person-1"
        assert data["entity_type"] == "person"
        assert data["organizations"] == [{
            "organization_id": "org-2", "name": "Example Org", "is_internal": False,
            "parents": None, "org_type": None, "country": None, "is_current": None,
            "relation": None,
        }]
        assert data["cursor"] == encode_cursor({"name": "example org", "organization_id": "org-2"})
        call_kwargs = mock.get_organizations.call_args.kwargs
        assert call_kwargs["max_organizations"] == 2
        assert call_kwargs["cursor"] == "cur-4"

    @pytest.mark.parametrize(
        "endpoint,method,extra_params",
        [
            ("/connections/collaborators", "get_collaborators", {"sort": "name_desc"}),
            ("/connections/publications", "get_publications", {"sort": "title_desc"}),
            ("/connections/organizations", "get_organizations", {"sort": "name_desc"}),
            ("/connections/members", "get_members", {"sort": "name_desc"}),
        ],
    )
    def test_list_endpoints_forward_sort(self, client, app, endpoint, method, extra_params):
        return_val = {"publications": [], "cursor": None} if "publications" in endpoint else []
        with _mock_service(app, **{method: return_val}) as mock:
            resp = client.get(
                endpoint,
                params={
                    "entity_id": "e1",
                    "entity_type": "person",
                    "limit": 1,
                    **extra_params,
                },
            )
        assert resp.status_code == 200
        assert getattr(mock, method).call_args.kwargs["sort"] == extra_params["sort"]

    @pytest.mark.parametrize(
        "endpoint",
        [
            "/connections/collaborators",
            "/connections/publications",
            "/connections/organizations",
            "/connections/members",
        ],
    )
    def test_list_endpoint_limit_validation_too_high(self, client, endpoint):
        resp = client.get(
            endpoint,
            params={
                "entity_id": "e1",
                "entity_type": "person",
                "limit": 999,
            },
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize(
        "endpoint",
        [
            "/connections/collaborators",
            "/connections/publications",
            "/connections/organizations",
            "/connections/members",
        ],
    )
    def test_list_endpoint_limit_validation_too_low(self, client, endpoint):
        resp = client.get(
            endpoint,
            params={
                "entity_id": "e1",
                "entity_type": "person",
                "limit": 0,
            },
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize(
        "endpoint,method",
        [
            ("/connections/collaborators", "get_collaborators"),
            ("/connections/publications", "get_publications"),
            ("/connections/organizations", "get_organizations"),
            ("/connections/members", "get_members"),
        ],
    )
    @pytest.mark.parametrize(
        "error,expected_status",
        [
            (InvalidEntityTypeError("bad type"), 400),
            (InvalidCursorError("bad cursor"), 400),
            (InvalidSortError("bad sort"), 400),
            (ConnectionsError("db fail"), 500),
            (RuntimeError("boom"), 500),
            (HTTPException(status_code=418, detail="teapot"), 418),
        ],
    )
    def test_list_endpoints_full_exception_matrix(self, client, app, endpoint, method, error, expected_status):
        with _mock_service(app) as mock:
            getattr(mock, method).side_effect = error
            resp = client.get(
                endpoint,
                params={
                    "entity_id": "e1",
                    "entity_type": "person",
                    "limit": 1,
                },
            )

        assert resp.status_code == expected_status


class TestPublicationDetailsEndpoint:
    def test_returns_200_with_full_data(self, client, app):
        with _mock_publications_repo(
            app,
            find_details_by_doi={
                "doi": "10.1234/test",
                "title": "A Great Paper",
                "year": 2023,
                "category": "article",
                "abstract": "This paper is about graphs.",
                "authors": ["Smith, J", "Doe, A"],
            },
        ):
            resp = client.get("/connections/publication", params={"doi": "10.1234/test"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["doi"] == "10.1234/test"
        assert data["title"] == "A Great Paper"
        assert data["year"] == 2023
        assert data["abstract"] == "This paper is about graphs."
        assert data["authors"] == ["Smith, J", "Doe, A"]

    def test_returns_404_when_doi_not_found(self, client, app):
        with _mock_publications_repo(app, find_details_by_doi=None):
            resp = client.get("/connections/publication", params={"doi": "10.9999/missing"})
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Publication not found."

    def test_missing_doi_param_returns_422(self, client):
        resp = client.get("/connections/publication")
        assert resp.status_code == 422

    def test_empty_doi_returns_422(self, client):
        resp = client.get("/connections/publication", params={"doi": ""})
        assert resp.status_code == 422

    def test_doi_too_long_returns_422(self, client):
        resp = client.get("/connections/publication", params={"doi": "x" * 501})
        assert resp.status_code == 422

    def test_publications_error_returns_500(self, client, app):
        with _mock_publications_repo(app) as mock:
            mock.find_details_by_doi.side_effect = PublicationsError("db error")
            resp = client.get("/connections/publication", params={"doi": "10.1/a"})
        assert resp.status_code == 500
        assert resp.json()["detail"] == "Connections query failed."

    def test_unexpected_error_returns_500(self, client, app):
        with _mock_publications_repo(app) as mock:
            mock.find_details_by_doi.side_effect = RuntimeError("boom")
            resp = client.get("/connections/publication", params={"doi": "10.1/a"})
        assert resp.status_code == 500

    def test_authors_can_be_empty(self, client, app):
        with _mock_publications_repo(
            app,
            find_details_by_doi={
                "doi": "10.1/no-authors",
                "title": "Solo Paper",
                "year": 2020,
                "category": "article",
                "abstract": None,
                "authors": [],
            },
        ):
            resp = client.get("/connections/publication", params={"doi": "10.1/no-authors"})
        assert resp.status_code == 200
        assert resp.json()["authors"] == []

    def test_optional_fields_can_be_null(self, client, app):
        with _mock_publications_repo(
            app,
            find_details_by_doi={
                "doi": "10.1/minimal",
                "title": None,
                "year": None,
                "category": None,
                "abstract": None,
                "authors": [],
            },
        ):
            resp = client.get("/connections/publication", params={"doi": "10.1/minimal"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["doi"] == "10.1/minimal"
        assert data["title"] is None
        assert data["year"] is None
