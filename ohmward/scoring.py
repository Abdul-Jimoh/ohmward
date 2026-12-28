"""Who gets paid. A pure function of the rounds, the opened answers and the recording.

The rule: each day miners are ranked by how much closer they were than the published reference forecast,
over every cut on the list. Each is paid for the minutes it takes off the average answer of those ranked above it (the
first, off the reference), miners who give the same answers share one payment, and nobody is paid until their lead over
the reference is clearly bigger than luck.

Each round looks HORIZON ahead. A cut still off by then counts as "at least that long", and an answer later than that
means the same thing. A round pays nothing until it closes, one quiet hour after its horizon: before that, the short
cuts have ended and the long ones haven't, which would favour whoever guesses short (or, scored the other way, long).
The recording is always read as it stood at closing, so it doesn't matter when a validator does the sums.

Rounds carry the number of the rules they were published under, and are always scored by those. Rules 2 differ from
1 (a round with no number) in six ways:
  * Pay is for what a miner adds to those ranked above it that day (`added`). Under rules 1 each was paid for its own
    minutes, whatever others had said, so one owner could be paid again for every slightly different name.
  * A miner is paid only once its lead over the reference is PROOF times what chance would give, cut by cut, and
    PROOF_BY_DAY times what chance would give, day by day (`proven`). Without the first, an owner with no model could
    enter many guesses under many names and be paid for the lucky ones. Without the second, one lucky day would do: in a
    storm the day's cuts all run long together, and a guess that suits one suits them all.
  * Once a miner has been asked, a round it misses counts as repeating the reference (`stand_in`). Otherwise names could
    take turns answering, and only those that met good rounds would be judged.
  * A cut seen off after the horizon outlasted it, even if we weren't recording at the horizon itself or never learned
    how the cut ended.
  * Customers a network only predicts are off don't make a cut count (`Cut.counts`); under rules 1 they do.
  * An end stands once the power has been back for an hour. Under rules 1 a cut that went off again later, before the
    round closed, counted as never having come back.
"""
import datetime as dt
from math import fsum  # sum() adds decimals differently from Python 3.12 on, and validators must agree
from statistics import median

from .timeline import MAX_GAP, MIN_CALLS, MIN_CUSTOMERS, OPEN, QUIET

RULES = 2
HORIZON = dt.timedelta(hours=8)
SETTLING = QUIET + MAX_GAP
MISSING = -60.0    # an unanswered cut costs this, so skipping a hard one never beats copying the reference
SAME = 2.0         # minutes; typical difference below this and two miners count as one
PROOF = 3          # a lead must be this many times what chance would give, which takes at least 9 different cuts
PROOF_BY_DAY = 2.5  # and this many times with each day's cuts added together, which takes at least 7 days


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


def asks(judged):
    """Every cut that counts, once for each round that asked about it, with times in minutes after the lock and capped as
    they are scored: [(miners asked, {hotkey: answer}, reference, end, horizon)]."""
    out = []
    for round_, answers, outcome in judged:
        lock, horizon = _time(round_, "locks_at"), _time(round_, "horizon_at")
        scored = lambda t: _minutes(min(max(t, lock), horizon), lock)
        for c, info in round_["cuts"].items():
            if "ended" in outcome[c]:
                said = {h: scored(answers[h][c]) for h in round_["miners"] if c in answers.get(h, {})}
                out.append((set(round_["miners"]), said, scored(dt.datetime.fromisoformat(info["reference"])),
                            _minutes(dt.datetime.fromisoformat(outcome[c]["ended"]), lock), _minutes(horizon, lock)))
    return out


