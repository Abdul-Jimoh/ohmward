"""Rules 2: each day, a miner is paid for what it adds to the average of those ranked above it."""
import datetime as dt

import pytest

from ohmward import attack, scoring
from ohmward.timeline import UTC


def judged(ends, day=1, hour=0, reference=200, rules=2, **said):
    """One closed round. ends: when each cut ended, in minutes after the lock. said: each miner's answers, in order."""
    lock = dt.datetime(2027, 1, day, hour, tzinfo=UTC)
    at = lambda m: lock + dt.timedelta(minutes=m)
    cuts = [f"C{i}" for i in range(len(ends))]
    round_ = {"id": f"{day}-{hour}", "locks_at": at(0).isoformat(), "horizon_at": at(480).isoformat(), "rules": rules,
              "miners": sorted(said), "cuts": {c: {"reference": at(reference).isoformat()} for c in cuts}}
    answers = {h: {c: at(m) for c, m in zip(cuts, x) if m is not None} for h, x in said.items()}
    return round_, answers, {c: {"status": "ended", "ended": at(m).isoformat()} for c, m in zip(cuts, ends)}


def added(*rounds):
    """{miner: minutes added}, over all the days."""
    days = scoring.scoreboard(list(rounds))["days"].values()
    return {h: sum(d.get(h, 0) for d in days) for h in set().union(*days)}


def test_second_place_is_paid_for_what_it_takes_off_the_average_above_it():
    """The end is 100. First says 120: 80 minutes better than the reference. With second's 60 the average is 90."""
    assert added(judged([100], first=[120], second=[60])) == {"first": 80, "second": 10}


def test_a_miner_that_makes_the_average_worse_earns_nothing_and_isnt_counted_in_it():
    got = added(judged([100], first=[120], worse=[150], third=[40]))
    assert got == {"first": 80, "worse": 0, "third": 0}  # 120 and 40 average 80, no nearer than 120
    assert added(judged([100], first=[120], worse=[149], third=[50])) == {"first": 80, "worse": 0, "third": 5}


def test_the_same_answer_under_two_names_is_ranked_once_and_split():
    assert added(judged([100, 300], a=[120, 300], b=[121, 300], c=[60, 300])) == {"a": 90, "b": 90, "c": 10}


def test_repeating_the_reference_earns_nothing_even_where_it_would_steady_the_average():
    assert added(judged([100], reference=130, first=[80], echo=[130])) == {"first": 10, "echo": 0}


def test_a_better_newcomer_is_paid_from_its_first_round():
    old = judged([100, 100], hour=1, steady=[130, 130])
    new = judged([100, 100], hour=2, steady=[130, 130], newcomer=[105, 105])
    # It ranks first on the one round it was asked in. There, steady's answer pulls the average 12.5 minutes away, twice.
    assert added(old, new) == {"steady": 140 - 25, "newcomer": 190}


def test_each_day_is_ranked_by_itself():
    one = judged([100], day=1, a=[110], b=[150])
    two = judged([100], day=2, a=[150], b=[110])
    assert added(one, two) == {"a": 90, "b": 90}


def test_a_guess_that_is_only_sometimes_lucky_isnt_paid_for_its_lucky_day():
    unlucky = judged([100, 100], day=1, late=[480, 480], honest=[150, 150])
    lucky = judged([480], day=2, late=[480], honest=[250])
    got = added(unlucky, lucky)
    assert got["late"] == 0 and got["honest"] == 150


def test_a_miner_has_to_beat_the_reference_that_day_too():
    """Good on the first day, worse than the reference on the second, where it would have steadied the average."""
    one = judged([100], day=1, up_and_down=[100], first=[200])
    two = judged([100], day=2, reference=130, up_and_down=[131], first=[80])
    assert added(one, two) == {"up_and_down": 100, "first": 10}


def test_rounds_under_the_old_rules_dont_count_towards_the_new_ones():
    old = judged([100, 100, 100], day=1, rules=1, late=[480] * 3)
    assert added(old, judged([480], day=2, late=[480]))["late"] == 280


def test_copies_asked_in_different_rounds_are_one_miner():
    """b joined for the last two rounds and is slightly closer, so it speaks for the pair there: 131 each. In the first
    round a does: 130. The pair is paid for each round once."""
    first = judged([100, 250], hour=0, a=[110, 240])
    later = [judged([100, 250], hour=h, a=[110, 240], b=[110, 241]) for h in (1, 2)]
    assert added(first, *later) == {"a": 196, "b": 196}


def test_a_blank_costs_an_hour():
    assert added(judged([100, 100], all=[100, 100], some=[100, None])) == {"all": 200, "some": 0}
    assert added(judged([100, 100], some=[100, None]))["some"] == 40


def test_published_rounds_keep_paying_each_miner_for_its_own_minutes():
    r = judged([100], rules=1, first=[120], second=[60])
    del r[0]["rules"]
    assert scoring.scoreboard([r])["days"] == {"rules 1": {"first": 80, "second": 60}}


def test_rounds_under_both_rules_add_up_in_minutes():
    m = scoring.scoreboard([judged([100, 100], rules=1, a=[150, 150], b=[200, 200]), judged([100], day=2, a=[200], b=[100])])["miners"]
    assert (m["a"]["share"], m["b"]["share"]) == (0.5, 0.5)


@pytest.mark.parametrize("trick", ["3 minutes apart", "nudged at random"])
@pytest.mark.parametrize("names", [5, 20])
def test_a_weak_owner_wins_little_with_many_names(trick, names):
    old, new, _ = attack.average("weakest", trick, names, runs=10)
    assert old["weakest"] > 0.5 and new["weakest"] < 0.2


@pytest.mark.parametrize("names", [5, 20])
def test_random_guesses_under_many_names_win_nothing(names):
    assert attack.average("weakest", "random guesses", names, runs=10)[1]["weakest"] < 0.01


def test_what_is_left_the_best_owner_still_gains_from_extra_names():
    """Not a goal but a known hole, stated in the README. If a change closes it, this fails and the README is out of date."""
    share = {n: attack.average("best", "nudged at random" if n > 1 else "one name", n, runs=24)[1] for n in (1, 5, 20)}
    assert share[1]["best"] < share[5]["best"] < share[20]["best"]
    assert share[1]["second"] > share[20]["second"] > 0


def test_names_that_take_turns_give_the_answers_one_name_would():
    one, many = (attack.miners(1, "weakest", trick, n) for trick, n in (("one name", 1), ("taking turns", 5)))
    for i, ((_, alone, _), (round_, answers, _)) in enumerate(zip(one, many)):
        assert [h for h in round_["miners"] if h.startswith("weakest")] == [f"weakest {i % 5}"]
        assert answers[f"weakest {i % 5}"] == alone["weakest 0"]


def test_what_is_left_names_that_take_turns_still_gain():
    """A known hole: a name is measured only on the rounds it was asked in."""
    one, many = (attack.average("weakest", trick, n, runs=16)[1] for trick, n in (("one name", 1), ("taking turns", 20)))
    assert one["weakest"] < 0.1 < 0.2 < many["weakest"]


def test_what_is_left_no_model_wins_by_luck_against_weak_miners():
    """A known hole while no miner clearly beats the reference."""
    share = {n: sum(attack.run_no_model((seed, "always-late", n))[1] for seed in range(4)) / 4 for n in (1, 20)}
    assert share[1] == 0 and share[20] > 0.5
