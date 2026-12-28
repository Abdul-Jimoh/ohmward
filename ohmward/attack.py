"""One owner, many names: how much of the pay do extra names win? Takes about three minutes.

    python3 -m ohmward.attack

Each run is two weeks of hourly rounds. The cuts, the reference forecasts and how the cuts ended are real, from
data/practice; that recording is 40 hours long, so each day is made by drawing its cuts again at random, with repeats.
A "stormy" fortnight draws each day from one five-hour stretch only, so that the day's cuts behave alike. In the last
table a storm lasts three days, so that three days' cuts do.

The miners are made up: three owners whose models remove 35%, 30% and 25% of the reference's miss and then make errors of
their own. One of them enters under many names. In the last rows an owner with no model at all plays against our real
example miner. The answers go through the same pay code as real rounds, under rules 2 and, to compare, under rules 1.
What the numbers show is how the rule behaves, not how good any real miner is.
"""
import datetime as dt
import functools
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor

from . import replay, scoring

SKILL = {"best": 0.35, "second": 0.30, "weakest": 0.25}  # the share of the reference's miss each owner's model removes
OWN_ERROR = 60   # minutes, drawn once for each owner, cut and five hours
NUDGE = 45       # minutes, for names "nudged"
OFFSETS = [sign * m for m in (1, 3, 6, 10, 20, 30, 45, 60, 90, 120) for sign in (1, -1)]  # minutes, one for each name
DAYS = 14
RUNS = 24
OLD_RUNS = 6     # the old rule is slower to work out, and is here only to compare
STRETCH = 5      # hours
START = dt.datetime(2027, 1, 4, tzinfo=dt.timezone.utc)
APART = dt.timedelta(minutes=57)  # between rounds: the recording has 25 that closed, and they have to fit in one day


def capped(minutes):
    return min(max(minutes, 0), 480)


@functools.cache
def real_cuts():
    """[[(round, reference, end, always late, always soon, our example miner)]], one list for each cut that counts.
    Times are in minutes after the lock, capped as they are scored. From the eight-hour, hourly rounds of the practice recording that closed."""
    hour = dt.timedelta(hours=1)
    done, board = replay.replay("data/practice", hour, hour, scoring.HORIZON)
    closed = [(r, a, board["rounds"][r["id"]]["outcomes"]) for r, a in done if board["rounds"][r["id"]]["closed"]]
    cuts = {}
    for i, (round_, said, outcome) in enumerate(closed):
        lock = dt.datetime.fromisoformat(round_["locks_at"])
        for c, info in round_["cuts"].items():
            if "ended" in outcome[c]:
                times = (dt.datetime.fromisoformat(info["reference"]), dt.datetime.fromisoformat(outcome[c]["ended"]),
                         *(said[m][c] for m in ("always-late", "always-soon", "simple")))
                cuts.setdefault(c, []).append((i, *(capped((t - lock).total_seconds() / 60) for t in times)))
    return [cuts[c] for c in sorted(cuts)]


