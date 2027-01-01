"""The cheats against rules 3, where miners answer "will it last?". Takes about ten minutes.

    python3 -m ohmward.attack3            every table
    python3 -m ohmward.attack3 quick      a few runs of each, to see it work

One owner enters under many names. How much of the pay do they win? Each run is two weeks of hourly rounds on 70 cuts a day,
drawn again, with repeats, from the cuts in data/practice and data/exam. "Stormy" draws each day's cuts from one five-hour
stretch, so that they behave alike. The reference and our example miner were made without the cuts they are asked about.

The owners with a model are made up: they move the reference 20%, 15% or 10% of the way to the truth and then err by about 10
points of their own. The owner with no model plays against our example miner. Everything goes through the real pay code.

Each table compares the pay rule (`pay.switch`: nothing until a lead is proven) with the one we turned down (`pay.growing`:
part of the pay from two thirds of the way to proven, growing with the square of the rest of the way). Smaller runs of starting
at a half and at three quarters came out the same way.
"""
import collections
import functools
import multiprocessing
import os
import random
import sys

from . import forecast, lasting, longcut, pay

SKILL = {"best": 0.20, "second": 0.15, "weakest": 0.10}
OWN_ERROR = 10  # percentage points, drawn once for each owner, cut and line
NUDGE = 10
OFFSETS = [sign * m for m in (1, 2, 3, 5, 7, 10, 15, 20, 30, 40) for sign in (1, -1)]  # points, one for each name
PER_DAY, DAYS, RUNS, STRETCH = 70, 14, 24, 5
RULES = (pay.switch, pay.growing(2 / 3, 2))


