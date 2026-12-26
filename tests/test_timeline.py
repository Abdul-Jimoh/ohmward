import datetime as dt
import pathlib

from conftest import at, npg, ukpn

from ohmward.timeline import Recording


def test_a_restored_cut_settles_after_an_hour(feed):
    feed.see(0, ukpn(estimate=240))
    feed.see(90, ukpn(state="Restored", estimate=240, restored=87))
    feed.passes(0, 120)
    assert feed.read().outcome("INCD-1").status == "open"
    feed.passes(123, 150)
    out = feed.read().outcome("INCD-1")
    assert (out.status, out.ended) == ("settled", at(87))


def test_a_reopened_cut_is_open_again_and_the_last_end_counts(feed):
    feed.see(0, ukpn())
    feed.see(60, ukpn(state="Restored", restored=58))
    feed.see(108, ukpn())
    feed.passes(0, 200)
    assert feed.read().outcome("INCD-1").status == "open"
    feed.see(201, ukpn(state="Restored", restored=199))
    feed.passes(203, 270)
    assert feed.read().outcome("INCD-1").ended == at(199)


def test_leaving_the_feed_while_open_is_never_an_end(feed):
    feed.see(0, ukpn())
    feed.see(60, None, key="INCD-1")
    feed.passes(0, 300)
    assert feed.read().outcome("INCD-1").status == "void"


def test_a_cut_that_comes_back_is_followed_again(feed):
    feed.see(0, ukpn())
    feed.see(60, None, key="INCD-1")
    feed.see(90, ukpn())
    feed.passes(0, 100)
    assert feed.read().outcome("INCD-1").status == "open"


def test_a_gap_in_our_recording_is_never_a_restoration(feed):
    feed.see(0, ukpn())
    feed.see(120, ukpn(state="Restored", restored=70))
    feed.passes(0, 60)
    feed.passes(120, 240)
    out = feed.read().outcome("INCD-1")
    assert out.status == "void" and "recording" in out.why


def test_one_network_being_down_is_a_gap_for_that_network(feed):
    feed.see(0, ukpn())
    feed.see(120, ukpn(state="Restored", restored=70))
    feed.passes(0, 60)
    feed.passes(63, 117, ukpn=False)
    feed.passes(120, 240)
    assert feed.read().outcome("INCD-1").status == "void"


def test_a_gap_during_the_quiet_hour_voids_the_cut(feed):
    feed.see(0, ukpn())
    feed.see(60, ukpn(state="Restored", restored=58))
    feed.passes(0, 66)
    feed.passes(110, 240)
    assert feed.read().outcome("INCD-1").status == "void"


def test_an_npg_cut_is_one_cut_until_every_postcode_is_back(feed):
    a, b = npg(postcode="NE1 1AA"), npg(postcode="NE1 1AB")
    feed.see(0, a, "npg", "a")
    feed.see(0, b, "npg", "b")
    feed.see(60, npg(status=6, updated=58), "npg", "a")
    feed.see(60, b, "npg", "b")
    feed.passes(0, 60)
    r = feed.read()
    assert len(r.cuts) == 1 and r.outcome("INCD-9").status == "open"
    feed.see(90, npg(status=6, updated=88), "npg", "a")
    feed.see(90, npg(status=6, updated=88), "npg", "b")
    feed.passes(63, 160)
    assert feed.read().outcome("INCD-9").ended == at(88)


def test_nothing_after_the_cutoff_is_read(feed):
    feed.see(0, ukpn(estimate=240))
    feed.see(90, ukpn(state="Restored", estimate=240, restored=87))
    feed.passes(0, 200)
    r = feed.read(until=80)
    assert [v.state for v in r.cuts["INCD-1"].versions] == ["open"]
    assert r.last_pass <= at(80)


def test_looking_back_gives_what_reading_only_the_past_gives():
    sample = pathlib.Path(__file__).parent.parent / "data" / "sample"
    whole = Recording(sample)
    for hours in (1, 6, 12):
        moment = whole.passes["ukpn"][0] + dt.timedelta(hours=hours)
        past, read = whole.as_of(moment), Recording(sample, until=moment)
        assert past.cuts == read.cuts and past.passes == read.passes and past.until == read.until


def test_a_half_written_line_is_skipped(feed):
    feed.see(0, ukpn())
    with open(feed.folder / "ukpn-2026-12-24.jsonl", "a") as f:
        f.write('{"seen": "2026-12')
    feed.passes(0, 3)
    assert len(feed.read().cuts) == 1


def test_times_with_any_number_of_decimals_are_read():
    from ohmward.timeline import when
    assert when("2026-12-24T13:13:11.75").microsecond == 750_000  # Python 3.10 can't read this by itself
    assert when("2026-12-24T13:13:11.7512345+00:00").microsecond == 751_234
    assert when("2026-12-24T13:13:11Z").utcoffset().total_seconds() == 0
