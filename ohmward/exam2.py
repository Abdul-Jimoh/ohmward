"""The second test on unseen power cuts: can our miner tell which cuts will last?

    python3 -m ohmward.exam2 count --recording FOLDER     how many cuts the unseen recording has. Nothing about any forecast
    python3 -m ohmward.exam2 odds                         how likely a pass is, if unseen cuts are like the published ones (a minute)
    python3 -m ohmward.exam2 open --recording FOLDER      the test. Meant to be run once

The first test (exam.py) was opened on 1 January 2027, so its cuts can't test anything made since. This one uses only cuts
that started on 2 January or later, from a recording nobody has looked at. Every half hour we ask about each cut that is
off and counts by the pay rule, once for each of 3, 4 and 6 hours that it hasn't passed.

WHAT COUNTS AS A PASS, written on 1 January 2027, before any of these cuts had begun:

  The miner's average cost (`lasting.cost`, where a sure and wrong "back soon" costs 5 for every 3 that a sure and wrong
  "it will last" costs) is lower than each rival's at 3 hours, at 4 hours, at 6 hours, and over all three together.
  And over all three together it is still lower in SURE of the redraws of the cuts, against each rival.

  The rivals are the company's own estimate turned into a chance, which is the reference (`lasting.reference`), and how
  often past cuts of the same age lasted (`forecast.usual_chance`).

  It is passed if all of that holds, failed if the miner is behind some rival over all three lines together, and undecided
  otherwise. The plain squared error is printed as well and decides nothing.

WHEN IT IS OPENED: at 800 settled cuts, or once 14 January is over with whatever there is by then, unless that is fewer
than 400: then the result is undecided.

EVERYTHING IS FROZEN: FROZEN is a fingerprint of this file's rule, the score, the reference, the miner and everything they
learned from. If one of them changes, the test won't open.
"""
import argparse
import datetime as dt
import functools
import hashlib
import pathlib
import random

from . import exam, forecast, lasting, longcut
from .timeline import UTC, Recording

UNSEEN_FROM = dt.datetime(2027, 1, 2, tzinfo=UTC)
LAST_MOMENT = dt.datetime(2027, 1, 15, tzinfo=UTC)  # the end of 14 January; nothing recorded later is read
ENOUGH, TOO_FEW = 800, 400
SURE, DRAWS = 0.90, 4000
RIVALS = ("company", "past cuts")
FROZEN = "4afe5a6983249e13"
HERE = pathlib.Path(__file__).parent


def fingerprint():
    data = [f for folder in ("practice", "exam") for f in sorted((lasting.ROOT / "data" / folder).iterdir()) if not f.name.startswith(".")]
    code = [HERE / f for f in ("exam.py", "timeline.py", "scoring.py", "forecast.py", "model.py", "lasting.py", "longcut.py", "reference.json", "longcut.json")]
    said = [hashlib.sha256(f.read_bytes()).hexdigest() for f in code + data]
    rule = pathlib.Path(__file__).read_text().replace(f'FROZEN = "{FROZEN}"', "")
    return hashlib.sha256("\n".join([*said, rule]).encode()).hexdigest()[:16]


def info(cut, moment):
    """What a round's list would say about this cut, as far as the miner reads it."""
    v = cut.at(moment)
    return {"started": cut.started.isoformat(), "estimate": v.estimate.isoformat() if v.estimate else None, "cause": cut.cause(moment),
            "reference": {str(h): lasting.reference(cut, moment, h) for h in lasting.open_lines(cut.started, moment)}}


def mark(rows, even=False):
    """{line: {cut: {forecast: cost added up, "asks": how many}}}. rows: [(cut id, line, lasted, {forecast: percent})]."""
    cost = (lambda p, y: (100 * y - p) ** 2) if even else lasting.cost
    out = {h: {} for h in lasting.LINES}
    for cut, line, lasted, said in rows:
        t = out[line].setdefault(cut, {"asks": 0, **dict.fromkeys(said, 0)})
        t["asks"] += 1
        for k, p in said.items():
            t[k] += cost(p, lasted)
    return out


def together(marks):
    out = {}
    for by_cut in marks.values():
        for c, x in by_cut.items():
            t = out.setdefault(c, dict.fromkeys(x, 0))
            for k in x:
                t[k] += x[k]
    return out


