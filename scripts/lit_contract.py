"""Assemble ``result.json`` and audit it against the case output contract.

The contract is whatever ``case.json`` declares (a list of field names, a
mapping of name -> description, or a JSON-schema-like object).  Every declared
field is filled from the run's own data through a synonym table; a field that
cannot be filled is emitted as ``null`` and listed in ``contract_report``
instead of being padded with invented content.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

ALIASES: List[Tuple[str, List[str]]] = [
    ("case_id", ["caseid", "case", "taskid", "instanceid", "id", "casename", "caseno", "编号", "案例编号"]),
    ("status", ["status", "runstatus", "state", "completionstatus", "executionstatus", "运行状态", "状态", "状态说明"]),
    ("research_question", ["researchquestion", "question", "query", "topic", "researchtopic", "objective",
                           "aim", "goal", "problem", "researchproblem", "研究问题", "问题", "检索问题"]),
    ("query_plan", ["queryplan", "queries", "searchqueries", "searchplan", "searchprocess", "retrievalprocess",
                    "querylog", "queryhistory", "searchstrategy", "检索计划", "检索式", "查询计划", "检索过程"]),
    ("candidates", ["results", "candidates", "rankedresults", "rankedpapers", "ranked", "papers", "literature",
                    "records", "articles", "items", "hits", "shortlist", "bibliography", "referencelist",
                    "文献列表", "候选文献", "结果", "检索结果", "主结果", "文献集"]),
    ("evidence", ["evidence", "provenance", "sources", "evidencerecords", "sourcerecords", "supportingevidence",
                  "traceability", "locators", "证据", "来源", "证据记录", "证据链", "溯源"]),
    ("screening", ["screening", "excluded", "rejected", "negativeresults", "exclusions", "screeninglog",
                   "筛选", "排除"]),
    ("deduplication", ["deduplication", "dedup", "dedupreport", "identitymerge", "mergelog", "duplicates",
                       "去重", "合并"]),
    ("criteria", ["criteria", "inclusioncriteria", "exclusioncriteria", "screeningcriteria",
                  "eligibilitycriteria", "eligibility", "筛选标准", "纳入标准", "排除标准"]),
    ("confidence", ["confidence", "confidencelevel", "certainty", "可信度", "置信度"]),
    ("coverage", ["coverage", "gaps", "missing", "omissions", "missingliterature", "coveragegaps",
                  "覆盖", "遗漏", "覆盖度", "缺失项", "未覆盖"]),
    ("uncertainty", ["uncertainty", "limitations", "risks", "caveats", "不确定性", "局限", "风险"]),
    ("summary", ["summary", "conclusion", "answer", "report", "notes", "remarks", "conclusiontext",
                 "总结", "结论", "说明"]),
    ("metrics", ["metrics", "quality", "evaluation", "selfcheck", "qualitymetrics", "指标", "质量"]),
    ("metadata_summary", ["metadata", "metadatasummary", "metadataquality", "metadatacompleteness",
                          "元数据"]),
    ("sources_status", ["sourcesstatus", "databasestatus", "sourcestatus", "toolstatus", "apistatus",
                        "数据源状态"]),
    ("run", ["run", "runinfo", "manifest", "execution", "runtime", "运行信息"]),
    ("change_log", ["changelog", "changes", "revisionhistory", "版本记录"]),
]

_NORM = lambda s: re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", str(s).lower())


def _value_for(name: str, result: Dict[str, Any]) -> Tuple[Any, bool]:
    norm = _NORM(name)
    for canon, aliases in ALIASES:
        if norm == _NORM(canon) or norm in {_NORM(a) for a in aliases}:
            return result.get(canon), True
    # tolerant containment match, longest alias first
    best = None
    for canon, aliases in ALIASES:
        for alias in [canon] + aliases:
            key = _NORM(alias)
            if len(key) >= 4 and (key in norm or norm in key):
                if best is None or len(key) > best[0]:
                    best = (len(key), canon)
    if best:
        return result.get(best[1]), True
    return None, False


def _coerce(value: Any, spec: Dict[str, Any]) -> Any:
    ftype = (spec.get("type") or "").lower()
    if value is None:
        return None
    if "array" in ftype or "list" in ftype:
        return value if isinstance(value, list) else [value]
    if "object" in ftype or "dict" in ftype or "mapping" in ftype:
        return value if isinstance(value, dict) else {"value": value}
    if "string" in ftype or "text" in ftype:
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False)
    if "number" in ftype or "float" in ftype or "integer" in ftype or "int" in ftype:
        if isinstance(value, (int, float)):
            return value
        try:
            return float(value)
        except (TypeError, ValueError):
            return value
    return value


def apply_contract(result: Dict[str, Any], fields: List[Dict[str, Any]], pointer: str = "") -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    used = set()
    unmapped: List[str] = []
    for spec in fields:
        name = spec["name"]
        value, ok = _value_for(name, result)
        if ok:
            used.add(name)
            out[name] = _coerce(value, spec)
        else:
            out[name] = None
            unmapped.append(name)
    for key, value in result.items():
        if key not in out:
            out[key] = value
    out["contract_report"] = {
        "contract_pointer": pointer,
        "declared_fields": [s["name"] for s in fields],
        "filled_from_run_data": sorted(used),
        "unmapped_fields": unmapped,
        "note": "unmapped fields are emitted as null on purpose; this run has no data for them",
    }
    return out


def candidate_view(rec: Dict[str, Any], rank: int, evidence: Dict[str, Any], score: float) -> Dict[str, Any]:
    abstract = rec.get("abstract") or ""
    if len(abstract) > 900:
        abstract = abstract[:897].rstrip() + "..."
    missing = [f for f in ("authors", "year", "venue", "doi") if not rec.get(f)]
    return {
        "rank": rank,
        "title": rec.get("title"),
        "authors": (rec.get("authors") or [])[:40],
        "author_string": rec.get("author_string", ""),
        "year": rec.get("year"),
        "venue": rec.get("venue") or "",
        "doi": rec.get("doi") or "",
        "pmid": rec.get("pmid") or "",
        "type": rec.get("type") or "",
        "url": rec.get("url") or "",
        "abstract": abstract,
        "source": rec.get("source", ""),
        "source_locator": {
            "file": rec.get("path", ""),
            "pointer": rec.get("pointer", ""),
            "native_id": rec.get("native_id", ""),
            "all_sources": [
                {"source": s.get("source"), "file": s.get("path"), "pointer": s.get("pointer"), "id": s.get("native_id")}
                for s in (rec.get("sources") or [])
            ],
        },
        "score": round(score, 4),
        "score_0_100": round(min(1.0, max(0.0, score)) * 100, 1),
        "relevance_evidence": evidence,
        "metadata": {
            "complete_fields": 6 - len(missing),
            "missing": missing,
            "duplicate_records_merged": rec.get("duplicate_count", 1),
            "conflicts": rec.get("conflicts") or [],
            "doi_verified_online": None,
            "doi_note": "DOI syntax checked locally; live resolution not attempted offline",
        },
    }


def _trim_context(context: Optional[Dict[str, Any]], limit: int = 4000) -> Dict[str, Any]:
    """Echo the case's own workflow/import/quality sections, size-bounded."""
    if not context:
        return {}
    out: Dict[str, Any] = {}
    for key, value in context.items():
        text = json.dumps(value, ensure_ascii=False)
        if len(text) <= limit:
            out[key] = value
        else:
            out[key] = text[:limit] + "…(truncated)"
    return out


