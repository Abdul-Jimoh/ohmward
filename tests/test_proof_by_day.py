"""Rules 2: a lead has to hold over days as well as over cuts, because one storm's cuts all go the same way."""
import datetime as dt

import pytest
from conftest import judged, separate

from ohmward import scoring


def week(leads, name="m", cuts=20):
    """One round a day about new cuts, with this lead in minutes on each of them."""
    return [separate(judged([100] * cuts, day=d, **{name: [200 - lead] * cuts}), d) for d, lead in enumerate(leads, 1)]


def miners(rounds):
    return scoring.scoreboard(rounds)["miners"]


def test_six_days_are_never_enough_and_seven_equal_ones_are():
    six, seven = miners(week([50] * 6))["m"], miners(week([50] * 7))["m"]
    assert six["times_chance"] > scoring.PROOF and six["share"] == 0
    assert (six["times_chance_by_day"], seven["times_chance_by_day"], seven["share"]) == (2.45, 2.65, 1.0)


def test_one_huge_day_isnt_proof():
    """Ahead every day and on every cut, but nearly all of it came in one storm."""
    m = miners(week([100] + [5] * 12))["m"]
    assert m["times_chance"] > scoring.PROOF and m["share"] == 0


def test_days_lost_count_against_the_days_won():
    """9 won and 3 lost is 6 against a chance of 3.46; 11 and 1 is 10 against 3.46."""
    assert miners(week([50] * 9 + [-50] * 3))["m"]["share"] == 0
    assert miners(week([50] * 11 + [-50]))["m"]["share"] == 1.0


def test_days_alone_arent_proof_either():
    """Seven good days with one cut each: too few cuts."""
    m = miners(week([50] * 7, cuts=1))["m"]
    assert m["times_chance_by_day"] > scoring.PROOF_BY_DAY and m["share"] == 0


def test_once_the_lead_holds_the_earlier_days_are_paid_too():
    days = scoring.scoreboard(week([50] * 7))["days"]
    assert len(days) == 7 and all(d == {"m": 1000} for d in days.values())


def test_a_cut_that_lasts_for_days_counts_on_the_first_of_them_only():
    """The same 20 cuts asked about on eight days are one day's luck."""
    same = [judged([100] * 20, day=d, m=[150] * 20) for d in range(1, 9)]
    m = miners(same)["m"]
    assert m["times_chance_by_day"] == 1.0 and m["share"] == 0


@pytest.mark.parametrize("before", [[200], None], ids=["repeating the reference", "silent"])
def test_one_good_round_isnt_seven_days(before):
    """Three long cuts start on each of seven days and are all still off on the last. A name that does nothing until then
    and answers that one round well has had one good day, not seven."""
    rounds = []
    for d in range(1, 8):
        ids = [f"{start}-{n}" for start in range(1, d + 1) for n in range(3)]
        says = [480] * len(ids) if d == 7 else before and before * len(ids)
        r, a, o = judged([480] * len(ids), day=d, late=says or [None] * len(ids))
        named = lambda by_cut: dict(zip(ids, by_cut.values()))
        rounds.append(({**r, "cuts": named(r["cuts"])}, {h: named(x) for h, x in a.items()}, named(o)))
    m = miners(rounds)["late"]
    assert m["times_chance"] > scoring.PROOF and m["times_chance_by_day"] == 1.0 and m["share"] == 0


@pytest.mark.parametrize("newcomer", [False, True])
def test_the_same_cuts_a_few_at_a_time_arent_new_luck_every_day(newcomer):
    """21 cuts that stay off for two weeks. A name wins on three of them a day for a week and repeats the reference on the
    rest. It was first asked about them all on one day: either it repeated the reference that day, or it had just come and
    others had been asked about three of them on each day of the week before."""
    ids = [f"C{n}" for n in range(21)]
    rounds = []
    for d in range(1, 15):
        asked = ids if d > 7 or not newcomer else ids[:3 * d]
        says = [480 if d > 7 and n // 3 == d - 8 else 200 for n in range(len(asked))]
        here = {"other": [200] * len(asked), **({"few": says} if d > 7 or not newcomer else {})}
        rounds.append(judged([480] * len(asked), day=d, **here))
    m = miners(rounds)["few"]
    assert m["times_chance"] > scoring.PROOF and m["times_chance_by_day"] == 1.0 and m["share"] == 0


def test_a_newcomer_cant_collect_days_from_before_it_came():
    """Cuts others were first asked about on seven different days, and all still off on the eighth, when the newcomer joins."""
    old = week([50] * 7, name="old")
    r, answers, outcome = judged([100] * 20, day=8, old=[150] * 20, new=[100] * 20)
    ids = [f"{1 + i % 7}-C{i}" for i in range(20)]
    named = lambda by_cut: dict(zip(ids, by_cut.values()))
    last = {**r, "cuts": named(r["cuts"])}, {h: named(a) for h, a in answers.items()}, named(outcome)
    m = miners([*old, last])
    assert m["new"]["times_chance"] > scoring.PROOF and m["new"]["times_chance_by_day"] == 1.0
    assert m["new"]["share"] == 0 and m["old"]["share"] == 1.0


def test_a_day_runs_from_midnight_to_midnight_in_utc():
    """Seven rounds an hour apart around midnight are two days, whatever the clock where the validator is says."""
    late = [separate(judged([100] * 20, day=1, hour=h, m=[150] * 20), f"a{h}") for h in (20, 21, 22, 23)]
    early = [separate(judged([100] * 20, day=2, hour=h, m=[150] * 20), f"b{h}") for h in (0, 1, 2, 3)]
    assert miners([*late, *early])["m"]["times_chance_by_day"] == 1.41
    shifted = []
    for r, a, o in [*late, *early]:
        lock = dt.datetime.fromisoformat(r["locks_at"]).astimezone(dt.timezone(dt.timedelta(hours=5)))
        shifted.append(({**r, "locks_at": lock.isoformat()}, a, o))
    assert miners(shifted)["m"]["times_chance_by_day"] == 1.41


def test_days_spent_repeating_the_reference_neither_help_nor_hurt():
    assert miners(week([50] * 6 + [0] * 5))["m"]["share"] == 0
    assert miners(week([50] * 7 + [0] * 5))["m"]["share"] == 1.0


@pytest.mark.parametrize("seventh, paid", [(6, 0), (7, 1.0)])
def test_just_under_isnt_enough(seventh, paid):
    """Six days of 50 and then one of 6 is 2.496 times what chance gives. With 7 it is 2.503."""
    assert miners(week([50] * 6 + [seventh]))["m"]["share"] == paid


def test_the_published_rounds_dont_use_days():
    m = miners([judged([100], rules=1, a=[100])])["a"]
    assert (m["share"], m["times_chance_by_day"]) == (1.0, None)


def test_the_order_rounds_are_given_in_makes_no_difference():
    rounds = week([50, 30, 80, 20, 60, 40, 70, 10, 50])
    assert scoring.scoreboard(rounds) == scoring.scoreboard(rounds[::-1])
