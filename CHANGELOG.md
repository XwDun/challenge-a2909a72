# Changelog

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
