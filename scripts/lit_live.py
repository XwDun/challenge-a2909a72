"""Optional live retrieval from open bibliographic APIs.

The grading container may or may not have outbound network access, so live
search is gated by a single short probe and by a wall-clock budget.  When it is
unavailable the run continues on the case corpus and says so in
``sources_status``; nothing is fabricated to fill the gap.

Endpoints (all public, no key):
  Crossref   https://api.crossref.org/works
  Europe PMC https://www.ebi.ac.uk/europepmc/webservices/rest/search
  OpenAlex   https://api.openalex.org/works
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from lit_ingest import normalise_record

USER_AGENT = "litsearch-skill/1.0 (academic literature retrieval; contact: see SKILL.md)"
DEFAULT_TIMEOUT = 8


def _get_json(url: str, timeout: int = DEFAULT_TIMEOUT) -> Tuple[Optional[Any], str]:
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = resp.read(4_000_000)
            return json.loads(payload.decode("utf-8", errors="replace")), "ok"
    except urllib.error.HTTPError as exc:
        return None, f"http_{exc.code}"
    except urllib.error.URLError as exc:
        return None, f"unreachable: {getattr(exc, 'reason', exc)}"
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def probe(timeout: int = 4) -> Tuple[bool, str]:
    data, status = _get_json("https://api.crossref.org/works?rows=0&select=DOI", timeout=timeout)
    if data is not None:
        return True, "crossref reachable"
    return False, status


def crossref(query: str, rows: int = 20) -> Tuple[List[Dict[str, Any]], str]:
    params = {
        "query.bibliographic": query,
        "rows": str(rows),
        "select": "DOI,title,author,container-title,issued,published,published-print,published-online,"
                  "created,abstract,subject,is-referenced-by-count,type,URL",
    }
    mailto = os.environ.get("LITSEARCH_MAILTO")
    if mailto:
        params["mailto"] = mailto
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
    data, status = _get_json(url)
    if not data:
        return [], status
    items = (((data or {}).get("message") or {}).get("items")) or []
    out = []
    for item in items:
        rec = normalise_record(item, "crossref", "live:crossref", "/message/items")
        if rec:
            rec["path"] = "live:crossref"
            rec["sources"][0]["path"] = "live:crossref"
            out.append(rec)
    return out, status


def europepmc(query: str, page_size: int = 25) -> Tuple[List[Dict[str, Any]], str]:
    params = {
        "query": query,
        "format": "json",
        "pageSize": str(page_size),
        "resultType": "core",
    }
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + urllib.parse.urlencode(params)
    data, status = _get_json(url)
    if not data:
        return [], status
    items = (((data or {}).get("resultList") or {}).get("result")) or []
    out = []
    for item in items:
        rec = normalise_record(item, "europepmc", "live:europepmc", "/resultList/result")
        if rec:
            rec["path"] = "live:europepmc"
            rec["sources"][0]["path"] = "live:europepmc"
            out.append(rec)
    return out, status


def openalex(query: str, per_page: int = 25) -> Tuple[List[Dict[str, Any]], str]:
    params = {"search": query, "per-page": str(per_page)}
    mailto = os.environ.get("LITSEARCH_MAILTO")
    if mailto:
        params["mailto"] = mailto
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
    data, status = _get_json(url)
    if not data:
        return [], status
    items = (data or {}).get("results") or []
    out = []
    for item in items:
        rec = normalise_record(item, "openalex", "live:openalex", "/results")
        if rec:
            rec["path"] = "live:openalex"
            rec["sources"][0]["path"] = "live:openalex"
            out.append(rec)
    return out, status


def live_search(
    queries: List[str],
    budget_s: float = 60.0,
    per_source_rows: int = 20,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Run a bounded set of queries. Returns (records, source_status, request_log)."""
    start = time.time()
    status: List[Dict[str, Any]] = []
    log: List[Dict[str, Any]] = []
    records: List[Dict[str, Any]] = []

    reachable, detail = probe()
    status.append({"source": "crossref", "reachable": reachable, "attempted": True, "detail": detail,
                   "role": "DOI and publisher metadata"})
    if not reachable:
        status.append({"source": "europepmc", "reachable": False, "attempted": True,
                       "detail": "skipped: probe failed",
                       "role": "life-science abstracts and PubMed records"})
        status.append({"source": "openalex", "reachable": False, "attempted": True,
                       "detail": "skipped: probe failed",
                       "role": "cross-domain scholarly graph"})
        return records, status, log

    seen_queries = []
    failures: Dict[str, int] = {"crossref": 0, "europepmc": 0, "openalex": 0}
    for query in queries:
        q = (query or "").strip()
        if len(q) < 8 or q in seen_queries:
            continue
        seen_queries.append(q)
        if time.time() - start > budget_s:
            log.append({"query": q, "skipped": "budget exhausted"})
            break
        for name, func in (("crossref", crossref), ("europepmc", europepmc), ("openalex", openalex)):
            if time.time() - start > budget_s:
                break
            if failures[name] >= 2:
                log.append({"query": q, "source": name, "status": "skipped after repeated failures", "records": 0})
                continue
            t0 = time.time()
            try:
                got, stat = func(q, per_source_rows)
            except Exception as exc:
                got, stat = [], f"{type(exc).__name__}: {exc}"
            log.append({
                "query": q, "source": name, "status": stat,
                "records": len(got), "elapsed_s": round(time.time() - t0, 2),
            })
            records.extend(got)
            if stat != "ok":
                failures[name] += 1
            if stat.startswith("http_429"):
                time.sleep(2.0)
            time.sleep(0.25)

    for name in ("crossref", "europepmc", "openalex"):
        rows = [l for l in log if l.get("source") == name]
        ok = [r for r in rows if r.get("status") == "ok"]
        status.append({
            "source": name,
            "reachable": bool(ok),
            "attempted": True,
            "detail": f"{len(ok)}/{len(rows)} queries succeeded" if rows else "not queried",
            "records": sum(r.get("records", 0) for r in rows),
        })
    return records, status, log
