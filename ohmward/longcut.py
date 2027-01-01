"""The example miner for "will it last?": the reference, corrected by what the company says caused the cut.

    python3 -m ohmward.longcut      fit it again to the published recordings, compare, and test it on cuts left out (a minute)

It reads only what the round's list says about a cut, so a miner needs no recording of its own. The company publishes a
cause as soon as it has one, and causes differ: when the power was switched off for safety, or is being routed round the
fault, it is usually back sooner than the company's estimate suggests. This turns the cause, the line, the time left and
how far the company's estimate is from the line into one chance, by logistic regression with its weights pulled to zero.

The weights in longcut.json were fitted once to data/practice and data/exam. Each cut's reference came from a table made
without it. Customers, calls, repair stage, network, and time of day were tried and added nothing on cuts left out.
"""
import collections
import datetime as dt
import functools
import json
import math
import pathlib

from . import exam, lasting, scoring
from .model import solve
from .timeline import Recording

WEIGHTS = pathlib.Path(__file__).with_name("longcut.json")
PULL = 120
BLOCKS = 6
CAUSES = {  # the codes and names the two networks use
    "fuse": ("124", "Primary Fuse Replacement"),
    "street cable": ("47", "108", "129", "U/G LV Mains Repair (Other)", "U/G LV CONSAC Repair", "U/G Service repair"),
    "high-voltage cable": ("52", "61", "U/G HV Mains Repair"),
    "overhead line": ("1", "3", "9", "11", "14", "42", "140", "O/H HV Mains Repair", "O/H LV Mains Repair", "Switchgear O/H HV",
                      "Transformer O/H HV", "LV O/H Plant", "Damaged LV O/H", "O/H Service Repair"),
    "switched off for safety": ("24", "26", "27", "Safety Interruption"),
    "being routed round": ("117", "118", "LV Restoration", "HV Restoration"),
}
GROUP = {code: group for group, codes in CAUSES.items() for code in codes}
NAMES = ["always", "reference", "4 hours", "6 hours", "time left", *CAUSES, *(f"{c}, later line" for c in CAUSES),
         "estimate passed", "estimate after the line", "how far after"]


def features(reference, line, age, cause, estimate):
    """age and estimate in hours since the cut began; estimate is None without one."""
    group, ahead = GROUP.get(cause), estimate is not None and estimate > age
    past = estimate - line if ahead else 0.0
    return [1.0, math.log(reference / (100 - reference)), float(line == 4), float(line == 6), math.log(line - age + 0.25),
            *(float(g == group) for g in CAUSES), *((line - 4) / 2 * (g == group) for g in CAUSES),
            float(estimate is not None and not ahead), float(past > 0), math.tanh(past / 1.5)]


def chance(weights, x):
    """In whole percent, 1 to 99."""
    return min(99, max(1, round(100 / (1 + math.exp(-sum(w * f for w, f in zip(weights, x)))))))


@functools.cache
def published():
    return json.loads(WEIGHTS.read_text())


def answer(info, moment):
    """{line: chance in percent} for one cut, from its entry in a round's list."""
    started = dt.datetime.fromisoformat(info["started"])
    hours = lambda t: (t - started).total_seconds() / 3600
    estimate = hours(dt.datetime.fromisoformat(info["estimate"])) if info["estimate"] else None
    return {line: chance(published(), features(p, int(line), max(0.0, hours(moment)), info["cause"], estimate))
            for line, p in info["reference"].items()}


def fit(rows):
    """Weights from [(features, lasted)], by Newton's method. rows that are the same add up, which is most of the speed."""
    same = {}
    for x, lasted in rows:
        t = same.setdefault(tuple(round(f, 2) for f in x), [0, 0])
        t[0] += 1
        t[1] += lasted
    n = len(NAMES)
    w = [0.0] * n
    for _ in range(30):
        grad = [-PULL * v if i else 0.0 for i, v in enumerate(w)]
        curve = [[(PULL if i else 1e-6) if i == j else 0.0 for j in range(n)] for i in range(n)]
        for x, (count, lasted) in same.items():
            p = 1 / (1 + math.exp(-sum(a * b for a, b in zip(w, x))))
            used = [i for i in range(n) if x[i]]
            for i in used:
                grad[i] += (lasted - count * p) * x[i]
                for j in used:
                    curve[i][j] += count * p * (1 - p) * x[i] * x[j]
        step = solve(curve, grad)
        w = [a + b for a, b in zip(w, step)]
        if max(map(abs, step)) < 1e-6:
            break
    return [round(v, 3) for v in w]


def lessons():
    """[(block, cut, moment, line, lasted, reference, features)] for every half hour of every published cut that counts. Each
    block of time gets a reference made from the others."""
    past = lasting.known_cuts()
    order = {id: i * BLOCKS // len(past) for i, (_, id) in enumerate(sorted((c.started, c.id) for c, *_ in past))}
    tables = [lasting.table([x for x in past if order[x[0].id] != b]) for b in range(BLOCKS)]
    out, done = [], set()
    for folder in ("practice", "exam"):
        recording = Recording(lasting.ROOT / "data" / folder)
        for cut, moment, _, beyond in exam.asks(recording, lines=lasting.LINES):
            if cut.id in done:
                continue
            estimate, age = cut.at(moment).estimate, (moment - cut.started).total_seconds() / 3600
            for line, lasted in beyond.items():
                if lasted is not None:
                    reference = lasting.look_up(tables[order[cut.id]], cut, moment, line)
                    out.append((order[cut.id], cut, moment, line, lasted, reference,
                                features(reference, line, age, cut.cause(moment), (estimate - cut.started).total_seconds() / 3600 if estimate else None)))
        done |= set(recording.cuts)
    return out


def main():
    rows = lessons()
    weights = fit([(x, y) for *_, y, _, x in rows])
    if not WEIGHTS.exists():
        WEIGHTS.write_text(json.dumps(weights) + "\n")
        print("written")
    print("the published weights match" if weights == published() else "THE PUBLISHED WEIGHTS ARE DIFFERENT")
    print(", ".join(f"{n} {w:+.2f}" for n, w in zip(NAMES, weights)))
    by_block = [fit([(x, y) for b, _, _, _, y, _, x in rows if b != k]) for k in range(BLOCKS)]
    by_cut, by_day, saved = collections.Counter(), collections.Counter(), {h: [] for h in lasting.LINES}
    for b, cut, moment, line, lasted, reference, x in rows:
        if moment.minute == 0:
            gain = lasting.cost(reference, lasted) - lasting.cost(chance(by_block[b], x), lasted)
            by_cut[cut.id] += gain
            by_day[moment.date()] += gain
            saved[line].append(gain)
    print(f"\non cuts left out, asked every hour: {sum(map(sum, saved.values())) / sum(map(len, saved.values())):.0f} closer than the reference on average ("
          + ", ".join(f"{h} hours {sum(v) / len(v):.0f}" for h, v in saved.items()) + ")")
    print(f"{scoring.times_chance(by_cut):.1f} times what chance gives over {len(by_cut)} cuts, {scoring.times_chance(by_day):.1f} by day over {len(by_day)} days")


if __name__ == "__main__":
    main()
