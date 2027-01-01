"""Turn the recorder's raw versions into one timeline per power cut, with a settled end or "can't tell".

The rules for "ended", per network:

  ukpn  The row says Restored and carries restoreddatetime. That time is the end.
  npg   incidentstatus moves from 5 to 6. The end is the updatedate on the first row that says 6.
  nged  The feed never says a cut is over; its rows just leave. These cuts are never settled.

and for all of them:

  * An end only settles after the network has said "restored" for QUIET without reopening the cut.
  * Once settled it stands: if the cut goes off again later, that is a new outage. This holds for rounds under rules 2
    and for the exam. Rounds under rules 1, and `measure`, take the last end, so a later reopening erases an earlier one.
  * A row that leaves while the cut is open is "can't tell", never an end.
  * If our recorder was off for more than MAX_GAP around the moment a cut turned to restored, it is "can't tell".

Which cuts count: those with at least MIN_CUSTOMERS customers off. Northern Powergrid adds customers it only predicts are
off, and one phone call can predict dozens, so there a cut also needs MIN_CUSTOMERS confirmed customers or MIN_CALLS
calls. That is a hurdle, not proof: the feed has shown 4 calls about a cut with 2 customers, so repeat calls add up.
UK Power Networks publishes one number and doesn't say whether it is confirmed.
"""
import bisect
import copy
import datetime as dt
import gzip
import itertools
import json
import pathlib
import re
from dataclasses import dataclass, field, replace
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
LONDON = ZoneInfo("Europe/London")
QUIET = dt.timedelta(minutes=60)
MAX_GAP = dt.timedelta(minutes=15)
MIN_CUSTOMERS = 3
MIN_CALLS = 3

OPEN, RESTORED, GONE = "open", "restored", "gone"


def when(text):
    """A published time as UTC. The networks that leave the zone out write UK local time."""
    if not text:
        return None
    # Python 3.10 only reads fractions of 3 or 6 digits; the feeds send any number.
    t = dt.datetime.fromisoformat(re.sub(r"\.(\d+)", lambda m: "." + m[1][:6].ljust(6, "0"), text).replace("Z", "+00:00"))
    return (t if t.tzinfo else t.replace(tzinfo=LONDON)).astimezone(UTC)


@dataclass(frozen=True)
class Version:
    seen: dt.datetime
    state: str
    estimate: dt.datetime | None = None
    ended: dt.datetime | None = None
    customers: int = 0
    calls: int = 0
    stage: str = ""
    confirmed: int | None = None  # None where the network doesn't say


@dataclass
class Cut:
    id: str
    network: str
    started: dt.datetime
    lat: float | None = None
    lon: float | None = None
    area: str = ""
    versions: list = field(default_factory=list)
    causes: list = field(default_factory=list)  # [(first seen, the network's code or name for the cause)], oldest first

    def at(self, moment):
        """The version on show at a moment, or None if we hadn't seen the cut yet."""
        seen = [v for v in self.versions if v.seen <= moment]
        return seen[-1] if seen else None

    def cause(self, moment):
        """What the network was giving as the cause at a moment, in its own words, or ""."""
        return next((why for seen, why in reversed(self.causes) if seen <= moment), "")

    def counts(self):
        """Is it more than one or two homes, on more than one phone call?"""
        backed = lambda v: v.confirmed is None or v.confirmed >= MIN_CUSTOMERS or v.calls >= MIN_CALLS
        return any(v.customers >= MIN_CUSTOMERS and backed(v) for v in self.versions)


@dataclass(frozen=True)
class Outcome:
    status: str  # settled | open | void
    ended: dt.datetime | None = None
    why: str = ""
    back: dt.datetime | None = None  # when we first saw the "restored" this is about
    stood: bool = False              # it was still "restored" an hour later, and we were watching


def _ukpn(r):
    if r["powercuttype"] == "Multiple":  # a map marker grouping other rows, not a cut
        return None
    over = r["powercuttype"] == "Restored"
    return dict(id=r["incidentreference"], started=when(r["receiveddate"] or r["creationdatetime"]),
                where=r.get("geopoint"), area=r["postcodesaffected"] or "", cause=r.get("incidentcategory")), dict(
        state=RESTORED if over else OPEN, estimate=when(r["estimatedrestorationdate"]),
        ended=when(r["restoreddatetime"]) if over else None, customers=r["nocustomeraffected"] or 0,
        calls=r["nocallsreported"] or 0, stage=str(r["statusid"]))


