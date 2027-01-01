"""What the website's first screen needs to replay one finished cut, from the sealed rounds and the recording.

    python -m ohmward.site INCD-120010-C "NE66, Alnwick" --rounds http://HOST:8808 --recording data/raw    writes site/data/replay.json

Only real cuts that have settled. A cut that started on 2 January 2027 or later is refused: the next test is on those, and nobody
looks at how they ended until it has been opened (`exam2`). The place is given by hand, as a postcode district and a town. Digits
and common street words in it are refused; whoever types it has to see to the rest.
"""
import argparse
import concurrent.futures
import datetime as dt
import json
import pathlib
import re
import urllib.request

from . import lasting, round3
from .rounds import iso
from .timeline import UTC, Recording

UNSEEN = dt.datetime(2027, 1, 2, tzinfo=UTC)
OUT = lasting.ROOT / "site" / "data" / "replay.json"
STREET = re.compile(r"\b(street|road|rd|lane|ln|avenue|ave|close|drive|crescent|terrace|place|court|gardens|grove|way|row|mews|square|flat|house|cottage|farm)\b|\bst$", re.I)
DISTRICT = re.compile(r"[A-Z]{1,2}\d[A-Z\d]?, [A-Z][A-Za-z' -]+")  # no digits after the comma


def steps(cut_id, rounds):
    """[(when it locked, its id, {miner: {line: percent}}, {line: company's chance}, the company's time)] for the opened rounds that asked about a cut."""
    out = []
    for round_, opened in rounds:
        if info := round_["cuts"].get(cut_id):
            given = {m: round3.read_payload(round_, m, x["text"])[0].get(cut_id, {}) for m, x in opened.items() if x.get("text")}
            out.append({"at": round_["locks_at"], "round": round_["id"], "answers": {m: a for m, a in given.items() if a},
                        "company": info["reference"], "estimate": info["estimate"]})
    return sorted(out, key=lambda s: s["at"])


def replay(cut_id, place, rounds, recording):
    """The whole story of one settled cut, with each miner's score against the company's estimate."""
    if not DISTRICT.fullmatch(place) or STREET.search(place):
        raise SystemExit("give the place as a postcode district and a town, such as \"NE66, Alnwick\"")
    cut = recording.cuts[cut_id]
    if cut.started >= UNSEEN:
        raise SystemExit(f"{cut_id} started on 2 January or later: it is kept for the next test")
    ended = recording.outcome(cut_id)
    if ended.status != "settled":
        raise SystemExit(f"{cut_id} hasn't settled: {ended.status}, {ended.why}")
    asked = steps(cut_id, rounds)
    if not asked:
        raise SystemExit(f"no opened round asked about {cut_id}")
    for s in asked:
        lasted = {h: ended.ended - cut.started > dt.timedelta(hours=int(h)) for h in s["company"]}
        s["scores"] = {m: {h: lasting.cost(s["company"][h], lasted[h]) - lasting.cost(p, lasted[h]) for h, p in a.items()} for m, a in s["answers"].items()}
    told = []
    for v in cut.versions:
        if v.estimate and (not told or told[-1]["estimate"] != iso(v.estimate)):
            told.append({"at": iso(v.seen), "estimate": iso(v.estimate)})
    return {"id": cut_id, "place": place, "network": cut.network, "started": iso(cut.started), "ended": iso(ended.ended), "told": told, "steps": asked}


def fetch(host):
    get = lambda path: json.loads(urllib.request.urlopen(host + path, timeout=30).read())

    def one(r):
        try:
            return get(f"/rounds/{r['id']}/round.json"), get(f"/rounds/{r['id']}/answers.json")
        except OSError:  # not opened yet
            return None
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        return [x for x in pool.map(one, get("/rounds")) if x]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cut")
    ap.add_argument("place")
    ap.add_argument("--rounds", required=True, help="a validator's address")
    ap.add_argument("--recording", type=pathlib.Path, default=lasting.ROOT / "data" / "raw")
    a = ap.parse_args()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(replay(a.cut, a.place, fetch(a.rounds.rstrip("/")), Recording(a.recording)), indent=1) + "\n")
    print(f"wrote {OUT.relative_to(lasting.ROOT)}")


if __name__ == "__main__":
    main()
