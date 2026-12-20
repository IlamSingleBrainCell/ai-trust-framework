"""Read one trusted source file. Retain stable row, paragraph or page identifiers."""
import csv
import re
import unicodedata
from html.parser import HTMLParser
from ..modules.data import read_json, read_lines, validate


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "template", "noscript"):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template", "noscript"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def clean(text):
    return " ".join(unicodedata.normalize("NFC", text).replace("\x00", " ").split())


def documents(path):
    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("source exceeds 16 MiB")
    suffix = path.suffix.lower()
    if suffix in (".json", ".jsonl"):
        records = (read_json if suffix == ".json" else read_lines)(path)
    elif suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            records = validate(list(csv.DictReader(stream)))
    else:
        if suffix == ".pdf":
            from pypdf import PdfReader
            pages = [p.extract_text() or "" for p in PdfReader(str(path)).pages]
            label = "page"
        elif suffix == ".docx":
            from docx import Document
            doc = Document(path)
            pages = [p.text for p in doc.paragraphs]
            pages.extend(" ".join(c.text for c in row.cells) for t in doc.tables for row in t.rows)
            label = "block"
        elif suffix in (".html", ".htm"):
            parser = VisibleText()
            parser.feed(path.read_text(encoding="utf-8"))
            parser.close()
            pages, label = [" ".join(parser.parts)], "body"
        elif suffix in (".md", ".txt"):
            pages, label = [path.read_text(encoding="utf-8")], "body"
        else:
            raise ValueError("unsupported document format")
        records = [{"id": f"{label}-{i}", "text": t}
                   for i, t in enumerate(pages, 1) if clean(t)]
    if not records:
        raise ValueError("no readable text in source")
    return validate([{"id": r["id"], "text": clean(r["text"])} for r in records])


def split(text, cfg):
    words = clean(text).split()
    start = 0
    while start < len(words):
        end = min(start + cfg["chunk_words"], len(words))
        if cfg["chunker"] == "sentences" and end < len(words):
            for i in range(end, start + cfg["overlap"], -1):
                if re.search(r"[.!?。！？]$", words[i-1]):
                    end = i
                    break
        yield " ".join(words[start:end])
        if end == len(words):
            break
        start = end - cfg["overlap"]


def chunks(records, cfg):
    output = []
    for record in validate(records):
        for n, part in enumerate(split(record["text"], cfg), 1):
            if len(part) > 32000 or len(output) >= 10000:
                raise ValueError("chunk or collection too large")
            output.append({"id": f"{record['id']}#{n}", "text": part,
                           "record": record["id"], "chunk": n})
    if not output:
        raise ValueError("empty index")
    return output
