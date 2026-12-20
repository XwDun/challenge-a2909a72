"""Ingestion layer for the source-bound literature retrieval skill.

Responsibilities
----------------
* locate and parse ``case.json`` regardless of minor schema variation;
* discover every bibliographic artefact that ships with the case
  (JSON/JSONL/CSV/TSV/BibTeX/RIS/XML PDFs, plain-text extracts);
* normalise heterogeneous records (Crossref, Europe PMC, OpenAlex,
  Semantic Scholar, PubMed, local document dumps) into one schema;
* keep a source locator for every record so a reviewer can re-open it;
* merge duplicate identities (DOI first, then title+year) without
  destroying the individual source statements.

Only the Python standard library is used.  PDF text extraction is attempted
with ``pdftotext`` (poppler), then ``pypdf`` when installed, and finally a
raw-stream fallback; failure is reported, never silently papered over.
"""

from __future__ import annotations

import csv
import html
import io
import json
import os
import re
import subprocess
import sys
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Tuple

MAX_FILE_BYTES = 40 * 1024 * 1024
MAX_FILES = 4000
TASK_FILE_NAMES = {"task.md", "instructions.md"}
TEXT_EXT = {".txt", ".md", ".markdown", ".rst", ".log"}
JSON_EXT = {".json", ".jsonl", ".ndjson", ".jl"}
TAB_EXT = {".csv", ".tsv"}
BIB_EXT = {".bib", ".bibtex"}
RIS_EXT = {".ris"}
XML_EXT = {".xml", ".jats", ".nxml"}
HTML_EXT = {".html", ".htm", ".xhtml"}
PDF_EXT = {".pdf"}

TITLE_KEYS = [
    "title", "display_name", "displayname", "article-title", "article_title",
    "paper_title", "papertitle", "document_title", "name", "heading",
]
ABSTRACT_KEYS = [
    "abstract", "abstractText", "abstract_text", "summary", "description",
    "abstract_inverted_index",
]
AUTHOR_KEYS = [
    "author", "authors", "authorships", "authorString", "author_string",
    "creator", "creators", "contributors",
]
YEAR_KEYS = [
    "year", "pubYear", "pub_year", "publication_year", "publicationYear",
    "issued", "published", "published-print", "published-online", "date",
    "publication_date", "publicationDate", "created",
]
VENUE_KEYS = [
    "container-title", "container_title", "journalTitle", "journal_title",
    "journal", "venue", "publicationVenue", "bookTitle", "book_title",
    "source_title", "host", "publisher",
]
DOI_KEYS = ["doi", "DOI", "Doi"]
ID_KEYS = ["id", "ID", "paperId", "paper_id", "pmid", "pmcid", "doc_id", "docId", "record_id"]

CONTAINER_HINTS = {
    "items", "results", "resultlist", "data", "records", "record", "papers",
    "documents", "document", "entries", "corpus", "works", "publications",
    "hits", "list", "rows", "articles", "candidates", "references",
    "cited_by", "citedby", "nodes", "edges", "messages", "response",
    "responses", "payload", "content", "body", "collection", "docs",
}


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def _u(text: Any) -> str:
    """NFKC-normalise any scalar into a clean string."""
    if text is None:
        return ""
    if isinstance(text, (int, float)):
        return str(text)
    if isinstance(text, (list, tuple)):
        parts = [_u(x) for x in text]
        return "; ".join(p for p in parts if p)
    if isinstance(text, dict):
        for key in ("value", "text", "name", "title", "display_name"):
            if key in text and isinstance(text[key], (str, int, float)):
                return _u(text[key])
        return ""
    s = str(text)
    s = unicodedata.normalize("NFKC", s)
    s = html.unescape(s)
    s = re.sub(r"<[^>]{1,400}>", " ", s)          # JATS / HTML tags
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def norm_doi(value: Any) -> str:
    s = _u(value).strip()
    if not s:
        return ""
    s = re.sub(r"(?i)^https?://(dx\.)?doi\.org/", "", s)
    s = re.sub(r"(?i)^doi:\s*", "", s)
    s = s.strip().strip(".")
    if re.match(r"^10\.\d{4,9}/\S+$", s):
        return s.lower()
    return ""


