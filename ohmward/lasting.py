"""The question miners are paid for: will this power cut last beyond 3, 4 and 6 hours?

    python3 -m ohmward.lasting      work out the reference table again from the published recordings and compare

An answer is a chance in whole percent, 0 to 100, for each line a cut hasn't passed yet. Hours count from when the company
says the cut began. 4 hours is about how long a closed fridge keeps food safe.

THE SCORE (`cost`, lower is better) is a squared error that leans towards caution. Giving your honest chance is always the
best you can do. Being sure and wrong costs 25,000 for "it will be back soon" and 15,000 for "it will last": 5 to 3, because
a false "back soon" is what loses the stock. It is built from shops that act at different chances: those that would already
act on a chance below one half count LEAN times as much as the rest.

THE REFERENCE (`reference`) is the company's own estimate, turned into a chance. The company only ever gives a time, so what
it says about a line is one of three things: back before it, back after it, or nothing current. A published table,
reference.json, says how often past cuts of the same age went on past the line when the company was saying the same. It was
made once from data/practice and data/exam and doesn't change, so repeating the company's estimate is repeating the
reference, and earns exactly nothing.

All sums are in whole numbers, so every validator gets the same answer.
"""
import datetime as dt
import functools
import json
import pathlib

from . import forecast
from .timeline import Recording

LINES = (3, 4, 6)  # hours after the cut began
LEAN = 3
STEP = 5           # minutes of a cut's age, between one row of the table and the next
SAYS = ("before", "after", "nothing")
ROOT = pathlib.Path(__file__).resolve().parent.parent
TABLE = pathlib.Path(__file__).with_name("reference.json")


def cost(said, lasted):
    """What an answer of `said` percent costs once we know. 0 is perfect; see the top for the worst."""
    low, high = min(said, 50), max(said, 50)
    if lasted:
        return LEAN * ((100 - low) ** 2 - 2500) + (100 - high) ** 2
    return LEAN * low ** 2 + high ** 2 - 2500


def says(version, started, line, moment):
    """What the company is saying about a line, 0 to 2 in SAYS."""
    if not version or not version.estimate or version.estimate <= moment:
        return 2
    return int(version.estimate - started > dt.timedelta(hours=line))


def percent(true, all_):
    """A share in whole percent, pulled towards one half by one cut. Never 0 or 100."""
    return min(99, max(1, (200 * true + 100 + all_ + 1) // (2 * (all_ + 1))))


def table(past):
    """{line: [[percent for each of SAYS] for each STEP of a cut's age]}. past: what `forecast.lives` returns."""
    out = {}
    for line in LINES:
        limit, rows = dt.timedelta(hours=line), []
        known = [(c, last) for c, last, ended in past if c.counts() and (ended or last - c.started > limit)]
        for k in range(line * 60 // STEP):
            age, tally = dt.timedelta(minutes=k * STEP), [[0, 0] for _ in SAYS]
            for c, last in known:
                if last - c.started > age:
                    at = c.started + age
                    t = tally[says(c.at(at) or c.versions[0], c.started, line, at)]
                    t[0] += last - c.started > limit
                    t[1] += 1
            rows.append([percent(*t) for t in tally])
        out[str(line)] = rows
    return out


def look_up(table_, cut, moment, line):
    age = max(0, int((moment - cut.started).total_seconds() // 60)) // STEP
    return table_[str(line)][age][says(cut.at(moment), cut.started, line, moment)]


@functools.cache
def published():
    return json.loads(TABLE.read_text())


def reference(cut, moment, line):
    """The chance, in percent, that matching earns nothing for."""
    return look_up(published(), cut, moment, line)


def open_lines(started, moment):
    """The lines a cut hasn't passed yet."""
    return [h for h in LINES if moment < started + dt.timedelta(hours=h)]


def known_cuts():
    """`forecast.lives` of the two published recordings, each cut once."""
    out = {}
    for folder in ("practice", "exam"):
        recording = Recording(ROOT / "data" / folder)
        for life in forecast.lives(recording, recording.last_pass):
            out.setdefault(life[0].id, life)
    return list(out.values())


def main():
    made = table(known_cuts())
    text = json.dumps(made, separators=(",", ":")).replace("]],", "]],\n") + "\n"
    if not TABLE.exists():
        TABLE.write_text(text)
        print("written")
    print("the published table matches" if made == published() else "THE PUBLISHED TABLE IS DIFFERENT")
    print(f"\nchance of lasting beyond each line, when the company says back: {', '.join(SAYS)}")
    for line in LINES:
        for age in range(0, line * 60, 60):
            print(f"  {line} hours, {age // 60} h into the cut: " + " ".join(f"{p:>4}%" for p in made[str(line)][age // STEP]))


if __name__ == "__main__":
    main()
