# Operations runbook

## 1. Pre-flight (10 seconds)

```bash
ls -la /input
python3 /skills/weekly-skill/scripts/litsearch.py probe --case /input/case.json
```

`probe` prints:

- the resolved `case_id` and research question,
- constraints (`top_k`, year window, facets),
- the declared `output_contract` fields,
- whether a citation graph was found,
- corpus files scanned / used and the number of records parsed per file kind.

If `corpus.records` is 0 while `/input` visibly contains PDFs or JSON, check
`corpus.errors`: a PDF without a text layer is reported, not silently dropped.

## 2. Standard run

```bash
python3 /skills/weekly-skill/scripts/litsearch.py run \
  --case /input/case.json --out /app/output
```

The console digest is intentionally short (≈ 6–10 lines):

```
case=... status=completed candidates=12
terms=13/27 expansions=13 facets=3 rounds=4
 1. 2021 | <title> | 10.xxxx/... | 97.9
 ...
uncertainty: ...
outputs: /app/output/result.json | report.md | queries.jsonl | evidence/
```

Do not dump `result.json` into the conversation; the digest plus `report.md` is
enough for the agent to write its answer.

## 3. Verification

```bash
python3 /skills/weekly-skill/scripts/litsearch.py selfcheck \
  --case /input/case.json --result /app/output/result.json
```

- `ok: true` → the declared contract fields exist and every candidate carries a
  locator and evidence.
- `problems` → a required structural element is missing; re-run before reporting.
- `warnings` → e.g. a null contract field or a candidate without a locator; pass
  them on to the user honestly.

Independent spot check (no extra tooling):

```bash
python3 - <<'PY'
import json
r = json.load(open('/app/output/result.json'))
print(r['case_id'], r['status'], len(r['candidates']))
print(r['candidates'][0]['source_locator'])
print(r['candidates'][0]['relevance_evidence']['quote'])
PY
```

Then open the file named by `source_locator.file` at the recorded pointer and
confirm the title/DOI match. This is the check a reviewer will perform.

## 4. If the contract asks for a field the script left null

1. Read `contract_report.unmapped_fields` in `result.json`.
2. Decide whether the information exists in the case (e.g. a "screening
   threshold" stated in `task.md`). If it does, add it from that source only.
3. If it does not exist, leave it `null`. Do not invent values; `null` plus an
   `uncertainty` entry is the correct answer.

Safe edit (keeps the file valid and the rest untouched):

```bash
python3 - <<'PY'
import json
p = '/app/output/result.json'
r = json.load(open(p, encoding='utf-8'))
r['screening_threshold'] = 'as stated in task.md: 2019-2025, English only'
json.dump(r, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
PY
```

## 5. Re-runs and repetition

- `result.json` is written atomically; a re-run replaces it. Copy the previous
  file aside if both are needed.
- Determinism: two runs on the same input produce identical `result.json`
  bytes. `run_manifest.json` is the only file that changes (timestamps, elapsed
  time, hashes).
- For the three official repetitions, simply run the same command three times.
  No state is carried between runs.

## 6. Budget

| phase | typical cost |
|---|---|
| `probe` | < 1 s |
| `run` on 9 documents | 1–3 s |
| `run` on 1 500 records | ≈ 3 s |
| `selfcheck` | < 0.5 s |
| live fallback (only when corpus < 5 records) | up to `--live-budget`, default 45 s |

The whole three-case evaluation stays far inside the 900 s / 64-request budget;
the script itself makes zero model requests.

## 7. Troubleshooting

| symptom | cause | action |
|---|---|---|
| `no case.json found` | case mounted elsewhere | pass `--case` explicitly; check `/input`, `/app/input`, cwd |
| `case.json is not valid JSON` | JSONL or preamble | the loader already retries JSONL; if it still fails, inspect the file and report |
| `corpus is empty` | materials are PDFs without a text layer, or only labels | report the scanned files and the parse errors; do not synthesise records |
| all candidates have empty DOI | source snapshot lacks DOIs | leave empty; `metadata.missing` already flags it |
| `vocabulary_match_degraded: true` | Chinese question, English corpus, no glossary overlap | extend `assets/glossary.json` for the domain, or report low confidence |
| contract fields null | the case asks for information the corpus does not carry | report as unknown |
| live probe fails | no outbound network in the container | expected; the run continues offline and says so |
| PDFs unreadable | no `pdftotext` and no `pypdf` | install poppler-utils or `pip install pypdf`; otherwise report |

## 8. Files to keep for review

`result.json`, `report.md`, `queries.jsonl`, `evidence/records.jsonl`,
`evidence/screening.csv`, `evidence/corpus_index.json`, `run_manifest.json`.
Together they let a reviewer reconstruct every query, every merge and every
ranked position without re-running anything.
