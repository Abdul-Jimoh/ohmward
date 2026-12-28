"""One owner under many names, over made-up fortnights of real cuts, through the real pay code. The luck test is on."""
import functools
import random

import pytest

from ohmward import attack, scoring

share = functools.cache(attack.average)


def test_taking_turns_wins_nothing():
    for owner in ("second", "weakest"):
        for names in (5, 20):
            got = share(owner, "taking turns", names, runs=4)
            assert got[owner] < 0.01 and got["best"] > 0.5  # and the others are still paid
            assert share(owner, "taking turns", names, runs=2, rules=1)[owner] > 0.5


def test_taking_turns_wins_nothing_even_for_the_best_owner():
    assert share("best", "taking turns", 20, runs=4)["best"] < 0.01


@pytest.mark.parametrize("renew", ["losers", "daily"])
def test_taking_turns_with_fresh_names_wins_nothing(renew):
    assert share("second", "taking turns", 20, renew, runs=4)["second"] < 0.02


@pytest.mark.parametrize("trick", ["late", "soon", "random"])
@pytest.mark.parametrize("renew", ["", "losers", "daily"])
def test_these_guesses_with_no_model_win_nothing(trick, renew):
    assert share("nobody", trick, 20, renew, runs=4)["nobody"] < 0.01


def test_each_fix_is_needed(monkeypatch):
    """Without the luck test, guesses under fresh names win. Without the stand-in, names that take turns win. Without the
    half of the luck test that counts days, one stormy day makes a guess look like skill, or a late joiner look best."""
    lucky = [attack.play(seed, "nobody", "late", 20, "daily") for seed in range(3)]
    turns = [attack.play(seed, "second", "taking turns", 20) for seed in range(3)]
    with monkeypatch.context() as m:
        m.setattr(scoring, "PROOF", 0)
        m.setattr(scoring, "PROOF_BY_DAY", 0)
        assert sum(attack.shares(j)["nobody"] for j in lucky) / 3 > 0.3
        assert sum(attack.shares(j)["second"] for j in turns) / 3 < 0.01
    storm = [attack.play(seed, "nobody", "offsets", 20, "daily", stormy=1) for seed in range(3)]
    joined = [attack.play(seed, "second", "joining late", 20, "daily", stormy=1) for seed in range(3)]
    with monkeypatch.context() as m:
        m.setattr(scoring, "PROOF_BY_DAY", 0)
        assert sum(attack.shares(j)["nobody"] for j in storm) / 3 > 0.2
        assert sum(attack.shares(j)["second"] for j in joined) / 3 > 0.25
    assert sum(attack.shares(j)["nobody"] for j in storm) == sum(attack.shares(j)["second"] for j in joined) == 0
    monkeypatch.setattr(scoring, "stand_in", lambda pool, first: pool)
    assert sum(attack.shares(j)["second"] for j in turns) / 3 > 0.3
    assert sum(attack.shares(j)["nobody"] for j in lucky) / 3 < 0.01


@pytest.mark.parametrize("then", ["taking turns", "splitting"])
def test_names_that_prove_themselves_and_then_cheat_win_nothing_from_it(then):
    """A week of honest answers from the best model, nudged, under 20 names. Then a week of a trick under the same names."""
    for seed in range(2):
        honest, trick = (attack.play(seed, "best", t, 20) for t in ("nudged", then))
        judged = [a if int(a[0]["id"].split("-")[0]) < 7 else b for a, b in zip(honest, trick)]
        days = list(scoring.scoreboard(judged)["days"].values())
        mine = [sum(x for h, x in d.items() if h.startswith("best")) for d in days]
        assert sum(mine[:7]) > 0 and sum(mine[7:]) < 0.02 * sum(sum(d.values()) for d in days[7:])


def test_what_is_left_nudged_names_still_gain():
    """Not a goal but a known hole, stated in the README. If a change closes it, this fails and the README is out of date."""
    one, many = (share("second", trick, n, runs=8)["second"] for trick, n in (("one name", 1), ("nudged", 20)))
    assert one + 0.03 < many < 0.45


@pytest.mark.parametrize("renew", ["losers", "daily"])
def test_taking_turns_with_fresh_names_wins_next_to_nothing_in_a_storm_too(renew):
    assert share("best", "taking turns", 20, renew, stormy=1, runs=4)["best"] < 0.05


