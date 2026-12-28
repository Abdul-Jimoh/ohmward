"""The recording the exam is on is read by the exam alone."""
import pathlib
import shutil

import pytest

from ohmward import exam, measure, miner, model, replay, rounds, timeline, validator
from ohmward.timeline import Recording

KEY = ["--key", "nobody/nothing", "--netuid", "1", "--network", "test"]


@pytest.mark.parametrize("command, words", [(miner, KEY), (validator, ["open", *KEY]), (validator, ["score", *KEY]),
                                            (validator, ["score"]), (replay, []), (measure, []), (model, [])])
def test_no_command_but_the_exam_reads_it(command, words, monkeypatch):
    monkeypatch.setattr("sys.argv", ["x", *words, "--recording", "data/local/london"])
    with pytest.raises(SystemExit, match="unseen"):
        command.main()


def test_a_link_doesnt_get_round_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "london").mkdir()
    (tmp_path / "other").mkdir()
    (tmp_path / "raw").symlink_to(tmp_path / "london")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "London").symlink_to(tmp_path / "other")
    for folder in ("london", "raw", "sub/London", str(tmp_path / "raw")):
        with pytest.raises(SystemExit):
            rounds.refuse_unseen(folder)
    rounds.refuse_unseen("other")


def test_a_copy_of_the_repo_kept_under_a_folder_called_london_still_works(tmp_path, monkeypatch):
    (tmp_path / "london" / "repo" / "data" / "raw").mkdir(parents=True)
    monkeypatch.chdir(tmp_path / "london" / "repo")
    monkeypatch.setattr(timeline, "ROOT", pathlib.Path.cwd().resolve())
    rounds.refuse_unseen("data/raw")


@pytest.mark.parametrize("inside, typed", [("", "."), ("sub", ".."), ("", "../London")])
def test_standing_inside_it_doesnt_get_round_it(tmp_path, monkeypatch, inside, typed):
    (tmp_path / "London" / "sub").mkdir(parents=True)
    monkeypatch.chdir(tmp_path / "London" / inside)
    with pytest.raises(SystemExit, match="unseen"):
        Recording(typed)


def test_the_exam_itself_can_read_it(tmp_path, monkeypatch, capsys):
    """With the practice recording under that name, since nothing here may touch the real one."""
    shutil.copytree(timeline.ROOT / "data" / "practice", tmp_path / "london")
    with pytest.raises(SystemExit):
        Recording(tmp_path / "london")
    monkeypatch.setattr("sys.argv", ["exam", "count", "--recording", str(tmp_path / "london")])
    exam.main()
    assert "settled" in capsys.readouterr().out
