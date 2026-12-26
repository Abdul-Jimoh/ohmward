"""One model for both questions: when the power comes back, and whether a cut lasts beyond 3 and 6 hours.

    python3 -m ohmward.model      fit the curve to the practice recording and print it

It learns the chance that a cut ends in each stretch of its life, given what the network was showing when we asked.
Multiplying those out gives the chance it is still off at any later time. The end time we answer with is where that
chance passes one half; the chance of lasting beyond 3 hours is read straight off. Cuts still running, or whose end we
lost, teach it only that they lasted as long as we saw. Plain Python, so anyone can refit it without installing anything.

The curve has four weights: a constant, how long the cut has lasted, whether the company's estimate is near, and night.
Fault type, customers, calls, network and a missing or passed estimate were tried and didn't help on held-out cuts. Nor
did forecast wind, gusts and rain, over 40 calm hours; there was no lightning to learn from. The
curve alone was no better than the reference, so the answer is the average of the curve, the reference and the company.
"""
import argparse
import bisect
import datetime as dt
import math

from .forecast import SOONEST, company_chance, guess, lives, minute, usual_chance
from .timeline import LONDON, OPEN, Recording

EDGES = [x / 2 for x in range(9)] + [5, 6, 7, 8, 10, 12, 15, 18, 24, 36, 48]  # hours into a cut
ASK_EVERY = dt.timedelta(minutes=60)  # moments in a past cut's life it is taught at
PULL = 1.0  # how hard weights are pulled to zero
NAMES = ["always", "age", "near_estimate", "night"]


def hours(delta):
    return delta.total_seconds() / 3600


def situation(cut, moment):
    """What was on show when we asked. Nothing later is used."""
    estimate = cut.at(moment).estimate
    return {"started": cut.started, "age": hours(moment - cut.started), "estimate": hours(estimate - cut.started) if estimate else None}


def features(s, middle):
    """The numbers the model sees for one stretch of a cut's life, around `middle` hours in."""
    ahead = s["estimate"] is not None and s["estimate"] > s["age"]
    clock = (s["started"] + dt.timedelta(hours=middle)).astimezone(LONDON).hour
    return [1.0, math.log(middle + 0.5), math.exp(-abs(middle - s["estimate"])) if ahead else 0.0, float(clock >= 22 or clock < 7)]


def stretches(age):
    """(from, to) in hours, for the rest of a cut's life."""
    for a, b in zip(EDGES, EDGES[1:]):
        if b > age:
            yield max(a, age), b


def rate(weights, s, a, b):
    """Ends per hour in this stretch."""
    x = sum(w * f for w, f in zip(weights, features(s, (a + b) / 2)))
    return math.exp(min(max(x, -8), 3))


def lessons(past):
    """(features, hours watched, ended here) from [(cut, last known off, whether it ended then)].

    A cut counts about once in each stretch it reaches, shared among the asks made by the stretch's start. (Asks made
    during a stretch add a little: an end weighs 1.1 on average.) Sharing among all of its asks looks the same, but short
    cuts have fewer, so it would weigh a cut by how it turned out and teach guessing short.
    """
    out = []
    for cut, last, ended in past:
        if not cut.counts():
            continue
        total = hours(last - cut.started)
        moment, asks = cut.versions[0].seen, []
        while moment < last and hours(moment - cut.started) < EDGES[-1]:
            if cut.at(moment).state == OPEN:
                asks.append(situation(cut, moment))
            moment += ASK_EVERY
        ages = [s["age"] for s in asks]
        for s in asks:
            for a, b in stretches(s["age"]):
                if a >= total:
                    break
                part = 1 / bisect.bisect_right(ages, a)
                out.append((features(s, (a + b) / 2), part * (min(b, total) - a), part * (ended and total <= b)))
    return out


def solve(m, v):
    m = [row[:] + [x] for row, x in zip(m, v)]
    n = len(v)
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(i + 1, n):
            k = m[r][i] / m[i][i]
            for c in range(i, n + 1):
                m[r][c] -= k * m[i][c]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (m[i][n] - sum(m[i][c] * x[c] for c in range(i + 1, n))) / m[i][i]
    return x


