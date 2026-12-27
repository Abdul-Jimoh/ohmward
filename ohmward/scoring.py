"""Who gets paid. A pure function of the rounds, the opened answers and the recording.

The rule in two sentences: each day miners are ranked by how much closer they were than the published reference forecast,
over every cut on the list. Each is paid for the minutes it takes off the average answer of those ranked above it (the
first, off the reference), and miners who give the same answers share one payment.

Each round looks HORIZON ahead. A cut still off by then counts as "at least that long", and an answer later than that
means the same thing. A round pays nothing until it closes, one quiet hour after its horizon: before that, the short
cuts have ended and the long ones haven't, which would favour whoever guesses short (or, scored the other way, long).
The recording is always read as it stood at closing, so it doesn't matter when a validator does the sums.

Rounds carry the number of the rules they were published under, and are always scored by those. Rules 2 differ from
1 (a round with no number) in four ways:
  * Pay is for what a miner adds to those ranked above it that day (`added`). Under rules 1 each was paid for its own
    minutes, whatever others had said, so one owner could be paid again for every slightly different name.
  * A cut seen off after the horizon outlasted it, even if we weren't recording at the horizon itself or never learned
    how the cut ended.
  * Customers a network only predicts are off don't make a cut count (`Cut.counts`); under rules 1 they do.
  * An end stands once the power has been back for an hour. Under rules 1 a cut that went off again later, before the
    round closed, counted as never having come back.
"""
import datetime as dt
from statistics import median

from .timeline import MAX_GAP, MIN_CALLS, MIN_CUSTOMERS, OPEN, QUIET

RULES = 2
HORIZON = dt.timedelta(hours=8)
SETTLING = QUIET + MAX_GAP
MISSING = -60.0    # an unanswered cut costs this, so skipping a hard one never beats copying the reference
SAME = 2.0         # minutes; typical difference below this and two miners count as one


def _minutes(a, b):
    return (a - b).total_seconds() / 60


def _time(round_, name):
    return dt.datetime.fromisoformat(round_[name])


def _seen_off_after(horizon, cut, recording):
    """Did our first look at or after the horizon still show the cut off, with no end published before the horizon?"""
    first = next((p for p in recording.passes[cut.network] if p >= horizon), None)
    if first is None or cut.at(first).state != OPEN:
        return False
    last = cut.versions[-1]
    return not (last.ended and last.ended <= horizon)


def outcomes(round_, recording):
    """What each cut on the list came to. `recording` must be cut off at the round's closing time."""
    lock, horizon, closes = (_time(round_, k) for k in ("locks_at", "horizon_at", "closes_at"))
    if recording.until is None or recording.until > closes:
        raise ValueError("read the recording as it stood when the round closed")
    closed = recording.last_pass and recording.last_pass >= closes - MAX_GAP
    new = round_.get("rules", 1) >= 2
    out = {}
    for cut_id in round_["cuts"]:
        void = lambda why: {"status": "void", "why": why}
        if cut_id not in recording.cuts:
            out[cut_id] = void("not in this recording")
            continue
        cut, o = recording.cuts[cut_id], recording.outcome(cut_id, asked=lock if new else None)
        big = cut.counts() if new else recording.biggest(cut_id) >= MIN_CUSTOMERS
        outlasted = {"status": "outlasted", "why": "still off at the horizon", "ended": horizon.isoformat()}
        maybe_back = o.back and o.back <= horizon  # back for an hour or so, as far as we can tell, then off again
        if (new and closed and o.status in ("void", "open") and cut.network != "nged" and big and not maybe_back
                and _seen_off_after(horizon, cut, recording)):
            out[cut_id] = outlasted
        elif o.status == "void":
            out[cut_id] = void(o.why)
        elif o.status == "settled" and o.ended <= lock:
            out[cut_id] = void("it had already ended when answers locked")
        elif o.status == "open" and not closed:
            out[cut_id] = {"status": "open", "why": o.why}
        elif o.status == "open" and cut.versions[-1].state != OPEN and cut.versions[-1].ended <= horizon:
            out[cut_id] = void("restored, but not settled when the round closed")
        elif not big:
            out[cut_id] = void(f"the network never counted {MIN_CUSTOMERS} customers off" if cut.network != "npg" or not new
                               else f"never {MIN_CUSTOMERS} confirmed customers or {MIN_CALLS} calls")
        elif o.status == "settled" and o.ended <= horizon:
            out[cut_id] = {"status": "ended", "why": "", "ended": o.ended.isoformat()}
        elif not any(horizon <= p <= horizon + MAX_GAP for p in recording.passes[cut.network]):
            out[cut_id] = void("we weren't recording at the horizon") if closed else {"status": "open", "why": ""}
        else:
            out[cut_id] = outlasted
    return out


