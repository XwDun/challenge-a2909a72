#!/usr/bin/env python3
"""A deliberately naive comparison run for the perovskite task.

This is what a researcher gets by reading the two API responses directly:
apply the year constraint, match English keywords in title/abstract, keep the
API's own order.  No glossary, no cross-source merge, no evidence locator.

Run: python3 baseline_naive.py materials artifacts_baseline
"""

import json
import os
import re
import sys

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def strip_tags(text):
    return re.sub(r"<[^>]+>", " ", text or "").strip()


def crossref_records(path):
    data = json.load(open(path, encoding="utf-8"))
    out = []
    for item in data["message"]["items"]:
        title = item.get("title") or [""]
        title = title[0] if isinstance(title, list) else title
        year = None
        for key in ("issued", "published-print", "published-online", "created"):
            parts = (item.get(key) or {}).get("date-parts")
            if parts and parts[0] and parts[0][0]:
                year = int(parts[0][0])
                break
        authors = []
        for a in item.get("author") or []:
            name = " ".join(x for x in (a.get("given"), a.get("family")) if x)
            if name:
                authors.append(name)
        venue = item.get("container-title") or []
        venue = venue[0] if isinstance(venue, list) and venue else (venue if isinstance(venue, str) else "")
        out.append({
            "source": "crossref",
            "title": strip_tags(title),
            "abstract": strip_tags(item.get("abstract") or ""),
            "year": year,
            "doi": (item.get("DOI") or "").lower(),
            "venue": venue,
            "authors": authors,
        })
    return out


def openalex_records(path):
    data = json.load(open(path, encoding="utf-8"))
    out = []
    for w in data["results"]:
        inv = w.get("abstract_inverted_index")
        abstract = ""
        if inv:
            positions = {}
            for word, idxs in inv.items():
                for i in idxs:
                    positions[i] = word
            abstract = " ".join(positions[i] for i in sorted(positions))
        authors = []
        for a in w.get("authorships") or []:
            name = (a.get("author") or {}).get("display_name")
            if name:
                authors.append(name)
        src = ((w.get("primary_location") or {}).get("source") or {})
        out.append({
            "source": "openalex",
            "title": w.get("display_name") or "",
            "abstract": abstract,
            "year": w.get("publication_year"),
            "doi": (w.get("doi") or "").replace("https://doi.org/", "").lower(),
            "venue": src.get("display_name") or "",
            "authors": authors,
        })
    return out


def matches_keywords(rec):
    text = (rec["title"] + " " + rec["abstract"]).lower()
    return "perovskite" in text and ("passivation" in text or "stability" in text)


def main():
    mat_dir, out_dir = sys.argv[1], sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)

    records = crossref_records(os.path.join(mat_dir, "crossref_items.json"))
    records += openalex_records(os.path.join(mat_dir, "openalex_page.json"))
    print("raw records:", len(records))

    # B1: literal Chinese keyword match on an English corpus
    literal_hits = [r for r in records if CJK_RE.search(r["title"] + r["abstract"])]
    print("literal Chinese keyword hits:", len(literal_hits))
    zh_terms = ["钙钛矿", "钝化", "稳定性"]
    literal_term_hits = sum(
        1 for r in records if any(t in (r["title"] + r["abstract"]) for t in zh_terms)
    )
    print("records containing the Chinese terms:", literal_term_hits)

    # B2: translated keywords + year filter, API order, no dedup
    kept = [r for r in records if r["year"] and 2019 <= int(r["year"]) <= 2024 and matches_keywords(r)]
    print("after year filter + keyword rule:", len(kept))
    top = kept[:10]

    dois = [r["doi"] for r in top if r["doi"]]
    dup = len(dois) - len(set(dois))
    complete = sum(1 for r in top if r["title"] and r["year"] and r["venue"] and r["authors"] and r["doi"])

    print("naive top-10 duplicates by DOI:", dup)
    print("naive top-10 metadata complete:", complete, "/", len(top))
    for i, r in enumerate(top, 1):
        print(f"{i:2d} {r['year']} {r['source']:9s} {r['doi']:32s} {r['title'][:70]}")

    json.dump(top, open(os.path.join(out_dir, "naive_top10.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    stats = {
        "records": len(records),
        "literal_zh_hits": literal_term_hits,
        "kept_after_filter": len(kept),
        "top_k": len(top),
        "duplicate_dois": dup,
        "metadata_complete": complete,
    }
    json.dump(stats, open(os.path.join(out_dir, "naive_stats.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("stats:", stats)


if __name__ == "__main__":
    main()