def _npg(r):
    over = r["incidentstatus"] == 6
    return dict(id=r["reference"], started=when(r["loggedtime"]), where=r.get("geopoint"), area=r["area"] or "", cause=r.get("powercutcategory")), dict(
        state=RESTORED if over else OPEN, estimate=when(r["estimatedtimetillresolution"]),
        ended=when(r["updatedate"]) if over else None,
        customers=(r["totalconfirmedpowercut"] or 0) + (r["totalpredictedpowercut"] or 0),
        calls=r["numberofcalls"] or 0, stage=str(r["customerstagesequence"]), confirmed=r["totalconfirmedpowercut"] or 0)


def _nged(r):
    n = lambda k: int(r[k] or 0)
    return dict(id=r["Incident ID"], started=when(r["Start Time"]),
                where={"lat": float(r["Location Latitude"]), "lon": float(r["Location Longitude"])}, area=r["Region"]), dict(
        state=OPEN, estimate=when(r["ETR"]), customers=n("Confirmed Off") + n("Predicted Off"),
        stage=r["Resource Status"])


READERS = {"ukpn": _ukpn, "npg": _npg, "nged": _nged}


def _lines(path):
    with (gzip.open(path, "rt") if path.suffix == ".gz" else open(path)) as f:
        for line in f:
            try:
                yield json.loads(line)
            except ValueError:
                continue  # a line cut short by a crash


ROOT = pathlib.Path(__file__).resolve().parent.parent


def refuse_unseen(recording):
    """The recording the exam is on (data/local/london) is for `exam` alone: until it is opened, nobody looks at how its
    cuts ended. Stops any folder called london, or a link to one."""
    typed, real = pathlib.Path(recording), pathlib.Path(recording).resolve()
    parts = (*typed.parts, *(real.relative_to(ROOT) if real.is_relative_to(ROOT) else real).parts)
    if "london" in (p.lower() for p in parts):
        raise SystemExit(f"{recording} is the unseen recording. Only the exam may read it")


class _SplitPass(Exception):
    """Rows seen at one moment aren't next to each other in the files. The recorder never writes them like that."""


def _one_by_one(rows):
    """(moment, rows seen then), holding only one pass in memory."""
    done = set()
    for seen, batch in itertools.groupby(rows, key=lambda x: x["seen"]):
        if seen in done:
            raise _SplitPass
        done.add(seen)
        yield seen, batch


def _all_at_once(rows):
    """The same, whatever order the rows are in."""
    batches = {}
    for x in rows:
        batches.setdefault(x["seen"], []).append(x)
    return batches.items()


