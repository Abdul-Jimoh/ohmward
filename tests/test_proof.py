"""Rules 2: nobody is paid until their lead is bigger than luck."""
import pytest
from conftest import judged

from ohmward import scoring


def miners(*rounds):
    return scoring.scoreboard(list(rounds))["miners"]


def separate(round_, name):
    """The same round about different cuts, named after it."""
    r, answers, outcome = round_
    new = lambda by_cut: {f"{name}-{c}": x for c, x in by_cut.items()}
    return {**r, "cuts": new(r["cuts"])}, {h: new(a) for h, a in answers.items()}, new(outcome)


def test_eight_cuts_are_never_enough_and_nine_equal_leads_are():
    assert miners(judged([100] * 8, sure=[100] * 8))["sure"]["share"] == 0
    m = miners(judged([100] * 9, sure=[100] * 9))["sure"]
    assert (m["share"], m["times_chance"]) == (1.0, 3.0)


@pytest.mark.parametrize("lead", [0.1, 1 / 3, 7.77, 99.999])
def test_nine_equal_leads_pass_whatever_they_are(lead):
    assert miners(judged([100] * 9, sure=[200 - lead] * 9))["sure"]["share"] == 1.0


def test_one_big_win_isnt_proof():
    """Ahead on every cut, but nearly all of it comes from one."""
    assert miners(judged([100] * 12, lucky=[100] + [199] * 11))["lucky"]["share"] == 0


def test_a_lead_smaller_than_its_ups_and_downs_isnt_proof():
    """Ahead by 60 on 14 cuts and behind by 60 on 6: a total of 8 x 60, where chance gives 4.47 x 60."""
    m = miners(judged([100] * 20, swings=[140] * 14 + [260] * 6))["swings"]
    assert m["minutes_closer"] > 0 and m["share"] == 0
    assert miners(judged([100] * 20, steadier=[140] * 17 + [260] * 3))["steadier"]["share"] == 1.0


def test_asking_about_the_same_cuts_again_isnt_more_proof():
    again = [judged([100] * 6, hour=h, sure=[100] * 6) for h in range(4)]
    assert miners(*again)["sure"]["share"] == 0
    assert miners(*(separate(r, i) for i, r in enumerate(again)))["sure"]["share"] == 1.0


def test_the_same_cut_on_two_days_is_still_one_cut():
    assert miners(judged([100] * 6, day=1, sure=[100] * 6), judged([100] * 6, day=2, sure=[100] * 6))["sure"]["share"] == 0


def test_a_newcomer_waits_and_then_its_earlier_days_count_too():
    first, second = (separate(judged([100] * 6, day=d, steady=[100] * 6), d) for d in (1, 2))
    assert miners(first)["steady"]["share"] == 0
    days = scoring.scoreboard([first, second])["days"]
    assert [d["steady"] for d in days.values()] == [600, 600]


def test_when_nobody_has_shown_more_than_luck_nobody_is_paid():
    b = scoring.scoreboard([judged([100] * 5, a=[100] * 5, b=[110] * 5)])
    assert b["closed_rounds"] == 1 and all(m["share"] == 0 for m in b["miners"].values())


def test_a_miner_without_proof_isnt_in_the_average_the_next_is_measured_against():
    lucky = judged([100] * 9, lucky=[100] * 8 + [480], steady=[150] * 9)  # 520 ahead on eight cuts is undone by the ninth
    assert scoring.scoreboard([lucky])["days"]["2027-01-01"] == {"lucky": 0, "steady": 450}


def test_a_copy_without_proof_doesnt_take_half_of_the_payment():
    old = separate(judged([100] * 9, day=1, known=[100] * 9), "old")
    new = judged([100] * 3, day=2, known=[100] * 3, copy=[100] * 3)
    days = scoring.scoreboard([old, new])["days"]
    assert days["2027-01-02"] == {"known": 300, "copy": 0}


def test_the_published_rounds_need_no_proof():
    m = miners(judged([100], rules=1, a=[100]))["a"]
    assert (m["share"], m["times_chance"]) == (1.0, None)


def test_a_published_round_is_no_proof_for_a_new_one():
    old = separate(judged([100] * 9, day=1, rules=1, a=[100] * 9), "old")
    assert scoring.scoreboard([old, judged([100] * 3, day=2, a=[100] * 3)])["days"]["2027-01-02"] == {"a": 0}


def test_just_under_three_isnt_three():
    """17 ahead and 4 behind out of 21 is 13 against a chance of 4.58: 2.84. With 18 and 3 it is 3.27."""
    for ahead, paid in ((17, 0), (18, 1.0)):
        m = miners(judged([100] * 21, close=[140] * ahead + [260] * (21 - ahead)))["close"]
        assert m["share"] == paid
    m = miners(judged([100] * 9, almost=[100] * 8 + [120]))["almost"]
    assert 2.98 < m["times_chance"] < 3 and m["share"] == 0
