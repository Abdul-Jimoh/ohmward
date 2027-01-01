"""The test that decides whether a model is worth paying for, on power cuts nobody here has looked at.

    python3 -m ohmward.exam count --recording FOLDER      how many cuts the unseen recording has. Nothing about any one cut or forecast
    python3 -m ohmward.exam practice                      the same sums inside the practice recording, held out in turn
    python3 -m ohmward.exam odds                          how likely each result is, if unseen cuts are like the practice ones
    python3 -m ohmward.exam open --recording FOLDER       the exam. Meant to be run once

Every half hour we ask about each cut that is off and counts by the pay rule (`Cut.counts`), and every ask counts the same, as in the pay rule. Averaging a cut's
asks first would give the short cuts more weight per ask, which rewards guessing short. All forecasts, the reference
included, know only the practice recording, which stops where the unseen cuts start.

WHAT COUNTS AS A PASS, written before the unseen recording was opened:

  When it ends       The model's average miss is lower than each rival's: the company's own estimate, that estimate
                     moved by its usual error, and the reference.
  Lasts beyond 3, 6  The model's average squared error is lower than each rival's at 3 hours, at 6 hours, and over
                     both together. The rivals are the company's estimate turned into its best chance, and the reference.

  A question is passed if that holds and, against each rival, still holds in SURE of the redraws of the cuts (for the
  second question, over both limits together). The exam is passed if either question is. It is failed if the model is
  behind some rival on both. Anything between is undecided.

WHEN IT IS OPENED: once there are 400 settled cuts, 25 cuts that lasted over 3 hours and 15 over 6. It was 100 settled
until 26 December, when only the number of unseen cuts was known (10): in a simulation from the practice cuts, 100 would
miss a real gain of the size seen there about three times in four, and 400 about one time in five (one in four after the
change of 27 December below: `exam odds`). 5 January is the last
day recorded for it. If there are still too few cuts then, the result is undecided.

An end stands once the power has been back for an hour, as in the pay rule. This was decided on 27 December, before the
exam was opened. The forecasts were then taught the same meaning of "ended" and frozen again.

THE MODEL IS FROZEN: FROZEN is a fingerprint of model.py, forecast.py and the practice recording, byte for byte, and of
every forecast and answer on the practice cuts. If one changes, it no longer matches and the exam won't open. It doesn't
cover the code in this file: the pass rule (NEEDED, SURE, RIVALS, LAST_MOMENT) and how the company's and the shifted
estimate are read (`Known.ends`). For those, compare this file with the git history.
"""
import argparse
import copy
import datetime as dt
import hashlib
import pathlib
import random

from . import forecast, model, scoring
from .timeline import MAX_GAP, OPEN, UTC, Recording

UNSEEN_FROM = dt.datetime(2026, 12, 26, 13, 26, tzinfo=UTC)
ASK_EVERY = dt.timedelta(minutes=30)
LIMITS = (3, 6)  # hours
NEEDED = {"settled": 400, "over 3 hours": 25, "over 6 hours": 15}
DRAWS = 4000
SURE = 0.90
LAST_MOMENT = dt.datetime(2027, 1, 6, tzinfo=UTC)  # the end of 5 January; nothing recorded later is read
FROZEN = "c03e4694198fe07b"  # 27 December 2026
RIVALS = {"end": ("company", "shifted", "reference"), "beyond": ("company", "reference")}


def clip(t, ask):
    return min(max(t, ask), ask + scoring.HORIZON)


def alone(recording, cut, moment):
    """The recording as it stood at a moment, with only this cut in it."""
    small = copy.copy(recording)
    small.cuts = {cut.id: cut}
    return small.as_of(moment)


def settle(recording, cut, ask, limit):
    """(was it still off at the limit, when it ended) by the pay rule, for one ask. None where the record can't say.

    The record is read as it stood when a round with this horizon would close, so long and short cuts get the same wait.
    One thing goes beyond the pay rule: if the network said "restored" by the limit but we lost the exact end, the answer
    is still "not off". Dropping those would lose short cuts and keep long ones, which rewards guessing long. The end
    question can't be mended that way, so there a gap still loses some cuts that ended in it.
    """
    closes = limit + scoring.SETTLING
    if recording.last_pass < closes:
        return None, None
    then = alone(recording, cut, closes)
    if not then.cuts or then.last_pass < closes - MAX_GAP:
        return None, None
    o = scoring.outcomes({"locks_at": ask.isoformat(), "horizon_at": limit.isoformat(), "closes_at": closes.isoformat(),
                          "rules": scoring.RULES, "cuts": [cut.id]}, then)[cut.id]
    if "ended" in o:
        return o["status"] == "outlasted", dt.datetime.fromisoformat(o["ended"])
    versions, end = then.cuts[cut.id].versions, then.outcome(cut.id, asked=ask)
    if not end.back or not (end.stood or all(v.state != OPEN for v in versions if v.seen > end.back)):
        return None, None  # never back, or off again and we can't say whether it had been back for an hour
    said = next(v.ended for v in versions if v.seen == end.back)
    return (False if end.back <= limit or (said and said <= limit) else None), None


