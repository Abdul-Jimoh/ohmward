"""How far off are the power companies' own estimates? Measured from the recording.

    python3 -m ohmward.measure

Counts every cut that settled while we were recording, with at least MIN_CUSTOMERS customers and a published
estimate. Each is compared with the last estimate shown before it ended.
"""
import argparse
from statistics import median

from .rounds import refuse_unseen
from .timeline import MIN_CUSTOMERS, OPEN, Recording


def misses(recording):
    """{cut id: minutes the real end fell after the last estimate}. Negative means the power was back early."""
    out = {}
    for cut in recording.cuts.values():
        o = recording.outcome(cut.id)
        if o.status != "settled" or recording.biggest(cut.id) < MIN_CUSTOMERS:
            continue
        shown = [v.estimate for v in cut.versions if v.state == OPEN and v.seen <= o.ended and v.estimate]
        if shown:
            out[cut.id] = (o.ended - shown[-1]).total_seconds() / 60
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recording", default="data/practice")
    folder = ap.parse_args().recording
    refuse_unseen(folder)
    recording = Recording(folder)
    m = misses(recording)
    if not m:
        raise SystemExit("no cut has settled in this recording yet")
    first = min(p[0] for p in recording.passes.values() if p)
    print(f"recorded {first:%Y-%m-%d %H:%M} to {recording.last_pass:%Y-%m-%d %H:%M} UTC")
    print(f"{len(m)} cuts ended with an estimate on show. {sum(x < 0 for x in m.values())} ended before it.")
    print(f"typical miss: {median(abs(x) for x in m.values()):.0f} minutes")


if __name__ == "__main__":
    main()
