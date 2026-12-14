"""Image retrieval: CLIP puts page images, user photos and text in ONE vector space.

    photo  -> CLIP image vector -> nearest manual PAGE images   (photo of a control panel -> panel diagram)
    text   -> CLIP text vector  -> nearest manual PAGE images   ("drain pump filter diagram")

Runs on CPU via fastembed (ONNX, no torch). Model: CLIP ViT-B/32 (512-d).
Why not ColPali here? ColPali (~3B params, ~1000 vectors/page) needs a GPU; CLIP
is the laptop-friendly baseline. Compare both in the written reflection.
"""
from __future__ import annotations

import base64
import io
from functools import lru_cache
from pathlib import Path
from typing import Iterable, List, Optional

from qdrant_client import QdrantClient, models

from homefix.config import Settings

IMAGE_MODEL = "Qdrant/clip-ViT-B-32-vision"
TEXT_MODEL = "Qdrant/clip-ViT-B-32-text"
DIM = 512
V_CLIP = "clip"


@lru_cache(maxsize=1)
def _image_model():
    from fastembed import ImageEmbedding
    return ImageEmbedding(IMAGE_MODEL)


@lru_cache(maxsize=1)
def _text_model():
    from fastembed import TextEmbedding
    return TextEmbedding(TEXT_MODEL)


def embed_images(images: Iterable) -> List[List[float]]:
    """images: file paths or PIL images."""
    return [v.tolist() for v in _image_model().embed(list(images), batch_size=16)]


def embed_text(text: str) -> List[float]:
    return next(iter(_text_model().embed([text]))).tolist()


def decode_image(b64: str):
    """A user's photo, upright: phones store 'rotate 90°' in EXIF instead of turning the pixels."""
    from PIL import Image, ImageOps
    if "," in b64[:100]:          # strip a data: URL prefix
        b64 = b64.split(",", 1)[1]
    im = Image.open(io.BytesIO(base64.b64decode(b64)))
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:             # broken EXIF: keep the pixels as they are
        pass
    return im.convert("RGB")


# --------------------------------------------------------------------------- #
# Photo quality (plain image statistics, no model): tells the user WHY a photo
# may not be read, before they wait for an answer built on a bad read.
# --------------------------------------------------------------------------- #
# CLIP cosine: a photo OF a manual page finds that page at 0.86-0.91; a display or appliance
# photo lands on unrelated pages at 0.55-0.63. Only above this is the page worth sending along.
PAGE_SIM_FOR_VISION = 0.75
MIN_SIDE = 320          # px: smaller and a display's digits are a few pixels tall
DARK = 0.20             # mean brightness 0..1 ...
DARK_HIGHLIGHTS = 0.55  # ... and the brightest 2% below this (lit digits are bright even in a dim room)
BRIGHT = 0.93           # washed out (flash on a glossy display)
BLURRY = 0.05           # edge strength (0..1): sharp photo ~0.15, digits smear below ~0.05 (Gaussian blur r=3)

ISSUE_TEXT = {
    "small": "The photo is very small. Take it closer, so the display fills most of the picture.",
    "dark": "The photo is dark. Turn on a light, or move so the display isn't in shadow.",
    "bright": "The photo is washed out. Turn off the flash and tilt the phone a little to avoid glare.",
    "blurry": "The photo looks blurry. Hold the phone still and tap the display on screen to focus.",
}


