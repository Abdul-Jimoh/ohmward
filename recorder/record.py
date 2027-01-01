"""Record every version of every power cut that three UK network operators publish.

    python3 recorder/record.py            keep recording
    python3 recorder/record.py --once     one pass, for checking

Each change is one line in data/raw/<source>-<UTC day>.jsonl: when we saw it, the key, and the row as published.
A row that leaves the feed gets a line with "row": null.
"""
import argparse, csv, datetime, hashlib, io, json, pathlib, sys, time, urllib.request

RAW = pathlib.Path(__file__).resolve().parent.parent / "data" / "raw"
EVERY = 180
NATIONAL_GRID = ("https://connecteddata.nationalgrid.co.uk/dataset/d6672e1e-c684-4cea-bb78-c7e5248b62a2/resource/"
                 "292f788f-4339-455b-8cc0-153e14509d4d/download/power_outage_ext.csv")
SOURCES = {
    "ukpn": ("https://ukpowernetworks.opendatasoft.com/api/explore/v2.1/catalog/datasets/ukpn-live-faults/exports/json",
             ("incidentreference",)),
    "npg": ("https://northernpowergrid.opendatasoft.com/api/explore/v2.1/catalog/datasets/live-power-cuts-data/exports/json",
            ("reference", "incidentid", "customerstagesequence", "postcode")),
    "nged": (NATIONAL_GRID, None),
}
# These move on every fetch without anything having happened. Northern Powergrid's updatedate alone was two thirds of its lines.
# When something else changes, the line written still has them all, so the time a cut was first marked restored is kept.
CLOCKS = {"elapsedtime", "duration", "id", "Upload Date", "updatedate"}


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "power-cut-recorder/0.1"})
    with urllib.request.urlopen(req, timeout=45) as r:
        body = r.read().decode("utf-8-sig", errors="replace")
    return list(csv.DictReader(io.StringIO(body))) if url.endswith(".csv") else json.loads(body)


def key_of(row, fields):
    if fields is None:
        fields = [k for k in row if k.lower().replace(" ", "") in ("incidentid", "incidentreference", "id")][:1]
        if not fields:
            raise ValueError(f"no id column in {list(row)[:8]}")
    return "|".join(json.dumps(row.get(f)) for f in fields)


def digest(row):
    return hashlib.sha256(json.dumps({k: v for k, v in row.items() if k not in CLOCKS}, sort_keys=True).encode()).hexdigest()[:16]


def replay(source):
    """What we had last seen, so a restart doesn't write everything again."""
    last = {}
    for file in sorted(RAW.glob(f"{source}-*.jsonl")):
        for line in file.read_text().splitlines():
            try:
                x = json.loads(line)
            except ValueError:
                continue  # a line cut short by a crash
            if x["row"] is None:
                last.pop(x["key"], None)
            else:
                last[x["key"]] = digest(x["row"])
    return last


def one_pass(source, last):
    url, fields = SOURCES[source]
    rows = {key_of(r, fields): r for r in fetch(url)}
    seen = now()
    lines = [{"seen": seen.isoformat(), "key": k, "row": r} for k, r in rows.items() if last.get(k) != digest(r)]
    lines += [{"seen": seen.isoformat(), "key": k, "row": None} for k in last if k not in rows]
    if lines:
        RAW.mkdir(parents=True, exist_ok=True)
        with open(RAW / f"{source}-{seen:%Y-%m-%d}.jsonl", "a") as f:
            f.writelines(json.dumps(x) + "\n" for x in lines)
    last.clear()
    last.update({k: digest(r) for k, r in rows.items()})
    return len(rows), len(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true")
    once = ap.parse_args().once
    state = {s: replay(s) for s in SOURCES}
    while True:
        start, ok = time.monotonic(), {}
        for s in SOURCES:
            try:
                total, changed = one_pass(s, state[s])
                ok[s] = True
                print(f"{now():%H:%M:%S} {s}: {total} rows, {changed} changes", flush=True)
            except Exception as x:  # one feed being down must not stop the others
                ok[s] = False
                print(f"{now():%H:%M:%S} {s}: {type(x).__name__}: {x}", file=sys.stderr, flush=True)
        # Gaps matter when scoring, so each pass is logged even when nothing changed.
        RAW.mkdir(parents=True, exist_ok=True)
        with open(RAW / "passes.log", "a") as f:
            f.write(json.dumps({"at": now().isoformat(), **ok}) + "\n")
        if once:
            sys.exit(0 if all(ok.values()) else 1)
        time.sleep(max(5, EVERY - (time.monotonic() - start)))


if __name__ == "__main__":
    main()
