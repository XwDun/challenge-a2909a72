"""Retrieval core: tokenisation, query planning, BM25F ranking, evidence.

Design notes
------------
* BM25F over title / keywords / abstract / venue / authors / full text with
  field weights, so a title hit outranks a passing mention in a long PDF.
* Query planning is explicit: the question is split into facets, each facet is
  expanded with the curated bilingual glossary, and three deterministic rounds
  (lexical, faceted, pseudo-relevance feedback) are scored separately.  The
  winning round is recorded per record, which makes the ranking auditable.
* No random component, no wall-clock input to the score: two runs on the same
  corpus produce the same ranking and the same bytes in result.json.
* Every returned record carries the query terms it matched, the field where
  they matched, and a verbatim quote when one is available.
"""

from __future__ import annotations

import json
import math
import os
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

# --------------------------------------------------------------------------
# tokenisation
# --------------------------------------------------------------------------

LATIN_RE = re.compile(r"[a-z0-9][a-z0-9\-\+\.']*")
CJK_RE = re.compile(r"[\u4e00-\u9fff]+")

STOPWORDS = set("""
a an the and or but if then than that this these those of in on at to for from by with without
within into onto over under about across between among during before after above below up down out off
is are was were be been being am do does did doing have has had having will would shall should can could
may might must not no nor so such as also more most less least very much many few both each either neither
one two three four five six seven eight nine ten first second third new novel recent study studies paper
papers article articles research researcher researchers result results method methods approach approaches
using used use uses based via toward towards towards per vs versus et al etc ie eg
we our you your they their it its he she his her them us this that what which who whom whose when where why how
""".split())

# Domain-neutral academic filler: kept in the index (IDF handles them) but not
# promoted to query terms unless the question has nothing else.
WEAK_TERMS = set("""
review overview survey analysis analyses systematic literature mapping scoping
potential role effect effects impact impacts influence affect affects improve improves
evidence evaluation assessment comparison comparisons performance application applications
determine examine investigate explore assess compare
case cases example examples framework model models modeling modelling
""".split())

BRITISH_AMERICAN = {
    "behaviour": "behavior", "behaviours": "behaviors", "colour": "color",
    "modelling": "modeling", "modelled": "modeled", "analyse": "analyze",
    "analysed": "analyzed", "analysing": "analyzing", "optimise": "optimize",
    "optimised": "optimized", "optimisation": "optimization",
    "characterise": "characterize", "characterised": "characterized",
    "characterisation": "characterization", "organisation": "organization",
    "generalise": "generalize", "generalisation": "generalization",
    "recognise": "recognize", "summarise": "summarize", "utilise": "utilize",
    "favour": "favor", "labour": "labor", "fibre": "fiber", "litre": "liter",
    "catalogue": "catalog", "programme": "program",
}


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    return text


