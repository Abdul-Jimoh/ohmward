"""The second test on unseen cuts: nothing opens early or after a change, and luck doesn't pass it."""
import datetime as dt
import random

import pytest

from ohmward import exam2, lasting, timeline

PRACTICE = str(timeline.ROOT / "data" / "practice")


def made_up(edge, cuts=800, seed=1):
    """Marks for a miner that leans this much (in points) further to the truth than its rivals, on most cuts."""
    r, rows = random.Random(seed), []
    for c in range(cuts):
        for line in lasting.LINES:
            y = r.random() < 0.5
            rows.append((f"cut {c}", line, y, {"company": 50, "past cuts": 50, "model": round(50 + (edge if y else -edge) + r.gauss(0, 15))}))
    return exam2.mark(rows)


def test_a_steady_edge_passes_and_none_doesnt():
    assert exam2.verdict(made_up(8), draws=300) == "passed"
    assert exam2.verdict(made_up(0), draws=300) == "failed"


def test_being_behind_at_one_line_isnt_a_pass():
    marks = made_up(8)
    for x in marks[3].values():
        x["model"] = x["company"] + 1
    assert exam2.verdict(marks, draws=300) == "undecided"


def test_it_wont_open_early_or_with_anything_changed(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["x", "open", "--recording", PRACTICE])
    monkeypatch.setattr(exam2, "ENOUGH", 10 ** 6)
    monkeypatch.setattr(exam2, "LAST_MOMENT", dt.datetime(2100, 1, 1, tzinfo=timeline.UTC))
    with pytest.raises(SystemExit, match="not enough"):
        exam2.main()
    monkeypatch.setattr(exam2, "ENOUGH", 0)
    monkeypatch.setattr(exam2, "fingerprint", lambda: "changed")
    with pytest.raises(SystemExit, match="frozen"):
        exam2.main()
    assert "beyond" not in capsys.readouterr().out


def test_everything_is_still_as_it_was_frozen():
    assert exam2.fingerprint() == exam2.FROZEN


def test_it_reads_only_cuts_that_started_from_2_january():
    assert exam2.UNSEEN_FROM == dt.datetime(2027, 1, 2, tzinfo=dt.timezone.utc)
    recording = timeline.Recording(PRACTICE)
    assert exam2.settled(recording) == 0


def test_opening_runs_to_a_verdict(monkeypatch, capsys):
    """On the practice recording, whose cuts the miner has learned from, so the verdict itself means nothing."""
    monkeypatch.setattr("sys.argv", ["x", "open", "--recording", PRACTICE])
    monkeypatch.setattr(exam2, "UNSEEN_FROM", dt.datetime(2026, 12, 24, tzinfo=timeline.UTC))
    monkeypatch.setattr(exam2, "ENOUGH", 10)
    monkeypatch.setattr(exam2, "TOO_FEW", 10)
    monkeypatch.setattr(exam2, "DRAWS", 200)
    exam2.main()
    out = capsys.readouterr().out
    assert "all three together" in out and "THE TEST IS " in out
