"""Measure the PHOTO path end to end: real photos -> n8n workflow 04 -> answer.

    python scripts/eval_photos.py                     # every photo listed in data/eval/photos/labels.json
    python scripts/eval_photos.py --only bosch        # photos whose file name contains "bosch"
    python scripts/eval_photos.py --no-write          # don't write docs/EVAL_PHOTOS.md

Needs everything running (./homefix.sh status). Each photo is ONE real question through the
webhook, exactly like the page sends it, so it uses the Groq quota: one vision call (~1,900
tokens, flat per image) + one answer call. The free vision limit is 7,000 tokens a minute,
so photos are spaced PACE_S seconds apart (a burst would only measure the wait-and-retry).

Add your photos:
  1. put them in data/eval/photos/ (JPEG/PNG; HEIC: export as JPEG first)
  2. add one entry per photo to data/eval/photos/labels.json:
       {"file": "my_bosch_display.jpg", "appliance_type": "dishwasher",
        "text": "",                      # what a user would type with it ("" = photo only)
        "error_code": "E21",             # what the display really shows (null if none)
        "brand": "Bosch",                # brand on the photo (null if not visible)
        "manual": "bosch-"}              # expected manual id prefix of the top evidence (null = any)

Per photo it reports: code read right?  brand read right?  top evidence from the expected
manual?  photo quality issues, the notes the user saw, and seconds taken.
"""
import argparse
import json
import mimetypes
import re
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PHOTOS = ROOT / "data" / "eval" / "photos"
WEBHOOK = "http://localhost:5678/webhook/diagnose"
PACE_S = 22          # 7000 tokens/min / ~1900 per photo ≈ 3 photos a minute


def norm_code(c):
    return re.sub(r"[^A-Z0-9]", "", str(c or "").upper()) or None


def ask(photo: Path, label: dict) -> dict:
    mime = mimetypes.guess_type(photo.name)[0] or "image/jpeg"
    t0 = time.time()
    r = httpx.post(WEBHOOK, timeout=180,
                   data={"text": label.get("text") or "", "appliance_type": label.get("appliance_type") or ""},
                   files={"image": (photo.name, photo.read_bytes(), mime)})
    r.raise_for_status()
    return {"seconds": round(time.time() - t0, 1), **r.json()}


def score(label: dict, res: dict) -> dict:
    ex = res.get("extracted") or {}
    understand = (res.get("trace") or [{}])[0].get("detail", "")
    want_code, got_code = norm_code(label.get("error_code")), norm_code(ex.get("error_code"))
    want_brand, got_brand = (label.get("brand") or "").lower() or None, (ex.get("brand") or "").lower() or None
    ev = res.get("manual_evidence") or []
    top = ev[0]["id"].split(":")[1] if ev else None
    q = re.search(r"photo quality: ([a-z, ]+)", understand)
    return {
        "code_ok": got_code == want_code,
        "code": f"{got_code or '-'}" + ("" if got_code == want_code else f" (want {want_code or '-'})"),
        "brand_ok": got_brand == want_brand,
        "brand": f"{got_brand or '-'}" + ("" if got_brand == want_brand else f" (want {want_brand or '-'})"),
        "manual_ok": not label.get("manual") or bool(top and top.startswith(label["manual"])),
        "top": top or "-",
        "quality": q.group(1).strip() if q else "?",
        "retried": "2nd try" in understand,
        "not_read": "photo not read" in understand,
        "confidence": res.get("confidence"),
        "notes": [n["text"] for n in res.get("coverage") or []],
        "seconds": res["seconds"],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    labels_file = PHOTOS / "labels.json"
    if not labels_file.exists():
        sys.exit(f"No {labels_file.relative_to(ROOT)}: copy labels.example.json and add your photos (see top of this file).")
    labels = [l for l in json.loads(labels_file.read_text())["photos"] if args.only in l["file"]]
    missing = [l["file"] for l in labels if not (PHOTOS / l["file"]).exists()]
    if missing:
        sys.exit(f"Listed but not in {PHOTOS.relative_to(ROOT)}: {', '.join(missing)}")
    if not labels:
        sys.exit("No photos to evaluate.")

    rows = []
    for i, label in enumerate(labels):
        if i:
            time.sleep(PACE_S)
        try:
            row = score(label, ask(PHOTOS / label["file"], label))
        except Exception as e:                     # one bad photo shouldn't stop the run
            row = {"error": str(e)[:120]}
        rows.append((label, row))
        mark = lambda ok: "✓" if ok else "✗"       # noqa: E731
        print(f"{label['file'][:34]:34} " + (f"ERROR {row['error']}" if "error" in row else
              f"code {mark(row['code_ok'])} {row['code']:16} brand {mark(row['brand_ok'])} {row['brand']:18} "
              f"manual {mark(row['manual_ok'])} {row['top'][:22]:22} quality {row['quality']:12} {row['seconds']:5}s"
              + (" (retried)" if row["retried"] else "")))

    ok = [r for _, r in rows if "error" not in r]
    n = len(ok) or 1
    summary = {
        "photos": len(rows),
        "code read right": sum(r["code_ok"] for r in ok) / n,
        "brand read right": sum(r["brand_ok"] for r in ok) / n,
        "top evidence from the expected manual": sum(r["manual_ok"] for r in ok) / n,
        "photo not read (quota/error)": sum(r["not_read"] for r in ok),
        "flagged by the quality check": sum(r["quality"] not in ("ok", "?") for r in ok),
        "median time": f"{sorted(r['seconds'] for r in ok)[len(ok) // 2] if ok else 0} s",
    }
    print("\n" + "\n".join(f"  {k}: {v:.0%}" if isinstance(v, float) else f"  {k}: {v}" for k, v in summary.items()))

    if not args.no_write:
        lines = ["# Photo evaluation", "", f"_{time.strftime('%Y-%m-%d %H:%M')} · `python scripts/eval_photos.py` · "
                 f"{len(rows)} photos through n8n workflow 04_", "",
                 "| Photo | Code | Brand | Top evidence | Quality | Notes shown | s |", "|---|---|---|---|---|---|---|"]
        for label, r in rows:
            if "error" in r:
                lines.append(f"| {label['file']} | error: {r['error']} | | | | | |")
                continue
            lines.append(f"| {label['file']} | {'✓' if r['code_ok'] else '✗'} {r['code']} | "
                         f"{'✓' if r['brand_ok'] else '✗'} {r['brand']} | {'✓' if r['manual_ok'] else '✗'} {r['top']} | "
                         f"{r['quality']} | {' / '.join(x[:60] for x in r['notes']) or '-'} | {r['seconds']} |")
        lines += ["", *[f"- **{k}:** {v:.0%}" if isinstance(v, float) else f"- **{k}:** {v}" for k, v in summary.items()], ""]
        (ROOT / "docs" / "EVAL_PHOTOS.md").write_text("\n".join(lines))
        print("\nwrote docs/EVAL_PHOTOS.md")


if __name__ == "__main__":
    main()
