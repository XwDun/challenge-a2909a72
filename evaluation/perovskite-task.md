# Real task: perovskite passivation, 2019–2024

A reproducible run on **real** bibliographic data, used in the submission document
to show what the Skill does end to end. Everything here can be re-run offline.

## Inputs

| File | What it is |
|---|---|
| `tasks/perovskite-passivation/case.json` | question, constraints (2019–2024, top 10), output contract |
| `tasks/perovskite-passivation/task.md` | the prompt a researcher would write |
| `tasks/perovskite-passivation/materials/crossref_items.json` | Crossref `query.bibliographic=perovskite solar cell passivation stability`, `filter=type:journal-article`, 50 records, fetched 2026-12-20 |
| `tasks/perovskite-passivation/materials/openalex_page.json` | OpenAlex `search=perovskite solar cell passivation stability`, 50 records, fetched 2026-12-20 |

Fetch again with `node tools/fetch_snapshot.mjs tasks/perovskite-passivation/materials`.

## Run

```bash
python3 scripts/litsearch.py run --case tasks/perovskite-passivation/case.json \
        --out runs/perovskite-passivation/skill --live off
```

| Step | Count |
|---|---|
| records read | 100 |
| duplicates merged | 12 (DOI match, guarded title match) |
| unique records | 88 |
| excluded by year filter | 26 |
| excluded as issue cover / erratum | 1 |
| remaining before ranking | 61 |
| returned candidates | 10 |

Top-10 sources: Crossref 4, OpenAlex 6. Metadata complete: 10/10. DOIs: 10/10.
Facet coverage: 3/3. Elapsed: 0.2 s. Two runs produce byte-identical `result.json`.

## Verification

```bash
python3 tools/verify_artifacts.py tasks/perovskite-passivation \
        runs/perovskite-passivation/skill/result.json
```

Every candidate's `source_locator` (file + JSON pointer) is dereferenced and the
title at that pointer is compared with the candidate title: `resolved 10/10`.

## Naive comparison (same files, same constraints)

```bash
python3 tools/baseline_naive.py tasks/perovskite-passivation/materials \
        runs/perovskite-passivation/baseline
```

- literal Chinese query on the English corpus: 0 hits;
- year filter + English keyword rule (`perovskite` and (`passivation` or `stability`)): 69 records, 29 without abstract, 6 duplicate DOIs;
- first 10 in API order: all from Crossref, 0 with a locator, 0 with a quote;
- overlap with the Skill's top 10: 2 records.

The naive run is a **retrieval baseline**, not an LLM agent run. No base-agent
numbers are available locally; the platform's whiteboard is not public.

## Files

- `runs/perovskite-passivation/skill/` — `result.json`, `report.md`, `queries.jsonl`, `evidence/`, `run_manifest.json`
- `runs/perovskite-passivation/baseline/` — `naive_top10.json`, `naive_stats.json`
- `evaluation/perovskite_task_run.txt` — console output of the three commands above
- `figures/fig1_pipeline.png`, `figures/fig2_effect.png`
