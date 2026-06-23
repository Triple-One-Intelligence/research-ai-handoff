# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Bronze -> staging Parquet ("silver" step 1 of 2).

Streams the raw bronze SQLite (zstd-compressed JSON payloads) and emits one
flat Parquet table per source record kind under SILVER_DIR/staging/.
No merging happens here — that is build.py's job — only flattening, so every
staging row is traceable to exactly one bronze payload.

Run:  python3 -m app.scripts.silver.extract   (host: PYTHONPATH=api)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET

import pyarrow as pa
import pyarrow.parquet as pq
import zstandard

BRONZE = os.getenv("BRONZE_DB", "/var/lib/research-ai/bronze/bronze.sqlite")
OUT = os.getenv("SILVER_DIR", "/var/lib/research-ai/silver") + "/staging"

_dctx = zstandard.ZstdDecompressor()


def _dec(blob: bytes):
    if blob[:1] == b"\x01":
        return json.loads(_dctx.decompress(blob[1:]))
    return json.loads(blob[1:])


def norm_doi(d: str | None) -> str | None:
    if not d:
        return None
    d = d.strip().lower()
    for p in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/",
              "http://dx.doi.org/", "doi.org/", "doi:"):
        if d.startswith(p):
            d = d[len(p):]
    return d.strip() or None


def norm_orcid(o: str | None) -> str | None:
    if not o:
        return None
    o = o.strip().upper().replace("HTTPS://ORCID.ORG/", "").replace("HTTP://ORCID.ORG/", "")
    return o if re.fullmatch(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]", o) else None


def norm_ror(r: str | None) -> str | None:
    if not r:
        return None
    return r.strip().lower().removeprefix("https://ror.org/").removeprefix("ror.org/") or None


def oa_strip(u: str | None) -> str | None:
    return u.rsplit("/", 1)[-1] if u else None


class Sink:
    """Buffered ParquetWriter: fixed schema, flushes every `batch` rows."""

    def __init__(self, name: str, schema: pa.Schema, batch: int = 500_000):
        self.path = f"{OUT}/{name}.parquet"
        self.schema = schema
        self.batch = batch
        self.rows: list[dict] = []
        self.writer: pq.ParquetWriter | None = None
        self.count = 0

    def add(self, row: dict):
        self.rows.append(row)
        self.count += 1
        if len(self.rows) >= self.batch:
            self.flush()

    def flush(self):
        if not self.rows:
            return
        tbl = pa.Table.from_pylist(self.rows, schema=self.schema)
        if self.writer is None:
            self.writer = pq.ParquetWriter(self.path, self.schema, compression="zstd")
        self.writer.write_table(tbl)
        self.rows = []

    def close(self):
        self.flush()
        if self.writer is None:  # write an empty file so DuckDB finds the table
            self.writer = pq.ParquetWriter(self.path, self.schema, compression="zstd")
        self.writer.close()
        print(f"  {self.path.split('/')[-1]:32s} {self.count:>10,} rows")


S = lambda *names: pa.schema([(n, pa.string()) for n in names])  # noqa: E731


def _with(schema: pa.Schema, **typed) -> pa.Schema:
    for n, t in typed.items():
        schema = schema.append(pa.field(n, t))
    return schema


# ---------------------------------------------------------------------------
# Pure
# ---------------------------------------------------------------------------

