# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import logging
import re
import time
from typing import Annotated, Generator

from fastapi import Depends
from neo4j import Driver, GraphDatabase, Session

from app.config import settings

log = logging.getLogger(__name__)

# Index names match scripts/import_neo4j_staging.sh — startup only verifies/creates
# them idempotently on a graph that the offline silver pipeline already indexed.
PERSON_FULLTEXT_INDEX = "person_name"
ORG_FULLTEXT_INDEX = "org_name"
OUTPUT_FULLTEXT_INDEX = "output_text"
VECTOR_INDEX_NAME = "output_embedding"


# Index names are interpolated into DDL Cypher strings, so validate them against injection.
def validate_index(index_name: str) -> None:
    """Validate Neo4j index identifiers before interpolating in DDL.

    Raises:
        ValueError: If `index_name` is not a safe Cypher identifier.
    """
    if not re.fullmatch(r"[A-Za-z_]\w*", index_name):
        raise ValueError(f"Invalid index name: {index_name!r}")


def validate_property_name(property_name: str) -> None:
    """Validate Neo4j property identifiers before interpolating in DDL.

    Raises:
        ValueError: If `property_name` is not a safe Cypher identifier.
    """
    if not re.fullmatch(r"[A-Za-z_]\w*", property_name):
        raise ValueError(f"Invalid property name: {property_name!r}")


validate_index(PERSON_FULLTEXT_INDEX)
validate_index(ORG_FULLTEXT_INDEX)
validate_index(OUTPUT_FULLTEXT_INDEX)
validate_index(VECTOR_INDEX_NAME)

# Module-level singleton — initialised by startup(), torn down by shutdown().
_driver: Driver | None = None


def get_driver() -> Driver:
    """Return the initialized Neo4j driver singleton.

    Raises:
        RuntimeError: If startup has not initialized the driver yet.
    """
    if _driver is None:
        raise RuntimeError("Neo4j driver not initialized — was startup() called?")
    return _driver


def connect_to_database(max_retries: int = 10, retry_delay: float = 3.0) -> None:
    """Create and verify a Neo4j driver with retry/backoff on connection failures.

    Raises:
        Exception: Re-raises the final connectivity error after exhausting retries.
    """
    global _driver
    for attempt in range(1, max_retries + 1):
        # GraphDatabase.driver() does not open a connection by itself;
        # verify_connectivity() performs the actual handshake.
        driver = GraphDatabase.driver(
            settings.REMOTE_NEO4J_URL, auth=(settings.REMOTE_NEO4J_USER, settings.REMOTE_NEO4J_PASS)
        )
        try:
            driver.verify_connectivity()
        except Exception as exc:
            driver.close()
            if attempt == max_retries:
                raise
            log.warning("DB connect attempt %d/%d failed: %s — retrying in %ss", attempt, max_retries, exc, retry_delay)
            time.sleep(retry_delay)
            continue
        _driver = driver
        return


def startup() -> None:
    """Initialize database connectivity and ensure required indexes exist.

    Raises:
        Exception: Propagates database startup/indexing failures to abort app startup.
    """
    try:
        connect_to_database()
    except Exception:
        log.exception("Couldn't connect to Neo4j database")
        # Close in case the driver was created but verify_connectivity() failed,
        # which would leave an open connection pool.
        if _driver is not None:
            _driver.close()
        raise

    log.info("Connected to Neo4j database.")
    ensure_property_indexes(_driver)
    ensure_fulltext_indexes(_driver)
    ensure_vector_index(_driver, settings.EMBED_DIMENSIONS)
    log.info("Startup complete.")


def get_session() -> Generator[Session, None, None]:
    """Yield a short-lived Neo4j session for request-scoped dependencies."""
    with get_driver().session() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
DriverDep = Annotated[Driver, Depends(get_driver)]


def shutdown() -> None:
    """Close the Neo4j driver singleton during application shutdown."""
    global _driver
    if _driver is not None:
        _driver.close()
        _driver = None
    log.info("Disconnected from Neo4j database.")


