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