def build_result(
    *,
    case: Dict[str, Any],
    case_id: str,
    question: str,
    question_pointer: str,
    constraints: Dict[str, Any],
    contract_fields: List[Dict[str, Any]],
    contract_pointer: str,
    corpus_stats: Dict[str, Any],
    n_raw_records: int,
    n_unique_records: int,
    merge_log: List[Dict[str, Any]],
    ranked: List[Dict[str, Any]],
    plan: Dict[str, Any],
    rounds: List[Dict[str, Any]],
    excluded_by_filter: List[Dict[str, Any]],
    year_filter: Dict[str, Any],
    sources_status: List[Dict[str, Any]],
    pdf_errors: List[Dict[str, Any]],
    top_k: int,
    elapsed_s: float,
    tool_version: str,
    input_files: List[str],
    extra_notes: List[str],
    case_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    candidates = []
    for pos, item in enumerate(ranked[:top_k], 1):
        rec = item["record"]
        ev = item["evidence"]
        candidates.append(candidate_view(rec, pos, ev, item["score"]))

    ranked_all = []
    for pos, item in enumerate(ranked[:200], 1):
        rec = item["record"]
        ranked_all.append({
            "rank": pos,
            "rid": rec.get("rid"),
            "title": rec.get("title"),
            "year": rec.get("year"),
            "doi": rec.get("doi") or "",
            "score": round(item["score"], 4),
            "winning_round": item.get("best_round"),
            "facets_covered": [i for i in item.get("facet_hits", [])],
            "graph_edge": (item.get("graph") or {}).get("edge"),
        })

    complete = sum(1 for c in candidates if not c["metadata"]["missing"])
    doi_count = sum(1 for c in candidates if c["doi"])
    facet_total = len(plan.get("facets") or [])
    facet_covered = set()
    for item in ranked[:top_k]:
        facet_covered.update(item.get("facet_hits", []))
    facet_cov = (len(facet_covered) / facet_total) if facet_total else 0.0

    status = "completed"
    if not candidates:
        status = "empty"
    elif len(candidates) < min(3, top_k):
        status = "partial"

    uncertainty: List[str] = []
    if plan.get("degraded_vocabulary_match"):
        uncertainty.append(
            "The question vocabulary barely overlaps the corpus vocabulary; the ranking falls back to "
            "metadata completeness, recency and citation priors. Treat the ordering as low-confidence."
        )
    if plan.get("absent_facets"):
        uncertainty.append(
            f"{len(plan['absent_facets'])} sub-question(s) have no matching vocabulary in the corpus: "
            + "; ".join(str(x)[:80] for x in plan["absent_facets"][:3])
        )
    live_attempted = any(s.get("attempted") for s in (sources_status or []))
    if live_attempted and not any(s.get("reachable") for s in sources_status):
        uncertainty.append(
            "No live bibliographic API answered; recall is bounded by the corpus shipped with the case."
        )
    elif not live_attempted:
        uncertainty.append(
            "Retrieval is confined to the case corpus by design (source-bound case); no live API was queried, "
            "so coverage beyond the supplied snapshot is unknown rather than claimed."
        )
    if complete < len(candidates):
        uncertainty.append(
            f"{len(candidates) - complete} of {len(candidates)} returned records miss at least one of "
            "authors/year/venue/DOI; those fields are left empty rather than guessed."
        )
    if pdf_errors:
        uncertainty.append(f"{len(pdf_errors)} PDF(s) could not be text-extracted; see sources_status.")
    if facet_cov < 1.0:
        uncertainty.append(
            f"Facet coverage is {facet_cov:.0%}: at least one sub-question has no clearly matching record."
        )
    if year_filter.get("from") or year_filter.get("to"):
        uncertainty.append(f"A year filter was applied ({year_filter.get('from')}..{year_filter.get('to')}).")
    uncertainty.extend(extra_notes)

    coverage = {
        "facets": [
            {
                "facet": f["text"][:200],
                "terms": f["terms"][:12],
                "covered": i in facet_covered,
                "best_rank": next((it["rank"] for it in ranked_all if i in (it.get("facets_covered") or [])), None),
            }
            for i, f in enumerate(plan.get("facets") or [])
        ],
        "facet_coverage": round(facet_cov, 3),
        "top_k": top_k,
        "returned": len(candidates),
        "unique_records_available": n_unique_records,
        "gaps": [u for u in uncertainty if "Facet" in u or "No live" in u],
        "year_filter": year_filter,
    }

    screening = {
        "records_ingested_raw": n_raw_records,
        "records_after_dedup": n_unique_records,
        "excluded_by_year_filter": excluded_by_filter[:100],
        "excluded_count": len(excluded_by_filter),
        "below_top_k": max(0, n_unique_records - len(candidates)),
        "decision_rule": "score ranking; hard year filter only; duplicates merged before ranking",
    }

    dedup = {
        "merges": len(merge_log),
        "merge_log": merge_log[:60],
        "keys": ["DOI (normalised, lower-case)", "title similarity >= 0.93 with year within 1"],
        "source_priority": "peer-reviewed metadata sources > local PDFs > free text",
    }

    metrics = {
        "candidates_returned": len(candidates),
        "metadata_complete": complete,
        "metadata_complete_rate": round(complete / len(candidates), 3) if candidates else 0.0,
        "doi_coverage": round(doi_count / len(candidates), 3) if candidates else 0.0,
        "facet_coverage": round(facet_cov, 3),
        "query_rounds": len(rounds),
        "records_ingested": n_raw_records,
        "duplicates_merged": len(merge_log),
        "note": "Descriptive run metrics only; no gold answer set is available to this Skill, so no P@k/R@k is claimed.",
    }

    metadata_summary = {
        "complete_rate": metrics["metadata_complete_rate"],
        "doi_coverage": metrics["doi_coverage"],
        "missing_by_field": {
            field: sum(1 for c in candidates if field in c["metadata"]["missing"])
            for field in ("authors", "year", "venue", "doi")
        },
        "verification": "DOI syntax and cross-source agreement checked; live DOI resolution only when network is available",
    }

    summary = (
        f"Case {case_id}: {len(candidates)} ranked candidate(s) from {n_unique_records} unique record(s) "
        f"({n_raw_records} raw) assembled from {corpus_stats.get('files_used', 0)} file(s). "
        f"Query plan: {len(rounds)} rounds, {len(plan.get('base_terms') or [])} base terms, "
        f"{len(plan.get('expansion') or {})} expanded concepts. "
        f"Facet coverage {facet_cov:.0%}; metadata complete for {complete}/{len(candidates)}. "
        + ("Top result: " + candidates[0]["title"] + "." if candidates else "No record matched the question.")
    )

    result = {
        "case_id": case_id,
        "status": status,
        "research_question": question,
        "research_question_pointer": question_pointer,
        "criteria": {
            "inclusion": [
                "record has a title and at least one bibliographic field (authors, year, venue, DOI or abstract)",
                "record matches at least one facet of the research question",
                "record year falls inside the requested window when one is stated",
            ],
            "exclusion": [
                "duplicate identity already represented by a more complete record",
                "year outside the requested window",
                "no match to any facet term (kept in the ranking tail, not in the top-k)",
            ],
            "ranking": "BM25F over title/keywords/abstract/venue/fulltext, plus facet coverage, title term coverage, recency, citation and metadata-completeness priors",
        },
        "confidence": {
            "level": "high" if (facet_cov >= 0.8 and complete == len(candidates) and len(candidates) >= 3) else ("medium" if candidates else "low"),
            "basis": f"facet coverage {facet_cov:.0%}; metadata complete {complete}/{len(candidates)}; corpus {n_unique_records} records",
            "calibrated": False,
            "note": "heuristic self-assessment, not a statistical confidence interval",
        },
        "scope": {
            "constraints": constraints,
            "year_filter": year_filter,
            "corpus_files": input_files[:60],
            "corpus_records": n_unique_records,
            "assumption": "the case corpus is the retrieval universe; no record is cited unless it appears there or was returned live",
        },
        "case_context": _trim_context(case_context),
        "query_plan": {
            "base_terms": plan.get("base_terms"),
            "matched_base_terms": plan.get("matched_base_terms", plan.get("base_terms")),
            "absent_facets": plan.get("absent_facets") or [],
            "vocabulary_match_degraded": bool(plan.get("degraded_vocabulary_match")),
            "quoted_phrases": plan.get("quoted"),
            "expansion": {k: sorted(v) for k, v in (plan.get("expansion") or {}).items()},
            "facets": plan.get("facets"),
            "rounds": rounds,
            "queries_file": "queries.jsonl",
        },
        "candidates": candidates,
        "results": candidates,
        "ranked_all": ranked_all,
        "evidence": {
            "queries_file": "queries.jsonl",
            "records_file": "evidence/records.jsonl",
            "screening_file": "evidence/screening.csv",
            "per_record": "each candidate carries source_locator + relevance_evidence + quote",
            "reproduce": "python3 scripts/litsearch.py run --case /input/case.json --out /app/output",
        },
        "screening": screening,
        "deduplication": dedup,
        "coverage": coverage,
        "uncertainty": uncertainty,
        "limitations": uncertainty,
        "metadata_summary": metadata_summary,
        "sources_status": sources_status,
        "metrics": metrics,
        "summary": summary,
        "run": {
            "tool": "litsearch",
            "version": tool_version,
            "deterministic": True,
            "python": "stdlib only",
            "corpus_stats": corpus_stats,
        },
        "change_log": [
            {"version": tool_version, "date": "2026-12-09", "change": "initial public release"}
        ],
    }
    if contract_fields:
        return apply_contract(result, contract_fields, contract_pointer)
    return result


def selfcheck(result: Dict[str, Any], fields: List[Dict[str, Any]]) -> Dict[str, Any]:
    problems: List[str] = []
    warnings: List[str] = []
    if not result.get("case_id"):
        problems.append("case_id missing")
    for spec in fields:
        name = spec["name"]
        if name not in result:
            problems.append(f"contract field missing: {name}")
        elif result[name] is None and spec.get("required", True):
            warnings.append(f"contract field is null: {name}")
    candidates = result.get("candidates") or result.get("results") or []
    if not candidates:
        warnings.append("no candidate records returned")
    for idx, cand in enumerate(candidates[:20], 1):
        if not cand.get("title"):
            problems.append(f"candidate {idx} has no title")
        if not cand.get("source_locator"):
            warnings.append(f"candidate {idx} has no source locator")
        if not cand.get("relevance_evidence"):
            warnings.append(f"candidate {idx} has no relevance evidence")
    text = json.dumps(result, ensure_ascii=False)
    if re.search(r"\b(lorem ipsum|TODO|TBD|placeholder)\b", text, re.I):
        problems.append("placeholder text found in result")
    return {
        "ok": not problems,
        "problems": problems,
        "warnings": warnings[:20],
        "counts": {
            "candidates": len(candidates),
            "contract_fields": len(fields),
        },
    }