class Recording:
    """Everything the recorder saw up to `until`. Nothing later is read, so a replay can't peek.
    unseen: only the exam sets this, to read the recording that `refuse_unseen` keeps from everything else."""

    def __init__(self, folder, until=None, unseen=False):
        if not unseen:
            refuse_unseen(folder)
        folder = pathlib.Path(folder)
        self.until = until
        self.passes = {n: [] for n in READERS}
        for line in _lines(folder / "passes.log"):
            at = dt.datetime.fromisoformat(line["at"])
            if until is None or at <= until:
                for n in READERS:
                    if line.get(n):
                        self.passes[n].append(at)
        try:  # one pass at a time: weeks of recording don't fit in memory when several miners read them at once
            self._read(folder, _one_by_one)
        except _SplitPass:
            self._read(folder, _all_at_once)

    def _read(self, folder, batches):
        self.cuts = {}
        for network, read in READERS.items():
            rows = (x for path in sorted(folder.glob(f"{network}-*.jsonl*")) for x in _lines(path)
                    if self.until is None or dt.datetime.fromisoformat(x["seen"]) <= self.until)
            self._build(network, batches(rows), read)

    def _build(self, network, batches, read):
        owner, live = {}, {}  # feed key -> cut, cut -> its keys still in the feed
        for seen, batch in batches:
            seen = dt.datetime.fromisoformat(seen)
            touched = {}
            for x in batch:
                if x["row"] is None:
                    cut_id = owner.pop(x["key"], None)
                    if cut_id:
                        live[cut_id].discard(x["key"])
                        touched.setdefault(cut_id, None)
                    continue
                parsed = read(x["row"])
                if parsed is None:
                    continue
                about, version = parsed
                cut = self.cuts.get(about["id"])
                if cut is None:
                    where = about["where"] or {}
                    cut = self.cuts[about["id"]] = Cut(about["id"], network, about["started"], where.get("lat"),
                                                      where.get("lon"), about["area"])
                if (why := str(about.get("cause") or "")) != (cut.causes[-1][1] if cut.causes else ""):
                    cut.causes.append((seen, why))
                owner[x["key"]] = cut.id
                live.setdefault(cut.id, set()).add(x["key"])
                # One npg cut is published as a row per postcode. It is open while any of them is.
                if touched.get(cut.id) is None or version["state"] == OPEN:
                    touched[cut.id] = version
            for cut_id, version in touched.items():
                versions = self.cuts[cut_id].versions
                if version is None:
                    if live[cut_id]:
                        continue  # some of its rows left, others remain
                    new = Version(seen, GONE)
                else:
                    new = Version(seen, **version)
                if not versions or _facts(versions[-1]) != _facts(new):
                    versions.append(new)

    def as_of(self, moment):
        """The same as reading the files again with until=moment, without the wait."""
        past = copy.copy(self)
        past.until = moment if self.until is None else min(moment, self.until)
        past.passes = {n: p[:bisect.bisect_right(p, past.until)] for n, p in self.passes.items()}
        past.cuts = {}
        for cut in self.cuts.values():
            seen = [v for v in cut.versions if v.seen <= past.until]
            if seen:
                past.cuts[cut.id] = replace(cut, versions=seen, causes=[x for x in cut.causes if x[0] <= past.until])
        return past

    @property
    def last_pass(self):
        return max((p[-1] for p in self.passes.values() if p), default=None)

    def outcome(self, cut_id, asked=None):
        """What the record says happened, as of the last pass.

        With `asked`, the first end after that moment that stood for QUIET, whatever the cut did later. Without it, the
        last end, and only if the cut never went off again.
        """
        cut = self.cuts[cut_id]
        if cut.network == "nged":
            return Outcome("void", why="National Grid never publishes when a cut ended")
        runs = restorations(cut.versions, asked)
        if asked is None:
            runs = [r for r in runs if r[1] is None]
        if not runs:
            return Outcome("void", why="left the feed while still open") if cut.versions[-1].state == GONE else Outcome("open")
        run = runs[0][0]
        first = run[0]
        hour = first.seen + QUIET
        watched = [p for p in self.passes[cut.network] if p >= first.seen]
        gap = any(b - a > MAX_GAP for a, b in zip(watched, watched[1:]) if a < hour)
        left = any(v.state == GONE and v.seen < hour for v in run)
        waiting = not watched or watched[-1] < hour
        found = lambda status, why="", ended=None: Outcome(status, ended, why, first.seen, not (gap or left or waiting))
        if first.ended is None:
            return found("void", "marked restored without a time")
        before = [p for p in self.passes[cut.network] if p < first.seen - dt.timedelta(seconds=60)]
        if not before or first.seen - before[-1] > MAX_GAP:
            return found("void", "we weren't recording when it was restored")
        if gap:
            return found("void", "we stopped recording before the end was settled")
        if left:
            return found("void", "left the feed before the end was settled")
        if waiting:
            return found("open", "restored, waiting to see if it reopens")
        return found("settled", ended=first.ended)

    def biggest(self, cut_id):
        return max(v.customers for v in self.cuts[cut_id].versions)

    def open_at(self, moment):
        return [c for c in self.cuts.values() if (v := c.at(moment)) and v.state == OPEN]


def restorations(versions, asked=None):
    """[(an unbroken run of "restored", when the cut was next seen off or None)], from the outage on at `asked` onwards.
    Runs that were over within QUIET are left out: the power wasn't really back."""
    if asked:
        off = [i for i, v in enumerate(versions) if v.state == OPEN and v.seen <= asked]
        versions = versions[off[-1] if off else 0:]
    out, run = [], []
    for v in versions:
        if v.state == OPEN:
            if run and v.seen - run[0].seen >= QUIET:
                out.append((run, v.seen))
            run = []
        elif run or v.state == RESTORED:
            run.append(v)
    return out + [(run, None)] if run else out


def _facts(v):
    # npg moves updatedate on every pass; only the first "restored" time means anything.
    return (v.state, v.estimate, v.customers, v.confirmed, v.calls, v.stage)
