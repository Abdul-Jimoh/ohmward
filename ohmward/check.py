"""Check any round yourself, without taking the validator's word for it, or ours.

    python -m ohmward.check                        the newest round that has closed, from the running validator
    python -m ohmward.check 20261229T120003Z       one round, from this repo or the running validator
    python -m ohmward.check all                    every round, and the whole scoreboard against the validator's own
    python -m ohmward.check --from http://ADDRESS  from another validator, or --from FOLDER for files you have

For each round it: works out the reference again from what the list says; reads every answer's fingerprint back from the chain
at its own block, and checks that block came before the lock; opens the seals itself; reads how each cut ended from the
recording; and adds up what each answer cost. It also compares the list with the recording: did the company really say that?
By default that recording is the validator's own, so to trust nobody, give yours with --recording.

What nobody can see from outside is an answer the validator turned away or left out. The miner who sent it can: its
fingerprint is on chain.

The two rounds in data/rounds and the 64 in data/testnet were made under older rules and are scored by those. The first two
were on a local chain that no longer exists, so their fingerprints can't be looked up.
"""
import argparse
import asyncio
import datetime as dt
import json
import pathlib
import tempfile

import bittensor as bt
import httpx

from . import lasting, round3, rounds, scoring
from .mine import NETUID, validators
from .serve import ROUND_ID, check
from .timeline import Recording
from .validator import show

OLD = {"data/testnet/rounds": "data/testnet/recording", "data/rounds": "data/sample"}
FILES = ("round.json", "sealed.json")


async def fingerprints(client, netuid, round_, sealed):
    """[(miner, why it doesn't hold or None)] for every answer that was counted."""
    return [(h, (await check(client, netuid, round_, h, s["sealed"], s["block"]))[0]) for h, s in sorted(sealed.items()) if s["sealed"]]


async def download(http, url, folder, names):
    for name in names:
        (folder / "rounds" / name).mkdir(parents=True, exist_ok=True)
        for file in FILES:
            (folder / "rounds" / name / file).write_bytes((await http.get(f"{url}/rounds/{name}/{file}")).raise_for_status().content)


