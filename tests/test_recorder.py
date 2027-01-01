"""The recorder writes a line when something happened, and only then."""
import importlib.util
import json
import pathlib

import pytest

spec = importlib.util.spec_from_file_location("record", pathlib.Path(__file__).resolve().parent.parent / "recorder" / "record.py")
record = importlib.util.module_from_spec(spec)
spec.loader.exec_module(record)


@pytest.fixture
def see(tmp_path, monkeypatch):
    monkeypatch.setattr(record, "RAW", tmp_path)
    last = {}

    def go(*rows):
        monkeypatch.setattr(record, "fetch", lambda _: list(rows))
        return record.one_pass("npg", last)[1]
    go.lines = lambda: [json.loads(x)["row"] for f in tmp_path.glob("npg-*.jsonl") for x in f.read_text().splitlines()]
    return go


def row(status, updated):
    return {"reference": "INCD-1", "incidentid": 1, "customerstagesequence": 1, "postcode": "S1", "incidentstatus": status, "updatedate": updated}


def test_a_clock_that_moves_by_itself_isnt_written_down(see):
    assert [see(row(5, t)) for t in ("10:00", "10:03", "10:06")] == [1, 0, 0]


def test_the_time_a_cut_was_marked_restored_is_kept(see):
    see(row(5, "10:00")), see(row(5, "10:03")), see(row(6, "10:06")), see(row(6, "10:09"))
    assert [(r["incidentstatus"], r["updatedate"]) for r in see.lines()] == [(5, "10:00"), (6, "10:06")]


def test_a_row_that_leaves_is_written_once(see):
    assert [see(row(5, "10:00")), see(), see()] == [1, 1, 0] and see.lines()[-1] is None


def test_a_restart_doesnt_write_everything_again(see):
    see(row(5, "10:00"))
    assert record.replay("npg") == {record.key_of(row(5, ""), record.SOURCES["npg"][1]): record.digest(row(5, "11:00"))}
