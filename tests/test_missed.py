"""Rules 2: once a miner has been asked, a round it misses counts as repeating the reference.

The luck test is off, so that each sum shows one thing. It has its own tests in test_proof.py.
"""
import pytest
from conftest import judged

from ohmward import scoring

pytestmark = pytest.mark.usefixtures("any_lead_counts")


def miners(*rounds):
    return scoring.scoreboard(list(rounds))["miners"]


def day(*rounds):
    return next(iter(scoring.scoreboard(list(rounds))["days"].values()))


@pytest.mark.parametrize("how", ["not listed", "listed but silent"])
def test_a_missed_round_counts_as_repeating_the_reference(how):
    """a is 100 closer in the round it answers, and would be ranked first on that alone. With the reference standing in for
    it in the other round its average is 50, behind b's 85. Behind b it adds 5 in the first round and spoils 40 in the second."""
    one = judged([100], hour=1, a=[100], b=[110])
    two = judged([100], hour=2, b=[120], **({} if how == "not listed" else {"a": []}))
    assert day(one, two) == {"a": 0, "b": 170}
    assert miners(one, two)["a"]["minutes_closer"] == 50


def test_both_ways_of_missing_a_round_pay_the_same():
    one = judged([100, 100], hour=1, a=[100, 120], b=[150, 90])
    two = [judged([100, 300], hour=2, b=[120, 290], **x) for x in ({}, {"a": []})]
    assert day(one, two[0]) == day(one, two[1])


def test_rounds_before_a_miner_was_first_asked_arent_held_against_it():
    m = miners(judged([100], hour=1, old=[150]), judged([100], hour=2, old=[150], new=[100]))
    assert (m["new"]["minutes_closer"], m["old"]["minutes_closer"]) == (100, 50)


def test_first_asked_yesterday_means_this_mornings_missed_round_counts():
    b = scoring.scoreboard([judged([100], day=1, a=[100]), judged([100], day=2, hour=1, b=[150]), judged([100], day=2, hour=5, a=[100], b=[150])])
    assert b["rounds"]["2-1"]["gains"] == {"a": {"C0": 0}, "b": {"C0": 50}}


def test_leaving_some_cuts_blank_still_costs_an_hour_each():
    b = scoring.scoreboard([judged([100, 100], picky=[100, None])])
    assert b["rounds"]["1-0"]["gains"]["picky"] == {"C0": 100, "C1": -60}


def test_the_order_rounds_are_read_in_doesnt_matter():
    rounds = [judged([100, 200], hour=h, a=[100 + h, 190], **({"b": [90, 200 - h]} if h % 2 else {})) for h in range(4)]
    one, two = scoring.scoreboard(rounds), scoring.scoreboard(rounds[::-1])
    assert one["days"] == two["days"] and one["miners"] == two["miners"]


def test_the_published_rounds_are_paid_without_stand_ins():
    one, two = judged([100], hour=1, rules=1, a=[100], b=[150]), judged([100], hour=2, rules=1, b=[150], a=[])
    b = scoring.scoreboard([one, two])
    assert b["rounds"]["1-2"]["gains"]["a"] == {"C0": -60}
    assert b["days"] == {"rules 1": {"a": 40, "b": 100}}


@pytest.mark.parametrize("silent", [{}, {"a": []}])
def test_a_first_round_that_never_closed_still_counts_as_being_asked(silent):
    """We weren't recording when it closed, so it pays nothing. But a had been asked, so missing the next round counts."""
    first = judged([100], hour=0, a=[100], b=[110])
    first[2]["C0"] = {"status": "open", "why": ""}
    got = scoring.scoreboard([first, judged([100], hour=1, b=[110], **silent), judged([100], hour=2, a=[100], b=[110])])
    assert got["miners"]["a"]["minutes_closer"] == 50


def test_silent_in_its_very_first_round_is_a_missed_round_not_an_hour_a_cut():
    b = scoring.scoreboard([judged([100, 100], hour=1, a=[], b=[110, 110])])
    assert b["rounds"]["1-1"]["gains"]["a"] == {"C0": 0, "C1": 0}
