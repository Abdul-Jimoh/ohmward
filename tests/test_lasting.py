"""The question "will it last?": its score, and a reference that repeating the company's estimate can't beat."""

import pytest
from conftest import at, ukpn

from ohmward import forecast, lasting


@pytest.mark.parametrize("true", range(1, 100))
def test_your_honest_chance_is_the_best_answer(true):
    expected = lambda said: true * lasting.cost(said, True) + (100 - true) * lasting.cost(said, False)
    assert min(range(101), key=expected) == true


def test_a_sure_wrong_back_soon_costs_5_for_every_3_of_a_sure_wrong_it_will_last():
    assert (lasting.cost(0, True), lasting.cost(100, False)) == (25_000, 15_000)
    assert lasting.cost(100, True) == lasting.cost(0, False) == 0


def test_the_published_table_comes_from_the_published_recordings():
    assert lasting.table(lasting.known_cuts()) == lasting.published()


def test_what_the_company_says_about_a_line(feed):
    feed.see(0, ukpn("A", estimate=200))
    feed.passes(0, 240)
    cut = feed.read().cuts["A"]
    say = lambda line, minute: lasting.SAYS[lasting.says(cut.at(at(minute)), cut.started, line, at(minute))]
    assert [say(line, 10) for line in (3, 4, 6)] == ["after", "before", "before"]
    assert say(4, 200) == "nothing"  # its time has come and the power is still off


def test_repeating_the_companys_estimate_is_the_reference_whatever_it_says(feed):
    """The reference depends on nothing but the company's estimate, the line and the cut's age."""
    feed.see(0, ukpn("A", estimate=200, customers=40, calls=3))
    feed.see(0, ukpn("B", estimate=230, customers=900, calls=70))
    feed.passes(0, 100)
    a, b = (feed.read().cuts[c] for c in "AB")
    for line in (4, 6):
        assert lasting.reference(a, at(60), line) == lasting.reference(b, at(64), line)
    assert lasting.open_lines(a.started, at(181)) == [4, 6]


def test_the_table_reads_only_the_past_at_the_age_asked_about(feed):
    """A past cut is counted by what the company said at that age, not by what it said later."""
    feed.see(0, ukpn("A", estimate=100))
    feed.see(90, ukpn("A", estimate=300))
    feed.see(250, ukpn("A", "Restored", restored=248))
    feed.passes(0, 400)
    recording = feed.read()
    made = lasting.table(forecast.lives(recording, recording.last_pass))
    early, later = made["4"][6], made["4"][20]  # half an hour in, and 100 minutes in
    assert early == [75, 50, 50] and later == [50, 75, 50]
