import datetime as dt

import pytest
from conftest import at, ukpn

from ohmward import exam, forecast
from ohmward.timeline import Recording


def marks(end, three, six, cuts=40):
    """Every cut the same: the model's loss, against rivals that all lose 10."""
    row = lambda loss: {"company": 10, "shifted": 10, "reference": 10, "model": loss, "asks": 1}
    return {q: {f"C{i}": row(loss) for i in range(cuts)} for q, loss in (("end", end), (3, three), (6, six))}


def test_one_question_is_enough_to_pass():
    assert exam.verdict(marks(9, 11, 11)) == ({"end": "passed", "beyond": "behind"}, "passed")


def test_a_model_that_is_behind_on_both_fails():
    assert exam.verdict(marks(11, 11, 11))[1] == "failed"
    assert exam.verdict(marks(11, 5, 11))[0]["beyond"] == "behind"  # it has to be ahead at both limits


def test_losing_to_any_one_rival_is_being_behind():
    m = marks(9, 11, 11)
    for x in m["end"].values():
        x["shifted"] = 8
    assert exam.verdict(m)[1] == "failed"


def test_every_ask_counts_the_same_so_guessing_short_doesnt_win():
    """Ninety short cuts asked about once, ten long ones asked about twenty times. The model guesses short."""
    short = {f"S{i}": {"company": 20, "shifted": 20, "reference": 20, "model": 10, "asks": 1} for i in range(90)}
    long = {f"L{i}": {"company": 200, "shifted": 200, "reference": 200, "model": 400, "asks": 20} for i in range(10)}
    saved, sure = exam.better(short | long, "reference")
    assert saved < 0 and sure < 0.05


def test_ahead_by_luck_is_undecided():
    m = marks(10, 11, 11)
    m["end"]["C0"]["model"] = 0  # one lucky cut
    assert exam.verdict(m) == ({"end": "ahead, not surely", "beyond": "behind"}, "undecided")


def test_a_cut_seen_off_after_six_hours_counts_even_if_its_end_is_lost(feed):
    feed.see(0, ukpn("LONG"))
    feed.see(400, None, key="LONG")
    feed.passes(0, 700)
    asked = exam.asks(feed.read())
    assert asked[0][3] == {3: True, 6: True}
    assert exam.counts(feed.read(), at(-1)) == {"settled": 0, "over 3 hours": 1, "over 6 hours": 1}


def test_short_cuts_arent_dropped_where_long_ones_are_kept(feed):
    """We lost the internet while SHORT came back. Its exact end is unknown, but it was plainly over by three hours."""
    feed.see(0, ukpn("SHORT"))
    feed.see(0, ukpn("LONG"))
    feed.passes(0, 100)
    feed.see(150, ukpn("SHORT", "Restored", restored=140))
    feed.passes(150, 700)
    asked = exam.asks(feed.read())
    assert {(cut.id, beyond[3]) for cut, moment, _, beyond in asked if moment < at(100)} == {("SHORT", False), ("LONG", True)}


def test_a_gap_when_the_question_closes_drops_long_and_short_alike(feed):
    feed.see(0, ukpn("SHORT"))
    feed.see(0, ukpn("LONG"))
    feed.see(60, ukpn("SHORT", "Restored", restored=60))
    feed.passes(0, 200)
    feed.passes(300, 700)  # the three-hour question closes at 255
    assert {beyond[3] for *_, beyond in exam.asks(feed.read())} == {None}


def test_a_cut_that_reopens_long_after_the_question_closed_doesnt_change_the_answer(feed):
    feed.see(0, ukpn("C"))
    feed.see(170, ukpn("C", "Restored", restored=170))
    feed.see(400, ukpn("C"))
    feed.passes(0, 900)
    assert {beyond[3] for _, moment, _, beyond in exam.asks(feed.read()) if moment < at(170)} == {False}


def test_a_cut_that_was_back_for_an_hour_ended_even_if_it_goes_off_again_before_the_question_closes(feed):
    feed.see(0, ukpn("C"))
    feed.see(100, ukpn("C", "Restored", restored=100))
    feed.see(165, ukpn("C"))
    feed.passes(0, 900)
    first, second = ([x for x in exam.asks(feed.read()) if (x[1] < at(100)) == early] for early in (True, False))
    assert {(end, beyond[3], beyond[6]) for _, _, end, beyond in first} == {(at(100), False, False)}
    assert second[0][1] == at(180) and second[0][3] == {3: None, 6: True}  # asked about again once it was off again
    assert exam.counts(feed.read(), at(-1))["settled"] == 1


