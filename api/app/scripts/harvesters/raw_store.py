# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Bronze raw-storage layer — content-addressed cache of raw API responses and
embeddings.

Purpose: capture every deterministic external input (Pure / OpenAlex / RSD /
ORCID / ROR responses) and every GPU-computed embedding *verbatim*, so a later
rebuild can construct the graph a different/faster way **without** re-hitting any
API or re-running the GPU. See ``docs/bronze-layer-spec.md``.

Opt-in and transparent: enabled only when the ``BRONZE_DIR`` env var is set. When
unset, every function is a no-op / cache-miss and the normal harvest path is
unchanged. Set ``BRONZE_REFRESH=1`` to bypass *reads* (force fresh fetches) while
still writing — i.e. refresh the snapshot.

Backing store: a single SQLite file (``$BRONZE_DIR/bronze.sqlite``, WAL mode) with
two tables:
  - ``http``  — one row per HTTP request, keyed by sha256(method+url+params+body)
  - ``embed`` — one row per (model, text), keyed by sha256(model+text)
HTTP payloads are stored as (optionally zstd-compressed) JSON; embeddings as raw
float32 bytes.
"""

from __future__ import annotations

import array
import hashlib
import json
import logging
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

log = logging.getLogger("harvest.raw_store")

# Sentinel distinguishing "not in cache" from "cached as null" (e.g. a 404).
MISS = object()

_DIR = os.environ.get("BRONZE_DIR", "").strip()
_REFRESH = os.environ.get("BRONZE_REFRESH", "").strip().lower() in ("1", "true", "yes", "on")

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None

# Optional zstd compression for HTTP payloads. Falls back to no-op if the
# library isn't present; a 1-byte prefix records which was used so reads work
# regardless of how the row was written.
#
# The (de)compressor contexts are thread-local: zstandard contexts are NOT
# safe for concurrent use, and the harvesters encode from parallel worker
# threads — a shared context segfaults the whole process under load.
try:
    import zstandard as _zstd  # type: ignore

    _HAVE_ZSTD = True
except Exception:  # pragma: no cover - zstd optional
    _HAVE_ZSTD = False

_zstd_local = threading.local()


def _cctx():
    ctx = getattr(_zstd_local, "cctx", None)
    if ctx is None:
        ctx = _zstd_local.cctx = _zstd.ZstdCompressor(level=10)
    return ctx


def _dctx():
    ctx = getattr(_zstd_local, "dctx", None)
    if ctx is None:
        ctx = _zstd_local.dctx = _zstd.ZstdDecompressor()
    return ctx


def enabled() -> bool:
    """True when the bronze store is active (``BRONZE_DIR`` set)."""
    return bool(_DIR)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        Path(_DIR).mkdir(parents=True, exist_ok=True)
        path = str(Path(_DIR) / "bronze.sqlite")
        _conn = sqlite3.connect(path, check_same_thread=False, timeout=30.0)
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA synchronous=NORMAL")
        _conn.execute(
            "CREATE TABLE IF NOT EXISTS http("
            "key TEXT PRIMARY KEY, source TEXT, method TEXT, url TEXT, "
            "params_json TEXT, status INTEGER, fetched_at TEXT, payload BLOB)"
        )
        # `text` is stored alongside the vector so the table is self-contained:
        # a later manual DB build can `SELECT text, vec` and attach embeddings to
        # any schema by matching abstract text — no re-hashing, no GPU.
        _conn.execute(
            "CREATE TABLE IF NOT EXISTS embed("
            "key TEXT PRIMARY KEY, model TEXT, dim INTEGER, vec BLOB, "
            "text TEXT, created_at TEXT)"
        )
        _conn.commit()
        log.info("Bronze raw store at %s (zstd=%s, refresh=%s)",
                 path, _HAVE_ZSTD, _REFRESH)
    return _conn


# ---------------------------------------------------------------------------
# Keying + payload (de)serialisation
# ---------------------------------------------------------------------------

def _canon(obj) -> str:
    if obj is None:
        return ""
    try:
        return json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)
    except Exception:
        return str(obj)


def _http_key(method: str, url: str, params, body) -> str:
    h = hashlib.sha256()
    h.update((method or "GET").upper().encode("utf-8"))
    h.update(b"\n")
    h.update((url or "").encode("utf-8"))
    h.update(b"\n")
    h.update(_canon(params).encode("utf-8"))
    h.update(b"\n")
    h.update(_canon(body).encode("utf-8"))
    return h.hexdigest()


def _embed_key(model: str, text: str) -> str:
    h = hashlib.sha256()
    h.update((model or "").encode("utf-8"))
    h.update(b"\n")
    h.update((text or "").encode("utf-8"))
    return h.hexdigest()


def _host(url: str) -> str:
    try:
        return urlparse(url).netloc or "?"
    except Exception:
        return "?"


def _encode_payload(raw: bytes) -> bytes:
    if _HAVE_ZSTD:
        return b"\x01" + _cctx().compress(raw)
    return b"\x00" + raw


def _decode_payload(blob: bytes) -> bytes:
    if blob[:1] == b"\x01":
        return _dctx().decompress(blob[1:])
    return blob[1:]


# ---------------------------------------------------------------------------
# HTTP response cache
# ---------------------------------------------------------------------------

def http_get(method: str, url: str, params=None, body=None):
    """Return the cached parsed-JSON value for a request.

    Returns ``MISS`` when not cached (or when disabled / refreshing), or the
    stored value — which may be ``None`` if the response was cached as null
    (e.g. a 404 "no record").
    """
    if not enabled() or _REFRESH:
        return MISS
    key = _http_key(method, url, params, body)
    try:
        with _lock:
            row = _connect().execute(
                "SELECT payload FROM http WHERE key=?", (key,)
            ).fetchone()
    except Exception:
        log.exception("bronze: http_get failed for %s", url)
        return MISS
    if row is None:
        return MISS
    blob = row[0]
    if blob is None:
        return None  # cached null (e.g. 404)
    try:
        return json.loads(_decode_payload(blob).decode("utf-8"))
    except Exception:
        log.warning("bronze: corrupt payload for %s — treating as miss", url)
        return MISS


def http_put(method: str, url: str, params, status: int, value, body=None) -> None:
    """Store a parsed-JSON response. ``value=None`` caches a definitive null."""
    if not enabled():
        return
    key = _http_key(method, url, params, body)
    if value is None:
        blob = None
    else:
        try:
            raw = json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")
        except Exception:
            log.warning("bronze: could not serialise response for %s", url)
            return
        blob = _encode_payload(raw)
    try:
        with _lock:
            c = _connect()
            c.execute(
                "INSERT OR REPLACE INTO http"
                "(key, source, method, url, params_json, status, fetched_at, payload) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (key, _host(url), (method or "GET").upper(), url,
                 _canon(params), status, _now(), blob),
            )
            c.commit()
    except Exception:
        log.exception("bronze: http_put failed for %s", url)


# ---------------------------------------------------------------------------
# Embedding cache
# ---------------------------------------------------------------------------

def embed_get_many(model: str, texts: list[str]) -> list[list[float] | None]:
    """Return cached vectors aligned to ``texts`` (``None`` per miss).

    All-``None`` when disabled or refreshing.
    """
    out: list[list[float] | None] = [None] * len(texts)
    if not enabled() or _REFRESH or not texts:
        return out
    keys = [_embed_key(model, t) for t in texts]
    try:
        with _lock:
            qmarks = ",".join("?" * len(keys))
            rows = dict(_connect().execute(
                f"SELECT key, vec FROM embed WHERE key IN ({qmarks})", keys
            ).fetchall())
    except Exception:
        log.exception("bronze: embed_get_many failed")
        return out
    for i, k in enumerate(keys):
        blob = rows.get(k)
        if blob is not None:
            a = array.array("f")
            a.frombytes(blob)
            out[i] = a.tolist()
    return out


def embed_put_many(model: str, texts: list[str], vecs: list) -> None:
    """Store embedding vectors for the given texts (skips ``None`` vectors)."""
    if not enabled():
        return
    now = _now()
    rows = []
    for t, v in zip(texts, vecs):
        if v is None:
            continue
        try:
            a = array.array("f", [float(x) for x in v])
        except Exception:
            continue
        rows.append((_embed_key(model, t), model, len(v), a.tobytes(), t, now))
    if not rows:
        return
    try:
        with _lock:
            c = _connect()
            c.executemany(
                "INSERT OR REPLACE INTO embed(key, model, dim, vec, text, created_at) "
                "VALUES(?,?,?,?,?,?)",
                rows,
            )
            c.commit()
    except Exception:
        log.exception("bronze: embed_put_many failed")


# ---------------------------------------------------------------------------
# Stats (for the `bronze` CLI / make bronze-stats)
# ---------------------------------------------------------------------------

def stats() -> dict:
    if not enabled():
        return {"enabled": False}
    with _lock:
        c = _connect()
        http_n = c.execute("SELECT count(*) FROM http").fetchone()[0]
        http_null = c.execute("SELECT count(*) FROM http WHERE payload IS NULL").fetchone()[0]
        by_source = c.execute(
            "SELECT source, count(*) FROM http GROUP BY source ORDER BY 2 DESC"
        ).fetchall()
        embed_n = c.execute("SELECT count(*) FROM embed").fetchone()[0]
        dims = c.execute("SELECT DISTINCT dim FROM embed").fetchall()
    path = str(Path(_DIR) / "bronze.sqlite")
    size = Path(path).stat().st_size if Path(path).exists() else 0
    return {
        "enabled": True,
        "path": path,
        "size_mb": round(size / 1e6, 1),
        "http_responses": http_n,
        "http_null_cached": http_null,
        "http_by_source": {s: n for s, n in by_source},
        "embeddings": embed_n,
        "embed_dims": [d[0] for d in dims],
    }