def extract_pure(con):
    out = Sink("src_pure_output", _with(S("uuid", "type_tail", "title", "doi", "status"),
                                        year=pa.int32(), n_authors=pa.int32()))
    auth = Sink("src_pure_authorship", _with(S("output_uuid", "person_uuid", "ext_person_uuid",
                                               "first_name", "last_name", "role"),
                                             seq=pa.int32(), corresponding=pa.bool_()))
    auth_org = Sink("src_pure_authorship_org", _with(S("output_uuid", "org_uuid"), seq=pa.int32()))

    for (blob,) in con.execute(
        "SELECT payload FROM http WHERE source='research-portal.uu.nl' "
        "AND url LIKE '%research-outputs%' AND payload IS NOT NULL"
    ):
        for it in _dec(blob).get("items") or []:
            uuid = it["uuid"]
            parts = ((it.get("type") or {}).get("uri", "")).rstrip("/").split("/")
            doi = None
            for ev in it.get("electronicVersions") or []:
                doi = doi or norm_doi(ev.get("doi"))
            year, status = None, None
            for ps in it.get("publicationStatuses") or []:
                if ps.get("current") or year is None:
                    year = (ps.get("publicationDate") or {}).get("year")
                    status = (ps.get("publicationStatus") or {}).get("uri", "").rsplit("/", 1)[-1]
                if ps.get("current"):
                    break
            pas = it.get("personAssociations") or []
            out.add({"uuid": uuid, "type_tail": "/".join(parts[-2:]),
                     "title": (it.get("title") or {}).get("value"),
                     "doi": doi, "status": status, "year": year, "n_authors": len(pas)})
            for seq, pa_ in enumerate(pas):
                name = pa_.get("name") or {}
                auth.add({
                    "output_uuid": uuid, "seq": seq,
                    "person_uuid": (pa_.get("person") or {}).get("uuid"),
                    "ext_person_uuid": (pa_.get("externalPerson") or {}).get("uuid"),
                    "first_name": name.get("firstName"), "last_name": name.get("lastName"),
                    "role": ((pa_.get("personRole") or {}).get("uri") or "").rsplit("/", 1)[-1],
                    "corresponding": bool(pa_.get("correspondingAuthor")),
                })
                for ou in pa_.get("organisationalUnits") or []:
                    if ou.get("uuid"):
                        auth_org.add({"output_uuid": uuid, "seq": seq, "org_uuid": ou["uuid"]})
    for s in (out, auth, auth_org):
        s.close()


def _loc_text(obj: dict | None) -> str | None:
    for loc in (obj or {}).get("text") or []:
        if loc.get("locale", "").startswith("en"):
            return loc.get("value")
    for loc in (obj or {}).get("text") or []:
        return loc.get("value")
    return None


def extract_pure_persons(con):
    pers = Sink("src_pure_person", S("uuid", "first_name", "last_name", "orcid"))
    ids = Sink("src_pure_person_id", S("person_uuid", "id_type", "value"))
    aff = Sink("src_pure_person_affil", S("person_uuid", "org_uuid", "start_date", "end_date"))

    for (blob,) in con.execute(
        "SELECT payload FROM http WHERE source='research-portal.uu.nl' "
        "AND url LIKE '%persons%' AND payload IS NOT NULL"
    ):
        for it in _dec(blob).get("items") or []:
            uuid = it["uuid"]
            name = it.get("name") or {}
            pers.add({"uuid": uuid, "first_name": name.get("firstName"),
                      "last_name": name.get("lastName"),
                      "orcid": norm_orcid(it.get("orcid"))})
            for rec in it.get("ids") or []:
                t = ((rec.get("type") or {}).get("uri") or "").rsplit("/", 1)[-1]
                v = (rec.get("value") or {}).get("value")
                if t and v:
                    ids.add({"person_uuid": uuid, "id_type": t, "value": str(v)})
            for sa in it.get("staffOrganisationAssociations") or []:
                ou = (sa.get("organisationalUnit") or {}).get("uuid")
                if ou:
                    p = sa.get("period") or {}
                    aff.add({"person_uuid": uuid, "org_uuid": ou,
                             "start_date": (p.get("startDate") or "")[:10] or None,
                             "end_date": (p.get("endDate") or "")[:10] or None})
    for s in (pers, ids, aff):
        s.close()


def extract_pure_orgs(con):
    org = Sink("src_pure_org", S("uuid", "name", "type_label", "parent_uuid"))
    for (blob,) in con.execute(
        "SELECT payload FROM http WHERE source='research-portal.uu.nl' "
        "AND url LIKE '%organisational-units%' AND payload IS NOT NULL"
    ):
        for it in _dec(blob).get("items") or []:
            parents = it.get("parents") or []
            org.add({"uuid": it["uuid"], "name": _loc_text(it.get("name")),
                     "type_label": _loc_text((it.get("type") or {}).get("term")),
                     "parent_uuid": parents[0]["uuid"] if parents else None})
    org.close()


