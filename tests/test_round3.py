"""Rounds that ask "will it last?": what is listed, what an answer may be, and how each line is settled."""
import datetime as dt
import json

import pytest
from conftest import at, npg, ukpn

from ohmward import round3


def listed(feed, minute=30, **how):
    return round3.make(feed.read(until=minute), at(minute), **how)


def test_the_list_holds_what_a_miner_needs_and_only_lines_still_ahead(feed):
    feed.see(0, {**ukpn("A", estimate=240), "incidentcategory": "24"})
    feed.see(0, npg("B", estimate=90), "npg")
    feed.passes(0, 200)
    first, later = listed(feed), listed(feed, 190)
    assert set(first["cuts"]) == {"A", "B"} and set(first["cuts"]["A"]["reference"]) == {"3", "4", "6"}
    assert first["cuts"]["A"]["cause"] == "24" and set(later["cuts"]["A"]["reference"]) == {"4", "6"}
    assert first["closes_at"] == at(6 * 60 + 75).isoformat()
    assert round3.wrong(first) is round3.wrong(later) is None


@pytest.mark.parametrize("change", [
    lambda x: x["cuts"]["A"]["reference"].update({"4": 50}), lambda x: x["cuts"]["A"]["reference"].pop("3"), lambda x: x["cuts"].clear(),
    lambda x: x.update(locks_at=at(60 * 24).isoformat()), lambda x: x.update(reveal_at=x["locks_at"]), lambda x: x.update(id="../x"),
    lambda x: x.pop("closes_at"), lambda x: x.update(closes_at=at(40).isoformat()), lambda x: x.update(opened_at="2026-12-24T12:30:00"),
    lambda x: x["cuts"].update(Z=7), lambda x: x["cuts"]["A"].update(estimate=[]), lambda x: x["cuts"]["A"].update(cause=3),
    lambda x: [x.update({k: x[k][:19]}) for k in ("opened_at", "locks_at", "reveal_at", "closes_at")] + [x["cuts"]["A"].update(started=x["cuts"]["A"]["started"][:19], estimate=None)],
    lambda x: x["cuts"]["A"].update(started=x["cuts"]["A"]["started"].replace("+00:00", "Z")), lambda x: x["cuts"]["A"].update(started="9999-12-31T23:59:59+00:00"), lambda x: x.update(rules=2)])
def test_a_list_that_cant_be_real_is_found_out(feed, change):
    feed.see(0, ukpn("A", estimate=240))
    feed.passes(0, 30)
    round_ = listed(feed)
    assert round3.wrong(round_) is None
    change(round_)
    assert round3.wrong(round_)


def test_a_list_is_compared_with_what_a_recording_saw(feed):
    feed.see(0, ukpn("A", estimate=240))
    feed.see(33, ukpn("A", estimate=300))
    feed.see(60, ukpn("A", estimate=90))
    feed.passes(0, 90)
    round_ = listed(feed)
    assert round3.doubts(round_, feed.read()) == {}
    for field, value, why in (("estimate", at(300).isoformat(), None), ("estimate", at(90).isoformat(), "an estimate the company wasn't giving"),
                              ("estimate", None, "an estimate the company wasn't giving"), ("started", at(5).isoformat(), "a different start"),
                              ("cause", "24", "a cause the company wasn't giving")):
        changed = {**round_, "cuts": {"A": {**round_["cuts"]["A"], field: value}}}
        assert round3.doubts(changed, feed.read()).get("A") == why  # a few minutes either way is two recorders, not a lie
    assert round3.doubts({**round_, "cuts": {"B": round_["cuts"]["A"]}}, feed.read()) == {"B": "we hadn't seen it"}


def test_a_round_about_new_cuts_lists_only_those(feed):
    feed.see(0, ukpn("A"))
    feed.see(21, ukpn("B", received=10))
    feed.passes(0, 30)
    round_ = listed(feed, only={"B"})
    assert set(round_["cuts"]) == {"B"} and round_["about"] == "new cuts"


