# Evaluation and self-check

All commands assume the current directory is the Skill root
(`cd /skills/weekly-skill`).

## 1. What this Skill measures itself

| check | how | where it appears |
|---|---|---|
| structural validity | declared contract fields present; `case_id` non-empty; every candidate has a title | `selfcheck` `ok` / `problems` |
| traceability | every candidate has `source_locator` and `relevance_evidence` | `selfcheck` warnings; `candidates[].source_locator` |
| metadata completeness | fraction of candidates carrying authors, year, venue, DOI | `metrics.metadata_complete_rate`, `metadata_summary` |
| facet coverage | fraction of question facets with at least one matching record | `coverage.facet_coverage` |
| duplicate handling | raw records vs unique records vs merges | `screening`, `deduplication` |
| determinism | two runs produce identical `result.json` | compare SHA-256 |
| corpus boundary | records per file kind, parse errors, PDF failures | `run.corpus_stats`, `sources_status` |

Command:

```bash
python3 scripts/litsearch.py selfcheck --case /input/case.json --result /app/output/result.json
```

## 2. What it cannot measure, and does not claim

Precision@k, Recall@k and nDCG@k need relevance labels. The official cases keep
their gold set and whiteboard on the platform, so this Skill **does not print a
P@k or R@k number**. `metrics` contains descriptive counts only, and
`confidence.calibrated` is `false`. Any quality claim in a report must either
cite the platform's evaluation or be phrased as a structural/coverage statement.

## 3. Reproducible comparison with a naive baseline

The platform runs its own baseline. For local sanity checks, the same corpus can
be ranked with a single lexical query (no expansion, facets, feedback or graph):

```bash
python3 scripts/litsearch.py baseline --case /input/case.json --out /app/output
```

This writes `baseline.json`. Compare the two rankings on the same case:

```python
import json
skill = json.load(open('/app/output/result.json'))['candidates']
base = json.load(open('/app/output/baseline.json'))['candidates']
key = lambda r: (r.get('doi') or '').lower() or (r.get('title') or '').lower()
ks = [key(r) for r in skill]
kb = [key(r) for r in base]
for k in (5, 10, 20):
    overlap = len(set(ks[:k]) & set(kb[:k])) / k
    print(f'overlap@{k} = {overlap:.2f}')
new_in_skill = [r['title'] for r in skill[:10] if key(r) not in set(kb)]
print('skill-only top-10:', len(new_in_skill))
```

`overlap@k` is a set-agreement measure, not a relevance measure. It answers
"does the richer pipeline change what is returned, and in which direction",
which is the question a reviewer can settle by opening the records.

## 4. Failure-mode tests shipped with the Skill

The repository was checked against five constructed cases plus the synthetic
example. These are interface tests, not official case results:

| test | input | expected |
|---|---|---|
| CSV corpus, list contract | 5-row CSV, `output_contract` as a list | ranked records, all fields filled |
| empty case | question only, no materials | `status=empty`, exit 0, explicit uncertainty |
| JSON-schema contract | `properties` + `required` + one unknown field | unknown field `null` and listed in `unmapped_fields` |
| determinism | same case twice | identical SHA-256 of `result.json` |
| PDF without metadata | one-page PDF with a title line | title extracted, year absent rather than guessed |
| large corpus | 1 500 records | < 5 s, no all-pairs blow-up, no false merges |
| cross-language mismatch | Chinese question, English corpus, no glossary overlap | `vocabulary_match_degraded=true`, low-confidence warning |

Re-run them with any case directory; the checks are structural and do not depend
on the official data.

## 5. Reporting template

A defensible summary for one case:

> Case `<id>`: `<n>` candidates from `<m>` unique records (`<r>` raw) in
> `<f>` files. Facet coverage `<x>%`; metadata complete for `<c>/<n>`.
> `<k>` sub-questions have no matching vocabulary and are listed as gaps.
> Retrieval was confined to the supplied snapshot; no live API was used.
> Every record carries a file/pointer locator and a verbatim quote.

State only what the artifacts contain. If the run was partial, say which stage
failed and what remains unknown.
