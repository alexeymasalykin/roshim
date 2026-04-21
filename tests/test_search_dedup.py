"""Unit tests for pure search dedup helpers."""
from src.agents.search import _rrf_score, _dedup_by_domain


def test_rrf_single_occurrence():
    assert _rrf_score([5]) == 1 / (60 + 5)


def test_rrf_multiple_occurrences_higher_score():
    """URL that appears multiple times across queries scores higher."""
    single = _rrf_score([10])
    multi = _rrf_score([10, 12, 15])
    assert multi > single


def test_rrf_better_position_wins():
    pos1 = _rrf_score([1])
    pos20 = _rrf_score([20])
    assert pos1 > pos20


def _sr(url, domain, position, query_index=0):
    from src.models import SearchResult
    return SearchResult(url=url, domain=domain, title="t", snippet="s",
                        position=position, query_index=query_index)


def test_dedup_picks_best_rrf_per_domain():
    results = [
        _sr("himprom.ru/a", "himprom.ru", position=1, query_index=0),
        _sr("himprom.ru/b", "himprom.ru", position=3, query_index=0),
        _sr("himprom.ru/a", "himprom.ru", position=2, query_index=1),
        _sr("lega.ru/x",    "lega.ru",    position=5, query_index=0),
    ]
    aggregators = frozenset()
    deduped = _dedup_by_domain(results, aggregators)
    urls = {r.url for r in deduped}
    assert urls == {"himprom.ru/a", "lega.ru/x"}  # /a wins by RRF (pos 1+2)


def test_dedup_keeps_all_for_aggregators():
    results = [
        _sr("pulscen.ru/a", "pulscen.ru", position=1),
        _sr("pulscen.ru/b", "pulscen.ru", position=2),
        _sr("pulscen.ru/c", "pulscen.ru", position=3),
    ]
    aggregators = frozenset({"pulscen.ru"})
    deduped = _dedup_by_domain(results, aggregators)
    assert len(deduped) == 3