def groups(hotkeys, asked):
    """Sets of miners whose answers are the same but for noise. asked: what `asks` returns.

    Answers are compared the way they are scored: only on cuts that count, and capped at the lock and the horizon.
    Two kinds of agreement say little, because honest miners share them:
      * both repeat the public reference (a blank beside a repeat is left out too);
      * both sit at the same cap, such as "still off at the horizon". That decides only when there is nothing else
        to compare, which is what stops one "always late" answer being paid under many names.
    Any other blank differs from any answer, so a miner who answered little can't tie together two who disagree.
    A round that asked only one of the two counts as a blank too, or a name asked once could tie two others together.
    """
    parent = {h: h for h in hotkeys}

    def root(h):
        while parent[h] != h:
            h = parent[h]
        return h

    # a miner's answers that differ from the reference; the rest can't tell two miners apart
    own = {h: {i: said[h] for i, (_, said, reference, *_) in enumerate(asked)
               if h in said and round(abs(said[h] - reference), 6) > SAME} for h in hotkeys}
    for i, a in enumerate(hotkeys):
        for b in hotkeys[i + 1:]:
            apart, capped = [], 0
            for n in own[a].keys() | own[b].keys():
                _, said, _, _, horizon = asked[n]
                if a not in said or b not in said:
                    apart.append(float("inf"))
                elif said[a] == said[b] and said[a] in (0, horizon):
                    capped += 1
                else:
                    apart.append(round(abs(said[a] - said[b]), 6))
            if median(apart) <= SAME if apart else capped:
                parent[root(b)] = root(a)
    out = {}
    for h in hotkeys:
        out.setdefault(root(h), []).append(h)
    return sorted(out.values())


def _average(by_miner):
    return {h: fsum(v) / len(v) if v else 0.0 for h, v in by_miner.items()}


def alone(mean, teams, cuts):
    """Rules 1: each group earns what its best member would have earned alone."""
    out = {}
    for group in teams:
        useful = [h for h in group if mean[h] > 0]
        for h in group:
            out[h] = cuts * max(mean[x] for x in useful) / len(useful) if h in useful else 0.0
    return out


def stand_in(pool, first):
    """Rules 2: one day's rounds, with the reference standing in for a miner in every round it missed.

    Missed means it wasn't listed, or was asked and gave no valid answer at all; `first` says when each miner was first
    asked, and rounds before that aren't held against it. A miner that answers a round but leaves some cuts blank still
    pays MISSING for those. A day a miner wasn't asked at all needs no stand-in: it earns nothing that day either way.
    """
    today = {h for r, *_ in pool for h in r["miners"]}
    out = []
    for round_, answers, outcome in pool:
        missed = {h for h in today if first[h] <= _time(round_, "locks_at") and not answers.get(h)}
        reference = {c: dt.datetime.fromisoformat(x["reference"]) for c, x in round_["cuts"].items()}
        out.append(({**round_, "miners": sorted(missed.union(round_["miners"]))},
                    {**answers, **dict.fromkeys(missed, reference)}, outcome))
    return out


def times_chance(leads):
    """Rules 2: how many times bigger a miner's total lead is than chance would give. leads: {cut: minutes closer than the
    reference, added up over every round that asked about it}, or the same for each day.

    If each cut (or day) were as likely to go for the miner as against it, the total would typically be the root of the
    summed squares. Rounds that ask about the same cut aren't separate luck, so they count as one. n cuts can't give more
    than the root of n.
    """
    chance = sum(x * x for x in leads.values()) ** 0.5
    return sum(leads.values()) / chance if chance else 0.0


def proven(by_cut, *by_day):
    """Rules 2: is this lead bigger than luck, both cut by cut and day by day? All add up to the same total.

    Cuts in one storm aren't separate luck, so days are tested too. A cut that lasts for days is asked about on each of
    them, so days are counted in two ways and the lead has to hold in both:
      * by the day the lead was won. Otherwise one good round about cuts first asked about on seven days would be seven days.
      * by the day this miner was first asked about the cut. Otherwise the same few cuts would be new luck every day.
    """
    total = sum(by_cut.values())
    return total > 0 and all(total ** 2 >= need ** 2 * sum(x * x for x in leads.values())
                             for need, leads in ((PROOF, by_cut), *((PROOF_BY_DAY, days) for days in by_day)))


