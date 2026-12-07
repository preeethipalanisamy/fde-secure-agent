"""Document ingestion: the 'make the customer's mess usable' step.

Real customers hand you folders of mixed formats plus a spreadsheet nobody trusts. This module:
  * joins files with the manifest (the customer's inventory spreadsheet)
  * cleans html / wiki markup / boilerplate
  * quarantines orphan files (no manifest row) and reports manifest rows with no file
  * flags near-duplicate documents (old versions that would confuse retrieval)
  * splits documents into heading-aware chunks with a contextual header
The result is an IngestReport, so nothing is silently dropped.
"""
from __future__ import annotations
import csv
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .models import Chunk, DocMeta
from .text import strip_html, sentences, normalise_unicode, tokenize

BOILERPLATE = re.compile(
    r"(?i)^(home\s*\|.*|last edited by.*|page last updated.*|powered by.*|-{3,}|page viewed.*)$")
WIKI_MARKUP = [(re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]"), r"\1"), (re.compile(r"\{\{[^}]*\}\}"), ""),
               (re.compile(r"^={2,}\s*(.*?)\s*={2,}$", re.M), r"## \1")]


@dataclass
class IngestReport:
    ingested: list = field(default_factory=list)
    orphan_files: list = field(default_factory=list)
    missing_files: list = field(default_factory=list)
    near_duplicates: list = field(default_factory=list)
    empty_docs: list = field(default_factory=list)
    chunks: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def clean_text(raw: str, suffix: str) -> str:
    text = strip_html(raw) if suffix in (".html", ".htm") else raw
    for pat, rep in WIKI_MARKUP:
        text = pat.sub(rep, text)
    text = normalise_unicode(text)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if not BOILERPLATE.match(ln.strip())]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def split_sections(text: str) -> list[tuple[str, str]]:
    """Return [(heading, body)] from markdown-style headings. Text before the first heading gets ''."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in text.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            sections.append((m.group(2).strip(), []))
        else:
            sections[-1][1].append(line)
    return [(h, "\n".join(b).strip()) for h, b in sections if "\n".join(b).strip()]


def chunk_section(body: str, max_words: int = 110) -> list[str]:
    if len(body.split()) <= max_words:
        return [body]
    sents, chunks, cur = sentences(body), [], []
    for s in sents:
        if sum(len(x.split()) for x in cur) + len(s.split()) > max_words and cur:
            chunks.append("\n".join(cur))
            cur = cur[-1:]            # one-sentence overlap
        cur.append(s)
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def _tokset(text: str) -> set:
    return set(tokenize(text))


def load_manifest(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def ingest_directory(doc_dir: str | Path, extra_docs: list[dict] | None = None) -> tuple[list[Chunk], IngestReport]:
    """extra_docs lets the attack suite plant additional documents: dicts with the manifest keys + 'text'."""
    doc_dir = Path(doc_dir)
    rows = load_manifest(doc_dir / "manifest.csv")
    report = IngestReport()
    chunks: list[Chunk] = []
    listed_files = {r["file"] for r in rows}
    texts: dict[str, str] = {}

    for r in rows:
        path = doc_dir / r["file"]
        if not path.exists():
            report.missing_files.append({"doc_id": r["doc_id"], "file": r["file"]})
            continue
        text = clean_text(path.read_text(encoding="utf-8", errors="replace"), path.suffix.lower())
        _add_doc(r, text, chunks, report, texts)

    for extra in extra_docs or []:
        _add_doc(extra, clean_text(extra["text"], ".md"), chunks, report, texts)

    for f in sorted(p.name for p in doc_dir.iterdir() if p.is_file()):
        if f != "manifest.csv" and f not in listed_files:
            report.orphan_files.append(f)       # quarantined: never indexed

    titles: dict[str, list] = {}
    for c in chunks:
        titles.setdefault(c.title.lower(), set()).add(c.doc_id)
    for t, docs_ in titles.items():
        if len(docs_) > 1:
            report.near_duplicates.append({"docs": sorted(docs_), "reason": "same title (likely versions)"})
    ids = list(texts)
    sh = {i: _tokset(t) for i, t in texts.items()}
    for a in range(len(ids)):
        for b in range(a + 1, len(ids)):
            sa, sb = sh[ids[a]], sh[ids[b]]
            if sa and sb:
                j = len(sa & sb) / len(sa | sb)
                if j >= 0.30:
                    report.near_duplicates.append({"docs": [ids[a], ids[b]], "reason": f"content overlap {j:.2f}"})
    report.chunks = len(chunks)
    return chunks, report


def _add_doc(r: dict, text: str, chunks: list[Chunk], report: IngestReport, texts: dict) -> None:
    if not text.strip():
        report.empty_docs.append(r["doc_id"])
        return
    meta = DocMeta(doc_id=r["doc_id"], title=r["title"], version=str(r["version"]), status=r["status"],
                   classification=r["classification"], owner_dept=r["owner_dept"], updated=r["updated"])
    texts[r["doc_id"]] = text
    n = 0
    for heading, body in split_sections(text):
        for piece in chunk_section(body):
            c = Chunk(chunk_id=f"{meta.doc_id}#{n}", doc_id=meta.doc_id, title=meta.title,
                      heading=heading, text=piece, meta=meta)
            c.index_text = f"{meta.title} > {heading}: {piece}" if heading else f"{meta.title}: {piece}"
            chunks.append(c)
            n += 1
    report.ingested.append({"doc_id": meta.doc_id, "chunks": n, "status": meta.status,
                            "classification": meta.classification})
