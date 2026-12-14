"""Photo robustness: EXIF rotation, quality check, misread-code correction, photo notes."""
import base64
import io

import pytest

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

from homefix.rag.query import analyze, correct_code  # noqa: E402

WASHER = ["0H", "A11", "C1", "E10", "E12", "E21", "E30", "MF200", "V1"]


def _display(blur=0.0, dim=1.0, size=(1000, 700)):
    im = Image.new("RGB", size, (200, 200, 195))
    d = ImageDraw.Draw(im)
    d.rectangle((150, 200, 850, 520), fill=(25, 25, 28))
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 200)
    except OSError:
        font = ImageFont.load_default()
    d.text((300, 250), "E30", font=font, fill=(90, 220, 255))
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    if dim != 1.0:
        im = im.point(lambda v: int(v * dim))
    return im


def test_correct_code_snaps_misreads_to_known_codes():
    assert correct_code("E3O", WASHER) == "E30"          # letter O for zero
    assert correct_code("F21", WASHER) == "E21"          # E/F
    assert correct_code("EZ1", WASHER) == "E21"          # Z/2
    assert correct_code("E:21-30", WASHER) == "E21"      # printed range
    assert correct_code("E30", WASHER) == "E30"


def test_correct_code_does_not_guess():
    assert correct_code("H2O", WASHER) is None           # nothing close: no code beats a wrong one
    assert correct_code("E99", WASHER) == "E99"          # well-formed but unknown: kept, coverage warns
    assert correct_code("E1O", ["E10", "E1O0"]) == "E10"
    assert correct_code("E3I", ["E31", "E3T"]) == "E31"  # T is not a confusion of I
    assert correct_code("EO", ["E0", "EO"]) == "EO"      # exact match wins


def test_analyze_uses_corrected_photo_code_and_remembers_the_read():
    q = analyze("what does this mean", "washer", {"error_code": "E3O"}, known_codes={"washer": WASHER})
    assert q.error_codes == ["E30"] and q.photo_read == "E3O"
    assert "read as E3O" in q.origin["error_code"]
    q = analyze("E10 again", "washer", {"error_code": "E30"}, known_codes={"washer": WASHER})
    assert q.error_codes == ["E10", "E30"] and q.photo_read is None
    q = analyze("hm", "washer", {"error": "rate limit"}, known_codes={"washer": WASHER})
    assert q.error_codes == []


def test_exif_rotation_is_applied():
    from homefix.vision import decode_image
    im = Image.new("RGB", (400, 200), "white")
    exif = im.getexif()
    exif[0x0112] = 6                                     # "rotate 90° CW to view": how phones save portrait shots
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=exif.tobytes())
    assert decode_image(base64.b64encode(buf.getvalue()).decode()).size == (200, 400)


def test_photo_quality_flags_blur_dark_small_but_not_a_lit_display():
    pytest.importorskip("numpy")
    from homefix.vision import photo_quality
    assert photo_quality(_display())["issues"] == []
    assert "blurry" in photo_quality(_display(blur=5))["issues"]
    assert "dark" in photo_quality(_display(dim=0.25))["issues"]
    assert "small" in photo_quality(_display(size=(1000, 700)).resize((280, 196)))["issues"]
    lit = Image.new("RGB", (900, 600), (10, 10, 12))     # dark room, bright digits: readable
    ImageDraw.Draw(lit).rectangle((300, 200, 600, 400), fill=(90, 220, 255))
    assert "dark" not in photo_quality(lit)["issues"]


def test_vision_jpeg_is_small():
    from homefix.vision import vision_jpeg_b64
    out = Image.open(io.BytesIO(base64.b64decode(vision_jpeg_b64(_display(size=(3000, 2000))))))
    assert max(out.size) == 768


def test_photo_notes_explain_failures():
    pytest.importorskip("fastapi")
    from homefix.api import photo_notes
    busy = photo_notes({"input": {"photo": {"error": "Rate limit reached ... (ITPM)"}}, "query": {}})
    assert busy and "per-minute limit" in busy[0]["text"]
    fixed = photo_notes({"input": {"photo": {"error_code": "E3O"}, "photo_quality": {"issues": []}},
                         "query": {"error_codes": ["E30"], "photo_read": "E3O",
                                   "origin": {"error_code": "photo (read as E3O)"}}})
    assert fixed[0]["level"] == "info" and "E30" in fixed[0]["text"]
    blurry = photo_notes({"input": {"photo": {"description": "a display"},
                                    "photo_quality": {"issues": ["blurry"], "advice": ["The photo looks blurry."]}},
                          "query": {"error_codes": []}})
    assert blurry[0]["level"] == "warn"
    assert photo_notes({"input": {}, "query": {}}) == []
