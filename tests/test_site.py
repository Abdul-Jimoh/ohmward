import datetime as dt
import json

import pytest

from ohmward import lasting, round3, site
from ohmward.rounds import iso
from ohmward.timeline import OPEN, RESTORED, UTC, Cut, Recording, Version

T = dt.datetime(2027, 1, 1, 12, tzinfo=UTC)
at = lambda minutes, start=T: start + dt.timedelta(minutes=minutes)


def a_recording(started=T, lasted=270, watched=400):
    r = Recording.__new__(Recording)
    r.passes = {"npg": [at(k, started) for k in range(0, watched, 3)], "ukpn": [], "nged": []}
    off = Version(at(3, started), OPEN, at(300, started), customers=10, confirmed=10)
    back = Version(at(lasted + 3, started), RESTORED, at(300, started), at(lasted, started), customers=10, confirmed=10)
    r.cuts = {"A": Cut("A", "npg", started, versions=[off, back] if watched > lasted else [off])}
    return r


def a_round(started=T, said={"4": 83, "6": 36}):
    opened = at(200, started)
    round_ = {"id": "X", "locks_at": iso(opened), "cuts": {"A": {"reference": {"4": 93, "6": 51}, "estimate": iso(at(300, started))}}}
    return round_, {"miner": {"text": round3.payload(round_, "miner", {"A": said})}}


def test_it_tells_one_settled_cut_with_the_real_score():
    x = site.replay("A", "NE66, Alnwick", [a_round()], a_recording())
    s, = x["steps"]
    assert x["ended"] == iso(at(270)) and s["answers"] == {"miner": {"4": 83, "6": 36}}
    assert s["scores"]["miner"] == {"4": lasting.cost(93, True) - lasting.cost(83, True), "6": lasting.cost(51, False) - lasting.cost(36, False)}
    assert s["scores"]["miner"]["4"] < 0 < s["scores"]["miner"]["6"]  # on the right side both times, and worse than the company once
    json.dumps(x)


def test_a_cut_kept_for_the_next_test_is_refused():
    late = dt.datetime(2027, 1, 2, tzinfo=UTC)
    with pytest.raises(SystemExit, match="next test"):
        site.replay("A", "NE66, Alnwick", [a_round(late)], a_recording(late))


def test_a_cut_that_hasnt_settled_is_refused():
    with pytest.raises(SystemExit, match="settled"):
        site.replay("A", "NE66, Alnwick", [a_round()], a_recording(watched=300))


@pytest.mark.parametrize("place", ["ZZ9 9ZZ, Alnwick", "12 High Street, Alnwick", "Alnwick", "NE66, Alnwick ZZ9 9ZZ", "NE66, ZZ9 9ZZ", "NE66, High Street 12", "NE66, High Street", "NE66, HIGH STREET", "NE66, High St",
                                   "NE66, Station Rd", "NE66, The Crescent", "NE66, Rose Cottage"])
def test_nothing_closer_than_a_district(place):
    with pytest.raises(SystemExit, match="district"):
        site.replay("A", place, [a_round()], a_recording())


@pytest.mark.parametrize("town", ["Newcastle upon Tyne", "Stockton-on-Tees", "St John's Chapel", "Princes Risborough"])
def test_real_towns_are_accepted(town):
    assert site.replay("A", f"NE66, {town}", [a_round()], a_recording())["place"].endswith(town)
