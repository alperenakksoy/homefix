"""Domain objects shared by ingestion, storage and retrieval.

LEARN: these mirror the Qdrant *payloads* in docs/DB_SCHEMA.md. Vectors are
stored next to the payload but are not part of these records.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

BBox = Tuple[float, float, float, float]  # x0, y0, x1, y1 in PDF points


@dataclass
class Block:
    """One layout element extracted from a PDF page."""
    page_no: int
    bbox: BBox
    text: str
    kind: str = "paragraph"   # heading | paragraph | table | figure | caption | list
    font_size: float = 10.0


@dataclass
class PageImage:
    page_no: int
    path: str
    width: int
    height: int


@dataclass
class ManualChunk:
    """A retrievable unit of a manual (text-bearing)."""
    manual_id: str
    page_no: int
    section_path: List[str]          # e.g. ["Troubleshooting", "Error codes"]
    kind: str                        # paragraph | table | figure | list
    text: str
    bbox: Optional[BBox] = None
    image_path: Optional[str] = None  # crop of the table/figure region
    error_codes: List[str] = field(default_factory=list)


@dataclass
class ManualMeta:
    manual_id: str
    brand: str
    model: str
    appliance_type: str
    language: str = "en"
    source_file: str = ""


@dataclass
class ForumPost:
    post_id: str
    source: str                      # reddit | ifixit | youtube | forum
    url: str
    title: str
    body: str
    brand: Optional[str] = None
    model: Optional[str] = None
    appliance_type: Optional[str] = None
    error_codes: List[str] = field(default_factory=list)
    resolved: bool = False
    accepted_answer: Optional[str] = None
    score: int = 0
    created_at: Optional[str] = None
    image_urls: List[str] = field(default_factory=list)