def gains(round_, answers, outcome):
    """{hotkey: {cut: minutes closer than the reference}} over every cut that counts."""
    lock, horizon = _time(round_, "locks_at"), _time(round_, "horizon_at")

    def error(answer, end):
        return abs(_minutes(min(max(answer, lock), horizon), end))

    out = {h: {} for h in round_["miners"]}
    for cut_id, info in round_["cuts"].items():
        if "ended" not in outcome[cut_id]:
            continue
        end = dt.datetime.fromisoformat(outcome[cut_id]["ended"])
        reference = error(dt.datetime.fromisoformat(info["reference"]), end)
        for h in out:
            given = answers.get(h, {}).get(cut_id)
            out[h][cut_id] = MISSING if given is None else round(reference - error(given, end), 3)
    return out


def groups(hotkeys, rounds):
    """Sets of miners whose answers are the same but for noise. rounds: [(round, answers, outcomes)].

    Answers are compared the way they are scored: only on cuts that count, and capped at the lock and the horizon.
    Two kinds of agreement say little, because honest miners share them:
      * both repeat the public reference (a blank beside a repeat is left out too);
      * both sit at the same cap, such as "still off at the horizon". That decides only when there is nothing else
        to compare, which is what stops one "always late" answer being paid under many names.
    Any other blank differs from any answer, so a miner who answered little can't tie together two who disagree.
    """
    parent = {h: h for h in hotkeys}

    def root(h):
        while parent[h] != h:
            h = parent[h]
        return h

    for i, a in enumerate(hotkeys):
        for b in hotkeys[i + 1:]:
            apart, capped = [], 0
            for round_, answers, outcome in rounds:
                lock, horizon = _time(round_, "locks_at"), _time(round_, "horizon_at")
                scored = lambda t: min(max(t, lock), horizon)
                mine, theirs = answers.get(a, {}), answers.get(b, {})
                for c in mine.keys() | theirs.keys():
                    if "ended" not in outcome[c]:
                        continue
                    reference = scored(dt.datetime.fromisoformat(round_["cuts"][c]["reference"]))
                    given = [scored(m[c]) for m in (mine, theirs) if c in m]
                    if all(abs(_minutes(x, reference)) <= SAME for x in given):
                        continue
                    if len(given) == 1:
                        apart.append(float("inf"))
                    elif given[0] == given[1] and given[0] in (lock, horizon):
                        capped += 1
                    else:
                        apart.append(abs(_minutes(*given)))
            if median(apart) <= SAME if apart else capped:
                parent[root(b)] = root(a)
    out = {}
    for h in hotkeys:
        out.setdefault(root(h), []).append(h)
    return sorted(out.values())


def _average(by_miner):
    return {h: sum(v) / len(v) if v else 0.0 for h, v in by_miner.items()}


def alone(mean, teams, asks):
    """Rules 1: each group earns what its best member would have earned alone."""
    out = {}
    for group in teams:
        useful = [h for h in group if mean[h] > 0]
        for h in group:
            out[h] = asks * max(mean[x] for x in useful) / len(useful) if h in useful else 0.0
    return out


