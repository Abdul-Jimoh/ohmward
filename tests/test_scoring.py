import datetime as dt
import json

import pytest
from conftest import at, npg, ukpn

from ohmward import forecast, model, rounds, scoring

pytestmark = pytest.mark.usefixtures("any_lead_counts")  # one small round can't pass the luck test: see test_proof.py


@pytest.fixture
def day(feed):
    """Three cuts open at minute 30. A ends at 100, B at 400, C outlasts the horizon at 512."""
    for id, estimate in (("A", 240), ("B", 200), ("C", 200)):
        feed.see(0, ukpn(id, estimate=estimate))
    feed.see(102, ukpn("A", "Restored", estimate=240, restored=100))
    feed.see(402, ukpn("B", "Restored", estimate=200, restored=400))
    feed.passes(0, 700)
    return feed


def round_for(feed, miners):
    r = rounds.make(feed.read(until=30), at(30), miners, dt.timedelta(minutes=2), dt.timedelta(minutes=3))
    for c in r["cuts"].values():
        c["reference"] = at(200).isoformat()  # a fixed reference keeps the sums readable
    return r


def everywhere(minute, cuts="ABC"):
    return {c: at(minute) for c in cuts}


def board(feed, answers):
    r = round_for(feed, list(answers))
    return scoring.pay([(r, answers)], rounds.reader(feed.folder))


def test_matching_the_reference_earns_nothing(day):
    m = board(day, {"echo": everywhere(200), "good": {"A": at(110), "B": at(390), "C": at(700)}})["miners"]
    assert m["echo"] == {"minutes_closer": 0.0, "same_as": [], "times_chance": 0.0, "times_chance_by_day": 0.0, "share": 0.0}
    assert m["good"]["share"] == 1.0


def test_gain_is_minutes_closer_than_the_reference(day):
    b = board(day, {"good": {"A": at(110), "B": at(390), "C": at(700)}})
    g = next(iter(b["rounds"].values()))["gains"]["good"]
    assert g["A"] == 100 - 10 and g["B"] == 200 - 10
    assert g["C"] == 512 - 200  # later than the horizon is the right answer for a cut that outlasts it


def test_skipping_a_cut_costs_more_than_copying_the_reference(day):
    full = {"A": at(110), "B": at(200), "C": at(200)}
    m = board(day, {"skips": {"A": at(110)}, "answers": full})["miners"]
    assert m["skips"]["minutes_closer"] < m["answers"]["minutes_closer"]


def test_nothing_is_paid_until_the_round_closes(feed):
    """Otherwise guessing late would earn on the cuts that are still off, and guessing short on those that aren't."""
    feed.see(0, ukpn("A", estimate=240))
    feed.see(0, ukpn("C", estimate=200))
    feed.see(102, ukpn("A", "Restored", estimate=240, restored=100))
    feed.passes(0, 400)
    b = board(feed, {"late": everywhere(700, "AC"), "short": everywhere(45, "AC"), "good": {"A": at(100), "C": at(700)}})
    assert b["closed_rounds"] == 0 and all(m["share"] == 0 for m in b["miners"].values())


def test_always_late_and_always_soon_lose_to_an_honest_miner(day):
    m = board(day, {"late": everywhere(700), "soon": everywhere(45), "good": {"A": at(120), "B": at(350), "C": at(500)}})["miners"]
    assert m["good"]["share"] > max(m["late"]["share"], m["soon"]["share"])


def test_a_cut_that_outlasts_the_horizon_counts_against_short_guesses(day):
    b = board(day, {"short": everywhere(45)})
    r = next(iter(b["rounds"].values()))
    assert r["outcomes"]["C"]["status"] == "outlasted" and r["gains"]["short"]["C"] < 0


def test_the_sums_dont_depend_on_when_they_are_done(day):
    answers = {"a": everywhere(300), "b": everywhere(90)}
    before = board(day, answers)
    day.see(705, ukpn("A"))  # reopened long after the round closed
    day.see(706, ukpn("C", "Restored", restored=704))
    day.passes(703, 1500)
    assert board(day, answers) == before


def test_not_recording_at_the_horizon_voids_what_we_cant_know(feed):
    feed.see(0, ukpn("C", estimate=200))
    feed.passes(0, 480)
    feed.passes(481, 700, ukpn=False)  # that network's feed never came back before the round closed
    r = next(iter(board(feed, {"m": everywhere(300, "C")})["rounds"].values()))
    assert r["outcomes"]["C"]["status"] == "void"


def outcome_after_a_gap(feed, rules, back=560):
    """Not recording from 499 until `back`; the horizon is 512."""
    feed.passes(0, 499)
    feed.passes(back, 700)
    r = round_for(feed, ["x"])
    r["rules"] = rules
    return scoring.outcomes(r, feed.read(until=30 + 2 + 480 + 75))["C"]["status"]


def test_a_cut_off_on_both_sides_of_a_gap_was_still_off(feed):
    feed.see(0, ukpn("C", estimate=200))
    assert outcome_after_a_gap(feed, rules=2) == "outlasted"