def test_joining_late_with_new_names_gains_little_even_in_a_storm():
    """New names every day never reach seven days. Keeping the names that are ahead and replacing the rest does a little better."""
    one, daily, losers = (share("second", trick, n, renew, stormy=1, runs=6)["second"] for trick, n, renew in
                          (("one name", 1, ""), ("joining late", 20, "daily"), ("joining late", 20, "losers")))
    assert daily == 0 and losers < one + 0.12


def test_what_is_left_a_fixed_shift_can_win_by_luck_while_miners_are_weak():
    """A known hole, stated in the README: names that each move the reference by their own fixed amount. Over some fortnights
    one of them is ahead day after day. Against miners with real skill it wins nothing."""
    runs = [attack.shares(attack.play(seed, "nobody", "offsets", 20))["nobody"] for seed in range(12)]
    assert 0 < sum(runs) / 12 < 0.5
    for seed in range(3):
        skilled, guesses = attack.play(seed, "second", "one name", 1), attack.play(seed, "nobody", "offsets", 20)
        both = [({**r, "miners": sorted({*r["miners"], *g["miners"]} - {"example"})}, {**a, **b}, o)
                for (r, a, o), (g, b, _) in zip(skilled, guesses)]
        assert attack.shares(both)["nobody"] < 0.05


def test_what_is_left_one_constant_can_beat_a_weak_miner():
    """A known hole, stated in the README. The luck test asks how steady a lead is, not how big, so a name with no model but
    a small steady correction passes where our example miner doesn't. Against miners with real skill it wins nothing."""
    assert share("nobody", "one constant", 1, runs=6)["nobody"] > 0.4
    skilled, constant = attack.play(1, "second", "one name", 1), attack.play(1, "nobody", "one constant", 1)
    both = [({**r, "miners": sorted({*r["miners"], *g["miners"]} - {"example"})}, {**a, **b}, o)
            for (r, a, o), (g, b, _) in zip(skilled, constant)]
    assert attack.shares(both)["nobody"] < 0.05


def test_a_weak_owner_wins_little_with_many_names():
    for trick in ("nudged", "3 minutes apart"):
        for names in (5, 20):
            assert share("weakest", trick, names, runs=4)["weakest"] < 0.2


def test_names_that_take_turns_give_the_answers_one_name_would():
    one, many = (attack.play(1, "weakest", trick, n, days=2) for trick, n in (("one name", 1), ("taking turns", 5)))
    seen = set()
    for (_, alone, _), (round_, answers, _) in zip(one, many):
        mine, = (h for h in round_["miners"] if h.startswith("weakest"))
        assert answers[mine].keys() == alone["weakest 0.0"].keys()
        seen.add(mine)
    assert len(seen) == 5


def test_a_strong_newcomer_waits_a_week_and_a_weak_one_much_longer():
    typical = {m: sorted(attack.days_until_paid(m, seed) or 99 for seed in range(30))[15] for m in (0.35, 0.25, 0.10)}
    assert typical[0.35] == typical[0.25] == 7 and typical[0.10] > 10


@pytest.mark.parametrize("lasts", [1, 3])
def test_all_the_cuts_of_one_storm_come_from_one_stretch_of_the_recording(lasts):
    stretches = {}  # the five-hour stretches a cut with these times could have come from
    for asks in attack.real_cuts():
        for ask in asks:
            stretches.setdefault(tuple(ask[1:]), set()).add(asks[0][0] // attack.STRETCH)
    storms = {}
    for day, _, _, cuts in attack.fortnight(random.Random(2), lasts, days=12):
        storms.setdefault(day // lasts, []).extend(stretches[tuple(c[1:])] for c in cuts)
    shared = [set.intersection(*x) for x in storms.values()]
    assert all(shared) and len(set(map(frozenset, shared))) > 1


def test_a_made_up_day_uses_real_cuts():
    real = {tuple(ask[1:]) for asks in attack.real_cuts() for ask in asks}
    days = attack.fortnight(random.Random(1), days=3)
    assert {tuple(cut[1:]) for *_, cuts in days for cut in cuts} <= real
    assert len({lock.date() for _, _, lock, _ in days}) == 3
