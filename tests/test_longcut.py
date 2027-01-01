"""The example miner for "will it last?"."""
from conftest import at, ukpn

from ohmward import longcut


def test_the_miner_needs_only_the_list():
    info = {"started": at(0).isoformat(), "estimate": at(150).isoformat(), "cause": "24", "reference": {"3": 40, "4": 30, "6": 20}}
    safe, fuse = longcut.answer(info, at(30)), longcut.answer({**info, "cause": "124"}, at(30))
    assert set(safe) == {"3", "4", "6"} and all(isinstance(p, int) and 1 <= p <= 99 for p in safe.values())
    assert safe["6"] < fuse["6"]  # switched off for safety: usually back sooner than after a blown fuse
    assert longcut.answer({**info, "estimate": None, "cause": ""}, at(30))


def test_causes_are_read_as_they_stood(feed):
    row = lambda cause: {**ukpn("A", estimate=200), "incidentcategory": cause}
    feed.see(0, row("104"))
    feed.see(50, row("47"))
    feed.passes(0, 90)
    whole = feed.read()
    assert [whole.cuts["A"].cause(at(m)) for m in (-1, 10, 60)] == ["", "104", "47"]
    assert whole.as_of(at(30)).cuts["A"].causes == feed.read(until=30).cuts["A"].causes == [(at(0), "104")]


def test_every_known_cause_belongs_to_one_group():
    assert sum(map(len, longcut.CAUSES.values())) == len(longcut.GROUP)