def fortnight(r, stormy=0, days=DAYS):
    """[(day, round in the day, lock, [(cut, reference, end, late, soon, example)])], drawn with r.
    stormy: how many days each storm lasts, 0 for ordinary days."""
    real = real_cuts()
    stretches = {}
    for asks in real:
        stretches.setdefault(asks[0][0] // STRETCH, []).append(asks)
    out = []
    for day in range(days):
        if stormy and day % stormy == 0:
            storm = stretches[r.choice(sorted(stretches))]
        rounds = {}
        for n, asks in enumerate(r.choices(storm if stormy else real, k=len(real))):
            for i, *times in asks:
                rounds.setdefault(i, []).append((f"{day}-{n}", *times))
        out += [(day, i, START + dt.timedelta(days=day) + i * APART, rounds[i]) for i in sorted(rounds)]
    return out


def play(seed, owner, trick, names, renew="", stormy=0, days=DAYS):
    """[(round, answers, outcomes)] with everyone answering, and `owner` doing so under this many names.

    owner: one of SKILL, or "nobody", who has no model and plays against our example miner.
    trick, for an owner with a model:
      "one name", "3 minutes apart", "nudged"  (each name's answers moved at random)
      "moved 45 either way"  each name's answer to each cut is 45 minutes earlier or later, at random
      "joining late"  every name gives the one model's answers, and they join one after another through the day
      "taking turns"  every name gives the one model's answers, but each can be reached only in its own rounds
      "splitting"     each name uses the model on its own share of the cuts and repeats the reference on the rest
    For "nobody": "late" or "soon", said by each name on its own share of the cuts, with the reference on the rest;
    "random", the reference moved at random for every name; "offsets", the reference moved by the same minutes on every
    cut, different for each name; or "one constant", the reference 10 minutes later wherever it is under 150 minutes away.
    That one was picked by trying it on the same 68 cuts these runs are made of, so it does better here than it should.
    renew: "daily" registers every name again each day, "losers" only those behind the reference so far.
    """
    r = random.Random(f"{seed} {owner} {trick}")
    chance = functools.cache(lambda *what_and_when: r.gauss(0, 1))
    whose = functools.cache(lambda cut: r.randrange(names))
    coin = functools.cache(lambda name, cut: r.choice((-1, 1)))
    honest = ["example"] if owner == "nobody" else [o for o in SKILL if o != owner]
    born, lead, today, out = [0] * names, [0.0] * names, 0, []
    for day, i, lock, cuts in fortnight(random.Random(seed), stormy, days):
        if day != today:
            today = day
            for j in range(names):
                if renew == "daily" or renew == "losers" and lead[j] <= 0:
                    born[j], lead[j] = day, 0.0
        turn = [j for j in range(names) if j == i % names or trick != "taking turns"]
        if trick == "joining late":
            turn = turn[:1 + i * names // 25]
        entered = honest + [f"{owner} {j}.{born[j]}" for j in turn]
        said = {h: {} for h in entered}
        at = lambda m: lock + dt.timedelta(minutes=m)
        for c, reference, end, late, soon, example in cuts:
            model = lambda o: reference + (end - reference) * SKILL[o] + OWN_ERROR * chance(o, c, i // STRETCH)
            for o in honest:
                said[o][c] = at(example if o == "example" else model(o))
            for j in turn:
                if owner == "nobody":
                    guess = {"late": late, "soon": soon}.get(trick, 0) if whose(c) == j else reference
                    answer = (reference + NUDGE * chance(j, c, i // STRETCH) if trick == "random" else
                              reference + 10 * (reference < 150) if trick == "one constant" else
                              reference + OFFSETS[j % len(OFFSETS)] if trick == "offsets" else guess)
                elif trick == "splitting":
                    answer = model(owner) if whose(c) == j else reference
                else:
                    moved = 3 * j if trick == "3 minutes apart" else NUDGE * chance(j, c, i // STRETCH) if trick == "nudged" and j else 0
                    if trick == "moved 45 either way" and j:
                        moved = NUDGE * coin(j, c)
                    answer = model(owner) + moved
                said[f"{owner} {j}.{born[j]}"][c] = at(answer)
                lead[j] += abs(reference - end) - abs(capped(answer) - end)
        round_ = {"id": f"{day}-{i:02}", "locks_at": lock.isoformat(), "horizon_at": at(480).isoformat(), "rules": 2,
                  "miners": sorted(entered), "cuts": {c: {"reference": at(reference).isoformat()} for c, reference, *_ in cuts}}
        out.append((round_, said, {c: {"status": "ended", "ended": at(end).isoformat()} for c, _, end, *_ in cuts}))
    return out


def shares(judged, rules=2):
    """{owner: share of pay}, adding up an owner's names. All zeros if nobody is paid."""
    out = dict.fromkeys(sorted({h.split()[0] for r, *_ in judged for h in r["miners"]}), 0.0)
    for h, m in scoring.scoreboard([({**r, "rules": rules}, a, o) for r, a, o in judged])["miners"].items():
        out[h.split()[0]] += m["share"]
    return out


def average(owner, trick, names, renew="", stormy=0, runs=RUNS, rules=2):
    """{owner: share of pay}, averaged over the runs."""
    got = [shares(play(seed, owner, trick, names, renew, stormy), rules) for seed in range(runs)]
    return {o: sum(x[o] for x in got) / runs for o in got[0]}


def days_until_paid(model, seed, days=28):
    """On which day a newcomer that answers every round first passes the luck test, or None within these days.
    model: the share of the reference's miss it removes, or "example" for our example miner."""
    r = random.Random(f"{seed} {model}")
    chance = functools.cache(lambda *what_and_when: r.gauss(0, 1))
    by_cut, by_day = {}, {}
    for day, i, _, cuts in fortnight(random.Random(seed), days=days):
        for c, reference, end, _, _, example in cuts:
            answer = example if model == "example" else reference + (end - reference) * model + OWN_ERROR * chance(c, i // STRETCH)
            closer = abs(reference - end) - abs(capped(answer) - end)
            by_cut[c] = by_cut.get(c, 0) + closer
            by_day[day] = by_day.get(day, 0) + closer
        if scoring.proven(by_cut, by_day):
            return day + 1
    return None


ROWS = [(owner, "one name", 1) for owner in SKILL] + [
    ("best", "nudged", 20), ("best", "moved 45 either way", 20), ("best", "taking turns", 20),
    ("second", "nudged", 20), ("second", "moved 45 either way", 20), ("second", "taking turns", 20),
    ("second", "joining late", 20, "daily"),
    ("weakest", "nudged", 20), ("weakest", "moved 45 either way", 20), ("weakest", "taking turns", 20)]
NO_MODEL = [("nobody", trick, 20, renew) for trick, renew in (
    ("late", "losers"), ("late", "daily"), ("random", "daily"), ("offsets", ""), ("offsets", "losers"), ("offsets", "daily"))] + [("nobody", "one constant", 1)]
FOUR_WEEKS = [("nobody", "offsets", 20), ("nobody", "one constant", 1)]
STORMY = [(owner, "one name", 1) for owner in SKILL] + [
    ("best", "taking turns", 20, "daily"), ("best", "taking turns", 20, "losers"),
    ("second", "joining late", 20, "daily"), ("second", "joining late", 20, "losers"), ("weakest", "joining late", 20, "losers"),
    ("second", "moved 45 either way", 20),
    ("nobody", "late", 20, "daily"), ("nobody", "offsets", 20, "losers"), ("nobody", "offsets", 20, "daily")]

LONG_STORMS = [("best", "one name", 1), ("second", "one name", 1), ("second", "joining late", 20, "losers"),
               ("nobody", "offsets", 20), ("nobody", "offsets", 20, "losers")]


def _run(job):
    row, seed, stormy, days = job
    judged = play(seed, *row, stormy=stormy, days=days)
    return shares(judged, 1) if seed < OLD_RUNS else None, shares(judged, 2)


def _wait(job):
    return days_until_paid(*job)


def table(rows, stormy, pool, days=DAYS):
    got = list(pool.map(_run, [(row, seed, stormy, days) for row in rows for seed in range(RUNS)], chunksize=2))
    for k, row in enumerate(rows):
        owner, trick, names, *renew = row
        mine = got[k * RUNS:(k + 1) * RUNS]
        old, new = ([x[i][owner] for x in mine if x[i]] for i in (0, 1))
        mean = sum(new) / RUNS
        margin = 2 * sum((x - mean) ** 2 for x in new) ** 0.5 / RUNS
        label = f"{'no model' if owner == 'nobody' else owner}, " + (trick if trick == "one constant" else "one name" if names == 1 else f"{names} names, {trick}")
        label += {"daily": ", all new every day", "losers": ", losers replaced daily"}.get("".join(renew), "")
        print(f"{label:<52}{sum(old) / OLD_RUNS:>8.0%}{mean:>10.0%} +-{margin:>3.0%}{sum(not any(x[1].values()) for x in mine) / RUNS:>18.0%}")


def main():
    real_cuts()  # once here, so the copies below start with it
    head = f"{'':<52}{'rules 1':>8}{'rules 2':>10}{'nobody is paid':>24}"
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) - 1)) as pool:
        print(f"One owner's share of the pay, average of {RUNS} made-up fortnights. Three owners with a model:\n\n{head}")
        table(ROWS, 0, pool)
        print(f"\nAn owner with no model, against our example miner:\n\n{head}")
        table(NO_MODEL, 0, pool)
        print(f"\nThe same over four weeks instead of two:\n\n{head}")
        table(FOUR_WEEKS, 0, pool, days=28)
        print(f"\nStormy: each day's cuts behave alike.\n\n{head}")
        table(STORMY, 1, pool)
        print(f"\nStorms that last three days.\n\n{head}")
        table(LONG_STORMS, 3, pool)
        print("\nThe day a newcomer that answers every hourly round can first be paid (100 newcomers each):\n")
        for model in (0.35, 0.25, 0.15, 0.10, "example"):
            waits = sorted(w or sys.maxsize for w in pool.map(_wait, [(model, seed) for seed in range(100)], chunksize=5))
            shown = lambda w: "29 or later" if w == sys.maxsize else str(w)
            label = "our example miner" if model == "example" else f"removes {model:.0%} of the reference's miss"
            print(f"{label:<42}half of them by day {shown(waits[49])}, nine in ten by day {shown(waits[89])}")


if __name__ == "__main__":
    main()
