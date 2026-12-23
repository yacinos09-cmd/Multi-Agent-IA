"""File SQLite. Une transaction remplace la totalité des vecteurs d'un document."""

import csv, time, zipfile, threading
from pathlib import Path
from typing import Iterator
import pymupdf
from docx import Document
from db import DOC, DATA, db, event, settings
from engine import engine, download
from rag import unit


def sections(path: Path, ocr: bool) -> Iterator[tuple[str, str]]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        with pymupdf.open(path) as pdf:
            if pdf.needs_pass or len(pdf) > 2000:
                raise ValueError("PDF protégé ou trop long")
            for i, page in enumerate(pdf, 1):
                body = page.get_text()
                if ocr and len(body.strip()) < 25:
                    if page.rect.get_area() > 4000000:
                        raise ValueError("Page trop grande pour OCR")
                    folder = DATA / "tessdata"
                    for lang in ("fra", "eng"):
                        download(engine.s, lang, folder / (lang + ".traineddata"))
                    tp = page.get_textpage_ocr(
                        language="fra+eng", dpi=180, full=True, tessdata=str(folder)
                    )
                    body = page.get_text(textpage=tp)
                yield f"page {i}", body
    elif ext == ".docx":
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > 100 * 1024**2:
                raise ValueError("DOCX décompressé trop grand")
        d = Document(path)
        for i, p in enumerate(d.paragraphs, 1):
            yield f"§ {i}", p.text
        for i, t in enumerate(d.tables, 1):
            for j, r in enumerate(t.rows, 1):
                yield f"table {i}, ligne {j}", " | ".join(cell.text for cell in r.cells)
    elif ext == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            for i, row in enumerate(csv.reader(f), 1):
                yield f"ligne {i}", " | ".join(row)
    else:
        with path.open(encoding="utf-8-sig") as f:
            for i, p in enumerate(f.read().split("\n\n"), 1):
                yield f"§ {i}", p


def chunks(text: str) -> Iterator[str]:
    text = text.strip()
    for start in range(0, len(text), 520):
        piece = text[start : start + 620].strip()
        if piece:
            yield piece
        if start + 620 >= len(text):
            break


def path_for(row) -> Path:
    return DOC / (row["id"] + Path(row["name"]).suffix.lower())


def index(r) -> None:
    key = (r["agent_id"], r["id"])
    version = engine.s.catalog[engine.s.embed][1]
    items = []
    for section, body in sections(path_for(r), r["ocr"]):
        for text in chunks(body):
            while settings().paused:
                time.sleep(1)
            with db() as c:
                if not c.execute(
                    "select 1 from documents where agent_id=? and id=? and state='running'",
                    key,
                ).fetchone():
                    return
            if len(items) >= 20000:
                raise ValueError("Limite de 20 000 passages par fichier")
            vec = unit(engine.embed(text)).tobytes()
            if engine.s.catalog[engine.s.embed][1] != version:
                raise ValueError("Modèle modifié, réindexer")
            items.append((*key, len(items), section, text, version, vec))
    if not items:
        raise ValueError("Aucun texte. Essayez l’OCR.")
    with db() as c:
        if not c.execute(
            "update documents set state='ready',error='' where agent_id=? and id=? and state='running'",
            key,
        ).rowcount:
            return
        c.execute("delete from chunks where agent_id=? and doc_id=?", key)
        c.executemany("insert into chunks values(?,?,?,?,?,?,?)", items)


def worker(stop: threading.Event) -> None:
    while not stop.wait(0.6):
        try:
            if not engine.ready or settings().paused:
                continue
            with db() as c:
                r = c.execute(
                    "update documents set state='running' where id=(select id from documents where state='queued' order by rowid limit 1) returning *"
                ).fetchone()
            if not r:
                continue
            try:
                index(r)
            except Exception as e:
                error = str(e)[:160] if isinstance(e, ValueError) else type(e).__name__
                with db() as c:
                    c.execute(
                        "update documents set state='error',error=? where id=? and state='running'",
                        (error, r["id"]),
                    )
                event("ingestion", error)
        except Exception as e:
            event("worker", type(e).__name__)