def stem(token: str) -> str:
    """A deliberately small Porter-like stemmer (recall oriented)."""
    if len(token) <= 4 or token.isdigit() or re.fullmatch(r"[a-z]{1,4}\d*", token):
        return token
    w = token
    if w.endswith("ies") and len(w) > 5:
        w = w[:-3] + "y"
    elif w.endswith("sses"):
        w = w[:-2]
    elif w.endswith("xes") or w.endswith("ches") or w.endswith("shes"):
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    for suf in ("ingly", "edly", "ing", "ed", "ly"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            w = w[: -len(suf)]
            break
    if w.endswith("e") and len(w) > 5:
        w = w[:-1]
    return w


def tokenize(text: str, keep_raw: bool = False) -> List[str]:
    text = fold(text)
    tokens: List[str] = []
    for mt in LATIN_RE.finditer(text):
        tok = mt.group(0).strip(".-'")
        if not tok:
            continue
        if "-" in tok:
            parts = [p for p in tok.split("-") if len(p) > 1]
            base = tok.replace("-", "")
            tokens.append(base)
            tokens.extend(parts)
        elif "." in tok and not re.match(r"^\d+\.\d+$", tok):
            tokens.extend([p for p in tok.split(".") if len(p) > 1])
        else:
            tokens.append(tok)
    for mt in CJK_RE.finditer(text):
        run = mt.group(0)
        if len(run) <= 6:
            tokens.append(run)
        for i in range(len(run) - 1):
            tokens.append(run[i:i + 2])
    out: List[str] = []
    seen = set()
    for tok in tokens:
        if keep_raw:
            if tok not in seen:
                seen.add(tok)
                out.append(tok)
            continue
        st = stem(tok)
        if len(st) < 2 and not st.isdigit():
            continue
        if st not in seen:
            seen.add(st)
            out.append(st)
    return out


def raw_tokens(text: str) -> List[str]:
    """Lower-cased Latin tokens before stemming (used for display/evidence)."""
    text = fold(text)
    out: List[str] = []
    for mt in LATIN_RE.finditer(text):
        tok = mt.group(0).strip(".-'")
        if tok:
            out.append(tok)
    return out


def content_tokens(text: str) -> List[str]:
    return [t for t in tokenize(text) if t not in STOPWORDS and not t.isdigit()]


# --------------------------------------------------------------------------
# glossary
# --------------------------------------------------------------------------

class Glossary:
    def __init__(self, data: Optional[Dict[str, Any]] = None):
        self.pairs: List[Dict[str, Any]] = (data or {}).get("pairs", []) if data else []
        self.zh_index: Dict[str, List[str]] = {}
        self.en_index: Dict[str, List[str]] = {}
        self.abbr_index: Dict[str, List[str]] = {}
        for pair in self.pairs:
            zh_terms = [fold(t) for t in pair.get("zh", [])]
            en_terms = [fold(t) for t in pair.get("en", [])]
            abbrs = [fold(t) for t in pair.get("abbr", [])]
            for zh in zh_terms:
                self.zh_index.setdefault(zh, [])
                for t in en_terms + abbrs:
                    if t not in self.zh_index[zh]:
                        self.zh_index[zh].append(t)
            for en in en_terms:
                self.en_index.setdefault(en, [])
                for t in zh_terms + abbrs:
                    if t not in self.en_index[en]:
                        self.en_index[en].append(t)
            for a in abbrs:
                self.abbr_index.setdefault(a, [])
                for t in en_terms:
                    if t not in self.abbr_index[a]:
                        self.abbr_index[a].append(t)

    @classmethod
    def load(cls, path: str) -> "Glossary":
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return cls(json.load(fh))
        except Exception:
            return cls({})

    def expand(self, term: str) -> Set[str]:
        term = fold(term)
        out: Set[str] = set()
        if term in self.zh_index:
            out.update(self.zh_index[term])
        if term in self.en_index:
            out.update(self.en_index[term])
        if term in self.abbr_index:
            out.update(self.abbr_index[term])
        # a Chinese phrase may contain a glossary key as a substring
        if any("\u4e00" <= ch <= "\u9fff" for ch in term):
            for zh, en in self.zh_index.items():
                if len(zh) >= 2 and zh in term:
                    out.update(en)
        return out

    def match_in_text(self, text: str) -> Set[str]:
        """Glossary terms (zh or en) that occur in the text."""
        text_f = fold(text)
        hits: Set[str] = set()
        for zh in self.zh_index:
            if len(zh) >= 2 and zh in text_f:
                hits.add(zh)
        for en in self.en_index:
            if len(en) >= 4 and re.search(r"(?<![a-z])" + re.escape(en) + r"(?![a-z])", text_f):
                hits.add(en)
        return hits


# --------------------------------------------------------------------------
# index
# --------------------------------------------------------------------------

FIELD_WEIGHTS = [
    ("title", 3.2),
    ("keywords", 2.0),
    ("abstract", 1.0),
    ("venue", 0.45),
    ("authors", 0.2),
    ("fulltext", 0.5),
]


class Index:
    def __init__(self, records: List[Dict[str, Any]]):
        self.records = records
        self.n = len(records)
        self.field_tokens: Dict[str, List[List[str]]] = {}
        self.field_tf: Dict[str, List[Dict[str, float]]] = {}
        self.field_len: Dict[str, List[int]] = {}
        self.df: Dict[str, int] = {}
        self.avgdl = 0.0
        self._build()

    def _field_text(self, rec: Dict[str, Any], field: str) -> str:
        if field == "authors":
            return " ".join(rec.get("authors") or [])
        if field == "keywords":
            return " ".join(rec.get("keywords") or [])
        return rec.get(field) or ""

    def _build(self):
        total_len = 0.0
        for field, weight in FIELD_WEIGHTS:
            toks_per_doc: List[List[str]] = []
            tf_per_doc: List[Dict[str, float]] = []
            len_per_doc: List[int] = []
            for rec in self.records:
                toks = tokenize(self._field_text(rec, field))
                toks_per_doc.append(toks)
                tf: Dict[str, float] = {}
                for tok in toks:
                    tf[tok] = tf.get(tok, 0.0) + 1.0
                tf_per_doc.append(tf)
                len_per_doc.append(len(toks))
                total_len += weight * len(toks)
            self.field_tokens[field] = toks_per_doc
            self.field_tf[field] = tf_per_doc
            self.field_len[field] = len_per_doc
        # document frequency on the union of fields (record-level)
        for idx in range(self.n):
            seen: Set[str] = set()
            for field, _ in FIELD_WEIGHTS:
                seen.update(self.field_tf[field][idx].keys())
            for tok in seen:
                self.df[tok] = self.df.get(tok, 0) + 1
        self.avgdl = total_len / max(1, self.n)
        # cache document token sets for evidence and MMR
        self.doc_tokens: List[Set[str]] = []
        self.title_tokens: List[Set[str]] = []
        for idx in range(self.n):
            union: Set[str] = set()
            for field, _ in FIELD_WEIGHTS:
                union.update(self.field_tf[field][idx].keys())
            self.doc_tokens.append(union)
            self.title_tokens.append(set(self.field_tf["title"][idx].keys()))

    def idf(self, term: str) -> float:
        df = self.df.get(term, 0)
        return math.log(1.0 + (self.n - df + 0.5) / (df + 0.5)) if self.n else 0.0

    def bm25(self, term_weights: Dict[str, float], k1: float = 1.25, b: float = 0.75) -> List[float]:
        scores = [0.0] * self.n
        if not term_weights:
            return scores
        weighted_len = [0.0] * self.n
        for field, weight in FIELD_WEIGHTS:
            for idx, ln in enumerate(self.field_len[field]):
                weighted_len[idx] += weight * ln
        for term, qweight in term_weights.items():
            if term not in self.df:
                continue
            idf = self.idf(term)
            if idf <= 0:
                continue
            for idx in range(self.n):
                tf = 0.0
                for field, weight in FIELD_WEIGHTS:
                    val = self.field_tf[field][idx].get(term)
                    if val:
                        tf += weight * val
                if tf <= 0:
                    continue
                dl = weighted_len[idx] or 1.0
                denom = tf + k1 * (1.0 - b + b * dl / (self.avgdl or 1.0))
                scores[idx] += qweight * idf * (tf * (k1 + 1.0)) / (denom or 1.0)
        return scores


# --------------------------------------------------------------------------
# query planning
# --------------------------------------------------------------------------

FACET_SPLIT = re.compile(
    r"[;；。？?！!\n，,]|\b(?:and|versus|vs\.?|compared (?:with|to)|in contrast to|as well as)\b|、|与|和|及|以及",
    re.I,
)

# Words that describe the request itself, not its subject.  They are removed
# before a clause is kept as a coverage facet, so that "请从随附的 Crossref
# 检索结果中找出 2019–2024 年发表的论文" does not become a facet of its own.
REQUEST_WORDS_RE = re.compile(
    r"(我在写|我想写|笔者|请从|请帮|请给出|随附|检索结果|检索到|返回的|找出|列出|给出|按相关性|排序依据|"
    r"最相关的|直接相关的|相关的|论文|文献|综述|筛选|排除|说明|要求|任务|验收|发表|一篇|关于|针对|围绕|"
    r"Crossref|OpenAlex|Europe\s*PMC|PubMed|Scopus|Web\s*of\s*Science|Google\s*Scholar|DOI|https?://\S+)",
    re.I,
)
YEAR_OR_COUNT_RE = re.compile(r"\b(?:19[5-9]\d|20[0-3]\d)\b|\d+")


def _facet_body_terms(clause: str) -> str:
    body = REQUEST_WORDS_RE.sub(" ", clause)
    body = YEAR_OR_COUNT_RE.sub(" ", body)
    body = re.sub(r"\s+", " ", body).strip(" 的")
    return body


def _facet_has_substance(body: str) -> bool:
    cjk = re.findall(r"[\u4e00-\u9fff]", body)
    latin = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", body)]
    if len(cjk) >= 4:
        return True
    return len(latin) >= 1 and len(cjk) >= 0 and len(body) >= 4

INSTRUCTION_RE = re.compile(
    r"^\s*(?:请|please|给出|give|provide|返回|return|检索|search|find|identify|list|列出|输出|output|"
    r"要求|requirement|任务|task|回答|answer|总结|summari[sz]e|按照|follow)",
    re.I,
)

PHRASE_RE = re.compile(r'"([^"]{3,120})"|“([^”]{3,120})”|「([^」]{3,120})」')


def _year_prior(year: Optional[int], current_year: int = 2026) -> float:
    if not isinstance(year, int):
        return 0.3
    delta = current_year - year
    if delta < 0:
        delta = 0
    return max(0.0, min(1.0, math.exp(-delta / 18.0)))


def _citation_prior(citations: Optional[int], max_cites: int) -> float:
    if not isinstance(citations, int) or citations <= 0 or max_cites <= 0:
        return 0.0
    return min(1.0, math.log1p(citations) / math.log1p(max_cites))


def split_facets(question: str) -> List[str]:
    parts = [p.strip(" \t，,.-") for p in FACET_SPLIT.split(question or "")]
    facets = []
    for part in parts:
        if not part:
            continue
        if INSTRUCTION_RE.match(part):
            continue
        # drop clauses that only describe the request (source names, years,
        # counts, "please give me the 10 most relevant papers")
        body = _facet_body_terms(part)
        if not _facet_has_substance(body):
            continue
        # drop clauses that are only years / counts (no content at all)
        stripped = re.sub(r"\b(19[5-9]\d|20[0-3]\d)\b|\d+", "", body)
        if len(re.findall(r"[\u4e00-\u9fff]|[A-Za-z]{3,}", stripped)) < 1:
            continue
        if content_tokens(body):
            facets.append(body)
    if not facets:
        facets = [question or ""]
    return facets


CJK_PARTICLES = "的了在中与和及对为是等请把被从到将其该这那有无可以于而或给更具各每"
CJK_PARTICLE_RE = re.compile("[" + CJK_PARTICLES + "]")

# Source names and URL fragments appear in task statements ("from Crossref and
# OpenAlex") but are not topical terms; keeping them would score every record
# from that source a little higher.
SOURCE_TOKENS = {
    "crossref", "openalex", "europepmc", "pubmed", "pmc", "scopus", "wos",
    "webofscience", "scholar", "google", "doi", "http", "https", "www",
    "org", "com", "json", "jsonl", "csv", "pdf", "xml", "html",
}


def cjk_segments(text: str) -> List[str]:
    """Split Chinese runs on grammatical particles into content phrases."""
    out: List[str] = []
    for mt in CJK_RE.finditer(text or ""):
        run = mt.group(0)
        for part in CJK_PARTICLE_RE.split(run):
            part = part.strip()
            if len(part) >= 2:
                out.append(part)
            if len(part) > 6:
                out.extend(part[i:i + 2] for i in range(len(part) - 1))
    return out


def _is_cjk(token: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in token)


def collect_query_terms(question: str, glossary: Glossary, constraints: Dict[str, Any],
                        cjk_mode: bool = False) -> Dict[str, Any]:
    """Build base terms, expansion map and facets.

    ``cjk_mode`` is enabled only when the corpus itself contains Chinese
    records; against an English corpus, Chinese surface forms are translated
    through the glossary instead of being indexed as un-matchable tokens.
    """
    base: List[str] = []
    seen: Set[str] = set()
    display: Dict[str, str] = {}

    def push(term: str, surface: Optional[str] = None):
        surface = surface or term
        term = stem(term)
        if not term or term in seen or term in STOPWORDS:
            return
        seen.add(term)
        base.append(term)
        display.setdefault(term, surface)

    for raw in raw_tokens(question or ""):
        st = stem(raw)
        if _is_cjk(st) or st in STOPWORDS or st in WEAK_TERMS:
            continue
        if st in SOURCE_TOKENS or st.isdigit():
            continue
        push(raw)

    quoted: List[str] = []
    for mt in PHRASE_RE.finditer(question or ""):
        phrase = next(g for g in mt.groups() if g)
        quoted.append(phrase.strip())
        for raw in raw_tokens(phrase):
            if not _is_cjk(raw) and stem(raw) not in STOPWORDS:
                push(raw)

    expansion: Dict[str, Set[str]] = {}
    glossary_hits = glossary.match_in_text(question or "")
    for hit in sorted(glossary_hits):
        raw_exps = [t.strip().lower() for t in sorted(glossary.expand(hit)) if t]
        exps = {stem(t) for t in raw_exps}
        expansion[stem(hit)] = exps
        if cjk_mode:
            for seg in cjk_segments(hit):
                push(seg, seg)
        for surface in sorted(set(raw_exps)):
            if _is_cjk(surface):
                continue
            if stem(surface) not in WEAK_TERMS:
                push(surface, surface)

    if cjk_mode:
        for seg in cjk_segments(question or ""):
            push(seg, seg)

    provided = constraints.get("provided_queries") or []
    if isinstance(provided, list):
        for query in provided[:40]:
            for raw in raw_tokens(str(query)):
                if stem(raw) not in STOPWORDS and stem(raw) not in WEAK_TERMS:
                    push(raw)

    if not base:
        for raw in raw_tokens(question or ""):
            if stem(raw) not in STOPWORDS:
                push(raw)

    facets = []
    for facet_text in split_facets(question):
        terms: List[str] = []
        fseen: Set[str] = set()

        def fpush(term: str):
            term = stem(term)
            if term and term not in fseen and term not in STOPWORDS:
                fseen.add(term)
                terms.append(term)

        for tok in tokenize(facet_text):
            if _is_cjk(tok):
                continue
            if tok not in WEAK_TERMS and tok not in SOURCE_TOKENS and not tok.isdigit():
                fpush(tok)
        for hit in sorted(glossary.match_in_text(facet_text)):
            for en in sorted(glossary.expand(hit)):
                if not _is_cjk(en):
                    fpush(en)
        if cjk_mode:
            for seg in cjk_segments(facet_text):
                fpush(seg)
        if terms:
            facets.append({"text": facet_text[:300], "terms": terms})
    if len(facets) < 2:
        facets = [{"text": t, "terms": [t]} for t in base[:6]]

    explicit = constraints.get("facets") or constraints.get("must_cover")
    if isinstance(explicit, list) and explicit:
        made = []
        for f in explicit:
            terms = [stem(t) for t in tokenize(str(f)) if not _is_cjk(t) and t not in STOPWORDS]
            for hit in glossary.match_in_text(str(f)):
                terms += [stem(e) for e in sorted(glossary.expand(hit)) if not _is_cjk(e)]
            if terms:
                made.append({"text": str(f)[:300], "terms": terms})
        if made:
            facets = made

    return {
        "base_terms": base,
        "display": display,
        "quoted": quoted,
        "expansion": expansion,
        "facets": facets,
    }


def question_years(question: str) -> Tuple[Optional[int], Optional[int]]:
    years = sorted(int(y) for y in re.findall(r"\b(19[5-9]\d|20[0-3]\d)\b", question or ""))
    if len(years) >= 2:
        return years[0], years[-1]
    if len(years) == 1:
        if re.search(r"(?:since|after|from|自|从)\s*" + str(years[0]), question or "", re.I):
            return years[0], None
    return None, None


# --------------------------------------------------------------------------
# scoring
# --------------------------------------------------------------------------

def _phrase_hit(rec: Dict[str, Any], phrases: Sequence[str]) -> bool:
    if not phrases:
        return False
    hay = fold(" ".join([rec.get("title") or "", rec.get("abstract") or ""]))
    for phrase in phrases:
        if fold(phrase) in hay:
            return True
    return False


def eval_round(
    index: Index,
    term_weights: Dict[str, float],
    facet_terms: List[Set[str]],
    phrases: Sequence[str],
    opts: Dict[str, Any],
) -> List[Dict[str, Any]]:
    bm25 = index.bm25(term_weights)
    max_bm25 = max(bm25) if bm25 else 0.0
    max_cites = max((r.get("citations") or 0) for r in index.records) if index.records else 0
    core_terms = [t for t in term_weights if term_weights[t] >= 1.0]
    results = []
    for idx, rec in enumerate(index.records):
        if max_bm25 > 0:
            norm = bm25[idx] / max_bm25
        else:
            norm = 0.0
        doc_tokens = index.doc_tokens[idx]
        title_tokens = index.title_tokens[idx]
        facet_cov = 0.0
        facet_hits: List[int] = []
        if facet_terms:
            for fi, terms in enumerate(facet_terms):
                if terms & doc_tokens:
                    facet_cov += 1.0
                    facet_hits.append(fi)
            facet_cov /= len(facet_terms)
        title_cov = 0.0
        if core_terms:
            hits = sum(1 for t in core_terms if t in title_tokens)
            title_cov = hits / len(core_terms)
        phrase = 1.0 if _phrase_hit(rec, phrases) else 0.0
        recency = _year_prior(rec.get("year"))
        cite = _citation_prior(rec.get("citations"), max_cites)
        score = (
            opts.get("w_bm25", 0.60) * norm
            + opts.get("w_facet", 0.20) * facet_cov
            + opts.get("w_title", 0.10) * title_cov
            + opts.get("w_phrase", 0.03) * phrase
            + opts.get("w_recency", 0.03) * recency
            + opts.get("w_cite", 0.01) * cite
            + opts.get("w_complete", 0.03) * (rec.get("metadata_completeness") or 0) / 6.0
        )
        matched = [t for t in term_weights if t in doc_tokens]
        results.append({
            "idx": idx,
            "score": score,
            "bm25": bm25[idx],
            "norm_bm25": norm,
            "facet_cov": facet_cov,
            "facet_hits": facet_hits,
            "title_cov": title_cov,
            "phrase": bool(phrase),
            "matched": matched,
        })
    return results


def _evidence_quote(rec: Dict[str, Any], terms: Iterable[str], max_len: int = 240) -> str:
    """A verbatim span from title/abstract that contains at least one query term."""
    terms = [t for t in terms if len(t) >= 3][:12]
    for field in ("title", "abstract"):
        text = rec.get(field) or ""
        if not text:
            continue
        low = fold(text)
        best = None
        for term in terms:
            pos = low.find(term)
            if pos >= 0 and (best is None or pos < best):
                best = pos
        if best is not None:
            start = max(0, best - 60)
            end = min(len(text), best + max_len - 60)
            snippet = text[start:end].strip()
            prefix = "…" if start > 0 else ""
            suffix = "…" if end < len(text) else ""
            return f"{prefix}{snippet}{suffix}"
    return ""


def _mmr(ranked: List[Tuple[int, float]], index: Index, k: int, lam: float = 0.9) -> List[Tuple[int, float]]:
    """Light diversity pass; keeps the score as the dominant signal."""
    selected: List[Tuple[int, float]] = []
    pool = list(ranked)
    while pool and len(selected) < k:
        best = None
        best_val = -1e9
        for item in pool:
            idx, score = item
            if selected:
                sim = 0.0
                toks = index.title_tokens[idx]
                for sel_idx, _ in selected:
                    other = index.title_tokens[sel_idx]
                    union = toks | other
                    if union:
                        sim = max(sim, len(toks & other) / len(union))
                val = lam * score - (1 - lam) * sim
            else:
                val = score
            if val > best_val + 1e-12:
                best_val = val
                best = item
        selected.append(best)
        pool.remove(best)
    return selected


def _cjk_corpus(records: List[Dict[str, Any]]) -> bool:
    if not records:
        return False
    hits = 0
    for rec in records:
        title = rec.get("title") or ""
        if any("\u4e00" <= ch <= "\u9fff" for ch in title):
            hits += 1
    return hits / len(records) >= 0.25


def rank_records(
    records: List[Dict[str, Any]],
    question: str,
    constraints: Dict[str, Any],
    glossary: Glossary,
    graph: Dict[str, Any],
) -> Dict[str, Any]:
    plan = collect_query_terms(question, glossary, constraints, cjk_mode=_cjk_corpus(records))
    index = Index(records)

    # Terms absent from the corpus vocabulary cannot discriminate; drop them
    # from scoring but keep the facets on record as coverage gaps.
    detected_base = list(plan["base_terms"])
    matched_base = [t for t in detected_base if t in index.df]
    degraded = len(matched_base) < 2
    for facet in plan["facets"]:
        facet["matched_terms"] = [t for t in facet["terms"] if t in index.df]
        facet["absent"] = not facet["matched_terms"]
    if degraded:
        matched_base = [t for t in matched_base if t in index.df]

    y_from = constraints.get("year_from") or constraints.get("from_year")
    y_to = constraints.get("year_to") or constraints.get("to_year")
    if y_from is None and y_to is None:
        y_from, y_to = question_years(question)
    try:
        y_from = int(y_from) if y_from is not None else None
        y_to = int(y_to) if y_to is not None else None
    except (TypeError, ValueError):
        y_from = y_to = None

    base_terms = matched_base
    expansion_terms: List[str] = []
    if not degraded:
        for term, exps in plan["expansion"].items():
            for e in sorted(exps):
                if e and e not in expansion_terms and e not in base_terms and e in index.df:
                    expansion_terms.append(e)

    facet_sets = [set(f.get("matched_terms") or []) for f in plan["facets"]]
    plan["detected_base_terms"] = detected_base
    plan["matched_base_terms"] = matched_base
    plan["degraded_vocabulary_match"] = degraded
    plan["absent_facets"] = [f["text"] for f in plan["facets"] if f.get("absent")]

    rounds: List[Dict[str, Any]] = []
    round_results: List[List[Dict[str, Any]]] = []

    def add_round(name: str, term_weights: Dict[str, float], opts: Dict[str, Any], note: str):
        res = eval_round(index, term_weights, facet_sets, plan["quoted"], opts)
        rounds.append({
            "round": len(rounds) + 1,
            "name": name,
            "terms": sorted(term_weights.keys()),
            "term_count": len(term_weights),
            "weighting": {k: opts[k] for k in opts},
            "note": note,
            "records_scored": len(res),
            "records_nonzero": sum(1 for r in res if r["score"] > 0),
        })
        round_results.append(res)
        return res

    base_weights = {t: 1.0 for t in base_terms}
    r1 = add_round("lexical", base_weights, {"w_bm25": 0.78, "w_facet": 0.08, "w_title": 0.10, "w_phrase": 0.02, "w_recency": 0.02, "w_cite": 0.0},
                   "question terms only; precision-oriented baseline")

    exp_weights = dict(base_weights)
    for t in expansion_terms:
        exp_weights[t] = 0.55
    r2 = add_round("expanded_faceted", exp_weights, {"w_bm25": 0.55, "w_facet": 0.27, "w_title": 0.10, "w_phrase": 0.04, "w_recency": 0.03, "w_cite": 0.01},
                   "glossary expansion + facet coverage")

    # pseudo-relevance feedback from the expanded round
    feedback_terms: List[str] = []
    top_idx = sorted(range(len(r2)), key=lambda i: (-r2[i]["score"], index.records[i].get("year") or 0))[:8]
    counts: Dict[str, float] = {}
    for i in top_idx:
        rec = index.records[i]
        for tok in tokenize(rec.get("title") or ""):
            if tok not in STOPWORDS:
                counts[tok] = counts.get(tok, 0) + 2.0
        for tok in tokenize(rec.get("abstract") or ""):
            if tok not in STOPWORDS:
                counts[tok] = counts.get(tok, 0) + 0.5
    ranked_feedback = []
    for tok, tf in counts.items():
        if tok in exp_weights or len(tok) < 3:
            continue
        weight = tf * index.idf(tok)
        ranked_feedback.append((weight, tok))
    ranked_feedback.sort(key=lambda x: (-x[0], x[1]))
    feedback_terms = [tok for _, tok in ranked_feedback[:12]]
    r3_weights = dict(exp_weights)
    for tok in feedback_terms:
        r3_weights[tok] = 0.45
    r3 = add_round("feedback", r3_weights, {"w_bm25": 0.55, "w_facet": 0.25, "w_title": 0.10, "w_phrase": 0.04, "w_recency": 0.04, "w_cite": 0.02},
                   "Rocchio-style expansion from top 8 of round 2")

    # ---- graph expansion -------------------------------------------------
    graph_boost: Dict[int, Dict[str, Any]] = {}
    if graph and graph.get("nodes") and graph.get("edges"):
        node_to_idx: Dict[str, int] = {}
        for idx, rec in enumerate(index.records):
            keys = [rec.get("doi") or "", rec.get("native_id") or "", rec.get("title") or ""]
            for key in keys:
                if key:
                    node_to_idx.setdefault(fold(str(key)), idx)
        adj: Dict[str, List[Tuple[str, str]]] = {}
        for src, dst, etype in graph["edges"]:
            adj.setdefault(src, []).append((dst, etype))
            # reverse direction allows both backward and forward chaining
            adj.setdefault(dst, []).append((src, "cited_by" if etype == "references" else etype))
        seed_order = sorted(range(len(r3)), key=lambda i: -r3[i]["score"])[:12]
        for seed_idx in seed_order:
            rec = index.records[seed_idx]
            seed_keys = [rec.get("doi") or "", rec.get("native_id") or ""]
            seed_nodes = []
            for key in seed_keys:
                if key and key in graph["nodes"]:
                    seed_nodes.append(key)
            for node in seed_nodes:
                for dst, etype in adj.get(node, [])[:40]:
                    target_idx = node_to_idx.get(fold(dst))
                    if target_idx is None:
                        continue
                    if target_idx not in graph_boost:
                        graph_boost[target_idx] = {
                            "from": rec.get("rid"),
                            "from_title": rec.get("title"),
                            "edge": etype,
                            "depth": 1,
                            "seed_score": r3[seed_idx]["score"],
                        }
    if graph_boost:
        rounds.append({
            "round": len(rounds) + 1,
            "name": "citation_graph",
            "terms": [],
            "term_count": 0,
            "weighting": {},
            "note": f"reference/citation chaining from top seeds; {len(graph_boost)} neighbours reached",
            "records_scored": len(index.records),
            "records_nonzero": len(graph_boost),
        })

    # ---- combine ---------------------------------------------------------
    combined: List[Dict[str, Any]] = []
    round_scores = [r1, r2, r3]
    for idx, rec in enumerate(records):
        best_round = max(range(3), key=lambda k: round_scores[k][idx]["score"])
        best = round_scores[best_round][idx]
        score = best["score"] * _record_prior(rec)
        boost = graph_boost.get(idx)
        if boost:
            score = min(1.0, score + 0.12 * boost["seed_score"] * (0.6 if boost["edge"] == "references" else 0.5))
        combined.append({
            "idx": idx,
            "score": score,
            "best_round": ["lexical", "expanded_faceted", "feedback"][best_round],
            "round_scores": [round_scores[k][idx]["score"] for k in range(3)],
            "matched": best["matched"],
            "facet_cov": max(round_scores[k][idx]["facet_cov"] for k in range(3)),
            "facet_hits": best["facet_hits"],
            "title_cov": best["title_cov"],
            "phrase": best["phrase"],
            "graph": boost,
        })

    # ---- hard filters ----------------------------------------------------
    filtered: List[Dict[str, Any]] = []
    excluded: List[Dict[str, Any]] = []
    for item in combined:
        rec = records[item["idx"]]
        reason = None
        year = rec.get("year")
        if y_from is not None and isinstance(year, int) and year < y_from:
            reason = f"year {year} before {y_from}"
        elif y_to is not None and isinstance(year, int) and year > y_to:
            reason = f"year {year} after {y_to}"
        elif _is_issue_cover(rec):
            reason = "issue cover / erratum record, not a research article"
        if reason:
            excluded.append({"rid": rec.get("rid"), "title": rec.get("title"), "reason": reason})
            continue
        filtered.append(item)

    filtered.sort(key=lambda it: (-it["score"], -(records[it["idx"]].get("year") or 0), records[it["idx"]].get("title") or ""))
    # diversity only inside the first block, keeps deterministic order
    head = filtered[:60]
    head_order = _mmr([(it["idx"], it["score"]) for it in head], index, len(head), lam=0.93)
    pos = {idx: rank for rank, (idx, _) in enumerate(head_order)}
    filtered = sorted(filtered, key=lambda it: (pos.get(it["idx"], 10**6), -it["score"]))

    return {
        "plan": plan,
        "rounds": rounds,
        "ranked": filtered,
        "excluded_by_filter": excluded,
        "index": index,
        "feedback_terms": feedback_terms,
        "year_filter": {"from": y_from, "to": y_to},
        "degraded": degraded,
    }


NON_ARTICLE_TITLE_RE = re.compile(
    r"\((?:[A-Z][A-Za-z.&]{1,40}(?:\s[A-Za-z.&]{1,20}){0,4}\s\d{1,2}/\d{4})\)\s*$"
    r"|\b(?:frontispiece|cover picture|cover image|issue cover|erratum|corrigendum|correction to|retraction note)\b",
    re.I,
)


def _is_issue_cover(rec: Dict[str, Any]) -> bool:
    """Issue covers and errata share titles with papers but are not papers.

    Crossref indexes them as ``journal-article``; they carry an issue marker
    such as "(Adv. Mater. Interfaces 9/2021)" in the title and usually no
    abstract.  Returning one as a top hit is a classic false positive.
    """
    title = rec.get("title") or ""
    if not NON_ARTICLE_TITLE_RE.search(title):
        return False
    return not (rec.get("abstract") or "").strip()


def _record_prior(rec: Dict[str, Any]) -> float:
    """Notes-like text files are evidence, not papers; keep them below papers.

    A case may ship a README or notes.md next to the records.  Such a file
    carries the query vocabulary but is not a bibliographic record, so it
    survives filtering with a mild penalty instead of topping the ranking.
    """
    if rec.get("doi") or rec.get("year"):
        return 1.0
    if str(rec.get("source") or "").lower() in {"text", "txt", "md", "markdown", "note", "notes", "document"}:
        return 0.72
    return 1.0


def make_evidence(rec: Dict[str, Any], item: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    display = plan.get("display") or {}
    matched = [display.get(t, t) for t in item["matched"][:14]]
    facets = plan.get("facets") or []
    covered = [facets[i]["text"][:120] for i in item.get("facet_hits", []) if i < len(facets)]
    field_hits = {}
    for term in matched[:10]:
        where = []
        if term in (rec.get("title") or "").lower():
            where.append("title")
        abstract = fold(rec.get("abstract") or "")
        if term and term in abstract:
            where.append("abstract")
        for kw in rec.get("keywords") or []:
            if term in fold(kw):
                where.append("keywords")
                break
        if where:
            field_hits[term] = where
    return {
        "matched_terms": matched,
        "matched_in_fields": field_hits,
        "facets_covered": covered,
        "facet_coverage": round(item.get("facet_cov", 0.0), 3),
        "title_term_coverage": round(item.get("title_cov", 0.0), 3),
        "exact_phrase_in_text": item.get("phrase", False),
        "quote": _evidence_quote(rec, matched),
        "winning_round": item.get("best_round"),
        "score_components": {
            "combined": round(item["score"], 4),
            "lexical": round(item["round_scores"][0], 4),
            "expanded": round(item["round_scores"][1], 4),
            "feedback": round(item["round_scores"][2], 4),
        },
    }
