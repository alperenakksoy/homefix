"""IKEA assembly instructions, fetched on request by article number.

People throw the paper manual away, then move house and can't rebuild the wardrobe. Every IKEA
product has an article number on a sticker on the furniture (e.g. 002.638.50). From it:

    article number -> https://www.ikea.com/<market>/p/<digits>/      (the official product page)
                   -> the "assembly_instructions/*.pdf" links on that page
                   -> PDF pages rendered to PNG and indexed with CLIP (manual_pages collection)

Why this is a MULTIMODAL retrieval problem: IKEA instructions are wordless drawings. The step pages
of the BILLY manual contain 2-32 characters of text each (page number, document id), so text search
finds nothing; the only way to find "where am I" is to compare a photo with the drawings (CLIP).

Being a good citizen: one product page + its PDFs per user request, cached on disk after that, an
honest User-Agent, and never IKEA's search pages (robots.txt disallows them; we only use /p/ pages
and the PDFs they link). The PDFs are IKEA's copyright: they stay on this machine, they are not
redistributed or committed (data/ is gitignored).
"""
from __future__ import annotations

import html
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import List, Optional

MARKET = os.environ.get("IKEA_MARKET", "de/en")          # country/language of ikea.com
UA = "HomeFix/0.1 (university student project; fetches one product page and its assembly PDF on request)"
MAX_PDF_BYTES = 40 * 1024 * 1024
SAFETY_TEXT_CHARS = 800      # pages with this much text are the multilingual warning pages, not steps
BLANK_INK = 0.001            # < 0.1% dark pixels = blank (end of the booklet); thin wall-anchoring
                             # drawings measure ~0.3%, truly blank pages 0.00-0.01%

# "002.638.50", "00263850", "S299.321.81", "s29932181", or a product URL ending in "-00263850/"
_ART = re.compile(r"(?i)(?<![\d])(s)?\s?(\d{3})[.\s-]?(\d{3})[.\s-]?(\d{2})(?![\d])")


class IkeaError(Exception):
    pass


def parse_article(text: str) -> Optional[str]:
    """Normalise to IKEA's URL form: 8 digits, prefixed with 's' for combinations."""
    m = _ART.search(text or "")
    if not m:
        return None
    return ("s" if m.group(1) else "") + m.group(2) + m.group(3) + m.group(4)


def display(article: str) -> str:
    d = article.lstrip("sS")
    return ("S" if article[:1].lower() == "s" else "") + f"{d[:3]}.{d[3:6]}.{d[6:]}"


def _get(url: str, max_bytes: int = 5 * 1024 * 1024) -> tuple:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise IkeaError("file too large")
        return data, r.geturl(), r.headers.get("Content-Type", "")


def _meta(page: str, prop: str) -> Optional[str]:
    m = re.search(rf'<meta property="og:{prop}" content="([^"]*)"', page)
    return html.unescape(m.group(1)) if m else None


def fetch_product(article: str) -> dict:
    url = f"https://www.ikea.com/{MARKET}/p/{article}/"
    try:
        body, final, _ = _get(url)
    except urllib.error.HTTPError as e:
        raise IkeaError(f"IKEA has no product {display(article)} in this country (HTTP {e.code}).") from e
    page = body.decode("utf-8", "replace")
    title = (_meta(page, "title") or "").replace(" - IKEA Germany", "").strip()
    title = re.sub(r"\s+-\s+IKEA.*$", "", title)
    pdfs = list(dict.fromkeys(re.findall(r'https://www\.ikea\.com/[a-z]{2}/[a-z]{2}/assembly_instructions/[^"\'\s<>]+?\.pdf', page)))
    return {"article": article, "article_display": display(article), "title": title or display(article),
            "image": _meta(page, "image"), "url": _meta(page, "url") or final, "pdfs": pdfs,
            "description": (_meta(page, "description") or "")[:240]}


def ink(png: Path) -> float:
    """Share of dark pixels on a rendered page (blank pages are ~0)."""
    from PIL import Image
    im = Image.open(png).convert("L").resize((200, 280))
    return sum(1 for v in im.getdata() if v < 160) / (200 * 280)


def manual_id(article: str) -> str:
    return f"ikea-{article.lower()}"


def _dir(s, article: str) -> Path:
    return s.data_dir / "ikea" / article.lower()


