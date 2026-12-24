import datetime as dt

import pytest
from conftest import at, ukpn

from ohmward import forecast, rounds, scoring


@pytest.fixture
def day(feed):
    """Three cuts open at minute 30. A ends at 100, B at 400, C is still off when the recording stops."""
    for id, estimate in (("A", 240), ("B", 200), ("C", 200)):
        feed.see(0, ukpn(id, estimate=estimate))
    feed.see(102, ukpn("A", "Restored", estimate=240, restored=100))
    feed.see(402, ukpn("B", "Restored", estimate=200, restored=400))
    feed.passes(0, 600)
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
    return scoring.pay([(r, answers)], feed.read())


def test_matching_the_reference_earns_nothing(day):
    m = board(day, {"echo": everywhere(200), "good": {"A": at(110), "B": at(390), "C": at(700)}})["miners"]
    assert m["echo"] == {"minutes_closer": 0.0, "same_as": [], "share": 0.0}
    assert m["good"]["share"] == 1.0


def test_gain_is_minutes_closer_than_the_reference(day):
    b = board(day, {"good": {"A": at(110), "B": at(390), "C": at(700)}})
    g = next(iter(b["rounds"].values()))["gains"]["good"]
    assert g["A"] == 100 - 10 and g["B"] == 200 - 10
    assert g["C"] == scoring.CAP  # still off at 600, so the reference is at least 400 out, which the cap holds at 360


def test_skipping_a_cut_costs_more_than_copying_the_reference(day):
    full = {"A": at(110), "B": at(200), "C": at(200)}
    m = board(day, {"skips": {"A": at(110)}, "answers": full})["miners"]
    assert m["skips"]["minutes_closer"] < m["answers"]["minutes_closer"]


def test_a_cut_still_off_stays_in_and_counts_against_short_guesses(day):
    b = board(day, {"short": everywhere(45), "echo": everywhere(200)})
    r = next(iter(b["rounds"].values()))
    assert r["outcomes"]["C"]["status"] == "open" and not b["final"]
    assert r["gains"]["short"]["C"] <= 0
    assert b["miners"]["short"]["share"] == 0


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
    feed.passes(0, 200)
    r = round_for(feed, ["m"])
    o = scoring.outcomes(r, feed.read())
    assert o["TINY"]["status"] == "void" and "customers" in o["TINY"]["why"]
    assert o["LATE"]["status"] == "void" and "already ended" in o["LATE"]["why"]


def test_two_validators_with_one_recording_agree(day):
    answers = {"a": everywhere(150), "b": everywhere(300), "c": {}}
    r = round_for(day, list(answers))
    assert scoring.pay([(r, answers)], day.read()) == scoring.pay([(r, dict(reversed(answers.items())))], day.read())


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
    for model in (forecast.reference, forecast.simple_model):
        guesses = model(past, at(30))
        assert set(guesses) == {"A", "B", "C"}
        assert all(t >= at(44) for t in guesses.values())
