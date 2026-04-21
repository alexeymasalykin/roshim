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


def test_dedup_keeps_all_for_aggregator_subdomains():
    """Whitelist matches by suffix — lugansk.pulscen.ru counts as pulscen.ru."""
    results = [
        _sr("lugansk.pulscen.ru/a", "lugansk.pulscen.ru", position=1, query_index=3),
        _sr("donetsk.pulscen.ru/b", "donetsk.pulscen.ru", position=2, query_index=3),
        _sr("abakan.pulscen.ru/c",  "abakan.pulscen.ru",  position=3, query_index=3),
    ]
    aggregators = frozenset({"pulscen.ru"})
    deduped = _dedup_by_domain(results, aggregators)
    assert len(deduped) == 3


def test_dedup_caps_aggregator_urls():
    """Noisy site: queries can flood one aggregator — cap to MAX_URLS_PER_AGGREGATOR."""
    from src import settings
    results = [_sr(f"pulscen.ru/{i}", "pulscen.ru", position=i) for i in range(20)]
    deduped = _dedup_by_domain(results, frozenset({"pulscen.ru"}))
    assert len(deduped) == settings.MAX_URLS_PER_AGGREGATOR
    kept_positions = {r.position for r in deduped}
    assert kept_positions == set(range(settings.MAX_URLS_PER_AGGREGATOR))


def test_dedup_cap_applies_across_subdomains():
    """Cap must group subdomains under root aggregator (pulscen.ru covers *.pulscen.ru)."""
    from src import settings
    results = [
        _sr("donetsk.pulscen.ru/1", "donetsk.pulscen.ru", position=1),
        _sr("donetsk.pulscen.ru/2", "donetsk.pulscen.ru", position=2),
        _sr("donetsk.pulscen.ru/3", "donetsk.pulscen.ru", position=3),
        _sr("lugansk.pulscen.ru/1", "lugansk.pulscen.ru", position=0),
        _sr("abakan.pulscen.ru/1",  "abakan.pulscen.ru",  position=4),
        _sr("almetievsk.pulscen.ru/1", "almetievsk.pulscen.ru", position=5),
        _sr("himprom.ru",            "himprom.ru",         position=0),
    ]
    deduped = _dedup_by_domain(results, frozenset({"pulscen.ru"}))
    pulscen_kept = [r for r in deduped if "pulscen.ru" in r.domain]
    himprom_kept = [r for r in deduped if r.domain == "himprom.ru"]
    assert len(pulscen_kept) == settings.MAX_URLS_PER_AGGREGATOR   # 5 total from *.pulscen.ru
    assert len(himprom_kept) == 1


def test_is_aggregator_domain_matches():
    from src.agents.search import is_aggregator_domain
    wl = frozenset({"pulscen.ru", "tiu.ru"})
    assert is_aggregator_domain("pulscen.ru", wl) is True
    assert is_aggregator_domain("lugansk.pulscen.ru", wl) is True
    assert is_aggregator_domain("xpulscen.ru", wl) is False   # не суффикс с точкой
    assert is_aggregator_domain("himprom.ru", wl) is False