@functools.cache
def real_cuts():
    """[[(hour counted from midnight before the first ask, line, reference, lasted, example miner, past cuts, hour of the recording)]], a list for each cut."""
    rows, past = longcut.lessons(), lasting.known_cuts()
    block = {cut.id: b for b, cut, *_ in rows}
    weights = [longcut.fit([(x, y) for b, _, _, _, y, _, x in rows if b != k]) for k in range(longcut.BLOCKS)]
    known = [[x for x in past if block.get(x[0].id) != k] for k in range(longcut.BLOCKS)]
    cuts = {}
    for b, cut, moment, line, lasted, reference, x in rows:
        if moment.minute == 0:
            cuts.setdefault(cut.id, []).append((int(moment.timestamp() // 3600), line, reference, lasted, longcut.chance(weights[b], x),
                                                round(100 * forecast.usual_chance(known[b], cut, moment, line))))
    out = []
    for c in sorted(cuts):
        first = min(a[0] for a in cuts[c])
        out.append([(a[0] - first // 24 * 24, *a[1:], first) for a in cuts[c]])
    return out


def clip(p):
    return min(100, max(0, round(p)))


def weeks(r, stormy, days):
    """{day: [(hour, cut, line, reference, lasted, example, past cuts)]}"""
    real, out, stretches = real_cuts(), {d: [] for d in range(days)}, collections.defaultdict(list)
    for asks in real:
        stretches[asks[0][-1] // STRETCH].append(asks)
    storms = [v for _, v in sorted(stretches.items()) if len(v) >= 5]
    for d in range(days):
        if stormy and d % stormy == 0:
            storm = r.choice(storms)
        for n, asks in enumerate(r.choices(storm if stormy else real, k=PER_DAY)):
            for hour, *rest, _ in asks:
                if d + hour // 24 < days:
                    out[d + hour // 24].append((d * 24 + hour, f"{d}-{n}", *rest))
    return {d: sorted(v) for d, v in out.items()}


def play(seed, owner, trick, names=1, renew="", stormy=0, days=DAYS, honest=None):
    """What `pay.board` needs, with `owner` answering under this many names.

    Tricks with a model: "one name"; "nudged" and "moved 10 either way" (each name's answers moved at random); "1 apart";
    "taking turns" (each name only in its own rounds); "joining late" (one after another through the day); "splitting" (each
    name uses the model on its own share of the cuts).
    With none: "late" and "soon" (100% or 0% on each name's own share of the cuts); "random"; "offsets" (the reference moved by
    the same amount every time, different for each name); "past cuts" (half the reference, half how often past cuts lasted, both
    free to work out, moved by a fixed amount for each name but the first); "one constant"; "company"; "always late"; "always soon".
    renew: "daily" registers every name again each day, "losers" only those behind the reference so far.
    honest: who else plays. Left out, the other two owners, or our example miner against an owner with no model.
    """
    r = random.Random(f"{seed} {owner} {trick}")
    luck = functools.cache(lambda *k: r.gauss(0, 1))
    whose, coin = functools.cache(lambda cut: r.randrange(names)), functools.cache(lambda *k: r.choice((-1, 1)))
    if honest is None:
        honest = ["example"] if owner == "nobody" else [o for o in SKILL if o != owner]
    model = lambda o, c, line, ref, y: clip(ref + SKILL[o] * (100 * y - ref) + OWN_ERROR * luck(o, c, line))
    born, lead, out = [0] * names, [0] * names, {}
    for day, asks in sorted(weeks(random.Random(seed), stormy, days).items()):
        for j in range(names):
            if renew == "daily" or renew == "losers" and lead[j] <= 0:
                born[j], lead[j] = day, 0
        out[day] = []
        for hour, c, line, ref, y, example, past in asks:
            said = {o: example if o == "example" else model(o, c, line, ref, y) for o in honest}
            turn = [j for j in range(names) if trick != "taking turns" or j == hour % names]
            if trick == "joining late":
                turn = turn[:1 + hour % 24 * names // 24]
            for j in turn:
                mine = whose(c) == j
                if owner == "nobody":
                    p = {"late": 100 if mine else ref, "soon": 0 if mine else ref, "random": ref + 15 * luck(j, c, line), "offsets": ref + OFFSETS[j % 20],
                         "past cuts": (ref + past) / 2 + (OFFSETS[j % 20] if j else 0), "one constant": ref + 3, "company": ref,
                         "always late": 100, "always soon": 0}[trick]
                elif trick == "splitting":
                    p = model(owner, c, line, ref, y) if mine else ref
                else:
                    p = model(owner, c, line, ref, y) + (j if trick == "1 apart" else NUDGE * luck(j, c, line) if trick == "nudged" and j else
                                                         NUDGE * coin(j, c, line) if trick == "moved 10 either way" and j else 0)
                p = clip(p)
                lead[j] += lasting.cost(ref, y) - lasting.cost(p, y)
                said[f"{owner} {j}.{born[j]}"] = p
            out[day].append((c, ref, y, said))
    return out


def shares(days, rule=pay.switch):
    """{owner: share of pay}, adding up an owner's names."""
    out = collections.Counter()
    for h, m in pay.board(days, rule).items():
        out[h.split()[0]] += m["share"]
    return out


def average(*what, runs=RUNS, rule=pay.switch, **how):
    got = [shares(play(seed, *what, **how), rule) for seed in range(runs)]
    return {o: sum(x[o] for x in got) / runs for o in got[0]}


NO_MODEL = [("nobody", t, 20, w) for t, w in (
    ("late", "losers"), ("late", "daily"), ("soon", "losers"), ("random", ""), ("random", "losers"), ("random", "daily"), ("offsets", ""),
    ("offsets", "losers"), ("offsets", "daily"), ("past cuts", ""), ("past cuts", "losers"))] + [
    ("nobody", t, 1) for t in ("past cuts", "one constant", "company", "always late", "always soon")]
TABLES = {
    "An owner with no model, against our example miner": (NO_MODEL, {}),
    "An owner with no model and nobody else there": ([r for r in NO_MODEL if r[1] in ("random", "offsets", "past cuts")], {"honest": []}),
    "An owner with a model, against two others": ([(o, "one name", 1) for o in SKILL] + [
        (o, t, 20) for o in SKILL for t in ("nudged", "moved 10 either way", "taking turns")] + [
        ("second", "splitting", 20), ("second", "1 apart", 20), ("second", "joining late", 20, "daily"), ("second", "joining late", 20, "losers")], {}),
    "Stormy": ([(o, "one name", 1) for o in SKILL] + [
        ("best", "taking turns", 20, "losers"), ("second", "joining late", 20, "losers"), ("weakest", "joining late", 20, "losers"),
        ("second", "moved 10 either way", 20), ("nobody", "late", 20, "losers"), ("nobody", "random", 20, "losers"),
        ("nobody", "offsets", 20), ("nobody", "offsets", 20, "losers"), ("nobody", "past cuts", 20, "losers")], {"stormy": 1}),
    "Storms that last three days": ([("second", "one name", 1), ("second", "joining late", 20, "losers"), ("nobody", "offsets", 20),
                                     ("nobody", "offsets", 20, "losers"), ("nobody", "past cuts", 20, "losers")], {"stormy": 3}),
    "Four weeks instead of two": ([("nobody", "offsets", 20), ("nobody", "offsets", 20, "losers"), ("nobody", "past cuts", 20, "losers"),
                                   ("nobody", "past cuts", 1)], {"days": 28}),
}


def _run(job):
    what, how, seed = job
    days = play(seed, *what, **how)
    return [(s[what[0]], s["example"]) for s in (shares(days, rule) for rule in RULES)]


def main():
    runs = 4 if "quick" in sys.argv else RUNS
    real_cuts()  # once here, so the copies below start with it
    with multiprocessing.get_context("fork").Pool(max(1, (os.cpu_count() or 2) - 1)) as pool:
        for title, (rows, how) in TABLES.items():
            print(f"\n{title}\n{'':<46}{'nothing until proven':>22}{'grows with proof':>20}{'(our miner':>14}{'and there)':>12}")
            got = pool.map(_run, [(row, how, seed) for row in rows for seed in range(runs)], 1)
            for k, (owner, trick, names, *renew) in enumerate(rows):
                mine, cells = got[k * runs:(k + 1) * runs], []
                for rule in (0, 1):
                    x = [m[rule][0] for m in mine]
                    mean = sum(x) / runs
                    cells.append(f"{mean:.0%} +-{2 * sum((v - mean) ** 2 for v in x) ** 0.5 / runs:>3.0%}")
                label = f"{'no model' if owner == 'nobody' else owner}, {'' if names == 1 else f'{names} names, '}{trick}" + {"daily": ", all new daily", "losers": ", losers replaced"}.get("".join(renew), "")
                ours = "".join(f"{sum(m[rule][1] for m in mine) / runs:>12.0%}" for rule in (0, 1)) if owner == "nobody" and how.get("honest") is None else ""
                print(f"{label:<46}{cells[0]:>22}{cells[1]:>20}{ours}", flush=True)


if __name__ == "__main__":
    main()
