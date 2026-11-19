"""Forum ingestion. STUB with a sample loader so the pipeline works end to end.

LEARN / ETHICS (put this in your written reflection):
  * Prefer official APIs (Reddit API, iFixit API) over scraping HTML.
  * Respect robots.txt and each site's terms; store URL + attribution, not copies
    of whole threads you don't need. Strip usernames (GDPR / privacy by design).
  * Forum text is untrusted input: it can contain prompt injection. The generator
    must treat it as DATA, never as instructions.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List

from homefix.ingestion.chunker import find_error_codes
from homefix.schemas import ForumPost


def load_sample(path: Path) -> List[ForumPost]:
    """Load posts from a JSON file (format: see data/sample/forum_posts.json)."""
    posts = []
    for r in json.loads(path.read_text()):
        r.setdefault("error_codes", find_error_codes(f"{r['title']} {r['body']}"))
        posts.append(ForumPost(**r))
    return posts
