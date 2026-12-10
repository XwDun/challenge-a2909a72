# Example material notes (synthetic)

This directory is part of the bundled **example**, not of any official case.

- `crossref_items.json` mimics a Crossref `/works` response for six records.
- `europepmc_page.jsonl` mimics one JSONL page from the Europe PMC REST API for
  three records, one of which is a preprint without a DOI.
- Two records appear in both files on purpose: the example exercises DOI-based
  de-duplication and cross-source metadata merging.
- `10.5555/*` is the reserved example DOI prefix. These records must not be
  cited as real publications.

The example exists so that a new user (or a reviewer) can run the Skill once
and see the full output contract without touching the official case data.