# Property indexes cover the remaining filter patterns (doi/year/type lookups,
# orcid/ror joins); id lookups are backed by the unique constraints created at
# import time by the silver pipeline.
_PROPERTY_INDEXES = {
    "person_orcid": ("Person", ("orcid",)),
    "output_doi": ("ResearchOutput", ("doi",)),
    "output_year": ("ResearchOutput", ("year",)),
    "output_type": ("ResearchOutput", ("type",)),
    "org_ror": ("Organization", ("ror",)),
}


def ensure_property_indexes(driver: Driver) -> None:
    """Create required b-tree property indexes used by API query patterns."""
    with driver.session() as session:
        for index_name, (label, props) in _PROPERTY_INDEXES.items():
            validate_index(index_name)
            for prop in props:
                validate_property_name(prop)
            indexed_props = ", ".join(f"n.{prop}" for prop in props)
            session.run(
                f"CREATE INDEX {index_name} IF NOT EXISTS "
                f"FOR (n:{label}) ON ({indexed_props})"
            )
            log.info("Ensured property index '%s' exists.", index_name)
        # Some equivalent indexes can already exist under a different name.
        # Wait for all indexes to become online.
        session.run("CALL db.awaitIndexes()")
        log.info("All indexes are online.")


def ensure_fulltext_indexes(driver: Driver) -> None:
    """Create the fulltext indexes used by autocomplete and hybrid retrieval."""
    with driver.session() as session:
        session.run(
            f"CREATE FULLTEXT INDEX {PERSON_FULLTEXT_INDEX} IF NOT EXISTS "
            "FOR (p:Person) ON EACH [p.name, p.oa_display_name, p.search_ascii]"
        )
        session.run(
            f"CREATE FULLTEXT INDEX {ORG_FULLTEXT_INDEX} IF NOT EXISTS "
            "FOR (o:Organization) ON EACH [o.name, o.search_ascii]"
        )
        session.run(
            f"CREATE FULLTEXT INDEX {OUTPUT_FULLTEXT_INDEX} IF NOT EXISTS "
            "FOR (o:ResearchOutput) ON EACH [o.title, o.abstract]"
        )
        log.info(
            "Ensured fulltext indexes '%s', '%s', '%s' exist.",
            PERSON_FULLTEXT_INDEX,
            ORG_FULLTEXT_INDEX,
            OUTPUT_FULLTEXT_INDEX,
        )
        session.run("CALL db.awaitIndexes()")
        log.info("All indexes are online.")


def ensure_vector_index(driver: Driver, embed_dimensions: int) -> None:
    """Ensure publication embedding vector index exists with expected dimensions."""
    with driver.session() as session:
        result = session.run(
            "SHOW VECTOR INDEXES YIELD name, options WHERE name = $name RETURN options",
            name=VECTOR_INDEX_NAME,
        )
        record = result.single()
        if record:
            existing_dims = record["options"].get("indexConfig", {}).get("vector.dimensions", 0)
            if existing_dims == embed_dimensions:
                log.info(
                    "Vector index '%s' exists with %d dimensions – OK.",
                    VECTOR_INDEX_NAME,
                    embed_dimensions,
                )
                return
            # Vector index dimensions cannot be altered — drop and recreate.
            log.warning(
                "Dimension mismatch (%d vs %d). Recreating index...",
                existing_dims,
                embed_dimensions,
            )
            session.run(f"DROP INDEX {VECTOR_INDEX_NAME}")
        session.run(
            f"CREATE VECTOR INDEX {VECTOR_INDEX_NAME} "
            f"FOR (n:ResearchOutput) ON (n.embedding) "
            f"OPTIONS {{indexConfig: {{"
            f"  `vector.dimensions`: {embed_dimensions},"
            f"  `vector.similarity_function`: 'cosine'"
            f"}}}}"
        )
        log.info("Created vector index '%s' (%d dimensions).", VECTOR_INDEX_NAME, embed_dimensions)
