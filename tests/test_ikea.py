"""IKEA article numbers: every way people type or photograph them."""
from homefix.ikea import display, parse_article


def test_article_number_formats():
    for text in ["002.638.50", "00263850", "002 638 50", "002-638-50", "Article no. 002.638.50 BILLY",
                 "https://www.ikea.com/de/en/p/billy-bookcase-white-00263850/"]:
        assert parse_article(text) == "00263850", text


def test_combination_s_numbers_and_display():
    assert parse_article("S299.321.81") == "s29932181"
    assert display("s29932181") == "S299.321.81"
    assert display("00263850") == "002.638.50"


def test_rejects_non_article_text():
    assert parse_article("BILLY bookcase") is None
    assert parse_article("12345") is None
    assert parse_article("0026385012") is None      # too many digits


PAGE = ('<meta property="og:title" content="BILLY bookcase, white - IKEA Germany">'
        '<script>{"goodToKnow":{"contentProps":{"goodToKnow":[{"name":"Included","text":"4 shelves included."},'
        '{"name":"Other information","text":"IKEA of Sweden AB"}]}},'
        '"materialsAndCare":{"contentProps":{"materials":[{"materials":[{"part":"Back:","material":"Fibreboard"}]}],'
        '"careInstructions":[{"texts":["Wipe clean."]}]}},'
        '"safetyAndCompliance":{"contentProps":{"safetyAndCompliance":[{"name":"Warning","text":"Anchor it."}]}},'
        '"assemblyAndDocuments":{"contentProps":{"assemblyVideos":[],"attachments":{'
        '"assembly":{"header":"Assembly instructions","attachments":[{"url":"https://www.ikea.com/de/en/assembly_instructions/b.pdf","label":"BILLY"}]},'
        '"customerDisassembly":{"header":"Disassembly instructions","attachments":[]},'
        '"manual":{"header":"Advice and care instructions","attachments":[{"url":"https://www.ikea.com/de/en/manuals/b.pdf"}]}}}},'
        '"packaging":{"packages":[{"name":"BILLY","typeName":"Bookcase","quantity":{"value":1},'
        '"measurementGroups":[{"measurements":[{"type":"weight","text":"36.85 kg"}]}]}]}}</script>')


def test_product_page_is_read_completely(monkeypatch):
    from homefix import ikea
    monkeypatch.setattr(ikea, "_get", lambda url, *a: (PAGE.encode(), url, "text/html"))
    p = ikea.fetch_product("00263850")
    assert p["title"] == "BILLY bookcase, white"
    assert [d["group"] for d in p["documents"]] == ["assembly", "manual"]
    assert p["pdfs"] == ["https://www.ikea.com/de/en/assembly_instructions/b.pdf"]
    assert p["good_to_know"] == [{"name": "Included", "text": "4 shelves included."}]   # "Other information" dropped
    assert p["materials"] == [{"part": "Back", "material": "Fibreboard"}] and p["care"] == ["Wipe clean."]
    assert p["safety"] == ["Anchor it."] and p["packages"][0]["measurements"]["weight"] == "36.85 kg"
    facts = ikea.facts_text(p)
    assert "Care: Wipe clean." in facts and "Safety: Anchor it." in facts and "36.85 kg" in facts


def test_pdf_links_and_second_hand_listings():
    import pytest
    from homefix.ikea import IkeaError, parse_ref, product_from_pdfs
    a = "https://www.ikea.com/de/en/assembly_instructions/malm-chest-of-4-drawers-white__AA-1972340-2-2.pdf"
    c = "https://www.ikea.com/de/en/manuals/malm-chest-of-4-drawers-white__AA-2180177-2-2.pdf"
    r = parse_ref(f"{a}\n{c}")
    assert r == {"key": "aa-1972340", "pdfs": [a, c], "alias": None}
    assert parse_ref(f"304.035.71 {a}")["alias"] == "30403571"            # number typed next to the link
    p = product_from_pdfs(r["pdfs"])
    assert p["title"] == "MALM chest of 4 drawers white" and p["pdfs"] == [a]
    assert [d["group"] for d in p["documents"]] == ["assembly", "manual"]
    assert parse_ref("aa-1972340") == {"key": "aa-1972340"}                  # reopening a saved product
    assert parse_ref("002.638.50") == {"key": "00263850"}
    with pytest.raises(IkeaError, match="second-hand"):
        parse_ref("https://www.ikea.com/de/de/second-hand/buy-from-ikea/#/dortmund/882174748")
