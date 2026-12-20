#!/usr/bin/env python3
"""litsearch — source-bound academic literature retrieval for agent harnesses.

Usage
-----
    python3 scripts/litsearch.py probe    --case /input/case.json
    python3 scripts/litsearch.py run      --case /input/case.json --out /app/output
    python3 scripts/litsearch.py summary  --result /app/output/result.json
    python3 scripts/litsearch.py selfcheck --case /input/case.json --result /app/output/result.json
    python3 scripts/litsearch.py demo     --out /tmp/litsearch-demo

Exit codes: 0 success (including an honest empty result), 2 strict-mode empty,
1 unexpected failure.  A failure never leaves a half-written result.json: the
file is written atomically after every stage has produced its data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import traceback
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import lit_case
import lit_contract
import lit_dedup
import lit_ingest
import lit_live
import lit_rank
import lit_report

VERSION = "1.0.0"
DEFAULT_SKILL_ROOT = os.path.dirname(HERE)


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _previous_output_dirs(root: str) -> List[str]:
    """Directories inside the case tree that already hold a litsearch run.

    A case whose output directory sits next to its materials would otherwise
    ingest its own earlier result.json on the next run.  Anything that carries
    our run_manifest.json marker is treated as output, never as evidence.
    """
    found: List[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {".git", "node_modules", "__pycache__"}]
        if "run_manifest.json" not in filenames:
            continue
        try:
            with open(os.path.join(dirpath, "run_manifest.json"), encoding="utf-8") as fh:
                manifest = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(manifest, dict) and manifest.get("tool") == "litsearch":
            found.append(os.path.abspath(dirpath))
    return found


def _find_case(explicit: Optional[str]) -> Optional[str]:
    candidates = []
    if explicit:
        candidates.append(explicit)
    candidates += [
        "/input/case.json",
        os.path.join(os.getcwd(), "case.json"),
        os.path.join(os.getcwd(), "input", "case.json"),
        "/app/input/case.json",
    ]
    env = os.environ.get("LITSEARCH_CASE")
    if env:
        candidates.insert(0, env)
    for path in candidates:
        if path and os.path.isfile(path):
            return os.path.abspath(path)
    return None


def _default_out() -> str:
    if os.path.isdir("/app"):
        return "/app/output"
    return os.path.abspath("output")


def _read_case(path: str) -> Tuple[Dict[str, Any], List[str]]:
    notes: List[str] = []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # tolerate JSONL or a file with a preamble
        data = None
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                data = obj
                notes.append("case file was parsed as JSONL; first object used")
                break
        if data is None:
            raise ValueError("case.json is not valid JSON")
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                notes.append("case file was a list; first object used")
                return item, notes
        raise ValueError("case file is an empty list")
    return data, notes


def _atomic_write_json(path: str, payload: Any) -> None:
    tmp = path + ".tmp"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _top_k(case: Dict[str, Any], constraints: Dict[str, Any], cli_value: Optional[int]) -> int:
    if cli_value:
        return max(1, min(200, int(cli_value)))
    for source in (constraints, case):
        for key in ("top_k", "topk", "max_results", "limit", "k", "n_results"):
            if key in source:
                try:
                    return max(1, min(200, int(source[key])))
                except (TypeError, ValueError):
                    pass
    return 15


# --------------------------------------------------------------------------
# pipeline
# --------------------------------------------------------------------------

def run_pipeline(args: argparse.Namespace) -> int:
    t_start = time.time()
    case_path = _find_case(args.case)
    if not case_path:
        print("[litsearch] FATAL: no case.json found (looked at --case, /input/case.json, ./case.json)", file=sys.stderr)
        return 1
    case, case_notes = _read_case(case_path)
    base_dir = os.path.dirname(case_path)
    out_dir = os.path.abspath(args.out or _default_out())
    notes: List[str] = list(case_notes)

    question, qptr = lit_case.find_question(case)
    if not question:
        notes.append("no research question field was detected; the run will rank on the task text if available")
    contract, cptr = lit_case.find_contract(case)
    contract_fields = lit_case.contract_fields(contract)
    constraints = lit_case.find_constraints(case)
    text_constraints = lit_case.parse_constraints_from_text(question)
    for key, value in text_constraints.items():
        constraints.setdefault(key, value)
    graph_raw, gptr = lit_case.find_graph(case)
    graph = lit_case.normalise_graph(graph_raw) if graph_raw else {"nodes": {}, "edges": []}
    if graph["nodes"]:
        notes.append(f"reference graph detected at {gptr}: {len(graph['nodes'])} nodes, {len(graph['edges'])} edges")
    case_context = lit_case.find_case_context(case)
    provided_queries = lit_case.find_provided_queries(case)
    if provided_queries:
        constraints["provided_queries"] = provided_queries
        notes.append(f"{len(provided_queries)} case-provided quer(ies) folded into the retrieval plan")

    top_k = _top_k(case, constraints, args.top_k)

    # corpus roots: the case directory is the authoritative input tree
    roots: List[str] = []
    for root in [base_dir] + list(args.roots or []):
        if root and os.path.isdir(root):
            roots.append(os.path.abspath(root))
    if os.path.isdir("/input") and os.path.abspath("/input") not in roots:
        roots.append("/input")
    # never ingest our own outputs; the skill tree is excluded only when the
    # case does not live inside it (the bundled example does)
    exclude = [out_dir]
    exclude.extend(_previous_output_dirs(base_dir))
    if not os.path.abspath(case_path).startswith(os.path.abspath(DEFAULT_SKILL_ROOT) + os.sep):
        exclude.append(DEFAULT_SKILL_ROOT)
    records, corpus_stats = lit_ingest.load_corpus(case, base_dir, roots, notes, exclude=exclude)
    n_raw = len(records)

    # optional live augmentation
    sources_status: List[Dict[str, Any]] = []
    live_log: List[Dict[str, Any]] = []
    live_mode = args.live
    if live_mode == "auto":
        # The official cases are source-bound: the supplied corpus is the
        # retrieval universe. Live querying is a fallback for runs whose case
        # ships little or no bibliographic material.
        live_mode = "on" if (len(records) < 5 and args.live_budget > 0) else "off"
    if live_mode == "on":
        plan_for_live = lit_rank.collect_query_terms(question, lit_rank.Glossary.load(args.glossary), constraints)
        queries: List[str] = []
        if question:
            queries.append(question[:280])
        for facet in (plan_for_live.get("facets") or [])[:2]:
            queries.append(" ".join(facet.get("terms", [])[:8]))
        live_records, sources_status, live_log = lit_live.live_search(queries, budget_s=args.live_budget)
        if live_records:
            records.extend(live_records)
        notes.append(f"live search: {len(live_records)} record(s) from "
                     f"{sum(1 for s in sources_status if s.get('reachable'))} reachable source(s)")
    else:
        reason = "live mode off" if args.live == "off" else (
            f"not queried: {len(records)} record(s) supplied by the case corpus")
        sources_status = [
            {"source": "crossref", "reachable": False, "attempted": False, "detail": reason, "role": "DOI metadata"},
            {"source": "europepmc", "reachable": False, "attempted": False, "detail": reason, "role": "life sciences"},
            {"source": "openalex", "reachable": False, "attempted": False, "detail": reason, "role": "cross-domain"},
        ]

    pdf_errors = [e for e in corpus_stats.get("errors", []) if "pdf" in str(e.get("error", "")).lower()]
    if not records:
        notes.append("corpus is empty: no bibliographic record could be read from the case files")
        unique: List[Dict[str, Any]] = []
        merge_log: List[Dict[str, Any]] = []
        ranked_items: List[Dict[str, Any]] = []
        plan = {"base_terms": lit_rank.content_tokens(question), "quoted": [], "expansion": {}, "facets": []}
        rounds: List[Dict[str, Any]] = []
        excluded_filter: List[Dict[str, Any]] = []
        year_filter = {"from": constraints.get("year_from"), "to": constraints.get("year_to")}
    else:
        unique, merge_log = lit_dedup.deduplicate(records)
        glossary = lit_rank.Glossary.load(args.glossary)
        ranking = lit_rank.rank_records(unique, question, constraints, glossary, graph)
        plan = ranking["plan"]
        rounds = ranking["rounds"]
        excluded_filter = ranking["excluded_by_filter"]
        year_filter = ranking["year_filter"]
        ranked_items = []
        for item in ranking["ranked"]:
            rec = unique[item["idx"]]
            evidence = lit_rank.make_evidence(rec, item, plan)
            ranked_items.append({
                "record": rec,
                "score": item["score"],
                "evidence": evidence,
                "best_round": item["best_round"],
                "facet_hits": item.get("facet_hits", []),
                "graph": item.get("graph"),
            })

    elapsed = time.time() - t_start
    input_files = sorted({
        s.get("path") for rec in unique for s in (rec.get("sources") or []) if s.get("path")
    })
    result = lit_contract.build_result(
        case=case,
        case_id=lit_case.case_id(case),
        question=question,
        question_pointer=qptr,
        constraints=constraints,
        contract_fields=contract_fields,
        contract_pointer=cptr,
        corpus_stats=corpus_stats,
        n_raw_records=n_raw,
        n_unique_records=len(unique),
        merge_log=merge_log,
        ranked=ranked_items,
        plan=plan,
        rounds=rounds,
        excluded_by_filter=excluded_filter,
        year_filter=year_filter,
        sources_status=sources_status,
        pdf_errors=pdf_errors,
        top_k=top_k,
        elapsed_s=elapsed,
        tool_version=VERSION,
        input_files=input_files,
        extra_notes=notes,
        case_context=case_context,
    )

    # write everything
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError:
        fallback = os.path.abspath("output")
        notes.append(f"output directory {out_dir} was not writable; wrote to {fallback}")
        out_dir = fallback
        os.makedirs(out_dir, exist_ok=True)
    result_path = os.path.join(out_dir, "result.json")
    _atomic_write_json(result_path, result)
    lit_report.write_markdown(result, os.path.join(out_dir, "report.md"))
    lit_report.write_queries_jsonl(rounds, plan, os.path.join(out_dir, "queries.jsonl"))
    lit_report.write_records_jsonl(ranked_items, os.path.join(out_dir, "evidence", "records.jsonl"))
    lit_report.write_screening_csv(ranked_items, top_k, os.path.join(out_dir, "evidence", "screening.csv"))
    _atomic_write_json(os.path.join(out_dir, "evidence", "corpus_index.json"), [
        {
            "rid": rec.get("rid"), "title": rec.get("title"), "year": rec.get("year"),
            "doi": rec.get("doi"), "source": rec.get("source"), "path": rec.get("path"),
            "pointer": rec.get("pointer"), "sources": len(rec.get("sources") or []),
        }
        for rec in unique
    ])
    manifest = {
        "tool": "litsearch",
        "version": VERSION,
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "case_path": case_path,
        "case_sha256": _sha256(case_path),
        "out_dir": out_dir,
        "argv": sys.argv,
        "python": sys.version.split()[0],
        "elapsed_s": round(elapsed, 2),
        "result_sha256": _sha256(result_path),
        "counts": {
            "raw_records": n_raw,
            "unique_records": len(unique),
            "candidates": len(result.get("candidates") or []),
            "merges": len(merge_log),
        },
        "live": {"mode": live_mode, "log": live_log[:40], "sources": sources_status},
        "notes": notes,
    }
    _atomic_write_json(os.path.join(out_dir, "run_manifest.json"), manifest)

    # console digest (small on purpose: the harness has a token budget)
    print(lit_report.console_digest(result))
    print(f"outputs: {result_path} | report.md | queries.jsonl | evidence/")
    if notes:
        print("notes: " + "; ".join(n[:180] for n in notes[:4]))
    if args.strict and not (result.get("candidates") or []):
        return 2
    return 0


# --------------------------------------------------------------------------
# subcommands
# --------------------------------------------------------------------------

def cmd_probe(args: argparse.Namespace) -> int:
    case_path = _find_case(args.case)
    if not case_path:
        print(json.dumps({"error": "no case.json found"}, ensure_ascii=False, indent=2))
        return 1
    case, _ = _read_case(case_path)
    base_dir = os.path.dirname(case_path)
    summary = lit_case.probe_case(case, base_dir)
    contract, cptr = lit_case.find_contract(case)
    summary["contract_fields"] = lit_case.contract_fields(contract)
    roots = [base_dir] + list(args.roots or [])
    records, stats = lit_ingest.load_corpus(case, base_dir, [r for r in roots if os.path.isdir(r)], [])
    summary["corpus"] = {
        "records": len(records),
        "files_used": stats.get("files_used"),
        "files_scanned": stats.get("files_scanned"),
        "by_kind": stats.get("by_kind"),
        "errors": stats.get("errors", [])[:10],
    }
    summary["sample_titles"] = [r.get("title") for r in records[:5]]
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_baseline(args: argparse.Namespace) -> int:
    """Naive single-query ranking, for an honest side-by-side comparison.

    This is the 'base agent' behaviour in miniature: one lexical query, no
    glossary expansion, no facets, no feedback, no graph. It is not a substitute
    for the platform's own baseline run, but it lets a reviewer reproduce the
    delta on the same corpus.
    """
    case_path = _find_case(args.case)
    if not case_path:
        print("[litsearch] no case.json found", file=sys.stderr)
        return 1
    case, _ = _read_case(case_path)
    base_dir = os.path.dirname(case_path)
    question, _ = lit_case.find_question(case)
    constraints = lit_case.find_constraints(case)
    out_dir = os.path.abspath(args.out or _default_out())
    records, _stats = lit_ingest.load_corpus(case, base_dir, [base_dir], [], exclude=[out_dir])
    unique, _ = lit_dedup.deduplicate(records)
    if not unique:
        print("[litsearch] corpus empty; baseline has nothing to rank", file=sys.stderr)
        return 1
    glossary = lit_rank.Glossary.load(args.glossary)
    plan = lit_rank.collect_query_terms(question, glossary, constraints,
                                        cjk_mode=lit_rank._cjk_corpus(unique))
    index = lit_rank.Index(unique)
    terms = {t: 1.0 for t in plan["base_terms"] if t in index.df}
    scored = lit_rank.eval_round(index, terms, [], plan.get("quoted") or [], {"w_bm25": 1.0})
    order = sorted(range(len(scored)), key=lambda i: (-scored[i]["score"], unique[i].get("title") or ""))
    top_k = _top_k(case, constraints, args.top_k)
    rows = []
    for pos, idx in enumerate(order[:top_k], 1):
        rec = unique[idx]
        rows.append({
            "rank": pos, "title": rec.get("title"), "year": rec.get("year"),
            "doi": rec.get("doi") or "", "score": round(scored[idx]["score"], 4),
            "source": rec.get("source"),
        })
    os.makedirs(out_dir, exist_ok=True)
    payload = {
        "method": "baseline: single lexical query, no expansion/facets/feedback/graph",
        "case_id": lit_case.case_id(case),
        "research_question": question,
        "query_terms": sorted(terms.keys()),
        "candidates": rows,
        "note": "No precision/recall is computed here: this Skill has no gold labels. "
                "Compare this list with result.json's candidates on the same case.",
    }
    _atomic_write_json(os.path.join(out_dir, "baseline.json"), payload)
    print(f"baseline: {len(rows)} candidates, {len(terms)} terms -> {os.path.join(out_dir, 'baseline.json')}")
    for row in rows[:5]:
        print(f"{row['rank']:>2}. {row['year'] or '----'} | {(row['title'] or '')[:80]}")
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    path = args.result or os.path.join(_default_out(), "result.json")
    if not os.path.isfile(path):
        print(f"[litsearch] no result at {path}", file=sys.stderr)
        return 1
    with open(path, "r", encoding="utf-8") as fh:
        result = json.load(fh)
    print(lit_report.console_digest(result))
    print(f"status={result.get('status')} metrics={json.dumps(result.get('metrics') or {}, ensure_ascii=False)}")
    missing = (result.get("contract_report") or {}).get("unmapped_fields")
    if missing:
        print("contract fields still empty: " + ", ".join(missing))
    return 0


def cmd_selfcheck(args: argparse.Namespace) -> int:
    case_path = _find_case(args.case)
    if not case_path:
        print(json.dumps({"ok": False, "problems": ["case.json not found"]}, ensure_ascii=False, indent=2))
        return 1
    case, _ = _read_case(case_path)
    contract, _ = lit_case.find_contract(case)
    fields = lit_case.contract_fields(contract)
    path = args.result or os.path.join(_default_out(), "result.json")
    if not os.path.isfile(path):
        print(json.dumps({"ok": False, "problems": [f"result.json not found at {path}"]}, ensure_ascii=False, indent=2))
        return 1
    with open(path, "r", encoding="utf-8") as fh:
        result = json.load(fh)
    report = lit_contract.selfcheck(result, fields)
    report["result_path"] = path
    report["case_path"] = case_path
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 2


def cmd_ask(args: argparse.Namespace) -> int:
    """Ad-hoc question over a folder, without writing a case.json by hand.

    ``ask`` builds a minimal case in a temporary directory (the question, the
    top-k) and runs the same pipeline the harness would run, with the given
    folders as corpus roots.  It is the entry point for everyday use outside
    the challenge: ``litsearch.py ask --question "..." --roots ./materials``.
    """
    import tempfile

    question = (args.question or "").strip()
    if not question:
        print("[litsearch] ask: --question is required", file=sys.stderr)
        return 2
    roots = [os.path.abspath(r) for r in (args.roots or []) if os.path.isdir(r)]
    if not roots:
        print("[litsearch] ask: --roots must name at least one existing directory", file=sys.stderr)
        return 2
    tmp = tempfile.mkdtemp(prefix="litsearch-ask-")
    case = {
        "case_id": args.case_id or "adhoc",
        "question": question,
        "constraints": ({"top_k": args.top_k} if args.top_k else {"top_k": 10}),
    }
    case_path = os.path.join(tmp, "case.json")
    with open(case_path, "w", encoding="utf-8") as fh:
        json.dump(case, fh, ensure_ascii=False, indent=2)
    args.case = case_path
    args.roots = roots
    args.command = "run"
    return run_pipeline(args)


def cmd_demo(args: argparse.Namespace) -> int:
    example = os.path.join(DEFAULT_SKILL_ROOT, "examples", "example_case.json")
    if not os.path.isfile(example):
        print(f"[litsearch] example case missing: {example}", file=sys.stderr)
        return 1
    args.case = example
    args.out = args.out or os.path.abspath("demo_output")
    return run_pipeline(args)


# --------------------------------------------------------------------------
# argparse
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="litsearch",
        description="Source-bound academic literature retrieval (stdlib only).",
    )
    p.add_argument("--version", action="version", version=f"litsearch {VERSION}")
    sub = p.add_subparsers(dest="command")

    def common(sp):
        sp.add_argument("--case", help="path to case.json (default: /input/case.json, then ./case.json)")
        sp.add_argument("--out", help="output directory (default: /app/output when /app exists, else ./output)")
        sp.add_argument("--roots", nargs="*", help="extra corpus roots")
        sp.add_argument("--glossary", default=os.path.join(DEFAULT_SKILL_ROOT, "assets", "glossary.json"),
                        help="path to the bilingual glossary JSON")
        sp.add_argument("--top-k", type=int, default=None, help="number of candidates to return")

    run = sub.add_parser("run", help="run the full retrieval pipeline")
    common(run)
    run.add_argument("--live", choices=["auto", "on", "off"], default="auto",
                     help="live API augmentation (auto = on when a budget is set and the probe works)")
    run.add_argument("--live-budget", type=float, default=45.0,
                     help="wall-clock budget in seconds for live queries (0 disables)")
    run.add_argument("--strict", action="store_true", help="exit 2 when the result is empty")
    run.set_defaults(func=run_pipeline)

    probe = sub.add_parser("probe", help="summarise case.json without writing outputs")
    probe.add_argument("--case")
    probe.add_argument("--roots", nargs="*")
    probe.set_defaults(func=cmd_probe)

    summary = sub.add_parser("summary", help="print a compact digest of an existing result.json")
    summary.add_argument("--result")
    summary.set_defaults(func=cmd_summary)

    baseline = sub.add_parser("baseline", help="naive single-query ranking for an honest comparison")
    baseline.add_argument("--case")
    baseline.add_argument("--out")
    baseline.add_argument("--glossary", default=os.path.join(DEFAULT_SKILL_ROOT, "assets", "glossary.json"))
    baseline.add_argument("--top-k", type=int, default=None)
    baseline.set_defaults(func=cmd_baseline)

    check = sub.add_parser("selfcheck", help="validate result.json against the case output contract")
    check.add_argument("--case")
    check.add_argument("--result")
    check.set_defaults(func=cmd_selfcheck)

    demo = sub.add_parser("demo", help="run the bundled example case")
    common(demo)
    demo.add_argument("--live", choices=["auto", "on", "off"], default="off")
    demo.add_argument("--live-budget", type=float, default=0.0)
    demo.add_argument("--strict", action="store_true")
    demo.set_defaults(func=cmd_demo)

    ask = sub.add_parser("ask", help="ask a question over folders, no case.json needed")
    ask.add_argument("--question", required=True, help="research question in any language")
    ask.add_argument("--roots", nargs="+", required=True, help="folders/files that hold records or PDFs")
    ask.add_argument("--out", help="output directory (default: ./output)")
    ask.add_argument("--glossary", default=os.path.join(DEFAULT_SKILL_ROOT, "assets", "glossary.json"))
    ask.add_argument("--top-k", type=int, default=10)
    ask.add_argument("--case-id", default=None)
    ask.add_argument("--live", choices=["auto", "on", "off"], default="off")
    ask.add_argument("--live-budget", type=float, default=0.0)
    ask.add_argument("--strict", action="store_true")
    ask.set_defaults(func=cmd_ask)
    return p


def _emergency_result(args: argparse.Namespace, exc: BaseException) -> None:
    """Leave a structured deliverable behind when a run dies unexpectedly.

    A crashed run used to leave no result.json at all, which forces the calling
    agent to improvise.  Writing a partial record keeps the failure legible and
    keeps ``case_id`` / ``status`` present for the contract check.
    """
    if getattr(args, "command", None) != "run":
        return
    try:
        out_dir = os.path.abspath(getattr(args, "out", None) or _default_out())
        os.makedirs(out_dir, exist_ok=True)
        case_path = _find_case(getattr(args, "case", None))
        case: Any = {}
        if case_path:
            try:
                case = _read_case(case_path)[0]
            except Exception:
                case = {}
        case_id = ""
        if isinstance(case, dict):
            for key in ("case_id", "caseId", "id", "编号"):
                value = case.get(key)
                if isinstance(value, str) and value.strip():
                    case_id = value.strip()
                    break
        if not case_id and case_path:
            case_id = os.path.splitext(os.path.basename(case_path))[0]
        detail = f"{type(exc).__name__}: {exc}"
        payload = {
            "case_id": case_id,
            "status": "partial",
            "research_question": "",
            "query_plan": {"facets": [], "rounds": [], "note": "run aborted before the plan completed"},
            "ranked_results": [],
            "candidates": [],
            "results": [],
            "evidence": {},
            "uncertainty": [
                "检索在完成前异常终止，未返回候选文献",
                f"error: {detail}",
            ],
            "run": {"command": "run", "error": detail, "traceback": traceback.format_exc()[-4000:]},
            "change_log": ["litsearch.py 在未捕获异常后写出的应急结果"],
        }
        target = os.path.join(out_dir, "result.json")
        with open(target, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        print(f"[litsearch] emergency result written to {target}", file=sys.stderr)
    except Exception:
        pass


def main(argv: Optional[List[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 1
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        traceback.print_exc()
        _emergency_result(args, exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
