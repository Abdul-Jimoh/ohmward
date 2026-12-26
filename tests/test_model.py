import math
import pathlib

from conftest import at, ukpn

from ohmward import forecast, model
from ohmward.timeline import Recording

PRACTICE = pathlib.Path(__file__).parent.parent / "data" / "practice"


def practice_weights():
    practice = Recording(PRACTICE)
    return model.fit(forecast.lives(practice, practice.last_pass))


def test_chances_fall_with_time_and_the_answer_is_where_they_cross_one_half():
    w, s = practice_weights(), {"age": 1.3, "estimate": 4.0, "started": at(0)}
    chances = [model.still_off(w, s, h) for h in (1.3, 2, 3, 6, 12)]
    assert chances[0] == 1 and chances == sorted(chances, reverse=True)
    assert math.isclose(model.still_off(w, s, model.usual_end(w, s)), 0.5, abs_tol=1e-9)


def test_cuts_still_running_teach_it_that_cuts_run_longer(feed):
    for i in range(8):
        feed.see(0, ukpn(f"DONE{i}"))
        feed.see(60 + i, ukpn(f"DONE{i}", "Restored", restored=60 + i))
    feed.passes(0, 600)
    ended = model.fit(forecast.lives(feed.read(600), at(600)))
    for i in range(8):
        feed.see(0, ukpn(f"RUNNING{i}"))
    both = model.fit(forecast.lives(feed.read(600), at(600)))
    s = {"age": 1, "estimate": None, "started": at(0)}
    assert model.usual_end(both, s) > model.usual_end(ended, s)


def test_with_nothing_to_learn_from_it_still_answers():
    assert model.usual_end(model.fit([]), {"age": 1, "estimate": None, "started": at(0)}) > 1


def test_the_miner_answers_with_the_average_of_the_three(feed):
    feed.see(0, ukpn("A", estimate=300))
    feed.passes(0, 60)
    past, cut = forecast.lives(feed.read(60), at(60)), feed.read(60).cuts["A"]
    m = model.Model(past)
    three = [(t - at(60)).total_seconds() for t in (m.curve_end(cut, at(60)), forecast.guess(past, cut, at(60)), at(300))]
    assert abs((m.end(cut, at(60)) - at(60)).total_seconds() - sum(three) / 3) < 60
