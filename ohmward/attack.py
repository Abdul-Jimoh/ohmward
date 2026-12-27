"""One owner, many names: how much of the pay do extra names win? Takes a minute or two.

    python3 -m ohmward.attack

The rounds, the cuts and how they ended are real, from data/practice. The miners are made up: three owners whose models
remove 35%, 30% and 25% of the reference's miss and then make errors of their own. One of them enters under many names.
The last table is different: an owner with no model at all, against our real example miner.
The answers go through the same pay code as real rounds, under rules 2 and, to compare, under rules 1. What the numbers
show is how the rule behaves when some miners are better than others, not how good any real miner is.
"""
import datetime as dt
import functools
import os
import random
from concurrent.futures import ProcessPoolExecutor

from . import replay, rounds, scoring

SKILL = {"best": 0.35, "second": 0.30, "weakest": 0.25}  # the share of the reference's miss each owner's model removes
OWN_ERROR = 60   # minutes, drawn once for each owner, cut and six hours
NUDGE = 45       # minutes, for names "nudged at random"
RUNS = 96
TRICKS = {"one name": (1,), "3 minutes apart": (5, 20), "nudged at random": (5, 20), "taking turns": (5, 20), "random guesses": (5, 20)}
SPLITS = 20


@functools.cache
def real_rounds():
    """[(round, answers, outcomes)] for the eight-hour, hourly rounds of the practice recording that closed."""
    minutes = lambda m: dt.timedelta(minutes=m)
    done, board = replay.replay("data/practice", minutes(60), minutes(60), scoring.HORIZON)
    return [(r, a, board["rounds"][r["id"]]["outcomes"]) for r, a in done if board["rounds"][r["id"]]["closed"]]


def miners(seed, owner, trick, names):
    """[(round, answers, outcomes)] with every owner answering, and `owner` doing so under this many names.

    Names "taking turns" all run the same model, but each is reachable only in its own rounds, so it isn't asked in others.
    """
    r = random.Random(seed)
    error = functools.cache(lambda *who_and_when: r.gauss(0, 1))
    honest = [o for o in SKILL if o != owner]
    entered = honest + [f"{owner} {j}" for j in range(names)]
    out = []
    for i, (round_, _, outcome) in enumerate(real_rounds()):
        answers = {h: {} for h in entered}
        for c, info in round_["cuts"].items():
            reference = dt.datetime.fromisoformat(info["reference"])
            end = dt.datetime.fromisoformat(outcome[c].get("ended", info["reference"]))
            model = lambda o: (end - reference) * SKILL[o] + dt.timedelta(minutes=OWN_ERROR * error(o, c, i // 6))
            for o in honest:
                answers[o][c] = reference + model(o)
            for j in range(names):
                minutes = 3 * j if trick == "3 minutes apart" else 0 if trick == "taking turns" or not j else NUDGE * error(j, c, i // 6)
                nudge = dt.timedelta(minutes=minutes)
                answers[f"{owner} {j}"][c] = reference + (nudge if trick == "random guesses" else model(owner) + nudge)
        listed = [h for h in entered if trick != "taking turns" or h in honest or int(h.split()[1]) == i % names]
        out.append(({**round_, "miners": sorted(listed)}, {h: answers[h] for h in listed}, outcome))
    return out


def no_model(seed, guess, names):
    """[(round, answers, outcomes)]: the real example miner, against an owner who only repeats a guess ("always-late" or
    "always-soon"). Each name says it on its own part of the cuts and repeats the reference on the rest."""
    r = random.Random(seed)
    mine = functools.cache(lambda cut: r.randrange(names))
    out = []
    for round_, said, outcome in real_rounds():
        answers = {"example": said["simple"], **{f"guesser {j}": {} for j in range(names)}}
        for c in round_["cuts"]:
            for j in range(names):
                answers[f"guesser {j}"][c] = said[guess if mine(c) == j else "baseline"][c]
        out.append(({**round_, "miners": sorted(answers)}, answers, outcome))
    return out


def shares(judged, rules):
    """{owner: share of pay}, adding up an owner's names."""
    out = dict.fromkeys(sorted({h.split()[0] for r, *_ in judged for h in r["miners"]}), 0.0)
    for h, m in scoring.scoreboard([({**r, "rules": rules}, a, o) for r, a, o in judged])["miners"].items():
        out[h.split()[0]] += m["share"]
    return out


def run(job):
    owner, trick, names, seed = job
    judged = miners(seed, owner, trick, names)
    return [shares(judged, rules) for rules in (1, 2)]


def run_no_model(job):
    return [shares(no_model(*job), rules)["guesser"] for rules in (1, 2)]


def average(owner, trick, names, runs=RUNS, each=map):
    """[{owner: share} under rules 1, the same under rules 2], averaged over the runs, and twice the standard error of
    `owner`'s average under rules 2."""
    got = list(each(run, [(owner, trick, names, seed) for seed in range(runs)]))
    old, new = ({o: sum(x[i][o] for x in got) / len(got) for o in SKILL} for i in (0, 1))
    return old, new, 2 * (sum((x[1][owner] - new[owner]) ** 2 for x in got) ** 0.5) / len(got)


def main():
    print(f"share of the pay, average of {RUNS} runs over {len(real_rounds())} real rounds\n")
    print(f"{'':<42}{'rules 1: that owner':>21}{'rules 2: that owner':>21}{'best / second / weakest':>26}")
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) - 2)) as pool:
        each = functools.partial(pool.map, chunksize=4)
        for owner in SKILL:
            for trick, counts in TRICKS.items():
                if trick == "random guesses" and owner != "weakest":
                    continue
                for names in counts:
                    old, new, margin = average(owner, trick, names, each=each)
                    label = f"{owner} owner, " + ("one name" if names == 1 else f"{names} names, {trick}")
                    print(f"{label:<42}{old[owner]:>21.0%}{new[owner]:>15.0%} +-{margin:>3.0%}{' / '.join(f'{x:.0%}' for x in new.values()):>26}")
        first = [max(new.values()) for _, new in each(run, [("best", "one name", 1, seed) for seed in range(RUNS)])]
        print(f"\nwith one name each, whoever did best in a run took {sum(first) / RUNS:.0%} of its pay under rules 2, on average")
        print(f"\nan owner with no model against our example miner, average of {SPLITS} random splits of the cuts among the names")
        for guess in ("always-late", "always-soon"):
            for names in (1, 5, 20):
                old, new = zip(*pool.map(run_no_model, [(seed, guess, names) for seed in range(SPLITS)]))
                print(f"{guess + f', {names} name' + 's' * (names > 1):<42}{sum(old) / SPLITS:>21.0%}{sum(new) / SPLITS:>15.0%}"
                      f"   from {min(new):.0%} to {max(new):.0%}")


if __name__ == "__main__":
    main()
