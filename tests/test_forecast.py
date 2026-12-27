import datetime as dt
import pathlib

from conftest import at, ukpn

from ohmward import forecast, replay
from ohmward.forecast import typical

ROOT = pathlib.Path(__file__).parent.parent


def test_a_running_cut_counts_as_at_least_this_long():
    assert typical([(1, True), (2, True), (3, True)]) == 2
    assert typical([(1, True), (2, False), (2, False), (9, True)]) == 9
    assert typical([(1, True), (5, False), (6, False)]) == 6  # most are still running, so at least the longest seen


def past(feed, ends, estimate):
    for i, end in enumerate(ends):
        feed.see(0, ukpn(f"P{i}", estimate=estimate))
        feed.see(end, ukpn(f"P{i}", "Restored", estimate=estimate, restored=end))


def test_the_reference_only_learns_from_cuts_that_lasted_this_long(feed):
    """Five cuts beat their estimate early on. A cut still off after that is judged by the five that didn't."""
    past(feed, [40, 45, 50, 55, 60, 230, 240, 250, 260, 270], estimate=200)
    feed.see(400, ukpn("NEW", estimate=700, received=300))
    feed.passes(0, 400)
    assert forecast.reference(feed.read(400), at(400))["NEW"] == at(750)  # they ended 50 minutes after it, typically


def test_an_estimate_that_has_passed_is_replaced_by_the_usual_time_left(feed):
    past(feed, [130, 140, 150, 160, 170], estimate=100)
    feed.see(300, ukpn("NEW", estimate=350, received=300))
    feed.passes(0, 400)
    assert forecast.reference(feed.read(400), at(400))["NEW"] == at(450)


def test_with_little_to_go_on_the_reference_is_the_company_estimate(feed):
    past(feed, [40, 45], estimate=200)
    feed.see(300, ukpn("NEW", estimate=500, received=300))
    feed.passes(0, 310)
    assert forecast.reference(feed.read(310), at(310))["NEW"] == at(500)


def test_a_passed_estimate_is_compared_with_passed_estimates(feed):
    """Five cuts whose estimate still lay ahead ran for hours. They say nothing about one whose estimate has passed."""
    past(feed, [130, 140, 150, 160, 170], estimate=100)
    for i in range(6):
        feed.see(0, ukpn(f"AHEAD{i}", estimate=390))
        feed.see(380, ukpn(f"AHEAD{i}", "Restored", estimate=390, restored=380))
    feed.see(300, ukpn("NEW", estimate=350, received=300))
    feed.passes(0, 400)
    assert forecast.reference(feed.read(400), at(400))["NEW"] == at(450)


def test_the_forecasts_learn_the_same_end_the_pay_rule_uses(feed):
    feed.see(0, ukpn("C"))
    feed.see(60, ukpn("C", "Restored", restored=58))
    feed.see(130, ukpn("C"))
    feed.passes(0, 200)
    assert [(last, ended) for _, last, ended in forecast.lives(feed.read(100), at(100))] == [(at(58), True)]
    assert [(last, ended) for _, last, ended in forecast.lives(feed.read(200), at(200))] == [(at(58), True)]


def test_on_the_practice_recording_the_company_estimate_is_level_with_the_reference_at_best():
    """It loses in three of these four. With eight-hour rounds every half hour it is 0.9 minutes ahead, which is luck."""
    closer = {}
    for horizon, every in ((480, 60), (480, 30), (240, 30), (240, 60)):
        _, board = replay.replay(ROOT / "data" / "practice", *(dt.timedelta(minutes=m) for m in (every, 60, horizon)))
        closer[horizon, every] = board["miners"]["company-estimate"]["minutes_closer"]
    assert closer.pop((480, 30)) < 1
    assert all(x < 0 for x in closer.values())


def test_a_replayed_miner_sees_nothing_recorded_after_its_round_opened(monkeypatch):
    real, seen = replay.model.ends, []

    def ends(past, recording, moment):
        seen.append(max(v.seen for c in recording.cuts.values() for v in c.versions) <= moment
                    and max(last for _, last, _ in past) <= moment)
        return real(past, recording, moment)

    monkeypatch.setattr(replay.model, "ends", ends)
    minutes = lambda m: dt.timedelta(minutes=m)
    replay.replay(ROOT / "data" / "practice", minutes(480), minutes(60), minutes(480))
    assert seen and all(seen)
