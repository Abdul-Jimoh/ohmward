"""Pay under rules 3, in small cases that can be checked by hand."""
import pytest

from ohmward import pay
from ohmward.lasting import cost


def days(n, *asks, cuts=2):
    """n days that each ask the same things about `cuts` new cuts. asks: (reference, lasted, {miner: percent})."""
    return {f"2027-01-{d + 1:02}": [(f"{d}-{c}", *a) for c in range(cuts) for a in asks] for d in range(n)}


def test_repeating_the_reference_and_saying_nothing_both_earn_nothing_and_cost_nothing():
    got = pay.board(days(10, (40, True, {"good": 70, "repeats": 40}), (40, False, {"good": 20})))
    assert got["good"]["share"] == 1 and got["repeats"]["share"] == 0
    assert got["repeats"]["closer"] == 0 == got["repeats"]["times_chance"]


@pytest.mark.parametrize("n, share", [(6, 0), (7, 1)])
def test_six_days_are_never_enough_and_seven_equal_ones_are(n, share):
    assert pay.board(days(n, (40, True, {"good": 70})))["good"]["share"] == share


@pytest.mark.parametrize("cuts, share", [(8, 0), (9, 1)])
def test_eight_cuts_are_never_enough(cuts, share):
    ask = lambda d, c: (f"cut {c}", 40, True, {"good": 70})
    spread = {f"2027-01-{d + 1:02}": [ask(d, c) for c in range(cuts) if c % 8 == d] for d in range(8)}
    assert pay.board(spread)["good"]["share"] == share


def test_the_same_cuts_again_arent_more_proof():
    again = {f"2027-01-{d + 1:02}": [(f"cut {c}", 40, True, {"good": 70}) for c in range(8)] for d in range(20)}
    assert pay.board(again)["good"]["share"] == 0


def test_second_place_is_paid_for_what_it_takes_off_the_average_above_it():
    got = pay.board(days(8, (40, True, {"first": 80, "second": 70, "third": 90 })))
    # ranked third (90), first (80), second (70): each joins the average of those before it
    assert got["third"]["share"] == 1 and got["first"]["share"] == got["second"]["share"] == 0
    mixed = days(8, (40, True, {"a": 90, "b": 60}), (60, False, {"a": 50, "b": 20}), (60, False, {"a": 60, "b": 40}))
    got = pay.board(mixed)
    a = lambda p, y, ref: cost(ref, y) - cost(p, y)
    alone = {"a": a(90, True, 40) + a(50, False, 60), "b": a(60, True, 40) + a(20, False, 60) + a(40, False, 60)}
    first, second = sorted(alone, key=alone.get, reverse=True)
    extra = sum(cost(x, y) - cost(pay.middle([x, z]), y) for x, z, y in ((60, 90, True), (20, 50, False), (40, 60, False))) if first == "b" else None
    assert first == "b" and extra <= 0 and got["b"]["share"] == 1


def test_miners_who_give_the_same_answers_share_one_payment():
    got = pay.board(days(8, (40, True, {"x": 70, "copy": 71, "other": 55}), (50, False, {"x": 20, "copy": 21, "other": 45})))
    assert got["x"]["share"] == got["copy"]["share"] == 0.5 and got["x"]["same_as"] == ["copy"] and got["other"]["same_as"] == []


def test_a_name_that_answered_once_cant_tie_two_miners_together():
    asks = days(8, (40, True, {"a": 70, "b": 55}), (50, False, {"a": 20, "b": 45}))
    asks["2027-01-01"].append(("x", 50, True, {"a": 60, "b": 60, "once": 60}))
    got = pay.board(asks)
    assert not got["a"]["same_as"] and not got["b"]["same_as"]


def test_what_nobody_earned_goes_to_nobody():
    assert sum(m["share"] for m in pay.board(days(3, (40, True, {"good": 70, "bad": 10}))).values()) == 0
    part = pay.board(days(5, (40, True, {"good": 70})), pay.growing(0.5, 1))
    assert 0 < part["good"]["share"] < 1


def test_once_a_miner_passes_its_earlier_days_are_paid_too():
    late = {d: [(c, r, y, {**s, "late": 95} if d >= "2027-01-08" else s) for c, r, y, s in v] for d, v in days(14, (40, True, {"good": 70})).items()}
    got = pay.board(late)
    assert got["late"]["share"] > got["good"]["share"] > 0


def test_everything_is_in_whole_numbers():
    assert pay.middle([40, 41]) == 41 and pay.middle([40, 40, 41]) == 40
