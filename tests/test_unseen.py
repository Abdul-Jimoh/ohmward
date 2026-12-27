"""The recording the exam is on is read by the exam alone."""
import pytest

from ohmward import measure, miner, replay, rounds, validator

KEY = ["--key", "nobody/nothing", "--netuid", "1", "--network", "test"]


@pytest.mark.parametrize("command, words", [(miner, KEY), (validator, ["open", *KEY]), (validator, ["score", *KEY]),
                                            (validator, ["score"]), (replay, []), (measure, [])])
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
    rounds.refuse_unseen("data/raw")
