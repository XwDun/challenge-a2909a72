"""Identity resolution for bibliographic records.

Merging is deliberately conservative: a shared DOI is decisive; a title match
must clear 0.97 string similarity, agree on the year (when both carry one),
share an author, and — when the venues differ or the DOIs differ — clear 0.99.
Candidate pairs are found through an inverted index on title tokens so that a
few thousand records stay fast (no O(n^2) all-pairs comparison).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

from lit_ingest import (
    SOURCE_PRIORITY,
    author_key,
    completeness,
    norm_doi,
    norm_title,
)

STOP = {
    "the", "a", "an", "of", "for", "and", "in", "on", "to", "with", "by", "from",
    "study", "studies", "analysis", "review", "new", "novel", "using", "based",
}


def _title_tokens(title_norm: str) -> set:
    return {t for t in title_norm.split() if len(t) > 2 and not t.isdigit() and t not in STOP}


def _author_overlap(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    ka = {author_key(x) for x in (a.get("authors") or []) if x}
    kb = {author_key(x) for x in (b.get("authors") or []) if x}
    if not ka or not kb:
        return True  # missing authors must not block a merge on its own
    return bool(ka & kb)


def _same_venue(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    va = norm_title(a.get("venue") or "")
    vb = norm_title(b.get("venue") or "")
    if not va or not vb:
        return True
    return SequenceMatcher(None, va, vb).ratio() >= 0.9


def _digits_differ_only(t1: str, t2: str) -> bool:
    """'trial part 1' vs 'trial part 2' are different works, not duplicates."""
    import re
    d1 = re.findall(r"\d+", t1)
    d2 = re.findall(r"\d+", t2)
    if not d1 or not d2 or d1 == d2:
        return False
    return re.sub(r"\d+", "#", t1) == re.sub(r"\d+", "#", t2)


def merge_into(base: Dict[str, Any], other: Dict[str, Any]) -> None:
    for field in ("authors", "year", "venue", "doi", "abstract", "keywords", "type",
                  "language", "citations", "url", "fulltext"):
        cur = base.get(field)
        new = other.get(field)
        if field == "authors":
            base[field] = _dedup_authors([*(cur or []), *(new or [])])
        elif field == "keywords":
            base[field] = list(dict.fromkeys([*(cur or []), *(new or [])]))
        elif field == "citations":
            if isinstance(new, int) and (not isinstance(cur, int) or new > cur):
                base[field] = new
        elif field == "abstract":
            if new and (not cur or len(new) > len(cur) * 1.2):
                base[field] = new
        elif field == "fulltext":
            if new and (not cur or len(new) > len(cur)):
                base[field] = new
        else:
            if not cur and new:
                base[field] = new
    base["author_string"] = ", ".join(base["authors"][:12]) + (" et al." if len(base["authors"]) > 12 else "")
    base["sources"].extend(other.get("sources") or [])
    base["conflicts"] = base.get("conflicts") or []
    for field in ("title", "year", "venue", "doi"):
        a, b = base.get(field), other.get(field)
        if not a or not b:
            continue
        if str(a).strip().lower() == str(b).strip().lower():
            continue
        if field == "title" and SequenceMatcher(None, norm_title(a), norm_title(b)).ratio() > 0.93:
            continue
        if field == "year" and isinstance(a, int) and isinstance(b, int) and abs(a - b) <= 1:
            continue
        base["conflicts"].append({
            "field": field, "kept": str(a), "alternate": str(b), "source": other.get("source"),
        })


def _dedup_authors(names: List[str]) -> List[str]:
    seen = set()
    out = []
    for name in names:
        key = author_key(name)
        if key and key not in seen:
            seen.add(key)
            out.append(name)
    return out


def deduplicate(records: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    clusters: List[Dict[str, Any]] = []
    cluster_tokens: List[set] = []
    by_doi: Dict[str, int] = {}
    token_index: Dict[str, List[int]] = defaultdict(list)
    merge_log: List[Dict[str, Any]] = []

    ordered = sorted(
        records,
        key=lambda r: (-SOURCE_PRIORITY.get(r.get("source", ""), 0), -completeness(r), r.get("title_norm", "")),
    )

    for rec in ordered:
        doi = norm_doi(rec.get("doi"))
        target_id: Optional[int] = by_doi.get(doi) if doi else None
        tnorm = rec.get("title_norm") or norm_title(rec.get("title"))
        toks = _title_tokens(tnorm)

        if target_id is None and toks:
            counts: Counter = Counter()
            for tok in toks:
                for cid in token_index.get(tok, ())[:300]:
                    counts[cid] += 1
            need = max(3, int(0.6 * len(toks)))
            cands = [cid for cid, cnt in counts.items() if cnt >= need]
            cands.sort(key=lambda cid: (-counts[cid], cid))
            for cid in cands[:40]:
                cluster = clusters[cid]
                cnorm = cluster.get("title_norm") or ""
                if not cnorm:
                    continue
                if _digits_differ_only(tnorm, cnorm):
                    continue
                ratio = SequenceMatcher(None, tnorm, cnorm).ratio()
                year, cyear = rec.get("year"), cluster.get("year")
                years_ok = year is None or cyear is None or int(year) == int(cyear)
                if not years_ok or ratio < 0.97:
                    continue
                cdoi = norm_doi(cluster.get("doi"))
                doi_conflict = bool(doi and cdoi and doi != cdoi)
                venue_diff = not _same_venue(rec, cluster)
                threshold = 0.99 if (doi_conflict or venue_diff) else 0.97
                if ratio >= threshold and _author_overlap(rec, cluster):
                    target_id = cid
                    break

        if target_id is None:
            cid = len(clusters)
            clusters.append(rec)
            cluster_tokens.append(toks)
            for tok in toks:
                token_index[tok].append(cid)
            if doi:
                by_doi[doi] = cid
        else:
            target = clusters[target_id]
            before = completeness(target)
            merge_into(target, rec)
            if doi and doi not in by_doi:
                by_doi[doi] = target_id
            merge_log.append({
                "merged_title": rec.get("title"),
                "into_title": target.get("title"),
                "reason": "doi" if doi and norm_doi(target.get("doi")) == doi else "title_year_author",
                "sources": [s.get("source") for s in rec.get("sources", [])],
                "completeness_before": before,
                "completeness_after": completeness(target),
            })

    for idx, rec in enumerate(clusters, 1):
        rec["rid"] = f"r{idx:04d}"
        rec["duplicate_count"] = len(rec.get("sources", []))
        rec["metadata_completeness"] = completeness(rec)
    return clusters, merge_log