def test_an_end_we_cant_time_still_counts_as_short_if_it_stood_for_an_hour(feed):
    feed.see(0, ukpn("C"))
    feed.passes(0, 60)
    feed.see(100, ukpn("C", "Restored", restored=80))
    feed.see(170, ukpn("C"))
    feed.passes(100, 900)
    assert {(end, beyond[3]) for _, moment, end, beyond in exam.asks(feed.read()) if moment < at(80)} == {(None, False)}


def test_a_cut_first_listed_after_three_hours_isnt_a_three_hour_case(feed):
    feed.see(200, ukpn("LISTED-LATE"))
    feed.passes(0, 700)
    assert exam.counts(feed.read(), at(-1)) == {"settled": 0, "over 3 hours": 0, "over 6 hours": 1}


def test_a_young_cut_waits_until_either_answer_could_be_known(feed):
    """Otherwise the short ones would be in and the long ones missing."""
    feed.see(0, ukpn("SHORT"))
    feed.see(60, ukpn("SHORT", "Restored", restored=60))
    feed.passes(0, 200)
    assert all(end is None and set(beyond.values()) == {None} for _, _, end, beyond in exam.asks(feed.read()))


def test_cuts_from_before_the_unseen_period_are_left_out(feed):
    feed.see(0, ukpn("OLD", received=-5))
    feed.passes(0, 700)
    assert exam.asks(feed.read(), since=at(0)) == []


def test_the_exam_stays_shut_until_there_are_enough_cuts_or_the_last_day_is_over():
    enough = {"settled": 400, "over 3 hours": 25, "over 6 hours": 15}
    before, after = exam.LAST_MOMENT - dt.timedelta(minutes=1), exam.LAST_MOMENT
    assert not exam.refuses(enough, before)
    for name in enough:
        assert exam.refuses(enough | {name: enough[name] - 1}, before)
        assert not exam.refuses(enough | {name: 0}, after)


def known(recording):
    return exam.Known(forecast.lives(recording, recording.last_pass))


def test_the_model_is_the_one_that_was_frozen():
    practice = Recording("data/practice")
    k = known(practice)
    assert exam.frozen(practice, k)
    k.model.weights[0] += 0.05
    assert not exam.frozen(practice, k)


def open_exam(monkeypatch, *needed):
    """The whole command, with the practice cuts standing in for the unseen ones."""
    monkeypatch.setattr(exam, "UNSEEN_FROM", dt.datetime(2026, 12, 24, 21, tzinfo=exam.UTC))
    monkeypatch.setattr(exam, "NEEDED", dict(zip(exam.NEEDED, needed)))
    monkeypatch.setattr(exam, "refuses", lambda have, now, real=exam.refuses: real(have, dt.datetime(2026, 12, 28, tzinfo=exam.UTC)))
    monkeypatch.setattr("sys.argv", ["exam", "open", "--recording", "data/practice"])
    exam.main()


def test_opening_runs_to_a_verdict(monkeypatch, capsys):
    open_exam(monkeypatch, 10, 5, 5)
    assert "THE EXAM IS " in capsys.readouterr().out


def test_a_changed_model_cant_sit_the_exam(monkeypatch, capsys):
    monkeypatch.setattr(exam, "FROZEN", "something else")
    with pytest.raises(SystemExit, match="frozen"):
        open_exam(monkeypatch, 10, 5, 5)
    assert "minutes off" not in capsys.readouterr().out


def test_too_few_cuts_opens_nothing(monkeypatch, capsys):
    with pytest.raises(SystemExit, match="not enough"):
        open_exam(monkeypatch, 9999, 5, 5)
    assert "minutes off" not in capsys.readouterr().out


def test_nothing_recorded_after_the_last_day_is_read(monkeypatch, capsys):
    read = []
    monkeypatch.setattr(exam, "Recording", lambda folder, until=None, unseen=False: read.append((folder, until)) or Recording(folder, until))
    with pytest.raises(SystemExit):
        open_exam(monkeypatch, 9999, 5, 5)
    assert read[-1][1] == exam.LAST_MOMENT == dt.datetime(2027, 1, 6, tzinfo=exam.UTC)


def test_practice_never_forecasts_a_cut_with_what_that_cut_did(monkeypatch):
    class Honest(exam.Known):
        def ends(self, cut, moment):
            assert cut.id not in {c.id for c, *_ in self.past}
            return super().ends(cut, moment)
    monkeypatch.setattr(exam, "Known", Honest)
    assert exam.held_out(Recording("data/practice"))["end"]
