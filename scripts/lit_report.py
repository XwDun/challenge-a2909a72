"""Rendering: human-readable report, query log, screening table, console digest."""

from __future__ import annotations

import csv
import json
import os
from typing import Any, Dict, List


def _short(text: Any, n: int) -> str:
    s = str(text or "").replace("\n", " ").replace("|", "/")
    return s if len(s) <= n else s[: n - 1] + "…"


def write_queries_jsonl(rounds: List[Dict[str, Any]], plan: Dict[str, Any], path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for item in rounds:
            row = {
                "round": item.get("round"),
                "name": item.get("name"),
                "query_terms": item.get("terms"),
                "term_count": item.get("term_count"),
                "weighting": item.get("weighting"),
                "note": item.get("note"),
                "records_scored": item.get("records_scored"),
                "records_nonzero": item.get("records_nonzero"),
            }
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        fh.write(json.dumps({
            "round": "facets",
            "name": "facet_definition",
            "facets": plan.get("facets"),
            "base_terms": plan.get("base_terms"),
            "quoted_phrases": plan.get("quoted"),
        }, ensure_ascii=False) + "\n")


def write_records_jsonl(ranked: List[Dict[str, Any]], path: str, limit: int = 300) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for item in ranked[:limit]:
            rec = item["record"]
            fh.write(json.dumps({
                "rid": rec.get("rid"),
                "title": rec.get("title"),
                "authors": rec.get("authors"),
                "year": rec.get("year"),
                "venue": rec.get("venue"),
                "doi": rec.get("doi"),
                "type": rec.get("type"),
                "abstract": (rec.get("abstract") or "")[:1200],
                "sources": rec.get("sources"),
                "score": round(item["score"], 4),
                "winning_round": item.get("best_round"),
                "evidence": item.get("evidence"),
                "graph": item.get("graph"),
                "conflicts": rec.get("conflicts") or [],
            }, ensure_ascii=False) + "\n")


def write_screening_csv(ranked: List[Dict[str, Any]], top_k: int, path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["rank", "decision", "score", "year", "doi", "title", "reason"])
        for pos, item in enumerate(ranked, 1):
            rec = item["record"]
            decision = "included" if pos <= top_k else "ranked_below_top_k"
            reason = (item.get("evidence") or {}).get("winning_round", "")
            writer.writerow([
                pos, decision, round(item["score"], 4), rec.get("year") or "",
                rec.get("doi") or "", rec.get("title") or "", reason,
            ])


def write_markdown(result: Dict[str, Any], path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    cands = result.get("candidates") or []
    rounds = (result.get("query_plan") or {}).get("rounds") or []
    plan = result.get("query_plan") or {}
    lines: List[str] = []
    lines.append(f"# Literature retrieval report — {result.get('case_id')}")
    lines.append("")
    lines.append(f"**Status:** {result.get('status')}  ")
    lines.append(f"**Question:** {_short(result.get('research_question'), 500)}")
    lines.append("")
    lines.append("## Scope and corpus")
    lines.append("")
    scope = result.get("scope") or {}
    lines.append(f"- Corpus files: {len(scope.get('corpus_files') or [])}; unique records: {scope.get('corpus_records')}")
    lines.append(f"- Year filter: {(scope.get('year_filter') or {}).get('from')} .. {(scope.get('year_filter') or {}).get('to')}")
    lines.append(f"- Assumption: {scope.get('assumption')}")
    lines.append("")
    lines.append("## Query plan")
    lines.append("")
    lines.append("| round | name | terms | scored | non-zero | note |")
    lines.append("|---|---|---|---|---|---|")
    for r in rounds:
        lines.append(f"| {r.get('round')} | {r.get('name')} | {r.get('term_count')} | {r.get('records_scored')} | {r.get('records_nonzero')} | {_short(r.get('note'), 80)} |")
    lines.append("")
    facets = plan.get("facets") or []
    if facets:
        lines.append("Facets: " + "; ".join(f"`{_short(f.get('text'), 90)}`" for f in facets))
        lines.append("")
    lines.append("## Ranked candidates")
    lines.append("")
    lines.append("| # | year | first author | title | venue | DOI | score | evidence |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for c in cands:
        first = (c.get("authors") or [""])[0] if c.get("authors") else ""
        ev = c.get("relevance_evidence") or {}
        evid = ", ".join(ev.get("matched_terms") or [])[:60]
        lines.append(
            f"| {c.get('rank')} | {c.get('year') or ''} | {_short(first, 28)} | {_short(c.get('title'), 110)} | "
            f"{_short(c.get('venue'), 40)} | {c.get('doi') or ''} | {c.get('score_0_100')} | {_short(evid, 60)} |"
        )
    lines.append("")
    lines.append("## Per-record traceability")
    lines.append("")
    for c in cands[:12]:
        ev = c.get("relevance_evidence") or {}
        loc = c.get("source_locator") or {}
        lines.append(f"### {c.get('rank')}. {c.get('title')}")
        lines.append("")
        lines.append(f"- Year / venue: {c.get('year')} / {c.get('venue') or 'n/a'}")
        lines.append(f"- DOI: {c.get('doi') or 'n/a'}")
        lines.append(f"- Locator: `{loc.get('file')}` {loc.get('pointer') or ''}".rstrip())
        lines.append(f"- Score: {c.get('score_0_100')} ({ev.get('winning_round')} round)")
        lines.append(f"- Matched terms: {', '.join(ev.get('matched_terms') or []) or 'n/a'}")
        if ev.get("quote"):
            lines.append(f"- Quote: “{_short(ev.get('quote'), 260)}”")
        if c.get("metadata", {}).get("missing"):
            lines.append(f"- Missing metadata: {', '.join(c['metadata']['missing'])}")
        lines.append("")
    lines.append("## Deduplication")
    lines.append("")
    dedup = result.get("deduplication") or {}
    lines.append(f"- Merges: {dedup.get('merges')}; keys: {', '.join(dedup.get('keys') or [])}")
    for m in (dedup.get("merge_log") or [])[:5]:
        lines.append(f"- “{_short(m.get('merged_title'), 90)}” → “{_short(m.get('into_title'), 90)}” ({m.get('reason')})")
    lines.append("")
    lines.append("## Coverage and gaps")
    lines.append("")
    cov = result.get("coverage") or {}
    lines.append(f"- Facet coverage: {cov.get('facet_coverage')}")
    for f in cov.get("facets") or []:
        mark = "covered" if f.get("covered") else "NOT covered"
        lines.append(f"- [{mark}] {_short(f.get('facet'), 140)} (best rank {f.get('best_rank')})")
    lines.append("")
    lines.append("## Uncertainty")
    lines.append("")
    for u in result.get("uncertainty") or []:
        lines.append(f"- {u}")
    lines.append("")
    lines.append("## Self-check")
    lines.append("")
    for k, v in (result.get("metrics") or {}).items():
        lines.append(f"- {k}: {v}")
    lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def console_digest(result: Dict[str, Any], max_rows: int = 8) -> str:
    cands = result.get("candidates") or []
    out: List[str] = []
    out.append(f"case={result.get('case_id')} status={result.get('status')} candidates={len(cands)}")
    plan = result.get("query_plan") or {}
    out.append(f"terms={len(plan.get('matched_base_terms') or plan.get('base_terms') or [])}"
               f"/{len(plan.get('base_terms') or [])} expansions={len(plan.get('expansion') or {})} "
               f"facets={len(plan.get('facets') or [])} rounds={len(plan.get('rounds') or [])}")
    for c in cands[:max_rows]:
        out.append(f"{c.get('rank'):>2}. {c.get('year') or '----'} | {_short(c.get('title'), 96)} | "
                   f"{_short(c.get('doi') or 'no-doi', 40)} | {c.get('score_0_100')}")
    if len(cands) > max_rows:
        out.append(f"... {len(cands) - max_rows} more in result.json")
    unsure = result.get("uncertainty") or []
    if unsure:
        out.append("uncertainty: " + _short(unsure[0], 160))
    return "\n".join(out)
