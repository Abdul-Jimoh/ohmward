"""Rounds that ask "will it last?" (rules 3): the list, the answers, and what came true.

A round asks about every cut that is off now, or only about cuts that have just appeared, so that a new cut gets its first
answers within minutes. The list says everything a miner needs: what the company publishes about each cut, and the reference
chance for each line the cut hasn't passed. An answer is a whole percent from 0 to 100 for a line, or null for "too early to
say", which counts as repeating the reference.

Each line of each cut is settled by the same rules as the tests (`exam.settle`), from the recording as it stood SETTLING
after the cut would have reached the line. A round counts once all its lines are past that, whatever they came to.
"""
import datetime as dt
import hashlib
import json

from . import exam, lasting, pay, rounds
from .rounds import body, iso
from .scoring import SETTLING
from .timeline import OPEN, UTC

RULES = 3
LOCK = dt.timedelta(seconds=90)
REVEAL = LOCK  # after the lock. An answer given now then opens only once every round that is open now has locked, whoever asked
SURE = 70  # percent
MOST = 2000  # cuts in one list
START, UNSEEN = "a different start", "we hadn't seen it"
NEAR = dt.timedelta(minutes=10)  # two recorders don't read the feeds at the same moment


def in_words(percent):
    """What a shop is told. Less sure than SURE either way is "too early to say": on past cuts left out of the miner's learning,
    82% of the answers that were given came true, and 58% of those held back would have."""
    return "will last" if percent >= SURE else "won't last" if percent <= 100 - SURE else "too early to say"


def make(recording, moment, only=None, lock=LOCK):
    """The list. only: the ids to ask about, if not every cut that is off."""
    locks = moment + lock
    cuts = {}
    for cut in sorted(recording.open_at(moment), key=lambda c: c.id):
        lines = lasting.open_lines(cut.started, locks)
        if cut.network == "nged" or not lines or (only is not None and cut.id not in only):
            continue
        if len(cuts) == MOST:
            break
        v = cut.at(moment)
        cuts[cut.id] = {"network": cut.network, "area": cut.area, "lat": cut.lat, "lon": cut.lon, "started": iso(cut.started),
                        "estimate": iso(v.estimate) if v.estimate else None, "cause": cut.cause(moment), "stage": v.stage,
                        "customers": v.customers, "confirmed": v.confirmed, "calls": v.calls,
                        "reference": {str(h): lasting.reference(cut, moment, h) for h in lines}}
    last = max((dt.datetime.fromisoformat(x["started"]) + dt.timedelta(hours=max(map(int, x["reference"]))) for x in cuts.values()), default=locks)
    return {"id": moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ"), "rules": RULES, "about": "every cut" if only is None else "new cuts",
            "opened_at": iso(moment), "locks_at": iso(locks), "reveal_at": iso(locks + REVEAL), "closes_at": iso(last + SETTLING), "cuts": cuts}