async def download_recording(http, url, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for file in (await http.get(f"{url}/recording")).raise_for_status().json():
        if pathlib.PurePath(file).name != file:
            raise ValueError("a file name that isn't one")
        async with http.stream("GET", f"{url}/recording/{file}") as r:
            r.raise_for_status()
            with open(folder / file, "wb") as f:
                async for part in r.aiter_bytes():
                    f.write(part)


def one(round_, answers, recording):
    """Prints a round cut by cut. Returns its outcomes."""
    came = round3.outcomes(round_, recording)
    names = sorted(answers)
    print(f"\n{'cut':<16}{'line':>5}{'lasted?':>12}{'company':>9}" + "".join(f"{h[:8]:>10}" for h in names))
    cost = {h: 0 for h in names}
    for c, lines in came.items():
        for h, y in lines.items():
            reference = round_["cuts"][c]["reference"][h]
            print(f"{c:<16}{h + ' h':>5}{ {True: 'yes', False: 'no', None: 'not counted', 'open': 'not yet'}[y]:>12}{reference:>8}%"
                  + "".join(f"{str(answers[m].get(c, {}).get(h, 'blank')) + ('%' if h in answers[m].get(c, {}) else ''):>10}" for m in names))
            if y in (True, False):
                for m in names:
                    cost[m] += lasting.cost(reference, y) - lasting.cost(answers[m].get(c, {}).get(h, reference), y)
    print(f"{'closer than the company, added up':<42}" + "".join(f"{cost[h]:>10}" for h in names))
    return came


async def old(folder, home, netuid, network):
    """A round under rules 1 or 2, from this repo."""
    round_, sealed = (json.loads((folder / f).read_text()) for f in FILES)
    print(f"round {round_['id']}, rules {round_.get('rules', 1)}: when will it end? {len(round_['cuts'])} cuts")
    if home == "data/rounds":
        print("fingerprints: they were on a local chain that is gone, so they can't be looked up")
    else:
        async with bt.Subtensor(network) as client:
            for h, why in await fingerprints(client, netuid, round_, sealed):
                print(f"  {h[:8]} {why or 'fingerprint is on chain, from before the lock'}")
    with tempfile.TemporaryDirectory() as t:
        for f in FILES:
            (pathlib.Path(t) / f).write_text((folder / f).read_text())
        rounds.open_sealed(t)
        loaded = [rounds.load_answers(t)]
    print("seals opened")
    show(loaded, scoring.pay(loaded, rounds.reader(OLD[home])))


async def main_(a):
    for home in OLD:
        if ROUND_ID.fullmatch(a.round or "") and (pathlib.Path(home) / a.round).exists():
            return await old(pathlib.Path(home) / a.round, home, a.netuid, a.network)
    with tempfile.TemporaryDirectory() as temp:
        folder, theirs = pathlib.Path(temp), None
        async with bt.Subtensor(a.network) as client, httpx.AsyncClient(timeout=60) as http:
            source = a.source or next(iter((await validators(client, a.netuid)).values()), None)
            if source is None:
                raise SystemExit("no validator has published an address. Give one with --from")
            now = dt.datetime.now(dt.timezone.utc)
            if source.startswith("http"):
                source = source.rstrip("/")
                listed = (await http.get(f"{source}/rounds")).raise_for_status().json()
                if any(not ROUND_ID.fullmatch(r["id"]) for r in listed):
                    raise SystemExit("that validator lists a round with a strange name")
                done = [r["id"] for r in listed if round3.closed(r, now)]
                wanted = done if a.round == "all" else [a.round] if a.round else done[-1:]
                if not wanted:
                    raise SystemExit("no round has closed yet: a round closes about 7 hours after it opens")
                await download(http, source, folder, wanted)
                if not a.recording:
                    await download_recording(http, source, folder / "recording")
                theirs = (await http.get(f"{source}/scores")).raise_for_status().json()
            else:
                folder = pathlib.Path(source)
                wanted = [d.name for d in sorted((folder / "rounds").iterdir()) if ROUND_ID.fullmatch(d.name)]
                wanted = wanted if a.round == "all" else [a.round] if a.round else wanted[-1:]
            bad, unsure, judged = 0, 0, []
            recording = Recording(a.recording or folder / "recording")
            for name in wanted:
                round_, sealed = (json.loads((folder / "rounds" / name / f).read_text()) for f in FILES)
                if why := round3.wrong(round_):
                    bad += 1
                    print(f"round {name}: NOT A POSSIBLE LIST: {why}")
                    continue
                if (opens := dt.datetime.fromisoformat(round_["reveal_at"])) > dt.datetime.now(dt.timezone.utc):
                    raise SystemExit(f"round {name}: its answers are sealed until {opens:%H:%M:%S} UTC on {opens:%d %B}. Nobody can read them before")
                doubts = round3.doubts(round_, recording)
                honest = {c for c, why in doubts.items() if a.recording and why in (round3.START, round3.UNSEEN)}  # one of the two may have been down
                unsure += len(honest)
                for c in sorted(honest):
                    print(f"{c}: {doubts[c]} in your recording. That happens when one of the two recorders was down as the cut began")
                wrong = [f"{c}: the recording doesn't show what the list says: {why}" for c, why in doubts.items() if c not in honest]
                held = await fingerprints(client, a.netuid, round_, sealed)
                failed = [f"{h[:8]} {why}" for h, why in held if why]
                bad += len(wrong) + len(failed)
                print(f"round {name}: {len(round_['cuts'])} cuts. The company's chances match the table, and the list {'DOES NOT MATCH THE RECORDING' if wrong else 'matches the recording' + (f' but for {len(honest)} cut(s) it cannot confirm' if honest else '')}; "
                      f"{len(held) - len(failed)} of {len(held)} fingerprints were on chain before the lock", *wrong, *failed, sep="\n  " if wrong or failed else "")
                with tempfile.TemporaryDirectory() as t:
                    for f in FILES:
                        (pathlib.Path(t) / f).write_text((folder / "rounds" / name / f).read_text())
                    round3.open_sealed(pathlib.Path(t))
                    round_, answers = round3.load(pathlib.Path(t))
                judged.append((round_, answers, one(round_, answers, recording) if len(wanted) == 1 else round3.outcomes(round_, recording)))
        if len(wanted) > 1:
            board = round3.scoreboard(judged)
            print(f"\n{'miner':<10}{'share of pay':>14}{'closer, per ask':>17}{'times chance':>14}{'by day':>8}")
            for h, m in sorted(board.items(), key=lambda x: -x[1]["closer"]):
                print(f"{h[:8]:<10}{m['share']:>14.1%}{m['closer']:>17}{m['times_chance']:>14}{m['times_chance_by_day']:>8}")
            if theirs and theirs["rounds"] == len(judged):
                same = theirs["miners"] == board
                bad += not same
                print("the validator's own scoreboard", "is the same" if same else "IS DIFFERENT")
        print(f"\n{bad} THING(S) DON'T CHECK OUT" if bad else f"\n{unsure} CUT(S) COULDN'T BE CONFIRMED by your recording. The rest checks out" if unsure
              else "\nEVERYTHING CHECKS OUT")
        return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("round", nargs="?", help="a round's id, or all. Left out: the newest that has closed")
    ap.add_argument("--from", dest="source", help="a validator's address, or a folder with rounds/ and recording/")
    ap.add_argument("--recording", help="your own recording, instead of the validator's")
    ap.add_argument("--netuid", type=int, default=NETUID)
    ap.add_argument("--network", default="test")
    a = ap.parse_args()
    raise SystemExit(1 if asyncio.run(main_(a)) else 0)


if __name__ == "__main__":
    main()
