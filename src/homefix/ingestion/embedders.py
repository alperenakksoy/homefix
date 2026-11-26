"""Step 3: embedders behind tiny interfaces.

LEARN: three kinds of vectors, each good at something different.
  * Dense text   (bge-m3)  - meaning:   "machine won't drain" ~ "water stays in drum"
  * Sparse text  (BM25-ish)- exact words: error codes, part numbers, model names
  * Multivector  (ColPali) - page IMAGES: one vector per image patch (~1000x128),
                  compared with "MaxSim" late interaction. Reads diagrams/tables
                  without OCR.
We hide them behind interfaces so `HashingEmbedder` lets everything run offline.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Dict, List, Protocol, Tuple

Vector = List[float]
MultiVector = List[List[float]]
SparseVec = Tuple[List[int], List[float]]  # (indices, values)


class TextEmbedder(Protocol):
    dim: int
    def embed(self, texts: List[str]) -> List[Vector]: ...


class PageEmbedder(Protocol):
    dim: int
    def embed_images(self, image_paths: List[str]) -> List[MultiVector]: ...
    def embed_query(self, text: str) -> MultiVector: ...


# --------------------------------------------------------------------------- #
# Offline / test embedders (deterministic, no downloads)
# --------------------------------------------------------------------------- #
_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> List[str]:
    return _TOKEN.findall(text.lower())


class HashingEmbedder:
    """Feature-hashing bag-of-words. NOT semantic, but stable and fast."""

    def __init__(self, dim: int = 1024):
        self.dim = dim

    def embed(self, texts: List[str]) -> List[Vector]:
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for tok in _tokens(t):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                v[h % self.dim] += 1.0 if (h >> 64) & 1 else -1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out


def sparse_encode(text: str, buckets: int = 2 ** 18, k1: float = 1.2) -> SparseVec:
    """BM25-style term weights; Qdrant applies IDF server-side (Modifier.IDF).

    Term frequency is saturated (tf*(k1+1)/(tf+k1)), so a chunk that repeats
    "dishwasher" 12 times doesn't outrank one that mentions "drain" once.
    """
    counts: Dict[int, float] = {}
    for tok in _tokens(text):
        idx = int(hashlib.md5(tok.encode()).hexdigest(), 16) % buckets
        counts[idx] = counts.get(idx, 0.0) + 1.0
    idx_sorted = sorted(counts)
    return idx_sorted, [counts[i] * (k1 + 1) / (counts[i] + k1) for i in idx_sorted]


# --------------------------------------------------------------------------- #
# Real models (lazy imports; install with `pip install -e .[ml]`)
# --------------------------------------------------------------------------- #
class BgeM3Embedder:
    dim = 1024

    def __init__(self, model_name: str = "BAAI/bge-m3"):
        from sentence_transformers import SentenceTransformer
        self._m = SentenceTransformer(model_name)

    def embed(self, texts: List[str]) -> List[Vector]:
        return self._m.encode(texts, normalize_embeddings=True).tolist()


class ColPaliEmbedder:
    """Page images -> ~1030 patch vectors of dim 128 (ColPali v1.3)."""
    dim = 128

    def __init__(self, model_name: str = "vidore/colpali-v1.3", device: str = "auto"):
        import torch
        from colpali_engine.models import ColPali, ColPaliProcessor

        device = ("cuda" if torch.cuda.is_available() else
                  "mps" if torch.backends.mps.is_available() else "cpu") if device == "auto" else device
        self._torch, self._device = torch, device
        self._model = ColPali.from_pretrained(model_name, torch_dtype=torch.bfloat16).to(device).eval()
        self._proc = ColPaliProcessor.from_pretrained(model_name)

    def embed_images(self, image_paths: List[str]) -> List[MultiVector]:
        from PIL import Image
        out: List[MultiVector] = []
        for p in image_paths:  # batch size 1 keeps memory low on laptops
            batch = self._proc.process_images([Image.open(p).convert("RGB")]).to(self._device)
            with self._torch.no_grad():
                emb = self._model(**batch)
            out.append(emb[0].float().cpu().tolist())
        return out

    def embed_query(self, text: str) -> MultiVector:
        batch = self._proc.process_queries([text]).to(self._device)
        with self._torch.no_grad():
            emb = self._model(**batch)
        return emb[0].float().cpu().tolist()


def build_text_embedder(name: str, dim: int) -> TextEmbedder:
    return BgeM3Embedder() if name == "bge-m3" else HashingEmbedder(dim)


def build_page_embedder(name: str):
    return ColPaliEmbedder() if name == "colpali" else None
