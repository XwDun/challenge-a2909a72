> **参赛作品信息 · 北大专场学术效率赛**
>
> - 作品名称：源约束文献检索（source-bound-literature-retrieval）
> - 赛题：学术文献检索（challenge-a2909a72）
> - 参评 Attempt ID：**154235**（平台独立评测 **77.00 / 100**）
> - 作品版本：v1.4.0，对应本仓库标签 [`attempt-154235`](https://github.com/XwDun/challenge-a2909a72/tree/attempt-154235)，功能文件与提交 bundle 一致
> - 实测材料：见 [`evaluation/`](evaluation/)，含 8 次提交记录、本地回归测试 T1–T8、示例运行结果

# litsearch — source-bound academic literature retrieval

A self-contained Skill for agent harnesses that turns a research question plus a
supplied bibliographic corpus into a ranked, traceable candidate set.

- **Grounded**: every returned record comes from a file that ships with the case
  (or from a live API call that actually succeeded). No record is written from
  memory.
- **Auditable**: each candidate carries a file/JSON-pointer locator, the query
  terms it matched, the field where they matched, a score breakdown and a
  verbatim quote.
- **Honest**: empty results, missing metadata, unparseable PDFs and unreachable
  APIs are reported as such. No synthetic DOI, author or venue is ever emitted.
- **Deterministic**: the same case produces byte-identical `result.json` across
  runs; no timestamps or wall-clock values enter the result.
- **Portable**: Python standard library only; no network requirement.

## Contents

```
SKILL.md                  agent-facing instructions (YAML frontmatter)
README.md                 this file
scripts/
  litsearch.py            CLI: run | probe | summary | selfcheck | demo
  lit_case.py             case.json accessors (question, constraints, contract, graph)
  lit_ingest.py           file discovery, format parsing, record normalisation
  lit_dedup.py            identity resolution (DOI + guarded title/author/year match)
  lit_rank.py             tokenisation, glossary expansion, BM25F, facet scoring, evidence
  lit_contract.py         result assembly, contract mapping, self-check
  lit_report.py           markdown report, query log, screening table, console digest
  lit_live.py             optional Crossref / Europe PMC / OpenAlex augmentation
assets/
  glossary.json           ~150 bilingual term/abbreviation pairs
references/
  method.md               ranking and query-planning method
  interfaces.md           case.json discovery, contract mapping, result schema
  operations.md           runbook, exit codes, troubleshooting
  evaluation.md           self-check and honest comparison protocol
examples/
  example_case.json       synthetic case (clearly labelled, DOI prefix 10.5555)
  materials/              synthetic Crossref/Europe PMC responses
  example_run.md          real command output on the synthetic case
```

## Install

Copy the directory into the harness skill root (default `/skills/weekly-skill`).
No installation step, no third-party package.

Optional PDF extraction: `pdftotext` (poppler-utils) is preferred; `pdf-text`,
`mutool`, `pypdf`/`PyPDF2` are tried next, and a built-in stream decoder handles
simple text PDFs when none is installed. A PDF that yields no text at all is
reported as `pdf_text_unavailable` rather than silently skipped.

## Run

The commands below assume the current directory is the Skill root
(`cd /skills/weekly-skill`). At grading time the absolute form
`python3 /skills/weekly-skill/scripts/litsearch.py ...` is equivalent.

```bash
# one call, no arguments: reads /input/case.json, writes /app/output/result.json
python3 scripts/run_case.py

# inspect the case without writing anything
python3 scripts/litsearch.py probe --case /input/case.json

# full retrieval
python3 scripts/litsearch.py run --case /input/case.json --out /app/output

# validate the result against the declared output contract
python3 scripts/litsearch.py selfcheck --case /input/case.json --result /app/output/result.json

# run the bundled synthetic example
python3 scripts/litsearch.py demo --out /tmp/litsearch-demo
```

## What the pipeline does

1. **Case parsing** — finds the research question, constraints, output contract
   and citation graph by meaning, not by a fixed key name.
2. **Corpus ingestion** — walks the case directory, parses JSON/JSONL, CSV/TSV,
   BibTeX, RIS, XML, PDF and plain text, recognises Crossref / Europe PMC /
   OpenAlex / Semantic Scholar / PubMed shapes, and records a locator per record.
3. **Identity resolution** — DOI first; title matching requires 0.97 similarity,
   the same year, a shared author, and 0.99 when DOIs or venues differ.
4. **Query planning** — facets from the question, bilingual glossary expansion,
   abbreviation expansion, quoted phrases, and three scoring rounds plus an
   optional citation-graph round.
5. **Ranking** — BM25F over title/keywords/abstract/venue/authors/full text, plus
   facet coverage, title-term coverage, recency, citation and metadata priors,
   with a light MMR pass for near-duplicate titles.
6. **Reporting** — `result.json` mapped onto the case's own `output_contract`,
   plus a markdown report, a query log, a screening table and a corpus index.

## Scope and limits

- Recall is bounded by the supplied corpus. That is intentional: the official
  cases are source-bound, and the Skill reports the boundary instead of
  pretending to have searched the whole literature.
- The bilingual glossary covers common terms across ML/NLP, biomedicine,
  materials/chemistry, energy, physics and earth science. Unknown terminology is
  handled by pseudo-relevance feedback, but a fully Chinese question against a
  fully English corpus with no glossary overlap degrades to metadata ordering;
  the run flags this as `vocabulary_match_degraded`.
- PDF extraction quality depends on the PDF having a text layer. Scanned PDFs
  need OCR, which this Skill does not perform.
- Live APIs are opt-in and only used when the case supplies fewer than five
  records. Crossref and OpenAlex are queried; Europe PMC is queried with a short
  timeout and skipped after repeated failures.

## Maintenance

- The glossary is plain JSON: add `{"zh": [...], "en": [...], "abbr": [...]}` pairs.
- Ranking weights live in `lit_rank.eval_round` and the three `add_round` calls;
  they are explicit numbers, not learned parameters.
- The result schema is stable at version 1.0.0. `contract_report` records which
  declared fields were filled and which stayed `null`.
