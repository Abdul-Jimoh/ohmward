"""Replay real, recorded power cuts through the pay rule. No chain, no install: python3 is enough.

    python3 -m ohmward.replay

Rounds are opened at past moments. Each miner is given only what had been recorded by then, and is scored on what the
power companies published later. Because the outcomes already exist, a replay tests the pay rule; it is not evidence
that a forecast was made in advance. The rounds in data/rounds/ are: their answers were sealed first.
"""
import argparse
import collections
import datetime as dt

from . import forecast, model, rounds, scoring
from .timeline import Recording


def cast(round_, recording, moment):
    """The example miners, three cheats, and the company's own estimate repeated as it stands.

    The last one is a check on the reference itself: if it earns, the reference is worse than a number anyone can read.
    """
    reference = {c: dt.datetime.fromisoformat(x["reference"]) for c, x in round_["cuts"].items()}
    simple = {c: t for c, t in model.ends(forecast.lives(recording, moment), recording, moment).items() if c in reference}
    easy = sorted(reference, key=lambda c: reference[c])[:max(1, len(reference) // 3)]
    shown = {c: recording.cuts[c].at(moment).estimate or t for c, t in reference.items()}
    return {
        "baseline": reference,
        "company-estimate": shown,
        "simple": simple,
        "copier": {c: t + dt.timedelta(minutes=i % 3 - 1) for i, (c, t) in enumerate(simple.items())},
        "always-soon": {c: moment + forecast.SOONEST for c in reference},
        "always-late": {c: moment + dt.timedelta(hours=12) for c in reference},
        "easy-cuts-only": {c: simple[c] for c in easy},
    }


def replay(folder, every, warmup, horizon):
    read = rounds.reader(folder)
    whole = Recording(folder)
    moment = min(p[0] for p in whole.passes.values() if p) + warmup
    done = []
    while moment + horizon + scoring.SETTLING <= whole.last_pass:
        past = read(moment)
        round_ = rounds.make(past, moment, [], dt.timedelta(0), dt.timedelta(0), horizon)
        if round_["cuts"]:
            answers = cast(round_, past, moment)
            round_["miners"] = sorted(answers)
            done.append((round_, answers))
        moment += every
    return done, scoring.pay(done, read)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recording", default="data/practice")
    ap.add_argument("--every", type=int, default=60, help="minutes between rounds")
    ap.add_argument("--warmup", type=int, default=60, help="minutes recorded before the first round")
    ap.add_argument("--horizon", type=int, default=int(scoring.HORIZON.total_seconds() // 60), help="minutes ahead each round looks")
    a = ap.parse_args()
    rounds.refuse_unseen(a.recording)
    done, board = replay(a.recording, *(dt.timedelta(minutes=m) for m in (a.every, a.warmup, a.horizon)))
    if not done:
        raise SystemExit("the recording is too short to replay")
    paid = [r["outcomes"] for r in board["rounds"].values() if r["closed"]]
    c = collections.Counter(o["status"] for outcomes in paid for o in outcomes.values())
    distinct = {k for outcomes in paid for k, o in outcomes.items() if "ended" in o}
    print(f"{len(paid)} round{'s' * (len(paid) != 1)} on recorded cuts, opened {done[0][0]['opened_at'][:16]} to {done[-1][0]['opened_at'][:16]} UTC"
          + (f" ({len(done) - len(paid)} more pay nothing: we weren't recording when they closed)" if len(paid) < len(done) else ""))
    print(f"each miner was asked {sum(c.values())} times about {len(distinct)} different cuts that count: "
          f"{c['ended']} ended in time, {c['outlasted']} outlasted the horizon, {c['void']} don't count\n")
    print(f"{'miner':<18}{'minutes closer than the reference':>34}{'lead / chance':>16}{'by day':>9}{'share of pay':>15}")
    for h, m in sorted(board["miners"].items(), key=lambda x: (-x[1]["share"], -x[1]["minutes_closer"])):
        print(f"{h:<18}{m['minutes_closer']:>34.1f}{m['times_chance'] or 0:>16.1f}{m['times_chance_by_day'] or 0:>9.1f}{m['share']:>15.1%}" + (f"   shares with {', '.join(m['same_as'])}" if m["same_as"] else ""))
    if paid and not any(m["share"] for m in board["miners"].values()):
        print(f"\nNobody is paid: a lead has to be {scoring.PROOF} times what chance would give, and {scoring.PROOF_BY_DAY} times when each "
              "day's cuts are added together, which takes at least a week.")


if __name__ == "__main__":
    main()