def asks(recording, since=None, lines=LIMITS):
    """[(cut, moment, end or None, {limit: lasted beyond it or None})]. The end is capped as in the pay rule."""
    out = []
    for cut in recording.cuts.values():
        if cut.network == "nged" or not cut.counts() or (since and cut.started < since):
            continue
        moment = dt.datetime.fromtimestamp(-(-cut.versions[0].seen.timestamp() // 1800) * 1800, UTC)
        while moment <= cut.versions[-1].seen or (cut.versions[-1].state == OPEN and moment <= recording.last_pass):
            o = recording.outcome(cut.id, asked=moment)
            if cut.at(moment).state == OPEN and not (o.status == "settled" and o.ended <= moment):
                _, end = settle(recording, cut, moment, moment + scoring.HORIZON)
                beyond = {}
                for h in lines:
                    limit = cut.started + dt.timedelta(hours=h)
                    beyond[h] = settle(recording, cut, moment, limit)[0] if moment < limit else None
                out.append((cut, moment, end, beyond))
            moment += ASK_EVERY
    return out


class Known:
    """Everything the forecasts may use: past cuts, and what they lead each forecast to say."""

    def __init__(self, past):
        self.past, self.model = past, model.Model(past)
        done = [(c, last, (c.at(last) or c.versions[0]).estimate) for c, last, ended in past if ended]
        self.shift, self.length = forecast.usual_shift(done), forecast.usual_length(done)

    def ends(self, cut, moment):
        shown, reference = cut.at(moment).estimate, forecast.guess(self.past, cut, moment)
        shifted = shown + self.shift if shown else cut.started + self.length
        return {"company": shown or reference, "shifted": max(shifted, moment + forecast.SOONEST),
                "reference": reference, "model": self.model.end(cut, moment)}

    def chances(self, cut, moment, h):
        return {"company": forecast.company_chance(self.past, cut, moment, h),
                "reference": forecast.usual_chance(self.past, cut, moment, h), "model": self.model.chance(cut, moment, h)}


def fingerprint(known, asked):
    """The same for the same files, on any machine: ends to the minute, chances to three decimals."""
    here = pathlib.Path(__file__).parent
    files = [here / "model.py", here / "forecast.py", *sorted((here.parent / "data" / "practice").iterdir())]
    said = [hashlib.sha256(f.read_bytes()).hexdigest() for f in files if not f.name.startswith(".")]
    for cut, moment, end, beyond in asked:
        ends = [f"{k} {t:%d %H:%M}" for k, t in known.ends(cut, moment).items()]
        chances = [f"{h} {k} {p:.3f}" for h in beyond if moment < cut.started + dt.timedelta(hours=h) for k, p in known.chances(cut, moment, h).items()]
        said.append(f"{cut.id} {moment:%d %H:%M} {end} {beyond} " + ", ".join(ends + chances))
    return hashlib.sha256("\n".join(sorted(said)).encode()).hexdigest()[:16]


def frozen(practice, known):
    return fingerprint(known, asks(practice)) == FROZEN


def mark(asked, known_for):
    """{question: {cut: {forecast: loss added up over its asks, "asks": how many}}}. The loss is minutes off for the
    end, and squared error for a chance."""
    raw = {q: {} for q in ("end", *LIMITS)}
    for cut, moment, end, beyond in asked:
        known = known_for(cut)
        if end:
            losses = {k: abs((clip(t, moment) - end).total_seconds()) / 60 for k, t in known.ends(cut, moment).items()}
            raw["end"].setdefault(cut.id, []).append(losses)
        for h, lasted in beyond.items():
            if lasted is not None:
                raw[h].setdefault(cut.id, []).append({k: (p - lasted) ** 2 for k, p in known.chances(cut, moment, h).items()})
    return {q: {c: {"asks": len(v)} | {k: sum(x[k] for x in v) for k in v[0]} for c, v in by.items()} for q, by in raw.items()}


def average(by_cut, name):
    return sum(x[name] for x in by_cut.values()) / sum(x["asks"] for x in by_cut.values())


def better(by_cut, rival, seed=1, draws=DRAWS):
    """(average loss saved against a rival, share of redraws in which the model still wins). Whole cuts are redrawn, not
    asks: twenty asks about one long cut are one piece of evidence."""
    saved = [x[rival] - x["model"] for x in by_cut.values()]
    r = random.Random(seed)
    wins = sum(sum(r.choices(saved, k=len(saved))) > 0 for _ in range(draws))
    return average(by_cut, rival) - average(by_cut, "model"), wins / draws


def report(marks):
    for q, by_cut in marks.items():
        if not by_cut:
            print(f"\n{q}: nothing to score yet")
            continue
        what = "when it ends: minutes off" if q == "end" else f"lasts beyond {q} hours: squared error of the chance"
        print(f"\n{what}, {sum(x['asks'] for x in by_cut.values())} asks about {len(by_cut)} cuts")
        for k in [*RIVALS["end" if q == "end" else "beyond"], "model"]:
            line = f"  {k:<11}{average(by_cut, k):>8.{1 if q == 'end' else 4}f}"
            if k != "model":
                saved, sure = better(by_cut, k)
                line += f"   the model is {abs(saved):.{1 if q == 'end' else 4}f} {'better' if saved > 0 else 'worse'}, ahead in {sure:.0%} of redraws"
            print(line)


def verdict(marks, draws=DRAWS):
    """{question: "passed", "behind" or "ahead, not surely"} and the exam's result, by the rule at the top."""
    both = {}
    for h in LIMITS:
        for c, x in marks[h].items():
            total = both.setdefault(c, dict.fromkeys(x, 0))
            for k in x:
                total[k] += x[k]
    out = {}
    for question, main, every in (("end", marks["end"], [marks["end"]]), ("beyond", both, [both, *(marks[h] for h in LIMITS)])):
        rivals = RIVALS[question]
        if not all(every) or any(average(by_cut, r) <= average(by_cut, "model") for by_cut in every for r in rivals):
            out[question] = "behind"
        elif all(better(main, r, draws=draws)[1] >= SURE for r in rivals):
            out[question] = "passed"
        else:
            out[question] = "ahead, not surely"
    result = "passed" if "passed" in out.values() else "failed" if set(out.values()) == {"behind"} else "undecided"
    return out, result


def counts(recording, since):
    """How many cuts there are. Says nothing about any one cut, or about how any forecast did. A few settled cuts are never
    scored: they ended before the first half hour we ask at, or a gap hid the answer (on practice, 62 of 73 have a scored end).
    A long cut counts only if we could ask about it in time: some are first listed when already off for hours."""
    out = dict.fromkeys(NEEDED, 0)
    for cut in recording.cuts.values():
        if cut.network == "nged" or cut.started < since or not cut.counts():
            continue
        out["settled"] += recording.outcome(cut.id, asked=cut.versions[0].seen).status == "settled"
    asked = asks(recording, since)
    for h in LIMITS:
        out[f"over {h} hours"] = len({cut.id for cut, _, _, beyond in asked if beyond[h]})
    return out


def refuses(have, now):
    """Too early to open: too few cuts, and more may still come."""
    return now < LAST_MOMENT and any(have[n] < NEEDED[n] for n in NEEDED)


def held_out(recording, blocks=6):
    """Marks inside one recording: each block of time is forecast by what the others teach."""
    past = forecast.lives(recording, recording.last_pass)
    asked = asks(recording, since=min(p[0] for p in recording.passes.values() if p))
    order = sorted({(c.started, c.id) for c, *_ in asked})
    block = {id: i * blocks // len(order) for i, (_, id) in enumerate(order)}
    known = [Known([x for x in past if block.get(x[0].id) != b]) for b in range(blocks)]
    return mark(asked, lambda cut: known[block[cut.id]])


def odds(marks, cuts, runs=200, draws=200):
    """{result: how often it comes out}, if this many unseen cuts were drawn from the practice ones we could
    score, settled or not. Good to about 6 points."""
    ids, r = sorted(set().union(*marks.values())), random.Random(1)
    out = dict.fromkeys(("passed", "undecided", "failed"), 0)
    for _ in range(runs):
        drawn = r.choices(ids, k=cuts)
        out[verdict({q: {i: by[c] for i, c in enumerate(drawn) if c in by} for q, by in marks.items()}, draws)[1]] += 1 / runs
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=("count", "practice", "odds", "open"))
    ap.add_argument("--recording", help="the unseen recording, for count and open")
    a = ap.parse_args()
    practice = Recording("data/practice")
    if a.do == "practice":
        marks = held_out(practice)
        report(marks)
        print("\nby the exam's rule:", "; ".join(f"{q}: {v}" for q, v in verdict(marks)[0].items()))
        return
    if a.do == "odds":
        marks = held_out(practice)
        for cuts in (100, 200, NEEDED["settled"]):
            print(f"{cuts} cuts: " + ", ".join(f"{k} {v:.0%}" for k, v in odds(marks, cuts).items()))
        return
    if not a.recording:
        ap.error("say which recording")
    unseen = Recording(a.recording, until=LAST_MOMENT, unseen=True)
    have = counts(unseen, UNSEEN_FROM)
    for name, n in have.items():
        print(f"{name:<14}{n:>5} of {NEEDED[name]} needed")
    if a.do == "open":
        short = any(have[n] < NEEDED[n] for n in NEEDED)
        if refuses(have, dt.datetime.now(UTC)):
            raise SystemExit("not enough cuts yet, so nothing was opened")
        known = Known(forecast.lives(practice, practice.last_pass))
        if not frozen(practice, known):
            raise SystemExit("the forecasts are not the ones that were frozen, so nothing was opened")
        marks = mark(asks(unseen, UNSEEN_FROM), lambda cut: known)
        report(marks)
        questions, result = verdict(marks)
        print("\n" + "; ".join(f"{q}: {v}" for q, v in questions.items()))
        print("THE EXAM IS", "UNDECIDED: too few cuts" if short else result.upper())


if __name__ == "__main__":
    main()