def fit(past, pull=PULL):
    """Weights by Newton's method on a Poisson likelihood, with a penalty on all but the constant."""
    rows, n = {}, len(NAMES)
    for f, watched, ended in lessons(past):  # identical situations add up, which is most of the speed
        f = tuple(round(x, 3) for x in f)
        t = rows.setdefault(f, [0.0, 0.0])
        t[0] += watched
        t[1] += ended
    w = [0.0] * n
    if not rows:
        return [math.log(1 / 3)] + w[1:]  # nothing to learn from yet
    w[0] = math.log(max(sum(t[1] for t in rows.values()), 0.5) / sum(t[0] for t in rows.values()))
    for _ in range(25):
        grad = [0.0 if i == 0 else -pull * w[i] for i in range(n)]
        curve = [[(pull if i and i == j else 1e-9 if i == j else 0.0) for j in range(n)] for i in range(n)]
        for f, (watched, ended) in rows.items():
            mean = watched * math.exp(min(max(sum(a * b for a, b in zip(w, f)), -8), 3))
            for i in range(n):
                grad[i] += (ended - mean) * f[i]
                for j in range(n):
                    curve[i][j] += mean * f[i] * f[j]
        step = solve(curve, grad)
        w = [a + max(-1, min(1, b)) for a, b in zip(w, step)]
        if max(map(abs, step)) < 1e-5:
            break
    return w


def still_off(weights, s, until):
    """The chance a cut that is off at age s["age"] is still off `until` hours after it started."""
    total = 0.0
    for a, b in stretches(s["age"]):
        if a >= until:
            break
        total += rate(weights, s, a, b) * (min(b, until) - a)
    return math.exp(-total)


def usual_end(weights, s):
    """Hours into the cut at which it is as likely to be back as not."""
    need = math.log(2)
    a = s["age"]
    for a, b in stretches(s["age"]):
        r = rate(weights, s, a, b)
        if r * (b - a) >= need:
            return a + need / r
        need -= r * (b - a)
    return EDGES[-1]


class Model:
    """What the example miner knows: past cuts, and a curve fitted to them."""

    def __init__(self, past, pull=PULL):
        self.past, self.weights = past, fit(past, pull)

    def curve_end(self, cut, moment):
        return cut.started + dt.timedelta(hours=usual_end(self.weights, situation(cut, moment)))

    def end(self, cut, moment):
        """When the power comes back: the average of the curve, the reference and the company's estimate."""
        reference = guess(self.past, cut, moment)
        said = [max(t, moment) - moment for t in (self.curve_end(cut, moment), reference, cut.at(moment).estimate or reference)]
        return minute(max(moment + sum(said, dt.timedelta()) / 3, moment + SOONEST))

    def chance(self, cut, moment, hours_in):
        """The chance the cut is still off this many hours after it started: the average of the same three."""
        return (still_off(self.weights, situation(cut, moment), hours_in) + usual_chance(self.past, cut, moment, hours_in)
                + company_chance(self.past, cut, moment, hours_in)) / 3


def ends(past, recording, moment):
    """The miner's answers for a round: every open cut's end."""
    model = Model(past)
    return {cut.id: model.end(cut, moment) for cut in recording.open_at(moment)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recording", default="data/practice")
    recording = Recording(ap.parse_args().recording)
    weights = fit(lives(recording, recording.last_pass))
    print("the curve:", ", ".join(f"{n} {w:.2f}" for n, w in zip(NAMES, weights)))
    for age in (0.5, 1, 2, 4, 8):
        s = {"age": age, "estimate": None, "started": dt.datetime(2027, 1, 1, 9, tzinfo=LONDON)}
        print(f"started at 9:00, off for {age:g} h, no estimate: typically {usual_end(weights, s) - age:.1f} h more; "
              + ", ".join(f"{still_off(weights, s, h):.0%} beyond {h} h" for h in (3, 6) if h > age))


if __name__ == "__main__":
    main()
