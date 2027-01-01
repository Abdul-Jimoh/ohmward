"""When an answer is given, and when it is right."""
from ohmward import early


def test_only_sure_answers_are_given_and_marked():
    rows = [(90, True), (70, False), (30, False), (69, True), (31, True), (50, False)]
    assert early.said(rows) == (2 / 6, 1 / 6, 2 / 3)


def test_nothing_sure_is_nothing_said():
    assert early.said([(50, True), (60, False)]) == (0, 0, 0.0)
