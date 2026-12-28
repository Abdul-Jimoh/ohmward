"""Seal a round on testnet every hour, on the hour, until stopped.

    python -m ohmward.hourly        Ctrl-C stops the rounds and leaves the miners running

Needs `scripts/testnet.sh make` to be done and the recorder running (python3 recorder/record.py). What happens is written
to data/local/testnet/rounds.log. Before each round, miners that have died are started again, and so are miners that didn't
all answer the last one. A round that hangs is given up after ROUND_LIMIT, so it can't stop the ones after it.
It keeps a Mac from falling asleep by itself. Closing the lid still stops it, and those rounds are missed.
"""
import datetime as dt
import fcntl
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import time

MINERS = 3
START_LIMIT = 400  # seconds; scripts/testnet.sh gives each miner 90
ROUND_LIMIT = 600


class Hourly:
    def __init__(self, root):
        self.root = pathlib.Path(root)
        self.run = self.root / "data" / "local" / "testnet"
        self.run.mkdir(parents=True, exist_ok=True)
        self.restart = False

    def say(self, text):
        line = f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M:%S} UTC  {text}"
        print(line, flush=True)
        with open(self.run / "rounds.log", "a") as f:
            f.write(line + "\n")

    def testnet(self, what, limit):
        """Runs scripts/testnet.sh, output to the log. In its own session, so that Ctrl-C here doesn't reach the miners."""
        with open(self.run / "rounds.log", "a") as log:
            p = subprocess.Popen(["scripts/testnet.sh", what], cwd=self.root, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                 start_new_session=True)
        try:
            return p.wait(limit) == 0
        except subprocess.TimeoutExpired:
            self.say(f"'{what}' was still going after {limit:g} seconds, so it was stopped")
            return False
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()

    def miners(self):
        """Process ids of our miners that are alive. An id left from before a reboot may be another program's by now."""
        try:
            ids = (self.run / "pids").read_text().split()
        except FileNotFoundError:
            return []
        command = lambda i: subprocess.run(["ps", "-p", i, "-o", "command="], capture_output=True, text=True).stdout
        return [i for i in ids if "ohmward.miner" in command(i)]

    def start_miners(self):
        # testnet.sh stops every id in this file before it starts new ones, so only our own may be left in it
        (self.run / "pids").write_text("".join(i + "\n" for i in self.miners()))
        self.say("starting the miners")
        if not self.testnet("miners", START_LIMIT):
            self.say("the miners didn't all start")

    def sealed(self, before):
        """(answers sealed, miners asked) in the round made since `before`, or None if there is none."""
        new = sorted(self.rounds() - before)
        try:
            answers = json.loads((new[-1] / "sealed.json").read_text())
        except (IndexError, FileNotFoundError, ValueError):
            return None
        return sum(bool(a["sealed"]) for a in answers.values()), len(answers)

    def rounds(self):
        folder = self.root / "data" / "testnet" / "rounds"
        return set(folder.iterdir()) if folder.exists() else set()

    def hour(self):
        if self.restart or len(self.miners()) < MINERS:
            self.start_miners()
        before = self.rounds()
        finished = self.testnet("round", ROUND_LIMIT)
        got = self.sealed(before)
        if not finished or got is None:
            self.say("NO ROUND this hour; the reason is above in rounds.log")
        else:
            self.say(f"round sealed by {got[0]} of {got[1]} miners")
        self.restart = finished and (got is None or got[0] < MINERS)


def main():
    root = pathlib.Path(__file__).resolve().parent.parent
    if not (root / "data" / "testnet" / "netuid").exists():
        raise SystemExit("no subnet yet: run scripts/testnet.sh make")
    hourly = Hourly(root)
    lock = open(hourly.run / "hourly.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # let go by itself when this process ends, however it ends
    except BlockingIOError:
        raise SystemExit("already running: a second copy would seal every round twice")
    if shutil.which("caffeinate"):
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())], start_new_session=True)
    try:
        while True:
            try:
                hourly.hour()
            except Exception as x:  # whatever goes wrong in one hour, the next one is tried
                hourly.say(f"NO ROUND this hour: {type(x).__name__}: {x}")
            time.sleep(3600 - time.time() % 3600)
    except KeyboardInterrupt:
        hourly.say("stopped; the miners are still running (scripts/testnet.sh stop ends them)")
        sys.exit(0)


if __name__ == "__main__":
    main()