def extract_pure_datasets(con):
    ds = Sink("src_pure_dataset", _with(S("uuid", "doi", "title"), year=pa.int32()))
    dsa = Sink("src_pure_dataset_person", _with(S("dataset_uuid", "person_uuid", "ext_person_uuid",
                                                  "first_name", "last_name", "role"), seq=pa.int32()))
    for (blob,) in con.execute(
        "SELECT payload FROM http WHERE source='research-portal.uu.nl' "
        "AND url LIKE '%datasets%' AND payload IS NOT NULL"
    ):
        for it in _dec(blob).get("items") or []:
            ds.add({"uuid": it["uuid"], "doi": norm_doi(it.get("doi")),
                    "title": (it.get("title") or {}).get("value") or _loc_text(it.get("title")),
                    "year": (it.get("publicationDate") or {}).get("year")})
            for seq, pa_ in enumerate(it.get("personAssociations") or []):
                name = pa_.get("name") or {}
                dsa.add({"dataset_uuid": it["uuid"], "seq": seq,
                         "person_uuid": (pa_.get("person") or {}).get("uuid"),
                         "ext_person_uuid": (pa_.get("externalPerson") or {}).get("uuid"),
                         "first_name": name.get("firstName"), "last_name": name.get("lastName"),
                         "role": ((pa_.get("personRole") or {}).get("uri") or "").rsplit("/", 1)[-1]})
    ds.close()
    dsa.close()


# ---------------------------------------------------------------------------
# OpenAlex
# ---------------------------------------------------------------------------

def _oa_abstract(inv: dict | None) -> str | None:
    if not inv:
        return None
    pos = [(p, w) for w, ps in inv.items() for p in ps]
    if not pos:
        return None
    pos.sort()
    return " ".join(w for _, w in pos)


def extract_openalex(con):
    work = Sink("src_oa_work", _with(
        S("key", "doi", "title", "type", "venue", "venue_issn", "venue_type",
          "oa_status", "abstract", "topic_id", "topic_name",
          "subfield_id", "subfield_name", "field_id", "field_name",
          "domain_id", "domain_name"),
        year=pa.int32(), is_oa=pa.bool_(), topic_score=pa.float32(), n_authors=pa.int32()))
    auth = Sink("src_oa_authorship", _with(
        S("work_key", "author_id", "display_name", "orcid", "position", "raw_name"),
        seq=pa.int32(), corresponding=pa.bool_()))
    inst = Sink("src_oa_author_inst", _with(
        S("work_key", "inst_id", "ror", "inst_name", "country", "inst_type"), seq=pa.int32()))

    seen = set()
    for (blob,) in con.execute(
        "SELECT payload FROM http WHERE source='api.openalex.org' "
        "AND url LIKE '%works%' AND url LIKE '%select=%' AND payload IS NOT NULL"
    ):
        for w in _dec(blob).get("results") or []:
            doi = norm_doi(w.get("doi"))
            title = w.get("title") or ""
            year = w.get("publication_year")
            key = doi or "oa:" + hashlib.sha1(f"{title.lower()}|{year}".encode()).hexdigest()[:16]
            if key in seen:  # harvest pages can overlap on year boundaries
                continue
            seen.add(key)
            loc = w.get("primary_location") or {}
            src = loc.get("source") or {}
            t = w.get("primary_topic") or {}
            oa = w.get("open_access") or {}
            auths = w.get("authorships") or []
            work.add({
                "key": key, "doi": doi, "title": title, "type": w.get("type"),
                "venue": src.get("display_name"), "venue_issn": src.get("issn_l"),
                "venue_type": src.get("type"), "oa_status": oa.get("oa_status"),
                "abstract": _oa_abstract(w.get("abstract_inverted_index")),
                "topic_id": oa_strip(t.get("id")), "topic_name": t.get("display_name"),
                "subfield_id": oa_strip((t.get("subfield") or {}).get("id")),
                "subfield_name": (t.get("subfield") or {}).get("display_name"),
                "field_id": oa_strip((t.get("field") or {}).get("id")),
                "field_name": (t.get("field") or {}).get("display_name"),
                "domain_id": oa_strip((t.get("domain") or {}).get("id")),
                "domain_name": (t.get("domain") or {}).get("display_name"),
                "year": year, "is_oa": bool(oa.get("is_oa")),
                "topic_score": t.get("score"), "n_authors": len(auths),
            })
            for seq, a in enumerate(auths):
                au = a.get("author") or {}
                auth.add({"work_key": key, "seq": seq,
                          "author_id": oa_strip(au.get("id")),
                          "display_name": au.get("display_name"),
                          "orcid": norm_orcid(au.get("orcid")),
                          "position": a.get("author_position"),
                          "raw_name": a.get("raw_author_name"),
                          "corresponding": bool(a.get("is_corresponding"))})
                for i in a.get("institutions") or []:
                    inst.add({"work_key": key, "seq": seq,
                              "inst_id": oa_strip(i.get("id")),
                              "ror": norm_ror(i.get("ror")),
                              "inst_name": i.get("display_name"),
                              "country": i.get("country_code"),
                              "inst_type": i.get("type")})
    for s in (work, auth, inst):
        s.close()


