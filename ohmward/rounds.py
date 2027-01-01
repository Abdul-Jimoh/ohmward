"""Rounds on disk: the list, the sealed answers, and opening them.

A round is a folder holding round.json (what every miner was sent), sealed.json (what each miner sent back, still
encrypted) and, once the seal's time has passed, answers.json. The seal is timelock encryption against the public
drand beacon: nobody, the validator included, can open an answer before reveal_at.
"""
import datetime as dt
import functools
import hashlib
import json
import pathlib
import re
import time

from . import forecast, scoring
from .timeline import UTC, Recording, refuse_unseen

# The one way to write a time in an answer. Python versions differ in what else they read, and validators must agree.
TIME = re.compile(r"\d{4}-\d\d-\d\dT([01]\d|2[0-3]):\d\d:\d\d(\.\d{6})?\+00:00", re.ASCII)


def iso(t):
    return t.astimezone(UTC).isoformat()


def make(recording, moment, miners, lock_after, reveal_after, horizon=scoring.HORIZON):
    """The list every miner answers: all open cuts on networks that publish an end, with the reference beside each."""
    if reveal_after < lock_after:
        raise ValueError("answers would open before the round locks")
    reference = forecast.reference(recording, moment)
    cuts = {}
    for cut in sorted(recording.open_at(moment), key=lambda c: c.id):
        if cut.network == "nged":
            continue
        v = cut.at(moment)
        cuts[cut.id] = {"network": cut.network, "area": cut.area, "lat": cut.lat, "lon": cut.lon,
                        "started": iso(cut.started), "estimate": iso(v.estimate) if v.estimate else None,
                        "customers": v.customers, "calls": v.calls, "reference": iso(reference[cut.id])}
    return {"id": moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ"), "opened_at": iso(moment),
            "locks_at": iso(moment + lock_after), "reveal_at": iso(moment + reveal_after),
            "horizon_at": iso(moment + lock_after + horizon),
            "closes_at": iso(moment + lock_after + horizon + scoring.SETTLING), "rules": scoring.RULES,
            "miners": sorted(miners), "cuts": cuts}


def body(round_):
    return json.dumps(round_, sort_keys=True, separators=(",", ":")).encode()


def payload(round_, hotkey, answers):
    """What gets sealed. Naming the round and the miner inside stops a sealed answer being reused as someone else's."""
    return json.dumps({"round": hashlib.sha256(body(round_)).hexdigest(), "hotkey": hotkey,
                       "answers": {c: iso(t) for c, t in sorted(answers.items())}}, separators=(",", ":"))


def read_payload(round_, hotkey, text):
    """The answers inside an opened seal, or a reason they don't count."""
    try:
        x = json.loads(text)
        if x["round"] != hashlib.sha256(body(round_)).hexdigest():
            return {}, "sealed for a different round"
        if x["hotkey"] != hotkey:
            return {}, "sealed by a different miner"
        given = x["answers"].items()
    except (ValueError, KeyError, TypeError, AttributeError):
        return {}, "not a valid answer"
    out = {}
    for cut_id, text in given:
        try:
            t = dt.datetime.fromisoformat(text) if TIME.fullmatch(text) else None
        except (ValueError, TypeError):
            continue
        if cut_id in round_["cuts"] and t:
            out[cut_id] = t
    return out, None


def write(path, value):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, sort_keys=True) + "\n")


def load_answers(folder):
    """(round, {hotkey: {cut: time}}) from a finished round's folder."""
    folder = pathlib.Path(folder)
    round_ = json.loads((folder / "round.json").read_text())
    opened = json.loads((folder / "answers.json").read_text())
    return round_, {h: read_payload(round_, h, x["text"])[0] for h, x in opened.items() if x.get("text")}


def open_sealed(folder, wait=False, read=None):
    """Decrypt every sealed answer once the beacon allows it and write answers.json.

    The beacon's signature is fetched once for each moment and every answer is tried with it. If it can't be fetched nothing is
    written, so an outage never loses an honest answer, and an answer that is junk fails at once."""
    from bittensor import timelock
    signature = functools.cache(timelock._core.get_signature_for_round)
    folder = pathlib.Path(folder)
    round_ = json.loads((folder / "round.json").read_text())
    opened = {}
    for hotkey, s in json.loads((folder / "sealed.json").read_text()).items():
        if not s.get("sealed"):
            opened[hotkey] = {"text": None, "why": s.get("why", "no answer")}
            continue
        try:
            seal = timelock.Timelocked.parse(s["sealed"])
        except timelock.TimelockError:
            opened[hotkey] = {"text": None, "why": "not a sealed answer"}
            continue
        left = (seal.reveal_at - dt.datetime.now(UTC)).total_seconds()
        if left > 0 and not wait:
            raise timelock.TimelockNotReady(seal.reveal_round, seal.reveal_at, dt.timedelta(seconds=left))
        time.sleep(max(0, left + 1) if left > 0 else 0)
        key = signature(seal.reveal_round)
        try:
            text = bytes(timelock._core.decrypt_with_signature(seal.ciphertext, key)).decode()
            _, why = (read or read_payload)(round_, hotkey, text)
        except Exception as x:
            text, why = None, f"couldn't be opened: {type(x).__name__}"
        opened[hotkey] = {"text": text, "why": why}
    write(folder / "answers.json", opened)
    return opened


def reader(folder):
    """Reads the recording as it stood at a moment, remembering the last few."""
    whole = functools.cache(lambda: Recording(folder))
    return functools.lru_cache(maxsize=8)(lambda moment: whole().as_of(moment))
