"""The published reference forecast, and the example miners' models. Both see only the recording up to the round."""
import datetime as dt
from statistics import median

from .timeline import OPEN, RESTORED, UTC

SOONEST = dt.timedelta(minutes=15)  # a cut that is still open can't have ended yet
NO_ESTIMATE = dt.timedelta(minutes=120)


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


def reference(recording, moment):
    """The network's estimate moved by its usual error. Published with every round; matching it earns nothing."""
    done = finished(recording)
    shift, length = usual_shift(done), usual_length(done)
    out = {}
    for cut in recording.open_at(moment):
        estimate = cut.at(moment).estimate
        guess = estimate + shift if estimate else cut.started + length
        out[cut.id] = minute(max(guess, moment + SOONEST))
    return out


def simple_model(recording, moment):
    """The example miner. Halfway between two guesses:

    the network's estimate moved by that network's own usual error, and
    how much longer past cuts on the same network ran, once they had already run as long as this one.
    """
    done = finished(recording)
    out = {}
    for cut in recording.open_at(moment):
        same = [d for d in done if d[0].network == cut.network]
        age = moment - cut.started
        survivors = [end - c.started - age for c, end, _ in same if end - c.started > age]
        left = median(survivors) if len(survivors) >= 5 else usual_length(done)
        by_survival = moment + left
        estimate = cut.at(moment).estimate
        guess = by_survival
        if estimate:
            moved = max(estimate + usual_shift(same or done), moment + SOONEST)
            guess = moved + (by_survival - moved) / 2 if len(survivors) >= 5 else moved
        out[cut.id] = minute(max(guess, moment + SOONEST))
    return out