# ---------------------------------------------------------------------------
# ROR
# ---------------------------------------------------------------------------

def extract_ror(con):
    org = Sink("src_ror", _with(
        S("ror", "name", "country", "country_code", "city", "org_type",
          "status", "wikidata", "grid"), established=pa.int32()))
    rel = Sink("src_ror_rel", S("ror", "rel_type", "other_ror"))
    alias = Sink("src_ror_name", S("ror", "name", "name_type", "lang"))

    for (blob,) in con.execute(
        "SELECT payload FROM http WHERE source='api.ror.org' AND payload IS NOT NULL"
    ):
        d = _dec(blob)
        ror = norm_ror(d.get("id"))
        if not ror:
            continue
        display = None
        for nm in d.get("names") or []:
            types = nm.get("types") or []
            if "ror_display" in types:
                display = nm.get("value")
            elif nm.get("value"):
                alias.add({"ror": ror, "name": nm["value"],
                           "name_type": ",".join(types), "lang": nm.get("lang")})
        geo = ((d.get("locations") or [{}])[0]).get("geonames_details") or {}
        wikidata = grid = None
        for ext in d.get("external_ids") or []:
            if ext.get("type") == "wikidata":
                wikidata = ext.get("preferred") or (ext.get("all") or [None])[0]
            elif ext.get("type") == "grid":
                grid = ext.get("preferred") or (ext.get("all") or [None])[0]
        org.add({"ror": ror, "name": display,
                 "country": geo.get("country_name"), "country_code": geo.get("country_code"),
                 "city": geo.get("name"),
                 "org_type": (d.get("types") or [None])[0], "status": d.get("status"),
                 "wikidata": wikidata, "grid": grid, "established": d.get("established")})
        for r in d.get("relationships") or []:
            other = norm_ror(r.get("id"))
            if other:
                rel.add({"ror": ror, "rel_type": r.get("type"), "other_ror": other})
    for s in (org, rel, alias):
        s.close()


# ---------------------------------------------------------------------------
# ORCID
# ---------------------------------------------------------------------------