def cached(s, article: str) -> Optional[dict]:
    f = _dir(s, article) / "manual.json"
    if not f.exists():
        return None
    m = json.loads(f.read_text())
    changed = False
    for p in m["pages"]:
        if "ink" not in p:                                  # cached before blank-page detection
            p["ink"] = round(ink(s.data_dir / "pages" / m["id"] / f"page_{p['n']:04d}.png"), 4)
            changed = True
        if p["kind"] in ("step", "blank"):                  # re-derive with the current threshold
            kind = "blank" if p["ink"] < BLANK_INK else "step"
            changed |= kind != p["kind"]
            p["kind"] = kind
    if changed:
        m["step_pages"] = sum(p["kind"] == "step" for p in m["pages"])
        f.write_text(json.dumps(m, indent=1))
    return m


def list_cached(s) -> List[dict]:
    out = []
    for f in sorted((s.data_dir / "ikea").glob("*/manual.json"), key=lambda p: -p.stat().st_mtime):
        m = json.loads(f.read_text())
        out.append({k: m[k] for k in ("id", "article", "article_display", "title", "image", "url", "step_pages")})
    return out


def ensure_manual(client, s, article: str, dpi: int = 110) -> dict:
    """Product page -> PDFs -> page PNGs -> CLIP vectors. Cached after the first time."""
    hit = cached(s, article)
    if hit:
        return hit
    import fitz
    from homefix import vision

    product = fetch_product(article)
    if not product["pdfs"]:
        raise IkeaError(f"{product['title']} ({display(article)}) has no assembly instructions on ikea.com: "
                        "it may not need assembly.")
    mid = manual_id(article)
    d = _dir(s, article)
    d.mkdir(parents=True, exist_ok=True)
    out_dir = s.data_dir / "pages" / mid
    out_dir.mkdir(parents=True, exist_ok=True)

    pages, n = [], 0
    for i, url in enumerate(product["pdfs"][:4]):
        data, _, ctype = _get(url, MAX_PDF_BYTES)
        if not data.startswith(b"%PDF-"):
            raise IkeaError("IKEA returned something that is not a PDF.")
        pdf = d / f"instructions_{i + 1}.pdf"
        pdf.write_bytes(data)
        with fitz.open(pdf) as doc:
            for j, pg in enumerate(doc):
                n += 1
                png = out_dir / f"page_{n:04d}.png"
                pg.get_pixmap(dpi=dpi).save(png)
                chars = len(pg.get_text().strip())
                dark = round(ink(png), 4)
                kind = ("cover" if j == 0 else "safety" if chars >= SAFETY_TEXT_CHARS
                        else "blank" if dark < BLANK_INK else "step")
                pages.append({"n": n, "pdf": i + 1, "pdf_page": j + 1, "kind": kind, "text_chars": chars, "ink": dark,
                              "image_url": f"/pages/{mid}/page_{n:04d}.png"})
        time.sleep(0.5)                                      # polite between PDFs

    step_pages = [p["n"] for p in pages if p["kind"] == "step"]
    vision.index_pages(client, s, mid, "IKEA", product["title"], "furniture", set(step_pages))
    manual = {**product, "id": mid, "pages": pages, "step_pages": len(step_pages),
              "text_chars_on_step_pages": sum(p["text_chars"] for p in pages if p["kind"] == "step"),
              "fetched_at": int(time.time())}
    (d / "manual.json").write_text(json.dumps(manual, indent=1))
    return manual


def match(client, s, article: str, image=None, query: Optional[str] = None, k: int = 3) -> List[dict]:
    """Which step pages look like the user's photo (or match a text description)?"""
    from homefix import vision
    m = cached(s, article)
    if not m:
        raise IkeaError("Open the instructions first.")
    if image is not None:
        vec = vision.embed_images([image])[0]
    elif query:
        vec = vision.embed_text(query)
    else:
        raise IkeaError("Send a photo or a description.")
    steps = {p["n"] for p in m["pages"] if p["kind"] == "step"}
    hits = [h for h in vision.search_pages(client, s, vec, manual_id=m["id"], k=k + 6) if h.payload["page_no"] in steps][:k]
    return [{"n": h.payload["page_no"], "similarity": round(float(h.score), 3),
             "image_url": f"/pages/{m['id']}/page_{h.payload['page_no']:04d}.png"} for h in hits]
