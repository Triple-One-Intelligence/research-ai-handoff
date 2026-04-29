# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import pytest
from pydantic import ValidationError

from app.schemas.ai import EntityRef
from app.schemas.connections import Connections
from app.schemas.entities import AutocompleteSuggestion, Member, Organization, Person, Suggestions


class TestPerson:
    def test_valid_person(self):
        p = Person(author_id="abc123", name="John Doe")
        assert p.author_id == "abc123"
        assert p.name == "John Doe"

    def test_missing_author_id(self):
        with pytest.raises(ValidationError):
            Person(name="John Doe")

    def test_missing_name(self):
        with pytest.raises(ValidationError):
            Person(author_id="abc123")


class TestOrganization:
    def test_valid_organization(self):
        o = Organization(organization_id="org1", name="Utrecht University")
        assert o.organization_id == "org1"
        assert o.name == "Utrecht University"

    def test_missing_organization_id(self):
        with pytest.raises(ValidationError):
            Organization(name="Utrecht University")

    def test_missing_name(self):
        with pytest.raises(ValidationError):
            Organization(organization_id="abc123")


class TestSuggestions:
    def test_valid_suggestions(self):
        s = Suggestions(
            suggestions=[
                AutocompleteSuggestion(id="p1", type="person", name="John"),
                AutocompleteSuggestion(id="o1", type="organization", name="UU"),
            ],
        )
        assert len(s.suggestions) == 2

    def test_empty_suggestions(self):
        s = Suggestions(suggestions=[])
        assert s.suggestions == []

    def test_serialization(self):
        s = Suggestions(
            suggestions=[AutocompleteSuggestion(id="p1", type="person", name="John")],
        )
        data = s.model_dump()
        assert data["suggestions"][0]["id"] == "p1"
        assert data["suggestions"][0]["type"] == "person"


class TestConnections:
    def test_valid_connections(self):
        c = Connections(
            entity_id="p1",
            entity_type="person",
            collaborators=[Person(author_id="p2", name="Jane")],
            publications=[],
            organizations=[],
            members=[],
        )
        assert c.entity_id == "p1"
        assert len(c.collaborators) == 1

    def test_missing_entity_id(self):
        with pytest.raises(ValidationError):
            Connections(
                entity_type="person",
                collaborators=[],
                publications=[],
                organizations=[],
                members=[],
            )

    def test_with_members(self):
        c = Connections(
            entity_id="o1",
            entity_type="organization",
            collaborators=[],
            publications=[],
            organizations=[],
            members=[Member(author_id="p1", name="John")],
        )
        assert c.members[0].name == "John"


class TestPublication:
    def test_minimal_publication(self):
        from app.schemas.entities import Publication

        p = Publication(doi="10.1/test")
        assert p.doi == "10.1/test"
        assert p.title is None
        assert p.year is None
        assert p.versions is None

    def test_full_publication(self):
        from app.schemas.entities import Publication

        p = Publication(
            doi="10.1/test",
            title="Paper",
            year=2024,
            category="article",
            versions=[{"doi": "10.1/v2", "year": 2023, "category": "preprint"}],
        )
        assert p.versions is not None
        assert len(p.versions) == 1


class TestEntityRef:
    def test_valid_person(self):
        e = EntityRef(id="p1", type="person", label="John Doe")
        assert e.type == "person"

    def test_valid_organization(self):
        e = EntityRef(id="o1", type="organization", label="Utrecht University")
        assert e.type == "organization"

    def test_invalid_type_rejected(self):
        with pytest.raises(ValidationError):
            EntityRef(id="x1", type="unknown", label="Bad")

    def test_missing_fields(self):
        with pytest.raises(ValidationError):
            EntityRef(id="p1")