def extract_orcid(con):
    pers = Sink("src_orcid_person", S("orcid", "given", "family", "credit_name", "other_names"))
    extid = Sink("src_orcid_extid", S("orcid", "id_type", "value"))
    emp = Sink("src_orcid_employment", _with(
        S("orcid", "org_name", "dept", "role", "country", "disambig_id", "disambig_source"),
        start_year=pa.int32(), end_year=pa.int32()))
    wdoi = Sink("src_orcid_work_doi", S("orcid", "doi"), batch=1_000_000)
    kw = Sink("src_orcid_keyword", S("orcid", "keyword"))

    for (blob,) in con.execute(
        # Both ORCID hosts: member API (api.) and public API (pub.) store the
        # same record shape; which one populated bronze depends on ORCID_API_BASE.
        "SELECT payload FROM http WHERE source IN ('api.orcid.org', 'pub.orcid.org') "
        "AND payload IS NOT NULL"
    ):
        d = _dec(blob)
        if not isinstance(d, dict):
            continue
        orcid = ((d.get("orcid-identifier") or {}).get("path"))
        orcid = norm_orcid(orcid)
        if not orcid:
            continue
        p = d.get("person") or {}
        nm = p.get("name") or {}
        others = [o.get("content") for o in (p.get("other-names") or {}).get("other-name") or []
                  if o.get("content")]
        pers.add({"orcid": orcid,
                  "given": ((nm.get("given-names") or {}).get("value")),
                  "family": ((nm.get("family-name") or {}).get("value")),
                  "credit_name": ((nm.get("credit-name") or {}).get("value")),
                  "other_names": "; ".join(others) or None})
        for e in (p.get("external-identifiers") or {}).get("external-identifier") or []:
            if e.get("external-id-type") and e.get("external-id-value"):
                extid.add({"orcid": orcid, "id_type": e["external-id-type"],
                           "value": str(e["external-id-value"])})
        for k in (p.get("keywords") or {}).get("keyword") or []:
            if k.get("content"):
                kw.add({"orcid": orcid, "keyword": k["content"]})
        acts = d.get("activities-summary") or {}
        for g in (acts.get("employments") or {}).get("affiliation-group") or []:
            for s in g.get("summaries") or []:
                es = s.get("employment-summary") or {}
                o = es.get("organization") or {}
                dis = o.get("disambiguated-organization") or {}
                sd = es.get("start-date") or {}
                ed = es.get("end-date") or {}
                emp.add({"orcid": orcid, "org_name": o.get("name"),
                         "dept": es.get("department-name"), "role": es.get("role-title"),
                         "country": (o.get("address") or {}).get("country"),
                         "disambig_id": dis.get("disambiguated-organization-identifier"),
                         "disambig_source": dis.get("disambiguation-source"),
                         "start_year": int(((sd.get("year") or {}).get("value") or 0)) or None,
                         "end_year": int(((ed.get("year") or {}).get("value") or 0)) or None})
        for g in (acts.get("works") or {}).get("group") or []:
            for e in (g.get("external-ids") or {}).get("external-id") or []:
                if e.get("external-id-type") == "doi":
                    doi = norm_doi(((e.get("external-id-normalized") or {}).get("value"))
                                   or e.get("external-id-value"))
                    if doi:
                        wdoi.add({"orcid": orcid, "doi": doi})
    for s in (pers, extid, emp, wdoi, kw):
        s.close()


# ---------------------------------------------------------------------------
# Yoda (DataCite OAI XML) + RSD
# ---------------------------------------------------------------------------

def _xml_findall(el, local):
    return [e for e in el.iter() if e.tag.endswith("}" + local) or e.tag == local]


def _xml_first_text(el, local):
    for e in _xml_findall(el, local):
        if e.text and e.text.strip():
            return e.text.strip()
    return None


