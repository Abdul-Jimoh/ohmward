"""The hourly runner, against a stand-in for scripts/testnet.sh that starts real processes."""
import fcntl
import os
import signal
import subprocess
import sys
import time

import pytest

from ohmward import hourly

STAND_IN = """#!/usr/bin/env bash
RUN=data/local/testnet
case $1 in
miners)
  xargs kill < $RUN/pids 2>/dev/null
  : > $RUN/pids
  for i in a b c; do
    nohup {python} -c "$(cat miner.py)" ohmward.miner > /dev/null 2>&1 & echo $! >> $RUN/pids
    echo "simple miner $i on port 1" > $RUN/$i.log
  done
  echo x >> starts ;;
round)
  echo x >> tries
  case "$(cat mood)" in
    hang) sleep 60 ;;
    fail) echo "the recording stopped"; exit 1 ;;
    *) d=data/testnet/rounds/$(wc -l < tries | tr -d ' '); mkdir -p $d; cp mood $d/sealed.json ;;
  esac ;;
esac
"""
ALL = '{"a": {"sealed": "x"}, "b": {"sealed": "x"}, "c": {"sealed": "x"}}'
ONE_SILENT = '{"a": {"sealed": "x"}, "b": {"sealed": null}, "c": {"sealed": "x"}}'


@pytest.fixture
def testnet(tmp_path):
    (tmp_path / "scripts").mkdir()
    script = tmp_path / "scripts" / "testnet.sh"
    script.write_text(STAND_IN.replace("{python}", sys.executable))
    script.chmod(0o755)
    (tmp_path / "miner.py").write_text("import time; time.sleep(60)")
    h = hourly.Hourly(tmp_path)

    def hour(mood):
        (tmp_path / "mood").write_text(mood)
        h.hour()
        return (h.run / "rounds.log").read_text().splitlines()[-1]
    h.go = hour
    h.starts = lambda: len((tmp_path / "starts").read_text().split())
    yield h
    for i in h.miners():
        os.kill(int(i), signal.SIGKILL)


def test_miners_are_started_once_and_left_alone_while_they_answer(testnet):
    assert "sealed by 3 of 3" in testnet.go(ALL) and "sealed by 3 of 3" in testnet.go(ALL)
    assert testnet.starts() == 1 and len(testnet.miners()) == 3


def test_a_miner_that_died_is_started_again(testnet):
    testnet.go(ALL)
    os.kill(int(testnet.miners()[0]), signal.SIGKILL)
    testnet.go(ALL)
    assert testnet.starts() == 2 and len(testnet.miners()) == 3


def test_miners_that_are_alive_but_dont_answer_are_started_again(testnet):
    assert "sealed by 2 of 3" in testnet.go(ONE_SILENT)
    testnet.go(ALL)
    assert testnet.starts() == 2


def test_other_peoples_miners_dont_hide_that_ours_is_silent(testnet):
    crowd = ONE_SILENT[:-1] + ', "stranger": {"sealed": "x"}}'
    assert "sealed by 3 of 4" in testnet.go(crowd)
    testnet.go(ALL[:-1] + ', "stranger": {"sealed": null}}')  # and a silent stranger is no reason to restart ours
    testnet.go(ALL)
    assert testnet.starts() == 2


def test_a_miner_that_ignores_being_stopped_doesnt_stay_behind(testnet):
    (testnet.root / "miner.py").write_text("import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)")
    testnet.go(ONE_SILENT)
    time.sleep(0.5)  # long enough for them to start ignoring it
    old = testnet.miners()
    testnet.go(ALL)
    alive = subprocess.run(["ps", "-o", "pid=", "-p", ",".join(old)], capture_output=True, text=True).stdout.split()
    assert len(old) == 3 and not alive and len(testnet.miners()) == 3


def test_a_log_that_cant_be_written_doesnt_stop_the_rounds(testnet):
    testnet.go(ALL)
    before = testnet.rounds()
    (testnet.run / "rounds.log").chmod(0o444)
    testnet.hour()
    assert len(testnet.rounds()) == len(before) + 1


def test_a_round_that_hangs_is_given_up_and_the_next_one_runs(testnet, monkeypatch):
    testnet.go(ALL)
    monkeypatch.setattr(hourly, "ROUND_LIMIT", 0.5)
    start = time.time()
    assert "NO ROUND" in testnet.go("hang") and time.time() - start < 10
    assert "still going after" in (testnet.run / "rounds.log").read_text()
    monkeypatch.setattr(hourly, "ROUND_LIMIT", 20)
    assert "sealed by 3 of 3" in testnet.go(ALL)


def test_a_round_that_fails_says_so_with_the_reason_in_the_log(testnet):
    assert "NO ROUND" in testnet.go("fail")
    assert "the recording stopped" in (testnet.run / "rounds.log").read_text()


def test_another_programs_process_is_never_stopped(testnet):
    """A reboot can leave the file behind, and its numbers may belong to something else by then."""
    other = subprocess.Popen(["sleep", "60"])
    try:
        (testnet.run / "pids").write_text(f"{other.pid}\n")
        assert testnet.miners() == []
        testnet.go(ALL)
        assert other.poll() is None and len(testnet.miners()) == 3
    finally:
        other.kill()
        other.wait()


def test_miners_outlive_ctrl_c(testnet):
    """Ctrl-C goes to every process in the terminal's group, so the miners must not be in it."""
    testnet.go(ALL)
    assert all(os.getpgid(int(i)) != os.getpgid(0) for i in testnet.miners())


def test_a_second_copy_refuses_to_start(tmp_path, monkeypatch):
    (tmp_path / "ohmward").mkdir()
    (tmp_path / "data" / "testnet").mkdir(parents=True)
    (tmp_path / "data" / "testnet" / "netuid").write_text("1")
    monkeypatch.setattr(hourly, "__file__", str(tmp_path / "ohmward" / "hourly.py"))
    first = open(hourly.Hourly(tmp_path).run / "hourly.lock", "w")
    fcntl.flock(first, fcntl.LOCK_EX)
    with pytest.raises(SystemExit, match="already running"):
        hourly.main()
