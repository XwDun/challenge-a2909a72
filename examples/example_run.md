# Minimal example (synthetic data — not an official case)

This directory contains a **fabricated** example so that a new user or reviewer
can exercise the full interface without the official data.

- `example_case.json` — one research question, year window, `output_contract`,
  and a four-node reference graph.
- `materials/crossref_items.json` — Crossref-shaped response, six records.
- `materials/europepmc_page.json` — Europe PMC-shaped page, three records, one
  preprint without a DOI.
- Every DOI uses the reserved `10.5555` prefix. **These are not real papers and
  must never be cited.**

## Command

```bash
python3 scripts/litsearch.py demo --out /tmp/litsearch-demo
```

## Actual console output

```
case=example-perovskite-001 status=completed candidates=7
terms=13/27 expansions=13 facets=2 rounds=4
 1. 2021 | Interfacial defect passivation for stable perovskite solar cells | 10.5555/exm.2021.001 | 97.9
 2. 2023 | Operando tracking of iodide migration at passivated perovskite interfaces | 10.5555/exm.2023.003 | 92.9
 3. 2022 | Dual-site molecular passivation of perovskite grain boundaries | 10.5555/exm.2022.002 | 64.7
 4. 2024 | Machine-learning screening of passivator molecules for halide perovskites | 10.5555/exm.2024.005 | 46.3
 5. 2025 | Passivation strategies for wide-bandgap perovskite tandems | no-doi | 44.1
 6. 2020 | Charge-carrier recombination at perovskite transport-layer interfaces | 10.5555/exm.2020.004 | 43.5
 7. ---- | Example material notes (synthetic) | no-doi | 13.3
uncertainty: Retrieval is confined to the case corpus by design (source-bound case); no live API was queried, ...
outputs: .../result.json | report.md | queries.jsonl | evidence/
notes: reference graph detected at /reference_graph: 4 nodes, 3 edges
```

## Excerpt of the produced `result.json` (EXAMPLE ONLY)

```jsonc
{
  "_EXAMPLE": "synthetic example output; not an official case result",
  "case_id": "example-perovskite-001",
  "status": "completed",
  "research_question": "在钙钛矿太阳能电池中，界面缺陷钝化（interfacial defect passivation）如何影响器件效率与长期稳定性？……",
  "query_plan": {
    "base_terms": ["interfacial", "defect", "passivation", "perovskite", "..."],
    "matched_base_terms": ["interfacial", "defect", "passivation", "..."],
    "expansion": {"钙钛矿": ["perovskite", "perovskites", "halide perovskite"]},
    "facets": [
      {"text": "在钙钛矿太阳能电池中，界面缺陷钝化……如何影响器件效率", "terms": ["perovskite", "solar", "cell", "defect", "passivation", "efficiency"]},
      {"text": "长期稳定性", "terms": ["stability", "durability", "degradation"]}
    ],
    "rounds": [
      {"round": 1, "name": "lexical", "term_count": 13, "records_nonzero": 8},
      {"round": 2, "name": "expanded_faceted", "term_count": 13, "records_nonzero": 8},
      {"round": 3, "name": "feedback", "term_count": 25, "records_nonzero": 8},
      {"round": 4, "name": "citation_graph", "term_count": 0, "records_nonzero": 4}
    ]
  },
  "candidates": [{
    "rank": 1,
    "title": "Interfacial defect passivation for stable perovskite solar cells",
    "authors": ["L. Zhang", "M. Ito"],
    "year": 2021,
    "venue": "Journal of Example Photovoltaics",
    "doi": "10.5555/exm.2021.001",
    "source": "crossref",
    "source_locator": {
      "file": "materials/crossref_items.json",
      "pointer": "/message/items/0",
      "all_sources": [
        {"source": "crossref", "file": "materials/crossref_items.json", "pointer": "/message/items/0"},
        {"source": "europepmc", "file": "materials/europepmc_page.json", "pointer": "/resultList/result/0", "id": "EXM1001"}
      ]
    },
    "score_0_100": 97.9,
    "relevance_evidence": {
      "matched_terms": ["interfacial", "defect", "passivation", "efficiency", "perovskite", "stability"],
      "matched_in_fields": {"interfacial": ["title"], "defect": ["title", "abstract"], "passivation": ["title", "abstract", "keywords"]},
      "facets_covered": ["在钙钛矿太阳能电池中……器件效率", "长期稳定性"],
      "quote": "Interfacial defect passivation for stable perovskite solar cells",
      "winning_round": "lexical"
    },
    "metadata": {"complete_fields": 6, "missing": [], "duplicate_records_merged": 3}
  }],
  "coverage": {"facet_coverage": 1.0, "gaps": []},
  "uncertainty": ["Retrieval is confined to the case corpus by design ..."],
  "contract_report": {"declared_fields": ["case_id", "status", "research_question", "query_plan", "ranked_results", "evidence", "uncertainty"], "unmapped_fields": []}
}
```

The full, untrimmed output of the same command is reproducible locally; it is
deliberately not shipped as a file so that it cannot be mistaken for an answer to
an official case.
