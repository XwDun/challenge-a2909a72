# Interfaces

## 1. Input layout assumed at execution time

```
/input/case.json         the official case record
/input/task.md           the task statement (optional but read it)
/input/...               any material the case ships (PDF, JSON, CSV, ...)
/app/work/               scratch space
/app/output/             final deliverables (result.json and evidence)
/skills/weekly-skill/    this Skill, installed by the evaluator
```

`case.json` is not assumed to follow one schema. The accessors search by meaning.

## 2. How `case.json` fields are located

| what | accepted keys (case-insensitive, nested search as fallback) |
|---|---|
| research question | `research_question`, `question`, `query`, `topic`, `objective`, `aim`, `goal`, `prompt`, `instruction`, `task_description` |
| constraints | `constraints`, `requirements`, `scope`, `filters`, `limits`, `parameters`, plus `top_k`/`max_results` at top level |
| output contract | `output_contract`, `output_schema`, `expected_output(s)`, `required_fields`, `result_schema` |
| citation graph | `reference_graph`, `citation_graph`, `graph`, `citation_network` |
| material list | any string value that is an existing path or ends in a known extension |

`probe` prints the resolved question, the resolved contract fields and the
number of records parsed per file kind. Use it before trusting any run.

## 3. Output contract shapes that are understood

```jsonc
// 1. list of field names
"output_contract": ["case_id", "status", "results", "query_plan"]

// 2. field -> description
"output_contract": {"case_id": "string", "results": "list of candidate records"}

// 3. explicit field list
"output_contract": {"fields": [{"name": "results", "type": "array", "required": true}]}

// 4. JSON-schema-like
"output_contract": {"type": "object", "required": ["results"],
                    "properties": {"results": {"type": "array"}}}
```

Field names are mapped through a synonym table (below). A declared field with no
counterpart in the run is emitted as `null` and listed in
`contract_report.unmapped_fields`; it is never filled with invented content.

## 4. Field synonym table (excerpt)

| canonical | accepted names |
|---|---|
| `case_id` | case_id, case, task_id, instance_id, id |
| `status` | status, run_status, state, completion_status |
| `research_question` | research_question, question, query, topic, objective, aim |
| `query_plan` | query_plan, queries, search_queries, search_process, retrieval_process, query_log, search_strategy |
| `candidates` | results, candidates, ranked_results, ranked_papers, papers, literature, records, articles, hits, shortlist, bibliography |
| `evidence` | evidence, provenance, sources, source_records, traceability, locators |
| `screening` | screening, excluded, rejected, negative_results, exclusions |
| `deduplication` | deduplication, dedup, merge_log, duplicates |
| `criteria` | criteria, inclusion_criteria, exclusion_criteria, screening_criteria, eligibility |
| `coverage` | coverage, gaps, missing, omissions, coverage_gaps |
| `uncertainty` | uncertainty, limitations, risks, caveats |
| `metrics` | metrics, quality, evaluation, selfcheck |
| `metadata_summary` | metadata, metadata_summary, metadata_quality |
| `sources_status` | sources_status, database_status, source_status, api_status |
| `run` | run, run_info, manifest, execution, runtime |
| `confidence` | confidence, confidence_level, certainty |
| `summary` | summary, conclusion, answer, report, notes |

## 5. `result.json` (canonical fields)

```jsonc
{
  "case_id": "...",
  "status": "completed | partial | empty",
  "research_question": "...",
  "scope": {"constraints": {}, "year_filter": {}, "corpus_files": [], "corpus_records": 0},
  "query_plan": {
    "base_terms": [], "matched_base_terms": [], "expansion": {},
    "facets": [{"text": "...", "terms": [], "matched_terms": [], "absent": false}],
    "rounds": [{"round": 1, "name": "lexical", "term_count": 12, "records_nonzero": 8}]
  },
  "candidates": [{
    "rank": 1, "title": "...", "authors": [], "year": 2021, "venue": "...", "doi": "...",
    "source": "crossref",
    "source_locator": {"file": "...", "pointer": "/message/items/0", "all_sources": []},
    "score_0_100": 97.9,
    "relevance_evidence": {"matched_terms": [], "matched_in_fields": {},
                            "facets_covered": [], "quote": "...", "winning_round": "lexical"},
    "metadata": {"complete_fields": 6, "missing": [], "conflicts": []}
  }],
  "ranked_all": [{"rank": 1, "rid": "r0001", "title": "...", "score": 0.97}],
  "screening": {"records_ingested_raw": 0, "records_after_dedup": 0, "excluded_count": 0},
  "deduplication": {"merges": 0, "keys": [], "merge_log": []},
  "coverage": {"facets": [], "facet_coverage": 1.0, "gaps": []},
  "uncertainty": [],
  "criteria": {"inclusion": [], "exclusion": [], "ranking": "..."},
  "confidence": {"level": "high", "basis": "...", "calibrated": false},
  "sources_status": [{"source": "crossref", "reachable": false, "attempted": false, "detail": "..."}],
  "contract_report": {"declared_fields": [], "unmapped_fields": []}
}
```

`results` and `ranked_results` are aliases of `candidates` when the contract asks
for them, so the same list is reachable under the name the case expects.

## 6. Companion files

| file | purpose |
|---|---|
| `report.md` | human-readable report: scope, query plan, ranked table, per-record traceability, dedup, coverage, uncertainty, metrics |
| `queries.jsonl` | one line per executed round plus one facet definition line |
| `evidence/records.jsonl` | up to 300 ranked records with full abstract, sources, evidence and graph provenance |
| `evidence/screening.csv` | every ranked record with `included` / `ranked_below_top_k` decision and reason |
| `evidence/corpus_index.json` | compact index of every unique record (rid, title, year, DOI, source, locator) |
| `run_manifest.json` | tool version, case hash, argv, elapsed time, live-search log, result hash |

## 7. CLI surface

```
litsearch run        --case PATH --out DIR [--top-k N] [--live auto|on|off]
                     [--live-budget SEC] [--roots DIR ...] [--glossary PATH] [--strict]
litsearch probe      --case PATH [--roots DIR ...]
litsearch summary    --result PATH
litsearch selfcheck  --case PATH --result PATH
litsearch demo       --out DIR
```

Exit codes: `0` success (including an honest empty result), `1` unexpected
failure or missing input, `2` empty result under `--strict`, `130` interrupted.
