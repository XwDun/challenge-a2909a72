# Method

## 1. Problem framing

The official cases are **source-bound**: the case ships a snapshot of real
bibliographic material (Crossref/Europe PMC/publisher responses, PDFs, a retained
reference graph) and the task is to retrieve and screen within that snapshot.
The method therefore has two jobs that a chat-only baseline does not do:

1. turn heterogeneous files into one normalised, de-duplicated record set with a
   locator per record;
2. rank that set against an explicit, recorded query plan and attach per-record
   evidence.

Live API search exists as a fallback but is off by default when the case corpus
is non-trivial, because extra records outside the snapshot dilute precision
against a source-bound gold set.

## 2. Query planning

### 2.1 Facets

The question is split on sentence punctuation, semicolons, and contrast words
(`and`, `versus`, `compared with`, `与`, `和`, `及`). Clauses that are
instructions rather than content (`请检索…`, `please find…`, `give the top 10…`)
are dropped, as are clauses that contain nothing but years and numbers. Each
remaining clause becomes a facet with its own term set. Facets serve two
purposes: they drive the coverage report, and they contribute a coverage term to
the ranking score.

### 2.2 Bilingual expansion

`assets/glossary.json` maps Chinese terms, English terms and abbreviations onto
one another, e.g. `钙钛矿 ↔ perovskite`, `稳定性 ↔ stability / long-term
stability / durability`, `RAG ↔ retrieval-augmented generation`. Expansion is
applied only when the source term actually occurs in the question. Against a
Chinese corpus the Chinese surface forms are also indexed; against an English
corpus the Chinese forms are translated instead of being indexed as
unmatchable tokens.

### 2.3 Corpus-vocabulary filter

A term with document frequency zero cannot discriminate. Before scoring, every
query term is checked against the corpus vocabulary; absent terms are dropped
from the scoring rounds but their facets remain in the coverage report as
explicit gaps. If fewer than two base terms survive, the run sets
`vocabulary_match_degraded = true` and falls back to metadata, recency and
citation priors rather than pretending the lexical match succeeded.

## 3. Ranking

### 3.1 BM25F

For a record $d$ and query term $t$ with query weight $q_t$:

$$
\mathrm{tf}_w(d,t) = \sum_{f \in F} w_f \cdot \mathrm{tf}(d,f,t),
\qquad
|d|_w = \sum_{f \in F} w_f \cdot |d_f|
$$

$$
\mathrm{score}_{\mathrm{BM25}}(d) = \sum_{t} q_t \cdot \mathrm{idf}(t) \cdot
\frac{\mathrm{tf}_w(d,t)\,(k_1+1)}
     {\mathrm{tf}_w(d,t) + k_1\left(1-b+b\,\frac{|d|_w}{\overline{|d|}_w}\right)}
$$

with $k_1 = 1.25$, $b = 0.75$, and field weights

| field | weight |
|---|---|
| title | 3.2 |
| keywords | 2.0 |
| abstract | 1.0 |
| full text | 0.5 |
| venue | 0.45 |
| authors | 0.2 |

$\mathrm{idf}(t) = \ln\!\left(1 + \frac{N - \mathrm{df}(t) + 0.5}{\mathrm{df}(t) + 0.5}\right)$.

### 3.2 Combined score

Each round normalises BM25 by its own maximum and combines:

$$
S = 0.60\,\hat{s}_{\mathrm{BM25}} + 0.20\,c_{\mathrm{facet}}
  + 0.10\,c_{\mathrm{title}} + 0.03\,\mathbb{1}_{\text{phrase}}
  + 0.03\,r_{\mathrm{year}} + 0.01\,r_{\mathrm{cite}}
  + 0.03\,\frac{m}{6}
$$

where $c_{\mathrm{facet}}$ is the fraction of facets with at least one matching
term, $c_{\mathrm{title}}$ is the fraction of core query terms present in the
title, $r_{\mathrm{year}} = e^{-\Delta/18}$, $r_{\mathrm{cite}}$ is a log-scaled
citation prior, and $m$ is the number of the six core metadata fields present
(title, authors, year, venue, DOI, abstract). The metadata prior is what keeps a
loose PDF or a README from outranking a well-described paper.

### 3.3 Three rounds

| round | terms | intent |
|---|---|---|
| 1 lexical | question terms only | precision baseline; no expansion |
| 2 expanded+faceted | + glossary/abbreviation expansion, facet coverage weighted | recall with facet discipline |
| 3 feedback | + top-12 terms from the top-8 records of round 2, weight 0.45 | recover vocabulary the question did not contain |

Per record, the best-scoring round is kept and recorded as `winning_round`, so a
reviewer can see whether a hit came from the literal question, from expansion,
or from feedback.

### 3.4 Citation-graph round

When the case includes a reference graph, the top-12 seeds are expanded one hop
along both directions (`references` and `cited_by`). A neighbour receives
`+0.12 · s_seed · decay` with decay 0.6 for references and 0.5 for citations,
and the edge that produced the boost is stored in the record's evidence. This is
how a paper that never mentions the question wording but is the methodological
source of a top hit still enters the candidate set.

### 3.5 Diversity

A light MMR pass ($\lambda = 0.93$) over the first 60 records reduces runs of
near-identical titles without materially changing the score order.

## 4. Identity resolution

1. **DOI**: normalised (lower-case, prefix stripped) and merged unconditionally.
2. **Title**: $\mathrm{ratio} \ge 0.97$, same year (both present), at least one
   shared author, and $\mathrm{ratio} \ge 0.99$ when the DOIs differ or the venues
   differ.
3. **Digit guard**: titles that differ only in their numbers (`… part 1` vs
   `… part 2`) are never merged.
4. Fields are merged with source priority (peer-reviewed metadata > local PDF >
   free text); disagreements are kept in `conflicts` instead of being silently
   overwritten.

Candidate pairs are found through an inverted index on title tokens, so the
procedure stays near-linear for a few thousand records.

## 5. Evidence model

For every returned record the Skill stores:

- `matched_terms` — the query terms found in the record (display form, not stem);
- `matched_in_fields` — title / abstract / keywords;
- `facets_covered` — which sub-questions the record answers;
- `score_components` — BM25, facet, title, phrase, recency, citation;
- `quote` — a verbatim span from the title or abstract containing a matched term;
- `source_locator` — file path, JSON pointer or PDF page source, native id, and
  every additional source that merged into this record.

A reviewer can therefore re-open the cited file at the recorded pointer and see
the same text.

## 6. Determinism

No random sampling, no wall-clock input, no hash-order iteration in the output.
The only time-dependent values live in `run_manifest.json`, not in
`result.json`. Two runs on the same corpus produce byte-identical results, which
is what makes the three repetitions of the official evaluation comparable.