def test_the_published_rounds_keep_the_rule_they_were_published_under(feed):
    feed.see(0, ukpn("C", estimate=200))
    assert outcome_after_a_gap(feed, rules=1) == "void"


def test_a_cut_that_ended_inside_the_gap_is_still_cant_tell(feed):
    feed.see(0, ukpn("C", estimate=200))
    feed.see(560, ukpn("C", "Restored", estimate=200, restored=530))
    assert outcome_after_a_gap(feed, rules=2) == "void"


def test_a_cut_off_after_the_horizon_counts_even_if_its_end_is_lost(feed):
    feed.see(0, ukpn("C", estimate=200))
    feed.see(530, None, key="C")
    assert outcome_after_a_gap(feed, rules=2, back=512) == "outlasted"


def test_an_end_published_before_the_horizon_beats_a_late_look(feed):
    """First look after the gap still says off, but the network then says it had ended before the horizon."""
    feed.see(0, ukpn("C", estimate=200))
    feed.see(563, ukpn("C", "Restored", estimate=200, restored=505))
    assert outcome_after_a_gap(feed, rules=2) == "void"


def outcome_when_off_again(feed, rules, **gap):
    """Back at 200, off again at 300, and still off when the round closes."""
    feed.see(0, ukpn("C", estimate=200))
    feed.see(201, ukpn("C", "Restored", estimate=200, restored=200))
    feed.see(300, ukpn("C", estimate=600))
    feed.passes(0, gap.get("stop", 700))
    feed.passes(gap.get("back", 700), 700)
    r = round_for(feed, ["x"])
    r["rules"] = rules
    return scoring.outcomes(r, feed.read(until=587))["C"]


def test_going_off_again_doesnt_erase_an_end_that_stood_for_an_hour(feed):
    o = outcome_when_off_again(feed, rules=2)
    assert (o["status"], o["ended"]) == ("ended", at(200).isoformat())


def test_the_published_rounds_still_let_a_reopened_cut_erase_its_end(feed):
    assert outcome_when_off_again(feed, rules=1)["status"] == "outlasted"


def test_off_at_the_horizon_isnt_outlasting_it_if_the_power_may_have_been_back(feed):
    assert outcome_when_off_again(feed, rules=2, stop=210, back=300)["status"] == "void"


def test_answering_only_easy_cuts_takes_nothing_from_the_miner_who_answered_all(day):
    good = {"A": at(110), "B": at(200), "C": at(210)}
    m = board(day, {"good": good, "easy": {"C": at(210)}})["miners"]
    assert m["easy"]["share"] == 0 and m["good"]["share"] == 1.0


def test_agreeing_with_the_public_reference_isnt_copying(day):
    m = board(day, {"a": {"A": at(110), "B": at(200), "C": at(200)}, "b": {"A": at(200), "B": at(390), "C": at(200)}})["miners"]
    assert m["a"]["same_as"] == m["b"]["same_as"] == []


def test_identical_miners_share_one_payment(day):
    a = {"A": at(110), "B": at(390), "C": at(700)}
    jitter = {c: t + dt.timedelta(minutes=1) for c, t in a.items()}
    other = {"A": at(150), "B": at(300), "C": at(400)}
    alone = board(day, {"a": a, "other": other})["miners"]
    split = board(day, {"a": a, "copy": jitter, "other": other})["miners"]
    assert split["a"]["same_as"] == ["copy"]
    assert split["a"]["share"] == split["copy"]["share"]
    assert split["a"]["share"] + split["copy"]["share"] <= alone["a"]["share"] + 1e-6


def test_tiny_cuts_and_cuts_that_ended_before_the_lock_dont_count(feed):
    feed.see(0, ukpn("TINY", customers=2))
    feed.see(0, ukpn("LATE"))
    feed.see(90, ukpn("TINY", "Restored", restored=88, customers=0))
    feed.see(33, ukpn("LATE", "Restored", restored=29))
    feed.passes(0, 700)
    r = round_for(feed, ["m"])
    o = scoring.outcomes(r, feed.read(until=587))
    assert o["TINY"]["status"] == "void" and "customers" in o["TINY"]["why"]
    assert o["LATE"]["status"] == "void" and "already ended" in o["LATE"]["why"]


def fault(feed, rules, **about):
    """A Northern Powergrid cut, off from the start and back at 200."""
    feed.see(0, npg("N", **about), network="npg")
    feed.see(200, npg("N", status=6, updated=200, **about), network="npg")
    feed.passes(0, 700)
    r = round_for(feed, ["m"])
    r["rules"] = rules
    return scoring.outcomes(r, feed.read(until=587))["N"]["status"]


@pytest.mark.parametrize("about, status", [
    (dict(customers=0, predicted=90, calls=1), "void"),   # one call, and the network's own guess
    (dict(customers=2, predicted=90, calls=2), "void"),
    (dict(customers=3, predicted=0, calls=1), "ended"),
    (dict(customers=0, predicted=90, calls=3), "ended"),
    (dict(customers=2, predicted=0, calls=4), "void"),    # one or two homes ringing again and again
])
def test_one_phone_call_cant_make_a_cut_count(feed, about, status):
    assert fault(feed, 2, **about) == status