def added(mean, overall, teams, judged):
    """Rules 2: {hotkey: minutes it took off the average answer of those ranked above it, over one day}.

    Ranked by the day's average, best first. A miner is ranked only if it beat the reference that day and over all the
    rounds being scored: a bad day costs nothing here, so a guess that is only sometimes lucky, such as "always late",
    would otherwise be paid for its lucky days. One that makes the average worse earns nothing and is left out of the
    average the next one is measured against. A group is ranked once, by its best member, and its useful members split
    what it earns. A blank costs MISSING, as in `gains`. A miner is measured only on rounds it was asked in, so one that
    joined late can still come first.
    """
    out = {h: 0.0 for group in teams for h in group}
    asks = []
    for round_, answers, outcome in judged:
        lock, horizon = _time(round_, "locks_at"), _time(round_, "horizon_at")
        scored = lambda t: _minutes(min(max(t, lock), horizon), lock)
        for c, info in round_["cuts"].items():
            if "ended" in outcome[c]:
                said = {h: scored(answers[h][c]) for h in round_["miners"] if c in answers.get(h, {})}
                asks.append((set(round_["miners"]), said, scored(dt.datetime.fromisoformat(info["reference"])),
                             _minutes(dt.datetime.fromisoformat(outcome[c]["ended"]), lock)))
    above = [[] for _ in asks]  # for each ask, the answers of those ranked so far
    order = lambda h: (-mean[h], h)
    ranked = [sorted((h for h in group if mean[h] > 0 and overall[h] > 0), key=order) for group in teams]
    for useful in sorted((g for g in ranked if g), key=lambda g: order(g[0])):
        total, joins = 0.0, []
        for i, (asked, said, reference, end) in enumerate(asks):
            member = next((h for h in useful if h in asked), None)
            if member is None:
                continue
            if member not in said:
                total += MISSING
                continue
            before = sum(above[i]) / len(above[i]) if above[i] else reference
            after = (sum(above[i]) + said[member]) / (len(above[i]) + 1)
            total += abs(before - end) - abs(after - end)
            joins.append((i, said[member]))
        if round(total, 3) > 0:
            for i, answer in joins:
                above[i].append(answer)
            for h in useful:
                out[h] = total / len(useful)
    return out


def pay(rounds, read):
    """The full, reproducible scoreboard.

    rounds: [(round, {hotkey: {cut: time}})]. read: a function giving the recording as it stood at a moment.
    """
    return scoreboard([(r, answers, outcomes(r, read(_time(r, "closes_at")))) for r, answers in rounds])


def scoreboard(judged):
    """judged: [(round, answers, outcomes)]. Rounds under rules 2 are paid day by day (UTC, by when answers locked)."""
    hotkeys = sorted({h for r, *_ in judged for h in r["miners"]})
    board = {"rounds": {}, "days": {}, "miners": {}}
    every, pools = {h: [] for h in hotkeys}, {}
    for round_, answers, o in judged:
        closed = all(x["status"] != "open" for x in o.values())
        g = gains(round_, answers, o)
        board["rounds"][round_["id"]] = {"closed": closed, "outcomes": o, "gains": g}
        if closed:
            day = _time(round_, "locks_at").astimezone(dt.timezone.utc).date().isoformat() if round_.get("rules", 1) >= 2 else "rules 1"
            pools.setdefault(day, []).append((round_, answers, o, g))
            for h, by_cut in g.items():
                every[h] += by_cut.values()
    overall = _average({h: [x for day, pool in pools.items() if day != "rules 1" for *_, g in pool for x in g.get(h, {}).values()]
                        for h in hotkeys})
    earned, same = {h: 0.0 for h in hotkeys}, {h: set() for h in hotkeys}
    for day, pool in sorted(pools.items()):
        listed = sorted({h for r, *_ in pool for h in r["miners"]})
        mean = _average({h: [x for *_, g in pool for x in g.get(h, {}).values()] for h in listed})
        paying = [x[:3] for x in pool]
        teams = groups(listed, paying)
        asks = sum("ended" in x for *_, o in paying for x in o.values())
        got = alone(mean, teams, asks) if day == "rules 1" else added(mean, overall, teams, paying)
        board["days"][day] = {h: round(x, 3) for h, x in got.items()}
        for h, x in got.items():
            earned[h] += x
        for group in teams:
            for h in group:
                same[h] |= set(group) - {h}
    total = sum(earned.values())
    for h, x in _average(every).items():
        board["miners"][h] = {"minutes_closer": round(x, 3), "same_as": sorted(same[h]),
                              "share": round(earned[h] / total, 6) if total else 0.0}
    statuses = [o["status"] for r in board["rounds"].values() for o in r["outcomes"].values()]
    board["counts"] = {s: statuses.count(s) for s in ("ended", "outlasted", "open", "void")}
    board["closed_rounds"] = sum(map(len, pools.values()))
    return board
