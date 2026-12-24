"""Who gets paid. A pure function of the rounds, the opened answers and the recording.

The rule in one sentence: you are paid for the minutes of error you take off the published reference forecast,
averaged over every cut on the list, and miners who give the same answers share one payment.
"""
import datetime as dt
from statistics import median

from .timeline import MIN_CUSTOMERS

CAP = 360.0        # minutes; one freak cut can't decide a round
MISSING = -60.0    # an unanswered cut costs this, so skipping a hard one never beats copying the reference
SAME = 2.0         # minutes; typical difference below this and two miners count as one


def _minutes(a, b):
    return (a - b).total_seconds() / 60


def outcomes(round_, recording):
    """What each cut on the list came to, judged only from the recording."""
    out = {}
    lock = dt.datetime.fromisoformat(round_["locks_at"])
    for cut_id in round_["cuts"]:
        if cut_id not in recording.cuts:
            out[cut_id] = {"status": "void", "why": "not in this recording"}
            continue
        o = recording.outcome(cut_id)
        status, why = o.status, o.why
        if status == "settled" and o.ended <= lock:
            status, why = "void", "it had already ended when answers locked"
        elif status == "settled" and recording.biggest(cut_id) < MIN_CUSTOMERS:
            status, why = "void", f"the network never counted {MIN_CUSTOMERS} customers off"
        out[cut_id] = {"status": status, "why": why}
        if status == "settled":
            out[cut_id]["ended"] = o.ended.isoformat()
    return out


def _loss(answer, outcome, now):
    """Minutes of error. For a cut that is still off we only know the answer is wrong by at least this much."""
    if outcome["status"] == "settled":
        return min(abs(_minutes(answer, dt.datetime.fromisoformat(outcome["ended"]))), CAP)
    return min(max(_minutes(now, answer), 0.0), CAP)


def gains(round_, answers, outcome, now):
    """{hotkey: {cut: minutes closer than the reference}} over every cut that isn't void."""
    out = {}
    for hotkey in round_["miners"]:
        given = answers.get(hotkey, {})
        out[hotkey] = {}
        for cut_id, info in round_["cuts"].items():
            if outcome[cut_id]["status"] == "void":
                continue
            if cut_id not in given:
                out[hotkey][cut_id] = MISSING
                continue
            reference = dt.datetime.fromisoformat(info["reference"])
            out[hotkey][cut_id] = round(_loss(reference, outcome[cut_id], now) - _loss(given[cut_id], outcome[cut_id], now), 3)
    return out


def groups(hotkeys, answers_by_round):
    """Sets of miners whose answers are the same but for noise."""
    parent = {h: h for h in hotkeys}

    def root(h):
        while parent[h] != h:
            h = parent[h]
        return h

    for i, a in enumerate(hotkeys):
        for b in hotkeys[i + 1:]:
            apart = [abs(_minutes(r[a][c], r[b][c])) for r in answers_by_round if a in r and b in r for c in r[a] if c in r[b]]
            if apart and median(apart) <= SAME:
                parent[root(b)] = root(a)
    out = {}
    for h in hotkeys:
        out.setdefault(root(h), []).append(h)
    return sorted(out.values())


def pay(rounds, recording):
    """rounds: [(round, {hotkey: {cut: time}})]. Returns the full, reproducible scoreboard."""
    now = recording.last_pass
    hotkeys = sorted({h for r, _ in rounds for h in r["miners"]})
    board = {"as_of": now.isoformat(), "rounds": {}, "miners": {}}
    every = {h: [] for h in hotkeys}
    for round_, answers in rounds:
        o = outcomes(round_, recording)
        g = gains(round_, answers, o, now)
        board["rounds"][round_["id"]] = {"outcomes": o, "gains": g}
        for h, by_cut in g.items():
            every[h] += by_cut.values()
    alike = groups(hotkeys, [a for _, a in rounds])
    earned = {}
    for group in alike:
        means = [sum(every[h]) / len(every[h]) if every[h] else 0.0 for h in group]
        for h, m in zip(group, means):
            earned[h] = max(0.0, sum(means) / len(means)) / len(group)
            board["miners"][h] = {"minutes_closer": round(m, 3), "same_as": [x for x in group if x != h]}
    total = sum(earned.values())
    for h in hotkeys:
        board["miners"][h]["share"] = round(earned[h] / total, 6) if total else 0.0
    statuses = [o["status"] for r in board["rounds"].values() for o in r["outcomes"].values()]
    board["final"] = "open" not in statuses
    board["counts"] = {s: statuses.count(s) for s in ("settled", "open", "void")}
    return board
