"""Copy part of the live recording into data/sample so anyone can check the results.

    python3 scripts/bundle.py

Leaves out National Grid (no reuse terms on its feed yet), map markers that aren't cuts, and rows where only a clock
moved. Then checks that the copy gives the same outcome for every cut as the original.
"""
import gzip
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ohmward.timeline import Recording, _lines  # noqa: E402

RAW, OUT = ROOT / "data" / "raw", ROOT / "data" / "sample"
CLOCKS = {"updatedate", "elapsedtime", "duration", "id"}


def main():
    until = Recording(RAW).last_pass
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.jsonl.gz"):
        old.unlink()
    passes = [x for x in _lines(RAW / "passes.log") if x["at"] <= until.isoformat()]
    (OUT / "passes.log").write_text("".join(json.dumps({**x, "nged": False}) + "\n" for x in passes))
    for network in ("ukpn", "npg"):
        last = {}
        for path in sorted(RAW.glob(f"{network}-*.jsonl")):
            with gzip.GzipFile(OUT / f"{path.name}.gz", "wb", mtime=0) as f:
                for x in _lines(path):
                    row = x["row"]
                    if x["seen"] > until.isoformat() or "MULT-" in x["key"]:
                        continue
                    facts = row and {k: v for k, v in row.items() if k not in CLOCKS}
                    if x["key"] in last and last[x["key"]] == facts:
                        continue
                    last[x["key"]] = facts
                    f.write((json.dumps(x, separators=(",", ":")) + "\n").encode())
    a, b = Recording(RAW, until), Recording(OUT, until)
    for id, cut in a.cuts.items():
        if cut.network != "nged" and a.outcome(id) != b.outcome(id):
            sys.exit(f"{id}: the copy says {b.outcome(id)}, the original {a.outcome(id)}")
    size = sum(p.stat().st_size for p in OUT.iterdir())
    print(f"{len(b.cuts)} cuts to {until:%Y-%m-%d %H:%M} UTC, {size / 1e6:.1f} MB, same outcomes as the original")


if __name__ == "__main__":
    main()