def extract_yoda(con):
    ds = Sink("src_yoda", _with(S("doi", "title", "abstract", "language"), year=pa.int32()))
    cr = Sink("src_yoda_person", S("doi", "name", "given", "family", "orcid", "affiliation", "role"))

    for (blob,) in con.execute(
        "SELECT payload FROM http WHERE source='oai.datacite.org' AND payload IS NOT NULL"
    ):
        records = _dec(blob)
        if not isinstance(records, list):
            continue
        for xml_str in records:
            try:
                root = ET.fromstring(xml_str)
            except ET.ParseError:
                continue
            doi = norm_doi(_xml_first_text(root, "identifier"))
            if not doi:
                continue
            abstract = None
            for de in _xml_findall(root, "description"):
                if de.get("descriptionType") == "Abstract" and de.text:
                    abstract = de.text.strip()
                    break
            year = _xml_first_text(root, "publicationYear")
            ds.add({"doi": doi, "title": _xml_first_text(root, "title"),
                    "abstract": abstract, "language": _xml_first_text(root, "language"),
                    "year": int(year) if year and year.isdigit() else None})

            def _person(el, role):
                name = _xml_first_text(el, "creatorName") or _xml_first_text(el, "contributorName")
                orcid = None
                for ni in _xml_findall(el, "nameIdentifier"):
                    if "orcid" in (ni.get("nameIdentifierScheme") or "").lower():
                        orcid = norm_orcid(ni.text)
                cr.add({"doi": doi, "name": name,
                        "given": _xml_first_text(el, "givenName"),
                        "family": _xml_first_text(el, "familyName"),
                        "orcid": orcid,
                        "affiliation": _xml_first_text(el, "affiliation"), "role": role})

            for el in _xml_findall(root, "creator"):
                _person(el, "creator")
            for el in _xml_findall(root, "contributor"):
                _person(el, el.get("contributorType") or "contributor")
    ds.close()
    cr.close()


def extract_rsd(con):
    sw = Sink("src_rsd", _with(S("slug", "brand_name", "concept_doi", "license"),
                               first_year=pa.int32()))
    co = Sink("src_rsd_person", S("slug", "orcid", "given", "family", "affiliation"))

    for (blob,) in con.execute(
        "SELECT payload FROM http WHERE source='research-software-directory.org' "
        "AND payload IS NOT NULL"
    ):
        d = _dec(blob)
        entries = []
        if isinstance(d, list):
            for org in d:
                entries.extend(org.get("software") or [])
        for s in entries:
            years = [m.get("publication_year")
                     for m in ((s.get("release") or {}).get("mention") or [])
                     if m.get("publication_year")]
            lic = (s.get("license_for_software") or [{}])[0].get("license")
            sw.add({"slug": s.get("slug"), "brand_name": s.get("brand_name"),
                    "concept_doi": norm_doi(s.get("concept_doi")), "license": lic,
                    "first_year": min(years) if years else None})
            for c in s.get("contributor") or []:
                co.add({"slug": s.get("slug"), "orcid": norm_orcid(c.get("orcid")),
                        "given": c.get("given_names"), "family": c.get("family_names"),
                        "affiliation": c.get("affiliation")})
    sw.close()
    co.close()


# ---------------------------------------------------------------------------
# Embeddings (bronze embed cache -> parquet, vectors as binary)
# ---------------------------------------------------------------------------

def extract_embed(con):
    emb = Sink("src_embed", _with(S("key", "model", "text"), dim=pa.int32(), vec=pa.binary()),
               batch=50_000)
    for key, model, dim, vec, text in con.execute(
        "SELECT key, model, dim, vec, text FROM embed"
    ):
        emb.add({"key": key, "model": model, "text": text, "dim": dim, "vec": vec})
    emb.close()


STEPS = [
    ("pure outputs", extract_pure),
    ("pure persons", extract_pure_persons),
    ("pure orgs", extract_pure_orgs),
    ("pure datasets", extract_pure_datasets),
    ("openalex", extract_openalex),
    ("ror", extract_ror),
    ("orcid", extract_orcid),
    ("yoda", extract_yoda),
    ("rsd", extract_rsd),
    ("embed", extract_embed),
]


def main():
    os.makedirs(OUT, exist_ok=True)
    con = sqlite3.connect(f"file:{BRONZE}?mode=ro&immutable=1", uri=True)
    only = set(sys.argv[1:])
    t0 = time.time()
    for name, fn in STEPS:
        if only and name not in only:
            continue
        t = time.time()
        print(f"== {name} ==", flush=True)
        fn(con)
        print(f"   done in {time.time() - t:.1f}s", flush=True)
    print(f"ALL DONE in {time.time() - t0:.1f}s -> {OUT}")


if __name__ == "__main__":
    main()
