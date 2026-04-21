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