def test_the_published_rounds_still_count_predicted_customers(feed):
    assert fault(feed, 1, customers=0, predicted=90, calls=1) == "ended"


def test_two_validators_with_one_recording_agree(day):
    answers = {"a": everywhere(150), "b": everywhere(300), "c": {}}
    r = round_for(day, list(answers))
    one, two = rounds.reader(day.folder), rounds.reader(day.folder)
    assert scoring.pay([(r, answers)], one) == scoring.pay([(r, dict(reversed(answers.items())))], two)


def test_sealed_answers_are_tied_to_their_round_and_miner(day):
    r = round_for(day, ["a", "b"])
    text = rounds.payload(r, "a", everywhere(150))
    assert rounds.read_payload(r, "a", text) == (everywhere(150), None)
    assert rounds.read_payload(r, "b", text)[1] == "sealed by a different miner"
    other = {**r, "id": "another"}
    assert rounds.read_payload(other, "a", text)[1] == "sealed for a different round"
    for bad in ("", "[]", "{}", '{"round":1}', "null", "7"):
        assert rounds.read_payload(r, "a", bad)[0] == {}


def test_the_forecasts_never_say_an_open_cut_already_ended(day):
    past = day.read(until=30)
    for guesses in (forecast.reference(past, at(30)), model.ends(forecast.lives(past, at(30)), past, at(30))):
        assert set(guesses) == {"A", "B", "C"}
        assert all(t >= at(44) for t in guesses.values())


def test_a_round_that_would_open_before_it_locks_is_never_made(day):
    with pytest.raises(ValueError):
        rounds.make(day.read(until=30), at(30), ["m"], dt.timedelta(seconds=90), dt.timedelta(seconds=60))


def test_answers_that_score_the_same_share_even_if_they_look_different(day):
    """Past the horizon every answer means the same, so spreading names out there must not multiply the pay."""
    m = board(day, {"late1": everywhere(600), "late2": everywhere(700), "late3": everywhere(900)})["miners"]
    assert m["late1"]["same_as"] == ["late2", "late3"]


def test_differing_only_on_cuts_that_dont_count_is_still_the_same_answer(feed):
    for id in "ABCD":
        feed.see(0, ukpn(id, estimate=200, customers=1 if id in "BCD" else 40))
    feed.see(102, ukpn("A", "Restored", estimate=200, restored=100))
    feed.passes(0, 700)
    one = {"A": at(110), "B": at(150), "C": at(150), "D": at(150)}
    two = {"A": at(110), "B": at(300), "C": at(300), "D": at(300)}
    m = board(feed, {"one": one, "two": two})["miners"]
    assert m["one"]["same_as"] == ["two"] and m["one"]["share"] == 0.5


@pytest.mark.parametrize("text", ["20261225T120000Z", "2026-12-25", "2026-12-25T12:00:00.5+00:00", "2026-13-25T12:00:00+00:00",
                                  "2026-12-25T24:00:00+00:00", 7, None])
def test_a_time_written_any_other_way_is_a_blank(day, text):
    r = round_for(day, ["m"])
    x = json.loads(rounds.payload(r, "m", everywhere(110)))
    x["answers"]["A"] = text
    given, why = rounds.read_payload(r, "m", json.dumps(x))
    assert why is None and set(given) == {"B", "C"}


def test_a_mostly_blank_miner_doesnt_tie_two_different_miners_together(day):
    good, late = {"A": at(110), "B": at(390), "C": at(700)}, everywhere(700)
    m = board(day, {"good": good, "late": late, "bridge": {"C": at(700)}})["miners"]
    assert m["good"]["same_as"] == [] and m["late"]["same_as"] == []


@pytest.fixture
def long_day(feed):
    """Seven cuts. A and B end; five outlast the horizon."""
    for id in "ABCDEFG":
        feed.see(0, ukpn(id, estimate=200))
    feed.see(102, ukpn("A", "Restored", estimate=200, restored=100))
    feed.see(302, ukpn("B", "Restored", estimate=200, restored=300))
    feed.passes(0, 700)
    return feed


def test_agreeing_that_cuts_outlast_the_horizon_isnt_copying(long_day):
    late = everywhere(700, "ABCDEFG")
    answers = {"good": {**late, "A": at(105), "B": at(280)}, "other": {**late, "A": at(140), "B": at(330)},
               "late1": late, "late2": everywhere(900, "ABCDEFG")}
    m = board(long_day, answers)["miners"]
    assert m["good"]["same_as"] == [] and m["other"]["same_as"] == []
    assert m["late1"]["same_as"] == ["late2"]


def test_a_blank_where_the_other_repeats_the_reference_doesnt_hide_a_copy(day):
    one = {"A": at(110), "B": at(200), "C": at(200)}
    m = board(day, {"one": one, "two": {"A": at(110), "B": at(200)}})["miners"]
    assert m["one"]["same_as"] == ["two"]
