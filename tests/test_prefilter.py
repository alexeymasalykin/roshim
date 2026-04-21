"""Regex prefilter unit tests."""
from src.agents.scraper import extract_hints


def test_phones_various_formats():
    html = """
    <a href='tel:+74951234567'>Phone</a>
    Call us: 8 (495) 123-45-67 or +7 800 555-35-35
    """
    hints = extract_hints(html)
    # at least 2 recognisable phones extracted
    assert len(hints.phones) >= 2


def test_emails():
    html = '<a href="mailto:info@himprom.ru">E</a> sales@lega.ru'
    hints = extract_hints(html)
    assert "info@himprom.ru" in hints.emails
    assert "sales@lega.ru" in hints.emails


def test_inns_10_and_12():
    html = "ИНН 2124000214 / ОГРН 1022100070116. ИП ИНН 500100732259"
    hints = extract_hints(html)
    assert "2124000214" in hints.inns
    assert "500100732259" in hints.inns


def test_empty_text():
    hints = extract_hints("")
    assert hints.phones == []
    assert hints.emails == []
    assert hints.inns == []


def test_dedup_in_hints():
    html = "info@x.ru info@x.ru info@x.ru"
    hints = extract_hints(html)
    assert hints.emails == ["info@x.ru"]