def verdict(marks, draws=DRAWS):
    every = together(marks)
    ahead = lambda by_cut, r: bool(by_cut) and exam.average(by_cut, r) > exam.average(by_cut, "model")
    if not all(ahead(every, r) for r in RIVALS):
        return "failed"
    if all(ahead(by_cut, r) for by_cut in marks.values() for r in RIVALS) and all(exam.better(every, r, draws=draws)[1] >= SURE for r in RIVALS):
        return "passed"
    return "undecided"


def report(marks):
    for name, by_cut in [*((f"beyond {h} hours", marks[h]) for h in lasting.LINES), ("all three together", together(marks))]:
        if not by_cut:
            print(f"\n{name}: nothing to score")
            continue
        print(f"\n{name}: {sum(x['asks'] for x in by_cut.values())} asks about {len(by_cut)} cuts")
        for k in (*RIVALS, "model"):
            line = f"  {k:<11}{exam.average(by_cut, k):>8.0f}"
            if k != "model":
                saved, sure = exam.better(by_cut, k)
                line += f"   our miner is {abs(saved):.0f} {'better' if saved > 0 else 'worse'}, ahead in {sure:.0%} of redraws"
            print(line)


def settled(recording):
    return sum(recording.outcome(c.id, asked=c.versions[0].seen).status == "settled" for c in recording.cuts.values()
               if c.network != "nged" and c.started >= UNSEEN_FROM and c.counts())


def refuses(have, now):
    return have < ENOUGH and now < LAST_MOMENT


def odds(rows, cuts, runs=150, draws=150):
    """{result: how often}, if this many unseen cuts were drawn from the published ones."""
    marks, r, out = mark(rows), random.Random(1), dict.fromkeys(("passed", "undecided", "failed"), 0)
    ids = sorted({c for by_cut in marks.values() for c in by_cut})
    for _ in range(runs):
        drawn = r.choices(ids, k=cuts)
        out[verdict({h: {i: by[c] for i, c in enumerate(drawn) if c in by} for h, by in marks.items()}, draws)] += 1 / runs
    return out


def left_out():
    """The same rows from the published recordings, each cut forecast by what the other blocks of time teach."""
    lessons, past = longcut.lessons(), lasting.known_cuts()
    block = {cut.id: b for b, cut, *_ in lessons}
    weights, known = {}, {}
    for k in range(longcut.BLOCKS):
        weights[k] = longcut.fit([(x, y) for b, _, _, _, y, _, x in lessons if b != k])
        known[k] = [x for x in past if block.get(x[0].id) != k]
    return [(cut.id, line, y, {"company": p, "past cuts": round(100 * forecast.usual_chance(known[b], cut, moment, line)),
                               "model": longcut.chance(weights[b], x)}) for b, cut, moment, line, y, p, x in lessons]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=("count", "odds", "open"))
    ap.add_argument("--recording", help="the unseen recording, for count and open")
    a = ap.parse_args()
    if a.do == "odds":
        rows = left_out()
        report(mark(rows))
        for cuts in (TOO_FEW, ENOUGH):
            print(f"\n{cuts} cuts: " + ", ".join(f"{k} {v:.0%}" for k, v in odds(rows, cuts).items()))
        return
    if not a.recording:
        ap.error("say which recording")
    unseen = Recording(a.recording, until=LAST_MOMENT, unseen=True)
    have = settled(unseen)
    print(f"settled {have} of {ENOUGH} needed")
    if a.do == "count":
        return
    if refuses(have, dt.datetime.now(UTC)):
        raise SystemExit("not enough cuts yet, so nothing was opened")
    if fingerprint() != FROZEN:
        raise SystemExit("something that was frozen has changed, so nothing was opened")
    past = lasting.known_cuts()
    usual = functools.cache(lambda cut, moment, line: round(100 * forecast.usual_chance(past, by_id[cut], moment, line)))
    by_id, rows = unseen.cuts, []
    for cut, moment, _, beyond in exam.asks(unseen, UNSEEN_FROM, lasting.LINES):
        said = longcut.answer(about := info(cut, moment), moment)
        rows += [(cut.id, h, y, {"company": about["reference"][str(h)], "past cuts": usual(cut.id, moment, h), "model": said[str(h)]})
                 for h, y in beyond.items() if y is not None]
    report(mark(rows))
    print("\nThe plain squared error, which decides nothing:")
    report(mark(rows, even=True))
    print("\nTHE TEST IS", "UNDECIDED: too few cuts" if have < TOO_FEW else verdict(mark(rows)).upper())


if __name__ == "__main__":
    main()
