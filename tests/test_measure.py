from conftest import ukpn

from ohmward.measure import misses


def test_compares_the_end_with_the_last_estimate_shown_before_it(feed):
    feed.see(0, ukpn("A", estimate=100))
    feed.see(50, ukpn("A", estimate=240))
    feed.see(90, ukpn("A", "Restored", estimate=240, restored=87))
    feed.see(0, ukpn("NONE"))
    feed.see(90, ukpn("NONE", "Restored", restored=87))
    feed.see(0, ukpn("TINY", estimate=100, customers=1))
    feed.see(90, ukpn("TINY", "Restored", estimate=100, restored=87, customers=0))
    feed.passes(0, 200)
    assert misses(feed.read()) == {"A": 87 - 240}
