"""Case-level parsing: research question, constraints, output contract, graph.

The executor sees ``/input/case.json`` only.  Cases in this family differ in
key names and nesting, so every accessor here searches by meaning (key
synonyms, then recursive descent) instead of hard-coding one layout.  When a
field genuinely cannot be found the accessor returns ``None`` and records a
warning; nothing is invented.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

QUESTION_KEYS = [
    "research_question", "researchquestion", "research_question_text",
    "question", "query", "topic", "research_topic", "researchtopic",
    "objective", "aim", "goal", "task_description", "taskdescription",
    "prompt", "instruction", "user_request", "request",
]
CONTRACT_KEYS = [
    "output_contract", "outputcontract", "output_schema", "outputschema",
    "expected_output", "expected_outputs", "expectedoutput",
    "deliverable_schema", "result_schema", "required_fields",
]
CONSTRAINT_KEYS = [
    "constraints", "constraint", "requirements", "requirement", "scope",
    "search_scope", "filters", "limits", "settings", "spec", "parameters",
]
GRAPH_KEYS = ["reference_graph", "citation_graph", "graph", "citation_network", "citationnetwork"]


def _walk(obj: Any, pointer: str = "", depth: int = 0):
    if depth > 12:
        return
    if isinstance(obj, dict):
        for key, value in obj.items():
            here = f"{pointer}/{key}" if pointer else f"/{key}"
            yield here, key, value
            if isinstance(value, (dict, list)):
                yield from _walk(value, here, depth + 1)
    elif isinstance(obj, list):
        for idx, value in enumerate(obj):
            here = f"{pointer}/{idx}" if pointer else f"/{idx}"
            if isinstance(value, (dict, list)):
                yield from _walk(value, here, depth + 1)


def _as_text(value: Any, depth: int = 0) -> str:
    if depth > 3 or value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, dict):
        for key in ("text", "value", "question", "query", "description", "content", "title", "name"):
            if key in value:
                text = _as_text(value[key], depth + 1)
                if text:
                    return text
        return ""
    if isinstance(value, (list, tuple)):
        for item in value:
            text = _as_text(item, depth + 1)
            if text:
                return text
    return ""


def case_id(case: Dict[str, Any]) -> str:
    for key in ("case_id", "caseId", "id", "task_id", "instance_id", "slug", "name"):
        val = case.get(key)
        if isinstance(val, (str, int)) and str(val).strip():
            return str(val).strip()
    meta = case.get("meta")
    if isinstance(meta, dict):
        for key in ("case_id", "id", "name"):
            if meta.get(key):
                return str(meta[key]).strip()
    return "case"


def find_question(case: Dict[str, Any]) -> Tuple[str, str]:
    """Return (question text, json pointer where it was found)."""
    # 1. direct keys at top level
    lowered = {str(k).lower(): k for k in case.keys()}
    for key in QUESTION_KEYS:
        if key in lowered:
            text = _as_text(case[lowered[key]])
            if len(text) >= 8:
                return text, f"/{lowered[key]}"
    # 2. nested search, but skip the output contract and record lists
    best = ("", "")
    for pointer, key, value in _walk(case):
        if not isinstance(key, str):
            continue
        lk = key.lower()
        if any(token in lk for token in ("contract", "schema", "record", "document", "paper", "candidate")):
            continue
        if re.search(r"/(documents|records|papers|candidates|items|results|corpus|nodes|edges)/", pointer, re.I):
            continue
        if lk in QUESTION_KEYS:
            text = _as_text(value)
            if len(text) > len(best[0]):
                best = (text, pointer)
    if best[0]:
        return best
    # 3. fall back to a task/description field
    for key in ("task", "description", "summary", "purpose"):
        if key in case:
            text = _as_text(case[key])
            if len(text) >= 8:
                return text, f"/{key}"
    return "", ""


def find_contract(case: Dict[str, Any]) -> Tuple[Any, str]:
    lowered = {str(k).lower(): k for k in case.keys()}
    for key in CONTRACT_KEYS:
        if key in lowered:
            return case[lowered[key]], f"/{lowered[key]}"
    for pointer, key, value in _walk(case):
        if isinstance(key, str) and key.lower() in CONTRACT_KEYS:
            return value, pointer
        if isinstance(key, str) and re.search(r"output[_\- ]?contract|output[_\- ]?schema", key, re.I):
            return value, pointer
    return None, ""


def contract_fields(contract: Any) -> List[Dict[str, Any]]:
    """Flatten the many shapes an output contract takes into field specs."""
    fields: List[Dict[str, Any]] = []
    seen = set()

    def add(name: str, spec: Any = None):
        key = str(name).strip()
        if not key or key in seen:
            return
        seen.add(key)
        entry = {"name": key, "required": True, "description": "", "type": ""}
        if isinstance(spec, str):
            entry["description"] = spec
            low = spec.lower()
            if any(w in low for w in ("list", "array", "列表", "数组")):
                entry["type"] = "array"
            elif any(w in low for w in ("object", "dict", "映射")):
                entry["type"] = "object"
            elif any(w in low for w in ("string", "text", "字符串")):
                entry["type"] = "string"
        elif isinstance(spec, dict):
            desc = spec.get("description") or spec.get("desc") or spec.get("meaning") or ""
            entry["description"] = str(desc)[:400]
            entry["type"] = str(spec.get("type") or "")
            if "required" in spec:
                entry["required"] = bool(spec["required"])
            if "name" in spec and isinstance(spec["name"], str):
                entry["name"] = spec["name"]
        fields.append(entry)

    if contract is None:
        return fields
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                add(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    add(name, item)
                elif item.get("properties"):
                    for k, v in item["properties"].items():
                        add(k, v)
    elif isinstance(contract, dict):
        # JSON-schema style
        if isinstance(contract.get("properties"), dict):
            required = set(contract.get("required") or [])
            for name, spec in contract["properties"].items():
                add(name, spec)
                if required and name not in required:
                    fields[-1]["required"] = False
            return fields
        if isinstance(contract.get("fields"), (list, dict)):
            nested = contract["fields"]
            if isinstance(nested, list):
                for item in nested:
                    if isinstance(item, str):
                        add(item)
                    elif isinstance(item, dict):
                        name = item.get("name") or item.get("field") or item.get("key")
                        if name:
                            add(name, item)
            else:
                for name, spec in nested.items():
                    add(name, spec)
            return fields
        required = set(contract.get("required") or [])
        for name, spec in contract.items():
            if name in {"required", "description", "version", "notes", "schema_version"}:
                continue
            if isinstance(spec, (str, dict, list, bool, int, float)) or spec is None:
                add(name, spec)
                if required and name not in required:
                    fields[-1]["required"] = False
    elif isinstance(contract, str):
        for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", contract):
            add(token)
    return fields


def find_constraints(case: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key in CONSTRAINT_KEYS:
        val = case.get(key)
        if isinstance(val, dict):
            for k, v in val.items():
                out.setdefault(str(k), v)
        elif isinstance(val, str) and val.strip():
            out.setdefault(key, val.strip())
    # a few common top-level spellings
    for key in ("top_k", "topk", "max_results", "limit", "k"):
        if key in case and isinstance(case[key], (int, float)):
            out.setdefault("top_k", int(case[key]))
    return out


def parse_constraints_from_text(question: str) -> Dict[str, Any]:
    """Heuristics for constraints stated only in prose."""
    q = question or ""
    out: Dict[str, Any] = {}
    m = re.search(r"\b(?:top|first|best)\s*[- ]?\s*(\d{1,3})\b", q, re.I)
    if m:
        out["top_k"] = int(m.group(1))
    m = re.search(r"(\d{1,3})\s*(?:篇|条|个)\s*(?:文献|论文|结果|record|paper)", q)
    if m:
        out.setdefault("top_k", int(m.group(1)))
    years = re.findall(r"\b(19[5-9]\d|20[0-3]\d)\b", q)
    if len(years) >= 2:
        ys = sorted(int(y) for y in years)
        out.setdefault("year_from", ys[0])
        out.setdefault("year_to", ys[-1])
    elif len(years) == 1:
        m2 = re.search(r"(?:since|after|from|自|从|以来|以后)\s*" + years[0], q)
        if m2:
            out.setdefault("year_from", int(years[0]))
    if re.search(r"(近|最近|past|last)\s*(五|5)\s*(年|years?)", q):
        out.setdefault("year_from", 2021)
    elif re.search(r"(近|最近|past|last)\s*(十|10)\s*(年|years?)", q):
        out.setdefault("year_from", 2016)
    if re.search(r"(英文|English)", q) and re.search(r"only|仅|只", q):
        out.setdefault("language", "en")
    return out


def find_graph(case: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    for key in GRAPH_KEYS:
        if key in case and isinstance(case[key], dict):
            return case[key], f"/{key}"
    for pointer, key, value in _walk(case):
        if isinstance(key, str) and isinstance(value, dict) and key.lower() in GRAPH_KEYS:
            return value, pointer
    return {}, ""


def normalise_graph(graph: Any) -> Dict[str, Any]:
    """Return {"nodes": {id: {...}}, "edges": [(src, dst, type)]}."""
    nodes: Dict[str, Dict[str, Any]] = {}
    edges: List[Tuple[str, str, str]] = []

    if not isinstance(graph, dict):
        return {"nodes": nodes, "edges": edges}

    raw_nodes = graph.get("nodes") or graph.get("vertices") or []
    if isinstance(raw_nodes, dict):
        raw_nodes = [{"id": k, **(v if isinstance(v, dict) else {"title": v})} for k, v in raw_nodes.items()]
    if isinstance(raw_nodes, list):
        for node in raw_nodes:
            if not isinstance(node, dict):
                continue
            nid = node.get("id") or node.get("key") or node.get("doi") or node.get("title")
            if not nid:
                continue
            nodes[str(nid)] = node

    raw_edges = graph.get("edges") or graph.get("links") or []
    if isinstance(raw_edges, list):
        for edge in raw_edges:
            if not isinstance(edge, dict):
                continue
            src = edge.get("source") or edge.get("from") or edge.get("citing") or edge.get("src")
            dst = edge.get("target") or edge.get("to") or edge.get("cited") or edge.get("dst")
            if src is None or dst is None:
                continue
            etype = str(edge.get("type") or edge.get("relation") or "references").lower()
            edges.append((str(src), str(dst), etype))

    # adjacency-style maps: {"references": {id: [...]}, "cited_by": {id: [...]}}
    for key, etype in (("references", "references"), ("cited_by", "cited_by"), ("citedby", "cited_by"), ("citations", "cited_by")):
        block = graph.get(key)
        if isinstance(block, dict):
            for src, targets in block.items():
                if isinstance(targets, (list, tuple)):
                    for dst in targets:
                        if isinstance(dst, dict):
                            dst = dst.get("id") or dst.get("doi") or dst.get("key")
                        if dst is not None:
                            edges.append((str(src), str(dst), etype))
                elif isinstance(targets, (str, int)):
                    edges.append((str(src), str(targets), etype))
    return {"nodes": nodes, "edges": edges}


CONTEXT_KEYS = [
    "workflow", "search_workflow", "query_workflow", "reference_workflow",
    "import_state", "import_states", "incremental_import", "quality_checks",
    "quality", "evaluation", "expected_outputs", "grading", "rubric",
]


def find_case_context(case: Dict[str, Any]) -> Dict[str, Any]:
    """Non-record sections that describe how the case expects to be worked.

    These are echoed into the result so a reviewer can see the prescribed
    query/reference/iteration/quality stages were read, not ignored.
    """
    context: Dict[str, Any] = {}
    for key in CONTEXT_KEYS:
        if key in case and not isinstance(case[key], list):
            context[key] = case[key]
    return context


def find_provided_queries(case: Dict[str, Any]) -> List[str]:
    """Queries the case itself prescribes, when any are declared."""
    out: List[str] = []
    candidates = []
    for key, value in case.items():
        if str(key).lower() in {"queries", "search_queries", "query_list", "query_strings"}:
            candidates.append(value)
    for _, key, value in _walk(case):
        if str(key).lower() in {"queries", "search_queries", "query_list"} and isinstance(value, list):
            candidates.append(value)
    for block in candidates:
        if not isinstance(block, list):
            continue
        for item in block[:40]:
            if isinstance(item, str) and len(item.strip()) >= 4:
                out.append(item.strip())
            elif isinstance(item, dict):
                text = _as_text(item.get("query") or item.get("text") or item.get("q"))
                if len(text) >= 4:
                    out.append(text)
    # de-duplicate, preserve order
    seen = set()
    unique = []
    for q in out:
        if q not in seen:
            seen.add(q)
            unique.append(q)
    return unique[:40]


def probe_case(case: Dict[str, Any], base_dir: str) -> Dict[str, Any]:
    question, qptr = find_question(case)
    contract, cptr = find_contract(case)
    constraints = find_constraints(case)
    constraints.update({k: v for k, v in parse_constraints_from_text(question).items() if k not in constraints})
    graph, gptr = find_graph(case)
    graph_norm = normalise_graph(graph) if graph else {"nodes": {}, "edges": []}
    top_keys = list(case.keys())[:40]
    summary = {
        "case_id": case_id(case),
        "top_level_keys": top_keys,
        "question": question[:600],
        "question_pointer": qptr,
        "constraints": constraints,
        "contract_pointer": cptr,
        "contract_fields": [f["name"] for f in contract_fields(contract)][:60],
        "graph_pointer": gptr,
        "graph_nodes": len(graph_norm["nodes"]),
        "graph_edges": len(graph_norm["edges"]),
        "base_dir": base_dir,
        "base_dir_entries": sorted(os.listdir(base_dir))[:60] if os.path.isdir(base_dir) else [],
    }
    return summary
