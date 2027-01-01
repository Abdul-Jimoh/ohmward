"""Who gets paid when miners answer "will it last?" (rules 3). A pure function of the answers and what came true.

The rule: each day miners are ranked by how much less their answers cost than the reference's (`lasting.cost`), added up
over everything they were asked. Each is paid for what it takes off the cost of the average answer of those ranked above it
(the first, off the reference), miners who give the same answers share one payment, and nobody is paid until their lead over
the reference is clearly bigger than luck.

"Clearly bigger" is the test rules 2 already used (`scoring.times_chance`): PROOF times what chance would give counting cut by
cut, and PROOF_BY_DAY times counting day by day, by both ways of counting days. Once a miner passes, its earlier days are paid
too. What nobody has earned is sent to the subnet owner's slot, which is the network's way of paying nobody.

A cut a miner says nothing about, and a round it misses, count as repeating the reference: no gain, no cost. So "too early
to say" is a real answer, and nobody has to guess. Scores are added up, not averaged, so a skipped cut adds nothing.

Your honest chance is the best answer for the score and for the first in the ranking. For those below it isn't quite: they are
paid for moving the average of those above, so leaning a little further than you believe can pay more.

`growing` is the rule we tried instead and turned down: a part of the pay as soon as a lead is part of the way to proven.
`python3 -m ohmward.attack3` shows why.
"""
from .lasting import cost
from .scoring import PROOF, PROOF_BY_DAY, times_chance

SAME = 2  # percent; if the answers of two miners differ by no more than this most of the time, they count as one


def strength(by_cut, *by_day):
    """How far a lead is from proven, by its weakest count. 1 is proven."""
    return min(times_chance(by_cut) / PROOF, *(times_chance(d) / PROOF_BY_DAY for d in by_day))


def switch(s):
    """The part of its pay a miner gets: nothing until its lead is proven, then all of it."""
    return float(s >= 1)


def growing(start, power):
    return lambda s: min(1.0, max(0.0, (s - start) / (1 - start)) ** power)


def middle(answers):
    """The average of whole percentages, to the nearest whole percent."""
    return (2 * sum(answers) + len(answers)) // (2 * len(answers))


def teams(names, asked):
    """Sets of miners whose answers are the same but for noise. asked: [(reference, lasted, {miner: percent})].

    Compared wherever at least one of the two says something other than the reference. A blank is a repeat of the reference.
    """
    parent = {h: h for h in names}

    def root(h):
        while parent[h] != h:
            h = parent[h]
        return h

    own = {h: {} for h in names}
    for i, (reference, _, said) in enumerate(asked):
        for h, p in said.items():
            if p != reference:
                own[h][i] = p
    names = sorted(names)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            either = own[a].keys() | own[b].keys()
            close = sum(abs(own[a].get(n, asked[n][0]) - own[b].get(n, asked[n][0])) <= SAME for n in either)
            if 2 * close > len(either):
                parent[root(b)] = root(a)
    out = {}
    for h in names:
        out.setdefault(root(h), []).append(h)
    return sorted(out.values())


def added(total, trusted, groups, asked):
    """{miner: how much it took off the cost of the average answer of those ranked above it, over one day}."""
    out, above = {}, [[] for _ in asked]
    order = lambda h: (-total[h], h)
    ranked = [sorted((h for h in g if total[h] > 0 and h in trusted), key=order) for g in groups]
    for useful in sorted((g for g in ranked if g), key=lambda g: order(g[0])):
        took, joins = 0, []
        for i, (reference, lasted, said) in enumerate(asked):
            own = next((said[h] for h in useful if h in said), None)
            if own is not None:
                before = middle(above[i]) if above[i] else reference
                took += cost(before, lasted) - cost(middle([*above[i], own]), lasted)
                joins.append((i, own))
        if took > 0:
            for i, own in joins:
                above[i].append(own)
            for h in useful:
                out[h] = took / len(useful)
    return out


def board(days, trust=switch):
    """{miner: {"share", "closer", "asked", "times_chance", "times_chance_by_day", "same_as"}}. What the shares leave over goes to nobody.

    days: {day: [(cut, reference, lasted, {miner: percent})]}, each ask about a line of a cut under the UTC day its answers
    locked. "closer" is the average cost saved over the asks a miner answered.
    """
    by_cut, won, asked_on, first, asked_ = {}, {}, {}, {}, {}
    for day in sorted(days):
        for cut, reference, lasted, said in days[day]:
            base = cost(reference, lasted)
            for h, p in said.items():
                x = base - cost(p, lasted)
                asked_[h] = asked_.get(h, 0) + 1
                for book, key in ((by_cut, cut), (won, day), (asked_on, first.setdefault((h, cut), day))):
                    mine = book.setdefault(h, {})
                    mine[key] = mine.get(key, 0) + x
    trusted = {h: t for h in by_cut if (t := trust(strength(by_cut[h], won[h], asked_on[h]))) > 0}
    earned, same = {}, {h: set() for h in by_cut}
    for day in sorted(days):
        asked = [x[1:] for x in days[day]]
        today = {h: won[h][day] for h in won if day in won[h]}
        groups = teams(list(today), asked)
        for g in groups:
            for h in g:
                same[h] |= set(g) - {h}
        for h, x in added(today, trusted, groups, asked).items():
            earned[h] = earned.get(h, 0) + x * trusted[h]
    all_ = sum(earned[h] for h in sorted(earned))
    most = max((trusted[h] for h in earned), default=0)
    return {h: {"share": round(most * earned.get(h, 0) / all_, 6) if all_ else 0.0, "closer": round(sum(by_cut[h].values()) / asked_[h], 1),
                "asked": asked_[h], "times_chance": round(times_chance(by_cut[h]), 2),
                "times_chance_by_day": round(min(times_chance(won[h]), times_chance(asked_on[h])), 2), "same_as": sorted(same[h])}
            for h in sorted(by_cut)}