def norm_title(value: Any) -> str:
    s = _u(value).lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def to_year(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        y = int(value)
        return y if 1500 <= y <= 2100 else None
    if isinstance(value, dict):
        for key in ("date-parts", "date_parts", "parts"):
            if key in value:
                return to_year(value[key])
        for key in ("year", "value", "date"):
            if key in value:
                return to_year(value[key])
        return None
    if isinstance(value, (list, tuple)):
        for item in value:
            y = to_year(item)
            if y:
                return y
        return None
    s = _u(value)
    m = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", s)
    return int(m.group(1)) if m else None


def author_key(name: str) -> str:
    """Collapse 'L. Zhang' and 'Zhang L' to one identity key."""
    toks = re.findall(r"[a-z]+", _u(name).lower())
    if not toks:
        return _u(name).lower()
    core = [t for t in toks if len(t) > 1] or toks
    return "".join(sorted(core))


def split_authors(value: Any) -> List[str]:
    out: List[str] = []
    if not value:
        return out
    if isinstance(value, str):
        s = _u(value)
        if not s:
            return out
        parts = re.split(r"\s*(?:;|\band\b|&)\s*", s)
        if len(parts) == 1:
            # "Zhang L, Ito M, Wang S" -> surname-first list
            segs = [p.strip() for p in s.split(",")]
            surname_first = re.compile(r"^[A-Z][A-Za-z'\-]{1,30}(?:\s+[A-Z]\.?(?:\s?[A-Z]\.?)?)$")
            if len(segs) >= 2 and all(surname_first.match(seg) for seg in segs):
                parts = segs
            else:
                cand = re.split(r",\s*(?=[A-Z][^,]{0,40}$)", s)
                parts = cand if len(cand) > 1 else [s]
        for p in parts:
            p = p.strip(" .,")
            if p and p.lower() not in {"et al", "others"}:
                out.append(p)
        return out
    if isinstance(value, dict):
        for key in ("author", "authors", "creators", "contributors"):
            if key in value:
                return split_authors(value[key])
        name = ""
        if "family" in value and "given" in value:
            name = f"{_u(value['given'])} {_u(value['family'])}".strip()
        elif "family" in value:
            name = _u(value["family"])
        elif "name" in value:
            name = _u(value["name"])
        elif "display_name" in value:
            name = _u(value["display_name"])
        elif "literal" in value:
            name = _u(value["literal"])
        if not name and "author" in value:
            name = _u(value["author"])
        return [name] if name else []
    if isinstance(value, (list, tuple)):
        for item in value:
            out.extend(split_authors(item))
        return dedup_authors(out)
    return out


def dedup_authors(names: List[str]) -> List[str]:
    seen = set()
    out = []
    for name in names:
        key = author_key(name)
        if key and key not in seen:
            seen.add(key)
            out.append(name)
    return out


def flatten_keywords(value: Any) -> List[str]:
    out: List[str] = []
    if not value:
        return out
    if isinstance(value, str):
        for part in re.split(r"[;,|]", value):
            part = _u(part)
            if part:
                out.append(part)
        return out
    if isinstance(value, dict):
        for key in ("keyword", "keywords", "subject", "subjects", "concepts", "terms"):
            if key in value:
                return flatten_keywords(value[key])
        if "display_name" in value:
            return [_u(value["display_name"])]
        return []
    if isinstance(value, (list, tuple)):
        for item in value:
            out.extend(flatten_keywords(item))
    return out


def abstract_from_inverted(index: Any) -> str:
    """OpenAlex ships abstracts as {token: [positions]}."""
    if not isinstance(index, dict):
        return ""
    slots: List[Tuple[int, str]] = []
    for token, positions in index.items():
        if isinstance(positions, (list, tuple)):
            for p in positions:
                if isinstance(p, int):
                    slots.append((p, token))
    if not slots:
        return ""
    slots.sort()
    return _u(" ".join(tok for _, tok in slots))


def deep_get(obj: Any, path: Iterable[str]) -> Any:
    cur = obj
    for key in path:
        if isinstance(cur, dict):
            if key not in cur:
                return None
            cur = cur[key]
        elif isinstance(cur, list) and key.isdigit() and int(key) < len(cur):
            cur = cur[int(key)]
        else:
            return None
    return cur


def walk_pairs(obj: Any, pointer: str = "", depth: int = 0):
    """Yield (json-pointer, key, value) for every mapping entry, bounded."""
    if depth > 14:
        return
    if isinstance(obj, dict):
        for key, value in obj.items():
            here = f"{pointer}/{key}" if pointer else f"/{key}"
            yield here, key, value
            if isinstance(value, (dict, list)):
                yield from walk_pairs(value, here, depth + 1)
    elif isinstance(obj, list):
        for idx, value in enumerate(obj):
            here = f"{pointer}/{idx}" if pointer else f"/{idx}"
            if isinstance(value, (dict, list)):
                yield from walk_pairs(value, here, depth + 1)


# --------------------------------------------------------------------------
# file reading
# --------------------------------------------------------------------------

def read_text_file(path: str, limit: int = MAX_FILE_BYTES) -> str:
    data = b""
    try:
        with open(path, "rb") as fh:
            data = fh.read(min(limit, MAX_FILE_BYTES))
    except OSError:
        return ""
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


PDF_TEXT_COMMANDS = (
    ("pdftotext", ["-layout", "-enc", "UTF-8", "{path}", "-"], "pdftotext"),
    ("pdftotext.exe", ["-layout", "-enc", "UTF-8", "{path}", "-"], "pdftotext"),
    ("pdf-text", ["{path}"], "pdf-text"),
    ("pdftext", ["{path}"], "pdftext"),
    ("mutool", ["draw", "-F", "txt", "-o", "-", "{path}"], "mutool"),
)


def _pdf_stream_text(path: str) -> str:
    """Last-resort extractor: inflate content streams and pull Tj/TJ strings.

    Covers simple, non-encrypted PDFs without any third-party library.  It is
    deliberately conservative: it returns "" rather than guessing when no text
    operator can be decoded.
    """
    import zlib

    try:
        blob = open(path, "rb").read()
    except OSError:
        return ""
    if b"/Encrypt" in blob:
        return ""
    chunks: List[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", blob, flags=re.S):
        raw = match.group(1)
        try:
            data = zlib.decompress(raw)
        except Exception:
            data = raw
        if b"Tj" not in data and b"TJ" not in data:
            continue
        for text_op in re.finditer(rb"\((?:\\.|[^\\()])*\)\s*Tj|\[(.*?)\]\s*TJ", data, flags=re.S):
            piece = text_op.group(0)
            for literal in re.finditer(rb"\((?:\\.|[^\\()])*\)", piece):
                s = literal.group(0)[1:-1]
                s = s.replace(b"\\(", b"(").replace(b"\\)", b")").replace(b"\\\\", b"\\")
                try:
                    chunks.append(s.decode("latin-1"))
                except Exception:
                    continue
            chunks.append(" ")
    text = re.sub(r"[ \t]+", " ", "".join(chunks)).strip()
    # A handful of stray glyphs is not a usable document body.
    return text if len(re.findall(r"[A-Za-z]{3,}", text)) >= 20 else ""


def pdf_text(path: str) -> Tuple[str, str]:
    """Return (text, method). Empty text means extraction failed."""
    from shutil import which

    for name, argv, label in PDF_TEXT_COMMANDS:
        exe = which(name)
        if not exe:
            continue
        try:
            proc = subprocess.run(
                [exe] + [a.format(path=path) for a in argv],
                capture_output=True, timeout=60,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.decode("utf-8", errors="replace"), label
        except Exception:
            continue
    for module in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(module)
            reader = mod.PdfReader(path)
            pages = [page.extract_text() or "" for page in reader.pages[:60]]
            text = "\n".join(pages).strip()
            if text:
                return text, module
        except Exception:
            continue
    text = _pdf_stream_text(path)
    if text:
        return text, "stream"
    return "", "unavailable"


META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.I | re.S)
ATTR_RE = re.compile(r"([A-Za-z:_-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", re.S)


def _html_meta(html: str) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    for tag in META_TAG_RE.findall(html):
        attrs: Dict[str, str] = {}
        for match in ATTR_RE.finditer(tag):
            value = match.group(2) if match.group(2) is not None else match.group(3)
            attrs[match.group(1).lower()] = value or ""
        key = (attrs.get("name") or attrs.get("property") or "").strip().lower()
        value = _u(attrs.get("content") or "")
        if key and value:
            out.setdefault(key, []).append(value)
    return out


def records_from_html(html: str, path: str = "") -> List[Dict[str, Any]]:
    """One record from a publisher landing page (citation_* meta tags)."""
    metas = _html_meta(html)

    def first(*keys: str) -> str:
        for key in keys:
            values = metas.get(key)
            if values:
                return values[0]
        return ""

    title = first("citation_title", "dc.title", "dcterms.title", "og:title", "twitter:title")
    if not title:
        match = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
        if match:
            title = _u(re.sub(r"<[^>]+>", " ", match.group(1)))
    if not title.strip():
        return []

    raw: Dict[str, Any] = {"title": title}
    authors = metas.get("citation_author") or metas.get("dc.creator") or metas.get("dcterms.creator") or []
    if authors:
        raw["authors"] = authors
    date = first("citation_publication_date", "citation_date", "citation_year", "dc.date", "dcterms.issued")
    if date:
        raw["year"] = date
    venue = first("citation_journal_title", "citation_conference_title", "citation_publisher",
                  "prism.publicationname", "dc.source")
    if venue:
        raw["venue"] = venue
    doi = first("citation_doi", "dc.identifier", "dc.identifier.doi", "prism.doi")
    if doi:
        raw["doi"] = doi
    abstract = first("citation_abstract", "dc.description", "description", "og:description")
    if abstract:
        raw["abstract"] = abstract
    keywords = metas.get("citation_keywords") or metas.get("keywords") or []
    if keywords:
        raw["keywords"] = [k.strip() for item in keywords for k in re.split(r"[;,]", item) if k.strip()]

    body = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    body = re.sub(r"(?s)<[^>]+>", " ", body)
    body = re.sub(r"\s+", " ", _u(body)).strip()
    if len(body) > 600:
        raw["fulltext"] = body[:20000]
    return [raw]


def pdf_meta(path: str) -> Dict[str, str]:
    """Document-information dictionary, when a PDF library is available."""
    try:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(path)
        meta = reader.metadata or {}
        return {
            "title": _u(meta.get("/Title")),
            "author": _u(meta.get("/Author")),
            "date": _u(meta.get("/CreationDate")),
        }
    except Exception:
        return {}


def parse_bibtex(text: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for match in re.finditer(r"@(\w+)\s*\{([^,]*),", text):
        entry_type = match.group(1).lower()
        if entry_type in {"string", "comment", "preamble"}:
            continue
        start = match.end()
        depth = 1
        i = start
        while i < len(text) and depth > 0:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[start:i - 1]
        fields: Dict[str, str] = {}
        for fm in re.finditer(r"(\w+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,\n]+)", body):
            key = fm.group(1).lower()
            val = fm.group(2).strip()
            if val.startswith("{") and val.endswith("}"):
                val = val[1:-1]
            elif val.startswith('"') and val.endswith('"'):
                val = val[1:-1]
            fields[key] = _u(val)
        if fields:
            fields["_entry_type"] = entry_type
            out.append(fields)
    return out


def parse_ris(text: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    current: Dict[str, Any] = {}
    for line in text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])\s{1,2}-\s?(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            current = {"_entry_type": val}
        elif tag == "ER":
            if current:
                out.append(current)
            current = {}
        elif tag in {"TI", "T1", "BT"}:
            current["title"] = val
        elif tag in {"AU", "A1"}:
            current.setdefault("authors", []).append(val)
        elif tag in {"PY", "Y1"}:
            current["year"] = val
        elif tag in {"JO", "T2", "JA", "JF"}:
            current.setdefault("journal", val)
        elif tag == "DO":
            current["doi"] = val
        elif tag in {"AB", "N2"}:
            current["abstract"] = val
        elif tag == "KW":
            current.setdefault("keywords", []).append(val)
    if current:
        out.append(current)
    return out


# --------------------------------------------------------------------------
# record normalisation
# --------------------------------------------------------------------------

def _pick(d: Dict[str, Any], keys: Iterable[str]) -> Any:
    for key in keys:
        if key in d and d[key] not in (None, "", [], {}):
            return d[key]
    return None


CASE_CONTAINER_KEYS = {
    "research_question", "question", "task", "output_contract", "case_id", "constraints",
    "materials", "rubric", "scoring", "instructions", "evaluation", "deliverables",
}


def looks_like_case_container(obj: Dict[str, Any]) -> bool:
    """A case record must not be mistaken for a bibliographic record."""
    keys = {str(k).lower() for k in obj.keys()}
    if keys & CASE_CONTAINER_KEYS:
        if not any(k in keys for k in ("doi", "abstract", "authors", "author")):
            return True
    return False


def looks_like_record(obj: Any) -> bool:
    if not isinstance(obj, dict):
        return False
    title = _pick(obj, TITLE_KEYS)
    if isinstance(title, (list, tuple)):
        title = title[0] if title else ""
    title_text = _u(title)
    if not title_text:
        return False
    support = (
        _pick(obj, DOI_KEYS) or _pick(obj, AUTHOR_KEYS) or _pick(obj, YEAR_KEYS)
        or _pick(obj, ABSTRACT_KEYS) or _pick(obj, VENUE_KEYS)
    )
    if not support and _pick(obj, ID_KEYS) and len(obj) >= 3 and len(title_text) > 25:
        support = True
    return bool(support)


def _detect_source(raw: Dict[str, Any], fallback: str) -> str:
    """Recognise the API whose response shape this record came from."""
    keys = {str(k) for k in raw.keys()}
    if "DOI" in keys and ("container-title" in keys or "is-referenced-by-count" in keys):
        return "crossref"
    if "authorString" in keys or ("pubYear" in keys and "journalTitle" in keys):
        return "europepmc"
    if "display_name" in keys and ("authorships" in keys or "publication_year" in keys):
        return "openalex"
    if "paperId" in keys or "externalIds" in keys:
        return "semanticscholar"
    if "pmid" in keys and "journal" in keys:
        return "pubmed"
    return fallback


def normalise_record(raw: Dict[str, Any], source: str, path: str = "", pointer: str = "") -> Optional[Dict[str, Any]]:
    source = _detect_source(raw, source)
    title = _u(_pick(raw, TITLE_KEYS))
    if not title:
        return None
    # Crossref keeps title as a list; _u already joins it.
    title = re.sub(r"\s+", " ", title).strip().lstrip("#").strip()
    if len(title) < 4:
        return None

    authors = split_authors(_pick(raw, AUTHOR_KEYS))
    year = to_year(_pick(raw, YEAR_KEYS))
    if year is None:
        for key in ("firstPublicationDate", "electronicPublicationDate", "dateOfPublication",
                    "firstIndexDate", "dateOfCreation", "publicationDate", "published"):
            year = to_year(raw.get(key))
            if year:
                break
    venue = _u(_pick(raw, VENUE_KEYS))
    if not venue:
        for trail in (
            ("journalInfo", "journal", "title"),
            ("journal", "title"),
            ("primary_location", "source", "display_name"),
            ("host_venue", "display_name"),
            ("venue", "display_name"),
            ("publicationVenue", "name"),
            ("container-title",),
        ):
            value = deep_get(raw, trail)
            if value:
                venue = _u(value)
                break
    doi = norm_doi(_pick(raw, DOI_KEYS))
    abstract = _u(_pick(raw, ABSTRACT_KEYS))
    if not abstract:
        abstract = abstract_from_inverted(raw.get("abstract_inverted_index"))

    keywords = flatten_keywords(_pick(raw, ["keywords", "keyword", "subject", "subjects", "concepts", "fields_of_study"]))

    citations = None
    for key in ("is-referenced-by-count", "cited_by_count", "citedByCount", "citationCount", "citations", "times_cited"):
        if key in raw and isinstance(raw[key], (int, float)):
            citations = int(raw[key])
            break

    native_id = ""
    for key in ("id", "ID", "paperId", "paper_id", "pmid", "pmcid", "doc_id", "docId", "record_id", "key"):
        val = raw.get(key)
        if isinstance(val, (str, int)) and str(val).strip():
            native_id = str(val).strip()
            break

    url = ""
    for key in ("URL", "url", "link", "links", "doi_url"):
        val = raw.get(key)
        if isinstance(val, str) and val.startswith("http"):
            url = val
            break

    fulltext = ""
    for key in ("fulltext", "full_text", "text", "content", "body"):
        val = raw.get(key)
        if isinstance(val, str) and len(val) > 400:
            fulltext = _u(val)
            break

    rtype = _u(_pick(raw, ["type", "pubType", "publication_type", "entry_type", "_entry_type", "work_type"]))
    language = _u(_pick(raw, ["language", "lang"]))

    record = {
        "title": title,
        "title_norm": norm_title(title),
        "authors": authors,
        "author_string": ", ".join(authors[:12]) + (" et al." if len(authors) > 12 else ""),
        "year": year,
        "venue": venue,
        "doi": doi,
        "pmid": str(raw.get("pmid") or "").strip() if isinstance(raw.get("pmid"), (str, int)) else "",
        "abstract": abstract,
        "keywords": keywords,
        "type": rtype,
        "language": language,
        "citations": citations,
        "url": url,
        "fulltext": fulltext[:20000],
        "native_id": native_id,
        "source": source,
        "path": path,
        "pointer": pointer,
        "sources": [{
            "source": source,
            "path": path,
            "pointer": pointer,
            "native_id": native_id,
            "doi": doi,
            "year": year,
        }],
    }
    return record


def extract_records(obj: Any, source: str, path: str = "", pointer: str = "", depth: int = 0) -> List[Dict[str, Any]]:
    """Recursively harvest record-shaped dictionaries."""
    found: List[Dict[str, Any]] = []
    if depth > 10:
        return found
    if isinstance(obj, dict):
        if looks_like_record(obj) and not looks_like_case_container(obj):
            rec = normalise_record(obj, source, path, pointer)
            if rec:
                found.append(rec)
                # A record may still nest a reference list; harvest it too.
                for key in ("references", "reference", "cited_by", "citedby", "references_list"):
                    if key in obj and isinstance(obj[key], (list, dict)):
                        found.extend(extract_records(obj[key], source, path, f"{pointer}/{key}", depth + 1))
                return found
        for key, value in obj.items():
            if isinstance(value, (dict, list)):
                if str(key).lower() in {"output_contract", "output_schema", "rubric", "scoring", "constraints"}:
                    continue
                child = f"{pointer}/{key}" if pointer else f"/{key}"
                if isinstance(value, list):
                    # only recurse into lists that can hold records
                    found.extend(extract_records(value, source, path, child, depth + 1))
                elif key.lower() in CONTAINER_HINTS or isinstance(value, dict):
                    found.extend(extract_records(value, source, path, child, depth + 1))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            if isinstance(item, (dict, list)):
                found.extend(extract_records(item, source, path, f"{pointer}/{idx}", depth + 1))
    return found


def records_from_rows(rows: List[Dict[str, Any]], source: str, path: str) -> List[Dict[str, Any]]:
    out = []
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        mapped = dict(row)
        lower = {str(k).strip().lower(): v for k, v in row.items()}
        aliases = {
            "title": ["title", "article_title", "paper_title", "name", "题名", "标题"],
            "doi": ["doi", "doi_url", "identifier"],
            "authors": ["authors", "author", "author_string", "作者"],
            "year": ["year", "pub_year", "publication_year", "date", "年份", "年"],
            "venue": ["journal", "venue", "container_title", "source", "期刊", "来源"],
            "abstract": ["abstract", "summary", "摘要"],
            "keywords": ["keywords", "keyword", "subject", "关键词"],
            "citations": ["citations", "cited_by_count", "citation_count", "被引"],
        }
        for canon, keys in aliases.items():
            if canon in mapped and mapped[canon]:
                continue
            for key in keys:
                if key in lower and lower[key] not in (None, ""):
                    mapped[canon] = lower[key]
                    break
        rec = normalise_record(mapped, source, path, f"/rows/{idx}")
        if rec:
            out.append(rec)
    return out


# --------------------------------------------------------------------------
# discovery
# --------------------------------------------------------------------------

def iter_files(root: str, limit: int = MAX_FILES, exclude: Iterable[str] = ()) -> Iterable[str]:
    seen = 0
    exclude_real = [os.path.realpath(p) for p in exclude if p]
    if os.path.isfile(root):
        yield root
        return
    root_real = os.path.realpath(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in {
            "__pycache__", "node_modules", ".git", ".venv", "venv", "site-packages",
        }]
        real_dir = os.path.realpath(dirpath)
        if any(real_dir == ex or real_dir.startswith(ex + os.sep) for ex in exclude_real):
            dirnames[:] = []
            continue
        at_root = real_dir == root_real
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            # The task statement and the case file sit next to the materials and
            # would otherwise be ingested as documents that match every query.
            if at_root and name.lower() in TASK_FILE_NAMES:
                continue
            path = os.path.join(dirpath, name)
            try:
                if os.path.getsize(path) > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            yield path
            seen += 1
            if seen >= limit:
                return


def collect_case_paths(case: Any, base_dir: str) -> List[str]:
    """Every string in the case that looks like a usable path/URL."""
    paths: List[str] = []
    for _, key, value in walk_pairs(case):
        if not isinstance(value, str) or len(value) > 400:
            continue
        if re.search(r"(?i)(https?://|doi\.org)", value):
            continue
        if re.search(r"\.(json|jsonl|ndjson|csv|tsv|bib|ris|pdf|xml|txt|md)$", value) or "/" in value or "\\" in value:
            candidate = value if os.path.isabs(value) else os.path.join(base_dir, value)
            if os.path.exists(candidate):
                paths.append(os.path.normpath(candidate))
    # de-duplicate, preserve order
    seen = set()
    out = []
    for p in paths:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def load_corpus(case: Any, base_dir: str, roots: List[str], log: List[str],
                exclude: Iterable[str] = ()) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    stats: Dict[str, Any] = {"files_scanned": 0, "files_used": 0, "by_kind": {}, "errors": []}
    candidates = list(roots) + collect_case_paths(case, base_dir)
    # base_dir itself is only scanned when it is a dedicated input tree
    files: List[str] = []
    seen_files = set()
    for root in candidates:
        if not root or not os.path.exists(root):
            continue
        for path in iter_files(root, exclude=exclude):
            real = os.path.realpath(path)
            if real in seen_files:
                continue
            seen_files.add(real)
            files.append(path)

    for path in files:
        stats["files_scanned"] += 1
        ext = os.path.splitext(path)[1].lower()
        rel = os.path.relpath(path, base_dir) if path.startswith(base_dir) else path
        try:
            if ext in JSON_EXT:
                text = read_text_file(path)
                if not text.strip():
                    continue
                parsed = None
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError:
                    parsed = None
                if parsed is not None:
                    new = extract_records(parsed, "json", rel)
                else:
                    new = []
                    for lineno, line in enumerate(text.splitlines()):
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        new.extend(extract_records(obj, "jsonl", rel, f"/line/{lineno + 1}"))
                if new:
                    records.extend(new)
                    stats["by_kind"]["json"] = stats["by_kind"].get("json", 0) + len(new)
                    stats["files_used"] += 1
            elif ext in TAB_EXT:
                text = read_text_file(path)
                if not text.strip():
                    continue
                delim = "\t" if ext == ".tsv" else ","
                reader = csv.DictReader(io.StringIO(text), delimiter=delim)
                rows = list(reader)
                new = records_from_rows(rows, "table", rel)
                if new:
                    records.extend(new)
                    stats["by_kind"]["table"] = stats["by_kind"].get("table", 0) + len(new)
                    stats["files_used"] += 1
            elif ext in BIB_EXT:
                new = extract_records({"items": parse_bibtex(read_text_file(path))}, "bibtex", rel)
                if new:
                    records.extend(new)
                    stats["by_kind"]["bibtex"] = stats["by_kind"].get("bibtex", 0) + len(new)
                    stats["files_used"] += 1
            elif ext in RIS_EXT:
                new = extract_records({"items": parse_ris(read_text_file(path))}, "ris", rel)
                if new:
                    records.extend(new)
                    stats["by_kind"]["ris"] = stats["by_kind"].get("ris", 0) + len(new)
                    stats["files_used"] += 1
            elif ext in HTML_EXT:
                html = read_text_file(path)
                if not html.strip():
                    continue
                new = [rec for rec in (
                    normalise_record(raw, "html", rel, "/meta") for raw in records_from_html(html, rel)
                ) if rec]
                if new:
                    records.extend(new)
                    stats["by_kind"]["html"] = stats["by_kind"].get("html", 0) + len(new)
                    stats["files_used"] += 1
            elif ext in PDF_EXT:
                text, method = pdf_text(path)
                if not text.strip():
                    stats["errors"].append({"path": rel, "error": "pdf_text_unavailable", "method": method})
                    continue
                head = text[:6000]
                lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                meta = pdf_meta(path)
                title = ""
                m_title = re.search(r"(?im)^\s*title\s*[:：]\s*(.{4,300})$", head)
                if m_title:
                    title = m_title.group(1).strip()
                elif meta.get("title") and len(meta["title"]) > 8 and not re.match(
                        r"(?i)^(microsoft word|untitled|document\d*|pdf\b)", meta["title"]):
                    title = meta["title"][:300]
                else:
                    title = lines[0][:300] if lines else os.path.splitext(os.path.basename(path))[0]
                doi_match = re.search(r"10\.\d{4,9}/[^\s\"<>]+", head)
                year_match = re.search(r"\b(19[5-9]\d|20[0-3]\d)\b", head)
                authors: List[str] = []
                m_auth = re.search(r"(?im)^\s*(?:authors?|by)\s*[:：]\s*(.{3,400})$", head)
                if m_auth:
                    authors = split_authors(m_auth.group(1))
                abstract = ""
                m_abs = re.search(r"(?is)\babstract\b[\s:.\-]*\n?(.{80,3000}?)(?:\n\s*(?:1\.|introduction|keywords|key words)\b|$)", text)
                if m_abs:
                    abstract = m_abs.group(1).strip()
                elif len(lines) > 3:
                    abstract = " ".join(lines[1:8])[:1200]
                rec = normalise_record({
                    "title": title,
                    "doi": doi_match.group(0).rstrip(".,;") if doi_match else "",
                    "year": year_match.group(1) if year_match else None,
                    "authors": authors,
                    "abstract": abstract or text[:1200],
                    "fulltext": text,
                    "id": os.path.basename(path),
                }, "pdf", rel, "/pdf")
                if rec:
                    records.append(rec)
                    stats["by_kind"]["pdf"] = stats["by_kind"].get("pdf", 0) + 1
                    stats["files_used"] += 1
            elif ext in XML_EXT:
                text = read_text_file(path)
                title_m = re.search(r"(?is)<article-title[^>]*>(.*?)</article-title>", text)
                if not title_m:
                    title_m = re.search(r"(?is)<title[^>]*>(.*?)</title>", text)
                if title_m:
                    doi_m = re.search(r'10\.\d{4,9}/[^\s"<>]+', text)
                    year_m = re.search(r"(?is)<year[^>]*>\s*(\d{4})", text)
                    rec = normalise_record({
                        "title": _u(title_m.group(1)),
                        "doi": doi_m.group(0).rstrip(".,;") if doi_m else "",
                        "year": year_m.group(1) if year_m else None,
                        "abstract": _u((re.search(r"(?is)<abstract[^>]*>(.*?)</abstract>", text) or [None, ""])[1]),
                        "id": os.path.basename(path),
                    }, "xml", rel, "/xml")
                    if rec:
                        records.append(rec)
                        stats["by_kind"]["xml"] = stats["by_kind"].get("xml", 0) + 1
                        stats["files_used"] += 1
            elif ext in TEXT_EXT:
                text = read_text_file(path)
                if len(text.strip()) < 40:
                    continue
                # A text file that carries a DOI and a title line is treated as a record.
                doi_m = re.search(r"10\.\d{4,9}/[^\s\"<>]+", text[:20000])
                title_m = re.search(r"(?im)^\s*(?:title|题名)\s*[:：]\s*(.+)$", text)
                if title_m and (doi_m or re.search(r"(?im)^\s*(?:authors?|作者)\s*[:：]", text)):
                    rec = normalise_record({
                        "title": title_m.group(1),
                        "doi": doi_m.group(0).rstrip(".,;") if doi_m else "",
                        "abstract": text[:4000],
                        "fulltext": text,
                        "id": os.path.basename(path),
                    }, "text", rel, "/text")
                    if rec:
                        records.append(rec)
                        stats["by_kind"]["text"] = stats["by_kind"].get("text", 0) + 1
                        stats["files_used"] += 1
                elif len(text) > 600:
                    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                    rec = normalise_record({
                        "title": lines[0][:200] if lines else os.path.basename(path),
                        "fulltext": text,
                        "abstract": text[:1200],
                        "id": os.path.basename(path),
                    }, "document", rel, "/document")
                    if rec:
                        records.append(rec)
                        stats["by_kind"]["document"] = stats["by_kind"].get("document", 0) + 1
                        stats["files_used"] += 1
        except Exception as exc:  # never abort the whole run for one file
            stats["errors"].append({"path": rel, "error": f"{type(exc).__name__}: {exc}"})

    return records, stats


# --------------------------------------------------------------------------
# identity / deduplication
# --------------------------------------------------------------------------

SOURCE_PRIORITY = {
    "crossref": 5, "europepmc": 5, "openalex": 4, "publisher": 5,
    "semanticscholar": 4, "pubmed": 5, "json": 3, "jsonl": 3, "xml": 3,
    "pdf": 2, "document": 1, "text": 2, "table": 2, "bibtex": 2, "ris": 2,
}


def completeness(rec: Dict[str, Any]) -> int:
    fields = ("title", "authors", "year", "venue", "doi", "abstract")
    return sum(1 for f in fields if rec.get(f))
