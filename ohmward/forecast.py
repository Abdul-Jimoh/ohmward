"""The published reference forecast. It sees only the recording up to the round."""
import datetime as dt
from statistics import median

from .timeline import MAX_GAP, MIN_CUSTOMERS, OPEN, RESTORED, UTC

SOONEST = dt.timedelta(minutes=15)  # a cut that is still open can't have ended yet
NO_ESTIMATE = dt.timedelta(minutes=120)
ENOUGH = 5  # past cuts, before their median is worth using


def minute(t):
    return t.astimezone(UTC).replace(second=0, microsecond=0)


def finished(recording):
    """(cut, published end, last estimate) for every cut the networks say has ended, recorded live or not."""
    out = []
    for cut in recording.cuts.values():
        last = cut.versions[-1]
        if last.state != RESTORED:
            last = cut.versions[-2] if last.state != OPEN and len(cut.versions) > 1 else last
        if last.state == RESTORED:
            run = next(v for i, v in enumerate(cut.versions)
                       if all(w.state != OPEN for w in cut.versions[i:]) and v.state == RESTORED)
            if run.ended and run.ended > cut.started:
                out.append((cut, run.ended, run.estimate))
    return out


def usual_shift(done):
    """How far the real end usually falls from the network's last estimate. Negative means earlier."""
    misses = [end - estimate for _, end, estimate in done if estimate]
    return median(misses) if misses else dt.timedelta(0)


def usual_length(done):
    lengths = [end - cut.started for cut, end, _ in done]
    return median(lengths) if lengths else NO_ESTIMATE


def lives(recording, moment):
    """(cut, last moment it was known to be off, whether that is its end) for every cut that can have an end.

    Cuts still running have to be in here. Learning only from cuts that have ended is learning from the short ones,
    which is what made the first reference shift every estimate too early.

    Northern Powergrid's end time is only right if we were watching: the field moves on every pass. If a cut ended in a
    gap, all we know is that it lasted until we last saw it off.
    """
    ends = {cut.id: end for cut, end, _ in finished(recording) if cut.network != "npg" or _watched(recording, cut)}
    out = []
    for cut in recording.cuts.values():
        if cut.network == "nged":
            continue
        if cut.id in ends:
            out.append((cut, ends[cut.id], True))
        elif cut.versions[-1].state == OPEN:
            out.append((cut, moment, False))
        elif any(v.state == OPEN for v in cut.versions):
            left = next(v.seen for i, v in enumerate(cut.versions) if all(w.state != OPEN for w in cut.versions[i:]))
            before = [p for p in recording.passes[cut.network] if p < left - dt.timedelta(seconds=60)]
            out.append((cut, max(before[-1:] + [v.seen for v in cut.versions if v.state == OPEN]), False))
    return out


def _watched(recording, cut):
    """Were we recording in the minutes before the cut's final "restored" first showed?"""
    first = next(v.seen for i, v in enumerate(cut.versions) if all(w.state != OPEN for w in cut.versions[i:]))
    before = [p for p in recording.passes[cut.network] if p < first - dt.timedelta(seconds=60)]
    return bool(before) and first - before[-1] <= MAX_GAP


def typical(values):
    """The median of [(value, ended)], where a value that hasn't ended means "at least this much" (Kaplan-Meier)."""
    values = sorted(values, key=lambda x: (x[0], not x[1]))
    left = 1.0
    for i, (value, ended) in enumerate(values):
        if ended:
            left *= 1 - 1 / (len(values) - i)
            if left <= 0.5:
                return value
    return values[-1][0]


def at_this_age(past, cut, age, measure):
    """`measure` of the past cuts that lasted at least this long: the same network's if there are enough, else all."""
    found = [(c.network, value, ended) for c, last, ended in past
             if c.id != cut.id and last - c.started > age and (value := measure(c, last)) is not None]
    for group in ([x for x in found if x[0] == cut.network], found):
        if len(group) >= ENOUGH:
            return typical([x[1:] for x in group])
    return None


def guess(past, cut, moment):
    """The reference for one cut, given what `lives` says about past ones.

    With a company estimate still to come: that estimate, moved by how far the end usually fell from the estimate
    past cuts were showing at this age. With none, or one that has already passed: how much longer they usually ran.
    """
    estimate, age = cut.at(moment).estimate, moment - cut.started

    def miss(c, last):
        shown = c.at(c.started + age) or c.versions[0]
        if shown.state == OPEN and shown.estimate and shown.estimate > max(c.started + age, shown.seen):
            return last - shown.estimate

    if estimate and estimate > moment:
        end = estimate + (at_this_age(past, cut, age, miss) or dt.timedelta(0))
    else:
        left = at_this_age(past, cut, age, lambda c, last: last - c.started - age)
        end = moment + (max(age, NO_ESTIMATE) if left is None else left)
    return minute(max(end, moment + SOONEST))


def _share(values):
    """The share that is true, pulled towards one half by one cut."""
    return (sum(values) + 0.5) / (len(values) + 1)


def _lasted(past, cut, age, limit):
    """[(past cut, did it last beyond the limit)] for cuts that lasted this long and whose answer is known."""
    return [(c, last - c.started > limit) for c, last, ended in past
            if c.id != cut.id and last - c.started > age and (ended or last - c.started > limit)
            and max(v.customers for v in c.versions) >= MIN_CUSTOMERS]


def usual_chance(past, cut, moment, hours):
    """The reference's chance that a cut lasts beyond this many hours: how often past cuts of this age did."""
    alike = _lasted(past, cut, moment - cut.started, dt.timedelta(hours=hours))
    mine = [x for c, x in alike if c.network == cut.network]
    return _share(mine if len(mine) >= ENOUGH else [x for _, x in alike])


def company_chance(past, cut, moment, hours):
    """The company never gives a chance, so it gets the best one its statement supports: how often past cuts of this
    age lasted beyond the limit when the company was saying the same (beyond it, within it, or nothing current)."""
    age, limit = moment - cut.started, dt.timedelta(hours=hours)

    def says(c, at):
        v = c.at(at) or c.versions[0]
        return None if not v.estimate or v.estimate <= at else v.estimate - c.started > limit

    now = says(cut, moment)
    return _share([x for c, x in _lasted(past, cut, age, limit) if says(c, c.started + age) == now])


def reference(recording, moment):
    """What past cuts did from the same age on. Published with every round; matching it earns nothing."""
    past = lives(recording, moment)
    return {cut.id: guess(past, cut, moment) for cut in recording.open_at(moment)}