def added(mean, passed, teams, asked):
    """Rules 2: {hotkey: minutes it took off the average answer of those ranked above it, over one day}.

    Ranked by the day's average, best first. A miner is ranked only if it beat the reference that day and is in `passed`:
    its lead over all the rounds being scored is bigger than luck. One that makes the average worse earns nothing and is
    left out of the average the next one is measured against. A group is ranked once, by its best member, and its useful
    members split what it earns. A blank costs MISSING, as in `gains`. Rounds from before a miner was first asked don't
    count for or against it, so one that joined late can still come first.
    """
    out = {h: 0.0 for group in teams for h in group}
    above = [[] for _ in asked]  # for each ask, the answers of those ranked so far
    order = lambda h: (-mean[h], h)
    ranked = [sorted((h for h in group if mean[h] > 0 and h in passed), key=order) for group in teams]
    for useful in sorted((g for g in ranked if g), key=lambda g: order(g[0])):
        parts, joins = [], []
        for i, (listed, said, reference, end, _) in enumerate(asked):
            member = next((h for h in useful if h in listed), None)
            if member is None:
                continue
            if member not in said:
                parts.append(MISSING)
                continue
            before = fsum(above[i]) / len(above[i]) if above[i] else reference
            after = fsum([*above[i], said[member]]) / (len(above[i]) + 1)
            parts.append(abs(before - end) - abs(after - end))
            joins.append((i, said[member]))
        total = fsum(parts)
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
    """judged: [(round, answers, outcomes)]. Rounds under rules 2 are paid day by day (UTC, by when answers locked).

    `times_chance` (cut by cut) and `times_chance_by_day` (the lower of the two ways of counting days) are None for a miner that has only been in rounds under
    rules 1, which don't use them.
    """
    hotkeys = sorted({h for r, *_ in judged for h in r["miners"]})
    board = {"rounds": {}, "days": {}, "miners": {}}
    pools, first = {}, {}
    for round_, answers, o in sorted(judged, key=lambda x: (_time(x[0], "locks_at"), x[0]["id"])):
        closed = all(x["status"] != "open" for x in o.values())
        new = round_.get("rules", 1) >= 2
        board["rounds"][round_["id"]] = {"closed": closed, "outcomes": o,
                                         "gains": None if closed and new else gains(round_, answers, o)}
        lock = _time(round_, "locks_at")
        for h in round_["miners"] if new else ():
            first.setdefault(h, lock)
        if closed:
            pools.setdefault(lock.astimezone(dt.timezone.utc).date().isoformat() if new else "rules 1", []).append((round_, answers, o))
    by_cut, by_day_won, by_day_asked, day_asked = ({h: {} for h in first} for _ in range(4))
    for day in pools:
        if day != "rules 1":
            pools[day] = stand_in(pools[day], first)
            for round_, answers, o in pools[day]:
                g = board["rounds"][round_["id"]]["gains"] = gains(round_, answers, o)
                for h, closer in g.items():
                    for c, x in closer.items():
                        whole = round(1000 * x)  # whole numbers, so every validator gets one answer
                        by_cut[h][c] = by_cut[h].get(c, 0) + whole
                        by_day_won[h][day] = by_day_won[h].get(day, 0) + whole
                        asked_on = day_asked[h].setdefault(c, day)
                        by_day_asked[h][asked_on] = by_day_asked[h].get(asked_on, 0) + whole
    passed = {h for h in first if proven(by_cut[h], by_day_won[h], by_day_asked[h])}
    every = {h: [] for h in hotkeys}
    earned, same = {h: 0.0 for h in hotkeys}, {h: set() for h in hotkeys}
    for day, pool in sorted(pools.items()):
        by_round = [board["rounds"][r["id"]]["gains"] for r, *_ in pool]
        listed = sorted({h for g in by_round for h in g})
        today = {h: [x for g in by_round for x in g.get(h, {}).values()] for h in listed}
        mean, asked = _average(today), asks(pool)
        teams = groups(listed, asked)
        got = alone(mean, teams, len(asked)) if day == "rules 1" else added(mean, passed, teams, asked)
        board["days"][day] = {h: round(x, 3) for h, x in got.items()}
        for h, x in got.items():
            earned[h] += x
            every[h] += today[h]
        for group in teams:
            for h in group:
                same[h] |= set(group) - {h}
    total = fsum(earned.values())
    for h, x in _average(every).items():
        board["miners"][h] = {"minutes_closer": round(x, 3), "same_as": sorted(same[h]),
                              "times_chance": round(times_chance(by_cut[h]), 2) if h in first else None,
                              "times_chance_by_day": round(min(times_chance(by_day_won[h]), times_chance(by_day_asked[h])), 2) if h in first else None,
                              "share": round(earned[h] / total, 6) if total else 0.0}
    statuses = [o["status"] for r in board["rounds"].values() for o in r["outcomes"].values()]
    board["counts"] = {s: statuses.count(s) for s in ("ended", "outlasted", "open", "void")}
    board["closed_rounds"] = sum(map(len, pools.values()))
    return board
