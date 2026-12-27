import datetime as dt
import pathlib

from ohmward import forecast, replay
from ohmward.timeline import UTC, Cut, Version

ROOT = pathlib.Path(__file__).parent.parent
NOW = dt.datetime(2026, 12, 25, 12, tzinfo=UTC)


class Tiny:
    """One open cut with a published estimate, one without."""
    def __init__(self):
        self.cuts = {}
        for name, estimate in (("with", NOW + dt.timedelta(hours=3)), ("without", None)):
            cut = Cut(name, "ukpn", NOW - dt.timedelta(hours=1))
            cut.versions.append(Version(NOW - dt.timedelta(minutes=30), "open", estimate, None, 10))
            self.cuts[name] = cut

    def open_at(self, moment):
        return list(self.cuts.values())


def test_the_company_estimate_is_replayed_unshifted():
    recording = Tiny()
    reference = forecast.reference(recording, NOW)
    round_ = {"cuts": {c: {"reference": t.isoformat()} for c, t in reference.items()}}
    answers = replay.cast(round_, recording, NOW)["company-estimate"]
    assert answers["with"] == NOW + dt.timedelta(hours=3)
    assert answers["without"] == reference["without"]  # nothing published, so it falls back


def test_a_replay_where_no_round_closed_still_prints(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["replay", "--recording", str(ROOT / "data" / "sample"), "--every", "600", "--warmup", "120"])
    replay.main()
    assert "company-estimate" in capsys.readouterr().out