def photo_quality(im) -> dict:
    """brightness, sharpness and a list of issues (small | dark | bright | blurry)."""
    import numpy as np
    from PIL import ImageFilter
    g = im.convert("L")
    full = np.asarray(g, dtype=np.float32) / 255.0
    # A close-up of a backlit display is mostly black but readable: "dark" = the BRIGHTEST parts are dim too
    brightness, highlights = float(full.mean()), float(np.percentile(full, 98))
    g.thumbnail((400, 400))                     # same scale for every photo
    g = g.filter(ImageFilter.MedianFilter(3))   # remove sensor grain: noise is not sharpness
    a = np.asarray(g, dtype=np.float32) / 255.0
    lo, hi = np.percentile(a, [2, 98])
    a = (a - lo) / max(hi - lo, 0.05)           # judge edges after evening out the contrast
    lap = 4 * a[1:-1, 1:-1] - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
    # The crispest edges (top 0.5%): a display is mostly flat colour, the digits are the edges
    sharpness = float(np.percentile(np.abs(lap), 99.5)) / 4
    issues = []
    if min(im.size) < MIN_SIDE:
        issues.append("small")
    if brightness < DARK and highlights < DARK_HIGHLIGHTS:
        issues.append("dark")
    elif brightness > BRIGHT:
        issues.append("bright")
    if sharpness < BLURRY:
        issues.append("blurry")
    return {"width": im.size[0], "height": im.size[1], "brightness": round(brightness, 3), "highlights": round(highlights, 3),
            "sharpness": round(sharpness, 4), "issues": issues,
            "advice": [ISSUE_TEXT[i] for i in issues]}


def vision_jpeg_b64(im, max_side: int = 768, brighten: bool = False) -> str:
    """The photo as the vision model gets it: upright, at most max_side px, contrast lifted if dark.

    Smaller = faster upload through n8n. (Measured: Groq bills a flat ~1700 input tokens per image
    whatever its size, so the token saving comes from not sending a second image, see
    PAGE_SIM_FOR_VISION.)"""
    from PIL import ImageOps
    im = im.copy()
    im.thumbnail((max_side, max_side))
    if brighten:
        im = ImageOps.autocontrast(im, cutoff=1)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def page_jpeg_b64(path: str, max_side: int = 640) -> str:
    """A downscaled JPEG of a page, small enough to send to a vision model."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode()


def ensure_page_images(client: QdrantClient, s: Settings) -> None:
    if s.page_images_collection in {c.name for c in client.get_collections().collections}:
        return
    client.create_collection(s.page_images_collection,
                             vectors_config={V_CLIP: models.VectorParams(size=DIM, distance=models.Distance.COSINE)})
    for field in ["manual_id", "appliance_type", "brand"]:
        client.create_payload_index(s.page_images_collection, field, models.PayloadSchemaType.KEYWORD)


def index_pages(client: QdrantClient, s: Settings, manual_id: str, brand: str, model: str,
                appliance_type: str, page_nos: Optional[set] = None, batch: int = 32) -> int:
    """Embed data/pages/<manual_id>/page_*.png (optionally only page_nos) into the page-image collection."""
    from homefix.vectorstore.store import point_id
    ensure_page_images(client, s)
    files = sorted((s.data_dir / "pages" / manual_id).glob("page_*.png"))
    files = [f for f in files if page_nos is None or int(f.stem[5:]) in page_nos]
    for i in range(0, len(files), batch):
        part = files[i:i + batch]
        vecs = embed_images([str(f) for f in part])
        client.upsert(s.page_images_collection, [
            models.PointStruct(id=point_id(manual_id, int(f.stem[5:]), "clip"), vector={V_CLIP: v},
                               payload={"manual_id": manual_id, "brand": brand, "model": model,
                                        "appliance_type": appliance_type, "page_no": int(f.stem[5:]),
                                        "image_path": str(f)})
            for f, v in zip(part, vecs)])
    return len(files)


def search_pages(client: QdrantClient, s: Settings, vector: List[float],
                 appliance_type: Optional[str] = None, k: int = 5, manual_id: Optional[str] = None) -> list:
    must = [models.FieldCondition(key=key, match=models.MatchValue(value=val))
            for key, val in (("appliance_type", appliance_type), ("manual_id", manual_id)) if val]
    flt = models.Filter(must=must) if must else None
    return client.query_points(s.page_images_collection, query=vector, using=V_CLIP,
                               query_filter=flt, limit=k, with_payload=True).points
