# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""
Configuration module for the harvest pipeline.

Reads settings from environment variables and configures structured logging
with live progress. The harvest writes only to the bronze raw store (see
``raw_store.py``); there is no live-database configuration here.
"""

import logging
import os
import sys

# ---------------------------------------------------------------------------
# Environment helpers
# ---------------------------------------------------------------------------

def _env(key: str, default: str = "") -> str:
    val = os.getenv(key)
    return val if val else default


# ---------------------------------------------------------------------------
# Harvest-specific settings (read from .env / shell env)
# ---------------------------------------------------------------------------

# Organization (defaults for UU). Set HARVEST_ORG_NAME and HARVEST_ORG_ROR
# per-deployment.
ORGANIZATION = _env("HARVEST_ORGANIZATION", "UU")
ORG_NAME = _env("HARVEST_ORG_NAME", "Utrecht University")
ORG_ROR = _env("HARVEST_ORG_ROR", "04pp8hn57")
# Default is "everything academic publishing has ever indexed". Pure passes
# this as a startDate/endDate filter; OpenAlex iterates year-by-year so the
# upfront count probe is one HTTP request per year (~130 requests, cheap).
# RSD and Yoda don't honour year filters — they always pull the full set.
YEAR_FIRST = _env("HARVEST_YEAR_FIRST", "1900")
YEAR_LAST = _env("HARVEST_YEAR_LAST", "2030")

# Pure
PURE_URL = _env("PURE_URL", "")
PURE_API_KEY = _env("PURE_API_KEY", "")

# OpenAlex
OPENALEX_MAILTO = _env("OPENALEX_MAILTO", "")
# Emit per-author RESEARCH_AREA (competence) edges from each work's primary
# OpenAlex topic. ON by default now: research areas power topic-based expert
# finding ("who works on X") and the master RAG pipelines (topic_experts etc.),
# and they're ORCID-independent so they cover ~all publishing researchers, not
# just the 35% with an ORCID. Set ENABLE_OPENALEX_TOPICS=0 to disable if a
# harvest's person-root step needs to be lighter.
ENABLE_OPENALEX_TOPICS = _env("ENABLE_OPENALEX_TOPICS", "1").lower() in ("1", "true", "yes", "on")

# Yoda (DataCite OAI endpoint + set)
YODA_URL = _env("YODA_URL", "https://oai.datacite.org/oai")
YODA_SET = _env("YODA_SET", "delft.uu")

# RSD
RSD_URL = _env("RSD_URL", "https://research-software-directory.org")
RSD_ORGANIZATION = _env("RSD_ORGANIZATION", "utrecht-university")

# UU Staff pages
UUSTAFF_URL = _env("UUSTAFF_URL", "")

# ORCID Public API (anonymous works for the read-public scope; a token
# obtained via 2-legged client_credentials extends rate limits).
ORCID_API_BASE = _env("ORCID_API_BASE", "https://pub.orcid.org/v3.0")
ORCID_ACCESS_TOKEN = _env("ORCID_ACCESS_TOKEN", "")
ORCID_CLIENT_ID = _env("ORCID_CLIENT_ID", "")
ORCID_CLIENT_SECRET = _env("ORCID_CLIENT_SECRET", "")

# ORCID sits behind Cloudflare, which bounces a large fraction of bulk reads
# with *instant* 429/503s no matter how slow we pace (measured: ~70% rejection
# even at <10 req/s). Those rejections are cheap, so throughput is maximised by
# high CONCURRENCY + short per-task retries, NOT by a low rate cap. Measured
# good-throughput: conc 12 ~5/s, conc 24 ~10/s, conc 40 ~14/s — but higher
# concurrency means more wasted (bounced) requests, which is heavier load on
# ORCID and risks the client being flagged. 24 is a sane default (~10/s,
# ~130k ORCIDs in ~3.5h). Bump ORCID_CONCURRENCY for more speed at more waste.
ORCID_CONCURRENCY = int(_env("ORCID_CONCURRENCY") or "24")
# Optional gentle pacing: requests/sec cap (0 = off, the default). Set >0 to be
# a polite citizen at the cost of throughput.
ORCID_RATE_LIMIT = float(_env("ORCID_RATE_LIMIT") or "0")
# How often to log fetch progress (one line every N completed ORCIDs).
ORCID_PROGRESS_EVERY = int(_env("ORCID_PROGRESS_EVERY", "100"))





# Logging
LOG_LEVEL = _env("HARVEST_LOG_LEVEL", "INFO").upper()

# Pipeline
MAX_RECORDS_PER_SOURCE = int(_env("HARVEST_MAX_RECORDS", "0"))  # 0 = unlimited

# ---------------------------------------------------------------------------
# Source-name constants (used in NodePair source_event tags)
# ---------------------------------------------------------------------------
SOURCE_OPENALEX = "OpenAlex"
SOURCE_PURE = "Pure"
SOURCE_RSD = "Research Software Directory"

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

class _ProgressFilter(logging.Filter):
    """Suppress progress-bar lines when LOG_LEVEL is above INFO."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not getattr(record, "is_progress", False)


def setup_logging() -> logging.Logger:
    """Configure the root harvest logger.

    - Console handler with timestamps and source module.
    - Level controlled by HARVEST_LOG_LEVEL env var.
    - Errors always show full tracebacks regardless of level.
    """
    logger = logging.getLogger("harvest")
    logger.setLevel(logging.DEBUG)  # capture everything, filter at handler

    # Idempotent: config.py calls setup_logging() once at import time and each
    # entry-point main() calls it again. Without clearing, handlers stack up and
    # every log line prints twice. Drop any handlers we previously installed.
    for _h in logger.handlers[:]:
        logger.removeHandler(_h)
        try:
            _h.close()
        except Exception:
            pass

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)-7s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    console = logging.StreamHandler(sys.stderr)
    console.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))
    console.setFormatter(fmt)

    # Always show ERROR+ even if user sets WARNING
    if console.level > logging.ERROR:
        console.setLevel(logging.ERROR)

    logger.addHandler(console)

    # Silence noisy libraries. The Neo4j driver logs every transient-error
    # retry (harmless deadlocks during concurrent writes — execute_write retries
    # them automatically) at WARNING, plus server deprecation notifications.
    # With no handler of their own these bubble to the root logger's lastResort
    # handler and print RAW to stderr, which both spams "transaction errors" and
    # corrupts the live dashboard. Keep only their genuine errors and stop them
    # propagating to the root handler.
    for _noisy in ("neo4j", "neo4j.notifications", "neo4j.io", "neo4j.pool",
                   "httpx", "httpcore", "urllib3"):
        _nl = logging.getLogger(_noisy)
        _nl.setLevel(logging.ERROR)
        _nl.propagate = False

    # Always write a complete plain-text log to /tmp/harvest.log
    # so the user can `tail -f` or `cat` it without being blocked by
    # the dashboard's screen overwrites.
    try:
        file_handler = logging.FileHandler("/work/harvest.log", mode="w")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(fmt)
        logger.addHandler(file_handler)
    except Exception:
        pass

    return logger


log = setup_logging()
