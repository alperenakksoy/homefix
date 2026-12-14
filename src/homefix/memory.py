"""History (past diagnoses) and memory (the user's appliances), stored in SQLite.

No accounts: the page generates an anonymous user_id per browser (localStorage).
The database file is data/homefix.db (gitignored with the rest of local data).
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at REAL NOT NULL,
  category TEXT, question TEXT NOT NULL, had_photo INTEGER DEFAULT 0,
  diagnosis TEXT, confidence REAL, follow_up_of TEXT, response_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS history_user ON history(user_id, created_at);
CREATE TABLE IF NOT EXISTS appliances (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, category TEXT NOT NULL,
  brand TEXT, model TEXT, nickname TEXT, notes TEXT,
  learned INTEGER DEFAULT 0,          -- 1 = added automatically from a diagnosis
  created_at REAL NOT NULL, last_used REAL
);
CREATE INDEX IF NOT EXISTS appliances_user ON appliances(user_id, category);
CREATE TABLE IF NOT EXISTS furniture (          -- IKEA products a user enrolled (link or article number)
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, article TEXT NOT NULL,
  title TEXT, image TEXT, room TEXT, nickname TEXT, created_at REAL NOT NULL,
  UNIQUE(user_id, article)
);
CREATE TABLE IF NOT EXISTS answer_cache (       -- raw LLM answers, see rag/cache.py
  key TEXT PRIMARY KEY, llm_text TEXT NOT NULL, created_at REAL NOT NULL, hits INTEGER DEFAULT 0
);
"""


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        finally:
            db.close()

    # ---------------- answer cache ----------------
    def cache_get(self, key: str, ttl_s: float) -> Optional[str]:
        with self._db() as db:
            row = db.execute("SELECT llm_text FROM answer_cache WHERE key=? AND created_at>?",
                             (key, time.time() - ttl_s)).fetchone()
            if row:
                db.execute("UPDATE answer_cache SET hits=hits+1 WHERE key=?", (key,))
            return row["llm_text"] if row else None

    def cache_put(self, key: str, llm_text: str, max_rows: int) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO answer_cache (key, llm_text, created_at, hits) VALUES (?,?,?,0)",
                       (key, llm_text, time.time()))
            db.execute("DELETE FROM answer_cache WHERE key NOT IN "
                       "(SELECT key FROM answer_cache ORDER BY created_at DESC LIMIT ?)", (max_rows,))

    def cache_stats(self) -> dict:
        with self._db() as db:
            r = db.execute("SELECT COUNT(*) n, COALESCE(SUM(hits),0) h FROM answer_cache").fetchone()
            return {"answers": r["n"], "hits": r["h"]}

    # ---------------- history ----------------
    def add_history(self, user_id: str, question: str, response: dict, category: Optional[str],
                    had_photo: bool, follow_up_of: Optional[str]) -> str:
        hid = uuid.uuid4().hex[:12]
        with self._db() as db:
            db.execute("INSERT INTO history VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (hid, user_id, time.time(), category, question[:2000], int(had_photo),
                        str(response.get("diagnosis", ""))[:1000], float(response.get("confidence") or 0),
                        follow_up_of, json.dumps(response)))
        self._learn(user_id, category, response.get("extracted") or {})
        return hid

    def list_history(self, user_id: str, limit: int = 100) -> list:
        with self._db() as db:
            rows = db.execute("SELECT id, created_at, category, question, had_photo, diagnosis, confidence, follow_up_of "
                              "FROM history WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (user_id, limit)).fetchall()
        return [dict(r, had_photo=bool(r["had_photo"])) for r in rows]

    def get_history(self, user_id: str, hid: str) -> Optional[dict]:
        with self._db() as db:
            r = db.execute("SELECT * FROM history WHERE user_id=? AND id=?", (user_id, hid)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["response"] = json.loads(d.pop("response_json"))
        d["had_photo"] = bool(d["had_photo"])
        return d

    def delete_history(self, user_id: str, hid: Optional[str] = None) -> int:
        with self._db() as db:
            cur = db.execute("DELETE FROM history WHERE user_id=?" + (" AND id=?" if hid else ""),
                             (user_id, hid) if hid else (user_id,))
            return cur.rowcount

    # ---------------- memory: appliances ----------------
    def list_appliances(self, user_id: str, category: Optional[str] = None) -> list:
        q, args = "SELECT * FROM appliances WHERE user_id=?", [user_id]
        if category:
            q += " AND category=?"; args.append(category)
        with self._db() as db:
            rows = db.execute(q + " ORDER BY COALESCE(last_used, created_at) DESC", args).fetchall()
        return [dict(r, learned=bool(r["learned"])) for r in rows]

    def save_appliance(self, user_id: str, category: str, brand: str = "", model: str = "",
                       nickname: str = "", notes: str = "", aid: Optional[str] = None, learned: bool = False) -> str:
        now = time.time()
        with self._db() as db:
            if aid:
                db.execute("UPDATE appliances SET category=?, brand=?, model=?, nickname=?, notes=?, learned=0, last_used=? "
                           "WHERE id=? AND user_id=?", (category, brand, model, nickname, notes[:500], now, aid, user_id))
                return aid
            aid = uuid.uuid4().hex[:12]
            db.execute("INSERT INTO appliances VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (aid, user_id, category, brand, model, nickname, notes[:500], int(learned), now, now))
            return aid

    def delete_appliance(self, user_id: str, aid: str) -> int:
        with self._db() as db:
            return db.execute("DELETE FROM appliances WHERE id=? AND user_id=?", (aid, user_id)).rowcount

    # ---------------- furniture (IKEA) ----------------
    def list_furniture(self, user_id: str) -> list:
        with self._db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM furniture WHERE user_id=? ORDER BY created_at DESC",
                                                (user_id,)).fetchall()]

    def add_furniture(self, user_id: str, article: str, title: str, image: Optional[str],
                      room: str = "", nickname: str = "") -> str:
        """Enrol a product (enrolling it again just updates room/nickname)."""
        with self._db() as db:
            row = db.execute("SELECT id FROM furniture WHERE user_id=? AND article=?", (user_id, article)).fetchone()
            if row:
                db.execute("UPDATE furniture SET room=?, nickname=?, title=?, image=? WHERE id=?",
                           (room[:40], nickname[:40], title, image, row["id"]))
                return row["id"]
            fid = uuid.uuid4().hex[:12]
            db.execute("INSERT INTO furniture VALUES (?,?,?,?,?,?,?,?)",
                       (fid, user_id, article, title, image, room[:40], nickname[:40], time.time()))
            return fid

    def delete_furniture(self, user_id: str, fid: str) -> int:
        with self._db() as db:
            return db.execute("DELETE FROM furniture WHERE id=? AND user_id=?", (fid, user_id)).rowcount

    def _learn(self, user_id: str, category: Optional[str], extracted: dict) -> None:
        """Remember an appliance the assistant identified (brand/model), once per category+brand."""
        brand = (extracted.get("brand") or "").strip()
        model = (extracted.get("model") or "").strip()
        category = category or (extracted.get("appliance_type") or "").strip().lower()
        if not category or not brand:
            return
        for a in self.list_appliances(user_id, category):
            if (a["brand"] or "").lower() == brand.lower():
                with self._db() as db:   # known: bump last_used, fill in a model we didn't have
                    db.execute("UPDATE appliances SET last_used=?, model=COALESCE(NULLIF(model,''), ?) WHERE id=?",
                               (time.time(), model, a["id"]))
                return
        self.save_appliance(user_id, category, brand.title() if brand.isupper() else brand, model, learned=True)

    def context(self, user_id: str, category: Optional[str]) -> str:
        """A short note for the agent: what we remember about this user's appliance(s)."""
        apps = self.list_appliances(user_id, category)[:2] if category else []
        bits = []
        for a in apps:
            name = " ".join(filter(None, [a["brand"], a["model"]])) or a["category"]
            extra = "; ".join(filter(None, [a["nickname"], a["notes"]]))
            bits.append(name + (f" ({extra})" if extra else ""))
        return ("The user's " + (category or "appliance") + ": " + " | ".join(bits))[:400] if bits else ""
