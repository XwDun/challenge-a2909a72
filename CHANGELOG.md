# Changelog

## 1.5.0 — 2026-12-20

- `litsearch.py ask --question ... --roots DIR [DIR ...] --out DIR`: ad-hoc
  question over a folder of records or PDFs, no `case.json` required. Same
  pipeline, same result schema as `run`.
- Coverage facets no longer treat request wording ("please pick the 10 most
  relevant papers from the Crossref/OpenAlex results") as a sub-question.
- Source names, file names and bare numbers are no longer used as query terms.
- Issue covers and errata (titles ending with an issue marker such as
  "(Adv. Mater. Interfaces 9/2021)" and without an abstract) are excluded and
  listed in `screening` with a reason.
- A case whose output directory sits inside the case tree no longer ingests its
  own earlier `result.json`: directories carrying a litsearch `run_manifest.json`
  are treated as output.
- Repo-only demo: `tasks/perovskite-passivation` (real Crossref + OpenAlex
  responses), `tools/baseline_naive.py`, `tools/verify_artifacts.py`,
  `runs/perovskite-passivation/`.

## 1.4.0 — 2026-12-10

- An unhandled exception during `run` now writes a structured `result.json`
  (`status: partial`, `case_id`, error summary, traceback) instead of leaving
  no deliverable behind.
- Submitted with playground CLI 0.1.61; platform score 77.00 (attempt 154235).

## 1.3.0 — 2026-12-10

- `GITHUB_URL.txt` with the public repository link, as required for the bonus item.

## 1.2.0 — 2026-12-10

- Publisher landing pages (`.html`/`.htm`) are parsed through `citation_*` meta
  tags; JATS XML articles are mapped to the same record shape.
- PDF text extraction adds `pdf-text`, `pdftext`, `mutool` and a built-in
  zlib-stream decoder as further fallbacks.

## 1.1.0 — 2026-12-10

- `scripts/run_case.py`: zero-argument entry point for harnesses that give the
  agent a single "run a file" tool (auto-detects `/input/case.json` and
  `/app/output`).
- Case-declared `queries` are folded into the retrieval plan; `workflow`,
  `import_state`, `quality` and similar sections are echoed into
  `result.case_context` so a reviewer can see they were read.
- PDF text extraction now tries `pdftotext`, `pdf-text`, `pdftext`, `mutool`,
  `pypdf`/`PyPDF2`, and finally a built-in zlib-stream decoder.
- The case's own `task.md` / `instructions.md` is never ingested as a document.
- Notes-like text without a DOI or year carries a 0.72 ranking prior so it does
  not outrank bibliographic records.
- Skill-root discovery checks `/skills/weekly-skill`, `/app/submission` and
  `/app/skills/weekly-skill` before falling back to a filesystem search.

## 1.0.0 — 2026-12-09

First public version.

- Case parsing by meaning (question, constraints, output contract, citation graph).
- Corpus ingestion for JSON/JSONL, CSV/TSV, BibTeX, RIS, XML, PDF and plain text,
  with Crossref / Europe PMC / OpenAlex / Semantic Scholar / PubMed shape detection.
- Conservative identity resolution (DOI; guarded title + year + author match;
  digit-guard against series parts).
- BM25F ranking with facet coverage, glossary expansion, pseudo-relevance
  feedback and citation-graph expansion; per-record evidence with verbatim quotes.
- Output-contract mapping with explicit `null` for fields the run cannot fill.
- Companion artifacts: markdown report, query log, screening table, corpus index,
  run manifest.
- Deterministic `result.json` (byte-identical across runs).
- Optional live Crossref / Europe PMC / OpenAlex fallback, used only when the
  case ships fewer than five records.
