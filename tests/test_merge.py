"""Unit tests for pure merge functions."""
import pytest

from src.merge import normalize_name


@pytest.mark.parametrize("raw,expected", [
    ('ПАО "Химпром"', "химпром"),
    ('ООО «Химпром»', "химпром"),
    ('АО Химпром', "химпром"),
    ('Химпром', "химпром"),
    ('Общество с ограниченной ответственностью "Лега"', "лега"),
    ('ООО "Русский Торговый Холдинг"', "русский торговый холдинг"),
    ('ООО Пчёлка', "пчелка"),  # ё→е normalization check
    ('Lega LLC', "lega"),
])
def test_normalize_name(raw: str, expected: str):
    assert normalize_name(raw) == expected


def test_normalize_name_empty():
    assert normalize_name("") == ""
    assert normalize_name("   ") == ""


from src.merge import merge_by_identity
from src.models import CompanyExtraction, CompanyType


def E(source_url, name_raw, inn=None, company_type=CompanyType.UNKNOWN,
      confidence=0.0, reasoning="", phones=None, emails=None,
      city=None, address=None):
    return CompanyExtraction(
        source_url=source_url, name_raw=name_raw, inn=inn,
        company_type=company_type, sells_target_product=True,
        confidence=confidence, reasoning=reasoning,
        phones=phones or [], emails=emails or [],
        city=city, address=address,
    )


def test_merge_by_inn_priority():
    """ИНН overrides name mismatch."""
    extractions = [
        E(source_url="https://a.ru/1", name_raw="ПАО Химпром", inn="2124000214",
          confidence=0.8, phones=["+7 800 111"], reasoning="mfg"),
        E(source_url="https://b.ru/2", name_raw="Химпром НЧ", inn="2124000214",
          confidence=0.9, phones=["+7 800 222"], reasoning="distributor"),
    ]
    merged = merge_by_identity(extractions)
    assert len(merged) == 1
    assert merged[0].inn == "2124000214"
    assert set(merged[0].phones) == {"+7 800 111", "+7 800 222"}
    assert merged[0].confidence == 0.9
    assert merged[0].reasoning == "distributor"  # from max-confidence record


def test_merge_by_normalized_name_when_no_inn():
    extractions = [
        E(source_url="https://a.ru", name_raw='ООО "Лега"', confidence=0.6,
          emails=["a@lega.ru"], reasoning="r1"),
        E(source_url="https://b.ru", name_raw="Лега", confidence=0.7,
          emails=["b@lega.ru"], reasoning="r2"),
    ]
    merged = merge_by_identity(extractions)
    assert len(merged) == 1
    assert set(merged[0].emails) == {"a@lega.ru", "b@lega.ru"}
    assert merged[0].confidence == 0.7


def test_merge_preserves_distinct_companies():
    extractions = [
        E(source_url="https://a.ru", name_raw="Химпром", confidence=0.8, reasoning="r1"),
        E(source_url="https://b.ru", name_raw="Лега", confidence=0.6, reasoning="r2"),
    ]
    merged = merge_by_identity(extractions)
    assert len(merged) == 2


def test_merge_sorts_by_confidence_desc():
    extractions = [
        E(source_url="https://a.ru", name_raw="Low", confidence=0.3, reasoning="r1"),
        E(source_url="https://b.ru", name_raw="High", confidence=0.9, reasoning="r2"),
        E(source_url="https://c.ru", name_raw="Mid", confidence=0.6, reasoning="r3"),
    ]
    merged = merge_by_identity(extractions)
    assert [m.confidence for m in merged] == [0.9, 0.6, 0.3]
