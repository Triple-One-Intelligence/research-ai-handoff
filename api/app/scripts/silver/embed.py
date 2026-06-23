# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Embed gold outputs ("silver" step 4): title+abstract+topics -> vectors.

Reads gold/embed_input.parquet, embeds every text with qwen3-embedding:0.6b
via the local ollama, caches each vector in the bronze embed table (keyed by
sha256(model\\n text) — same scheme as the harvest, so re-runs and future
rebuilds only embed the delta), and writes gold/output_embedding.parquet.

Run:  cd api && PYTHONPATH=. python3 -m app.scripts.silver.embed
"""
from __future__ import annotations

import array
import hashlib
import json
import os
import sqlite3
import time
import urllib.request

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

BRONZE = os.getenv("BRONZE_DB", "/var/lib/research-ai/bronze/bronze.sqlite")
GOLD = os.getenv("SILVER_DIR", "/var/lib/research-ai/silver") + "/gold"
OLLAMA = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("EMBED_MODEL", "qwen3-embedding:0.6b")
BATCH = int(os.getenv("EMBED_BATCH", "64"))


def key(text: str) -> str:
    h = hashlib.sha256()
    h.update(MODEL.encode())
    h.update(b"\n")
    h.update(text.encode())
    return h.hexdigest()


def embed_batch(texts: list[str]) -> list[list[float]]:
    body = json.dumps({"model": MODEL, "input": texts, "truncate": True}).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/embed", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)["embeddings"]


def main():
    rows = duckdb.sql(
        f"SELECT output_id, text, weak FROM '{GOLD}/embed_input.parquet'"
    ).fetchall()
    print(f"{len(rows):,} texts to embed with {MODEL}")

    con = sqlite3.connect(BRONZE, timeout=120)
    keys = [key(t) for _, t, _ in rows]

    # which are already cached?
    cached: dict[str, bytes] = {}
    CHUNK = 5000
    for i in range(0, len(keys), CHUNK):
        part = keys[i:i + CHUNK]
        q = ",".join("?" * len(part))
        for k, vec in con.execute(
            f"SELECT key, vec FROM embed WHERE model=? AND key IN ({q})", [MODEL, *part]
        ):
            cached[k] = vec
    todo = [i for i, k in enumerate(keys) if k not in cached]
    print(f"cache hits: {len(rows) - len(todo):,} | to embed: {len(todo):,}")

    t0 = time.time()
    done = 0
    for s in range(0, len(todo), BATCH):
        idxs = todo[s:s + BATCH]
        texts = [rows[i][1] for i in idxs]
        for attempt in range(3):
            try:
                vecs = embed_batch(texts)
                break
            except Exception as e:
                if attempt == 2:
                    raise
                print(f"retry after error: {e}", flush=True)
                time.sleep(5)
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        con.executemany(
            "INSERT OR REPLACE INTO embed(key, model, dim, vec, text, created_at) "
            "VALUES(?,?,?,?,?,?)",
            [(keys[i], MODEL, len(v), array.array("f", v).tobytes(), rows[i][1], now)
             for i, v in zip(idxs, vecs)])
        con.commit()
        for i, v in zip(idxs, vecs):
            cached[keys[i]] = array.array("f", v).tobytes()
        done += len(idxs)
        if done % (BATCH * 50) < BATCH:
            rate = done / (time.time() - t0)
            eta = (len(todo) - done) / rate / 60 if rate else 0
            print(f"  {done:,}/{len(todo):,}  {rate:.0f}/s  ETA {eta:.0f} min", flush=True)

    # write gold table (vec as float32 binary, same packing as bronze)
    out = pa.Table.from_pylist(
        [{"output_id": rows[i][0], "vec": cached[keys[i]], "weak": rows[i][2]}
         for i in range(len(rows)) if keys[i] in cached],
        schema=pa.schema([("output_id", pa.string()), ("vec", pa.binary()),
                          ("weak", pa.bool_())]))
    pq.write_table(out, f"{GOLD}/output_embedding.parquet", compression="zstd")
    print(f"done: {out.num_rows:,} vectors -> {GOLD}/output_embedding.parquet "
          f"in {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
