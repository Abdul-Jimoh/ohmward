"""Rules 2: each day, a miner is paid for what it adds to the average of those ranked above it.

The rounds here are too small for anyone to pass the luck test, so it is off. It has its own tests in test_proof.py.
"""
import pytest
from conftest import judged

from ohmward import scoring

pytestmark = pytest.mark.usefixtures("any_lead_counts")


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


def test_a_name_asked_once_cant_tie_two_miners_together():
    """best and second are 30 minutes apart in five rounds and agree in the sixth, where a new name says the same."""
    rounds = [judged([100] * 4, hour=h, best=[100] * 4, second=[130] * 4) for h in range(5)]
    last = lambda **new: judged([480], hour=5, best=[480], second=[480], **new)
    for r in (last(), last(new=[480])):
        m = scoring.scoreboard([*rounds, r])["miners"]
        assert m["best"]["same_as"] == m["second"]["same_as"] == []
        assert m["best"]["share"] > 0.8 and m["second"]["share"] == 0


def test_a_difference_of_two_minutes_from_the_reference_says_nothing():
    m = scoring.scoreboard([judged([100, 300], a=[201, 300], b=[199, 300])])["miners"]
    assert m["a"]["same_as"] == ["b"]
    m = scoring.scoreboard([judged([100, 300, 300], a=[202, 200, 250], b=[200, 202, 290])])["miners"]
    assert m["a"]["same_as"] == []  # they differ on the one cut where either says something


def test_the_ranking_adds_up_the_same_on_every_python():
    """0.1 ten times is 1 only when added exactly, and Python's own sum() changed in 3.12."""
    assert scoring._average({"a": [0.1] * 10}) == {"a": 0.1}