def reference_of(info, moment, line):
    """The table's chance, worked out from the list's own words."""
    started = dt.datetime.fromisoformat(info["started"])
    estimate = dt.datetime.fromisoformat(info["estimate"]) if info["estimate"] else None
    said = 2 if not estimate or estimate <= moment else int(estimate - started > dt.timedelta(hours=line))
    return lasting.published()[str(line)][max(0, int((moment - started).total_seconds() // 60)) // lasting.STEP][said]


def _time(text):
    """Only the one way `iso` writes a time: a list with any other could mean different things to two readers."""
    t = dt.datetime.fromisoformat(text)
    if t.tzinfo is None or iso(t) != text:
        raise ValueError("not a time of ours")
    return t


def wrong(round_):
    """Why this can't be a real list, or None: its times, its lines, and the company's chances, all from the list itself."""
    try:
        opened, locks, reveals, closes = (_time(round_[k]) for k in ("opened_at", "locks_at", "reveal_at", "closes_at"))
        cuts = round_["cuts"]
        if round_["rules"] != RULES or round_["about"] not in ("every cut", "new cuts") or not 0 < len(cuts) <= MOST:
            return "it isn't a list of these rules"
        if round_["id"] != opened.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ") or locks - opened != LOCK or reveals - locks != REVEAL:
            return "its times aren't a round's"
        last = locks
        for c, x in cuts.items():
            started = _time(x["started"])
            if x["estimate"] is not None:
                _time(x["estimate"])
            if type(x["cause"]) is not str or x["network"] not in ("ukpn", "npg"):
                return f"{c} isn't described as it should be"
            lines = lasting.open_lines(started, locks)
            right = {str(h): reference_of(x, opened, h) for h in lines}
            if not lines or x["reference"] != right:
                return f"the company's chances for {c} are {x['reference']}, and the table says {right}"
            last = max(last, started + dt.timedelta(hours=lines[-1]))
        return None if closes == last + SETTLING else "it closes at the wrong time"
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, IndexError):
        return "it isn't a list"


def doubts(round_, recording):
    """{cut: what is different} where the start, the estimate or the cause isn't what this recording saw at about the time the
    round opened. A different START can be honest: companies correct it, and a recorder that was down keeps the later one."""
    opened, out = dt.datetime.fromisoformat(round_["opened_at"]), {}
    for c, x in round_["cuts"].items():
        seen = recording.cuts[c].versions if c in recording.cuts else []
        before, near = [v for v in seen if v.seen < opened - NEAR], [v for v in seen if abs(v.seen - opened) <= NEAR]
        near += before[-1:]
        if not near:
            out[c] = UNSEEN
        elif recording.cuts[c].started != dt.datetime.fromisoformat(x["started"]):
            out[c] = START
        elif x["estimate"] not in {iso(v.estimate) if v.estimate else None for v in near}:
            out[c] = "an estimate the company wasn't giving"
        else:
            causes = recording.cuts[c].causes
            near = [why for seen, why in causes if abs(seen - opened) <= NEAR] + ([why for seen, why in causes if seen < opened - NEAR] or [""])[-1:]
            if x["cause"] not in near:
                out[c] = "a cause the company wasn't giving"
    return out


def payload(round_, hotkey, answers):
    """What gets sealed. It names the round and the miner, so it can't be reused as somebody else's."""
    return json.dumps({"round": hashlib.sha256(body(round_)).hexdigest(), "hotkey": hotkey,
                       "answers": {c: {str(h): p for h, p in sorted(a.items())} for c, a in sorted(answers.items())}}, separators=(",", ":"))


def read_payload(round_, hotkey, text):
    """({cut: {line: percent}}, None), or ({}, why not). Anything that isn't a whole percent for a line on the list is left out."""
    try:
        x = json.loads(text)
        if x["round"] != hashlib.sha256(body(round_)).hexdigest():
            return {}, "sealed for a different round"
        if x["hotkey"] != hotkey:
            return {}, "sealed by a different miner"
        given = list(x["answers"].items())
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {}, "not a valid answer"
    out = {}
    for c, lines in given:
        if c in round_["cuts"] and isinstance(lines, dict):
            good = {h: p for h, p in lines.items() if h in round_["cuts"][c]["reference"] and type(p) is int and 0 <= p <= 100}
            if good:
                out[c] = good
    return out, None


def outcomes(round_, recording):
    """{cut: {line: did it last? True, False, None for "can't tell or doesn't count", or "open"}}. recording: the whole of it, or as it stands."""
    lock, out = dt.datetime.fromisoformat(round_["locks_at"]), {}
    for c, info in round_["cuts"].items():
        out[c] = {}
        for h in info["reference"]:
            limit = dt.datetime.fromisoformat(info["started"]) + dt.timedelta(hours=int(h))
            closes = limit + SETTLING
            if recording.last_pass is None or recording.last_pass < closes:
                out[c][h] = "open"
                continue
            cut = exam.alone(recording, recording.cuts[c], closes).cuts.get(c) if c in recording.cuts else None
            if cut is None or not cut.counts() or cut.at(lock) is None:
                out[c][h] = None
                continue
            o = exam.alone(recording, cut, closes).outcome(c, asked=lock)
            over = cut.at(lock).state != OPEN or (o.status == "settled" and o.ended <= lock)
            out[c][h] = None if over else exam.settle(recording, recording.cuts[c], lock, limit)[0]
    return out


def closed(round_, moment):
    return dt.datetime.fromisoformat(round_["closes_at"]) <= moment


def scoreboard(judged):
    """`pay.board` for [(round, {miner: {cut: {line: percent}}}, outcomes)], closed rounds only."""
    days = {}
    for round_, answers, came in sorted(judged, key=lambda x: x[0]["id"]):
        day = dt.datetime.fromisoformat(round_["locks_at"]).astimezone(UTC).date().isoformat()
        asked = days.setdefault(day, [])
        for c, info in round_["cuts"].items():
            for h, reference in info["reference"].items():
                if came[c][h] in (True, False):
                    asked.append((c, reference, came[c][h], {m: a[c][h] for m, a in answers.items() if h in a.get(c, {})}))
    return pay.board(days)


def load(folder):
    """(round, {miner: answers}) from a folder that has been opened."""
    round_ = json.loads((folder / "round.json").read_text())
    opened = json.loads((folder / "answers.json").read_text())
    return round_, {h: read_payload(round_, h, x["text"])[0] for h, x in opened.items() if x.get("text")}


def score(folders, recording, ours=True):
    """(scoreboard, [(round, answers, outcomes)] of the closed rounds). ours=False for lists somebody else made: a cut whose
    entry isn't what this recording saw counts for nobody."""
    judged = []
    for round_, answers in (load(f) for f in folders):
        if not ours and wrong(round_):  # refused when it came; here in case a folder was filled some other way
            continue
        if closed(round_, recording.last_pass):
            came = outcomes(round_, recording)
            for c in () if ours else doubts(round_, recording):
                came[c] = dict.fromkeys(came[c])
            judged.append((round_, answers, came))
    return scoreboard(judged), judged


def open_sealed(folder):
    return rounds.open_sealed(folder, read=read_payload)
