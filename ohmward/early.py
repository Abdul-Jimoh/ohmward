"""How old must a power cut be before our answer is any use?

    python3 -m ohmward.early      about twenty seconds. Ends with the squared error of both, for the README

"Too early to say" is a real answer. We only say a cut will last, or won't, when the example miner is at least 70% sure
(`round3.in_words`). For each of 3, 4 and 6 hours this prints, by the age of the cut: how often we'd have said anything, how
often that was right, and how often the company's own estimate, held to the same bar, would have been. "Lasted" is how many
of those cuts did go on past the line: what you would score by always saying "it will last".

Every cut counts once in each row. It was forecast by weights and a reference made without it, but the miner's form was chosen
on these same cuts, so unseen ones may do worse.
"""
from . import lasting, longcut, round3

AGES = ((0, 30), (30, 60), (60, 90), (90, 120), (120, 150), (150, 180), (180, 210), (210, 240), (240, 300), (300, 360))  # minutes


def asked():
    """[(cut id, age in minutes, line, lasted, company's chance, our chance)], each forecast made without that cut's block of time."""
    rows = longcut.lessons()
    weights = [longcut.fit([(x, y) for b, _, _, _, y, _, x in rows if b != k]) for k in range(longcut.BLOCKS)]
    return [(c.id, (moment - c.started).total_seconds() / 60, line, lasted, reference, longcut.chance(weights[b], x))
            for b, c, moment, line, lasted, reference, x in rows]


def said(rows):
    """(share told "will last", share told "won't", share of the told that were right). rows: [(percent, lasted)]."""
    sure = [(round3.in_words(p) == "will last", lasted) for p, lasted in rows if round3.in_words(p) != "too early to say"]
    yes = sum(a for a, _ in sure)
    return yes / len(rows), (len(sure) - yes) / len(rows), sum(a == b for a, b in sure) / len(sure) if sure else 0.0


def main():
    rows = asked()
    print("                                 ours                       the company's")
    print("age of the cut   cuts  lasted    will   won't   right       will   won't   right")
    for line in lasting.LINES:
        print(f"will it last beyond {line} hours?")
        for a, b in AGES:
            if a >= line * 60:
                break
            first = {}
            for id, age, h, lasted, reference, ours in rows:
                if h == line and a <= age < b:
                    first.setdefault(id, (reference, ours, lasted))
            us, them = said([(o, y) for _, o, y in first.values()]), said([(r, y) for r, _, y in first.values()])
            lasted = sum(y for *_, y in first.values()) / len(first)
            print(f"  {a:3} to {b:3} min   {len(first):4}  {lasted:6.0%}  " + "    ".join("".join(f"{x:8.0%}" for x in t) for t in (us, them)))
    print("\nsquared error of the chance, every half hour of every cut, lower is better")
    for line in lasting.LINES:
        error = lambda k: sum((x[k] / 100 - x[3]) ** 2 for x in rows if x[2] == line) / sum(x[2] == line for x in rows)
        print(f"  {line} hours   ours {error(5):.3f}   the company's {error(4):.3f}")


if __name__ == "__main__":
    main()