def test_a_line_that_would_pass_before_the_lock_isnt_asked_about(feed):
    feed.see(0, ukpn("A"))
    feed.passes(0, 179)
    assert set(listed(feed, 179)["cuts"]["A"]["reference"]) == {"4", "6"}


@pytest.mark.parametrize("restored, seen, expected", [
    (170, 172, [False, False, False]), (200, 202, [True, False, False]), (300, 302, [True, True, False]), (None, None, [True, True, True])])
def test_each_line_is_settled_by_when_the_power_came_back(feed, restored, seen, expected):
    feed.see(0, ukpn("A"))
    if restored:
        feed.see(seen, ukpn("A", "Restored", restored=restored))
    feed.passes(0, 440)
    round_ = listed(feed)
    assert list(round3.outcomes(round_, feed.read())["A"].values()) == expected
    assert round3.closed(round_, feed.read().last_pass)


def test_nothing_is_settled_before_its_time(feed):
    feed.see(0, ukpn("A"))
    feed.see(52, ukpn("A", "Restored", restored=50))
    feed.passes(0, 200)
    assert set(round3.outcomes(listed(feed), feed.read())["A"].values()) == {"open"}  # short, but the long ones aren't known yet either


def test_tiny_cuts_cuts_already_over_and_gaps_count_for_nobody(feed):
    feed.see(0, ukpn("TINY", customers=2, calls=1))
    feed.see(0, ukpn("OVER"))
    feed.see(33, ukpn("OVER", "Restored", restored=29))
    feed.see(0, ukpn("LOST"))
    feed.see(21, ukpn("LOST2"))
    feed.passes(0, 160)
    feed.see(260, None, key="LOST")
    feed.passes(260, 440)
    came = round3.outcomes(listed(feed), feed.read())
    assert set(came["TINY"].values()) == set(came["OVER"].values()) == {None}
    assert came["LOST"]["3"] is None


def test_an_answer_is_a_whole_percent_for_a_line_on_the_list(feed):
    feed.see(0, ukpn("A"))
    feed.passes(0, 30)
    round_ = listed(feed)
    read = lambda a: round3.read_payload(round_, "me", round3.payload(round_, "me", {"A": a}))[0].get("A")
    assert read({"3": 0, "4": 100, "6": 37}) == {"3": 0, "4": 100, "6": 37}
    assert read({"3": None, "4": 50.0, "6": True}) is None  # None is "too early to say"
    assert read({"3": 101, "4": -1, "5": 50, "6": "40"}) is None
    sealed = round3.payload(round_, "me", {"A": {"3": 5}, "NOT LISTED": {"3": 5}})
    assert round3.read_payload(round_, "me", sealed)[0] == {"A": {"3": 5}}
    assert round3.read_payload(round_, "you", sealed) == ({}, "sealed by a different miner")
    assert round3.read_payload({**round_, "id": "x"}, "me", sealed) == ({}, "sealed for a different round")
    for junk in ("", "[]", "7", "null", "[" * 100_000):
        assert round3.read_payload(round_, "me", junk) == ({}, "not a valid answer")


def test_the_scoreboard_uses_closed_rounds_and_leaves_out_what_cant_be_told(feed):
    feed.see(0, ukpn("A"))
    feed.see(0, ukpn("TINY", customers=1, calls=1))
    feed.passes(0, 440)
    round_ = listed(feed)
    came = round3.outcomes(round_, feed.read())
    board = round3.scoreboard([(round_, {"m": {"A": {"3": 90, "4": 90}, "TINY": {"3": 90}}}, came)])
    assert board["m"]["asked"] == 2 and board["m"]["closer"] > 0 and board["m"]["share"] == 0


@pytest.mark.parametrize("percent, words", [(70, "will last"), (69, "too early to say"), (31, "too early to say"), (30, "won't last")])
def test_too_early_to_say(percent, words):
    assert round3.in_words(percent) == words
