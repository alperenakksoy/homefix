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
    from PIL import Image
    if "," in b64[:100]:          # strip a data: URL prefix
        b64 = b64.split(",", 1)[1]
    return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")


def page_jpeg_b64(path: str, max_side: int = 1024) -> str:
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
