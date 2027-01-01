"""The validator: opens rounds, collects sealed answers, and pays once the power companies' records settle.

    python -m ohmward.validator open  --key //validator --netuid 2      publish the open cuts, collect sealed answers
    python -m ohmward.validator score --key //validator --netuid 2      open the seals, score every round, set weights
    python -m ohmward.validator score                                   the same sums with no chain, to check them
"""
import argparse
import asyncio
import datetime as dt
import json
import pathlib

from . import rounds, scoring
from .timeline import UTC, Recording

BURN_UID = 0  # the subnet owner's slot. Weight sent there is the network's way of paying nobody.


MOST = 1_000_000  # bytes read from one miner


async def _ask(http, validator, miner, body, seconds):
    """One miner's sealed answer. Whatever the miner sends, or doesn't, the round goes on for everyone else."""
    try:
        return await asyncio.wait_for(_reply(http, validator, miner, body), seconds)
    except Exception as x:
        return {"sealed": None, "why": f"no answer: {type(x).__name__}"}


async def _reply(http, validator, miner, body):
    import bittensor as bt

    from . import chain
    axon = miner.axon.replace(chain.HERE + ":", "127.0.0.1:")
    headers = bt.http_auth.sign(validator, method="POST", path="/round", body=body, receiver_ss58=miner.hotkey)
    headers = {**headers, "accept-encoding": "identity"}
    async with http.stream("POST", f"http://{axon}/round", content=body, headers=headers) as r:
        r.raise_for_status()
        got = bytearray()
        async for part in r.aiter_raw():  # raw: a few compressed bytes could unpack to gigabytes
            got += part
            if len(got) > MOST:
                raise ValueError("reply too long")
    sealed = json.loads(got)["sealed"]
    if not isinstance(sealed, str):
        raise ValueError("not text")
    return {"sealed": sealed, "received_at": rounds.iso(dt.datetime.now(UTC))}


async def _check(client, netuid, round_, hotkey, answer):
    """A sealed answer counts only if it came before the lock, opens when the round says, and is on chain."""
    from bittensor import timelock

    from . import chain
    if not answer["sealed"]:
        return answer
    refuse = lambda why: {**answer, "refused": answer["sealed"], "sealed": None, "why": why}
    if answer["received_at"] > round_["locks_at"]:
        return refuse("arrived after the lock")
    try:
        opens = timelock.Timelocked.parse(answer["sealed"]).reveal_round
        fingerprinted = chain.note(round_["id"], answer["sealed"])
    except Exception:
        return refuse("not a sealed answer")
    if opens != timelock.round_at(round_["reveal_at"]):
        return refuse("sealed until a different time")
    text, block = await chain.published_note(client, netuid, hotkey)
    if text != fingerprinted:
        return refuse("its fingerprint isn't on chain")
    return {**answer, "block": block}


async def open_round(a):
    import bittensor as bt
    import httpx

    from . import chain
    validator = chain.key(a.key)
    async with bt.Subtensor(a.network) as client:
        graph = await client.subnets.metagraph(a.netuid)
        miners = {n.hotkey: n for n in graph.neurons if n.axon and n.hotkey != validator.ss58_address}
        moment = dt.datetime.now(UTC).replace(microsecond=0)
        recording = Recording(a.recording, until=moment)
        if moment - recording.last_pass > dt.timedelta(minutes=10):
            raise SystemExit(f"the recording stopped at {recording.last_pass:%H:%M} UTC; not opening a round on old data")
        round_ = rounds.make(recording, moment, miners, dt.timedelta(seconds=a.lock), dt.timedelta(seconds=a.lock + 30))
        folder = pathlib.Path(a.rounds) / round_["id"]
        rounds.write(folder / "round.json", round_)
        print(f"round {round_['id']}: {len(round_['cuts'])} open cuts, {len(miners)} miners")
        body = rounds.body(round_)
        async with httpx.AsyncClient(timeout=a.lock) as http:
            got = await asyncio.gather(*(_ask(http, validator, m, body, a.lock) for m in miners.values()))
        sealed = {h: await _check(client, a.netuid, round_, h, g) for h, g in zip(miners, got)}
        rounds.write(folder / "sealed.json", sealed)
        for h, s in sealed.items():
            print(f"  {h[:8]}  " + (f"sealed, fingerprint in block {s['block']}" if s["sealed"] else s["why"]))
        print(f"locked. Nobody can read the answers before {round_['reveal_at'][11:19]} UTC")


def score(a):
    """Open what can be opened and work out the scoreboard. Needs only the rounds and the recording."""
    loaded, later = [], 0
    for folder in sorted(pathlib.Path(a.rounds).iterdir()):
        if not (folder / "sealed.json").exists():
            continue
        if a.cuts_before and any(dt.datetime.fromisoformat(c["started"]) >= a.cuts_before
                                 for c in json.loads((folder / "round.json").read_text())["cuts"].values()):
            later += 1
            continue
        if not (folder / "answers.json").exists():
            from bittensor import timelock  # only opening a seal needs the SDK
            try:
                rounds.open_sealed(folder)
            except timelock.TimelockNotReady:
                print(f"round {folder.name} is still sealed")
                continue
        loaded.append(rounds.load_answers(folder))
    if later:
        print(f"{later} round(s) left sealed: they ask about cuts that started after {a.cuts_before:%Y-%m-%d %H:%M} UTC")
    if not loaded:
        raise SystemExit("no rounds to score")
    board = scoring.pay(loaded, rounds.reader(a.recording))
    show(loaded, board)
    if a.board:
        rounds.write(a.board, board)
    return board


def show(loaded, board):
    c = board["counts"]
    print(f"{len(loaded)} round(s), {board['closed_rounds']} closed. Cuts: {c['ended']} ended, {c['outlasted']} outlasted the "
          f"horizon, {c['open']} undecided, {c['void']} don't count")
    if not board["closed_rounds"]:
        print(f"nothing is paid until a round closes; the first closes at {loaded[0][0]['closes_at'][:16]} UTC")
    new = any(m["times_chance"] is not None for m in board["miners"].values())
    print("  miner     minutes closer than the reference   share of pay" + (f"   lead / chance (needs {scoring.PROOF})   by day (needs {scoring.PROOF_BY_DAY})" if new else ""))
    for h, m in sorted(board["miners"].items(), key=lambda x: -x[1]["minutes_closer"]):
        same = f"   same answers as {', '.join(x[:8] for x in m['same_as'])}" if m["same_as"] else ""
        lead = f"{m['times_chance']:>16.1f}{m['times_chance_by_day']:>21.1f}" if m["times_chance"] is not None else " " * 37 * new
        print(f"  {h[:8]}  {m['minutes_closer']:>10.1f}   {m['share']:>28.1%}{lead}{same}")


async def set_weights(a, board):
    import bittensor as bt

    from . import chain
    if not board["closed_rounds"]:
        return
    async with bt.Subtensor(a.network) as client:
        graph = await client.subnets.metagraph(a.netuid)
        uid = {n.hotkey: n.uid for n in graph.neurons}
        weights = {uid[h]: m["share"] for h, m in board["miners"].items() if m["share"] and h in uid}
        if a.pay_nobody or not weights:
            weights = {BURN_UID: 1.0}
        chain.must(await client.execute(bt.SetWeights(netuid=a.netuid, weights=weights), chain.key(a.key)), "setting weights")
        print(f"weights sent to netuid {a.netuid}: {weights}" + ("  (these rounds pay nobody, whatever they scored)" if a.pay_nobody else "  (nobody is ahead of the reference by more than luck)" if BURN_UID in weights else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=["open", "score"])
    ap.add_argument("--key", help="wallet/hotkey, or //Name on a local chain")
    ap.add_argument("--netuid", type=int)
    ap.add_argument("--network", default="local")
    ap.add_argument("--recording", default="data/raw")
    ap.add_argument("--rounds", default="data/rounds")
    ap.add_argument("--lock", type=int, default=90, help="seconds miners have to answer")
    ap.add_argument("--cuts-before", type=dt.datetime.fromisoformat, help="leave rounds sealed if any of their cuts started at or after this time, with its zone")
    ap.add_argument("--pay-nobody", action="store_true", help="show the scores, but send all the weight to the owner's slot")
    ap.add_argument("--board", help="write the full scoreboard here")
    a = ap.parse_args()
    if a.cuts_before and a.cuts_before.tzinfo is None:
        ap.error("--cuts-before needs a zone, such as +00:00")
    rounds.refuse_unseen(a.recording)
    if a.key:
        from . import chain
        chain.refuse_dev_key(a.key, a.network)
    if a.do == "open":
        if not a.key or a.netuid is None:
            ap.error("open needs --key and --netuid")
        asyncio.run(open_round(a))
    else:
        board = score(a)
        if a.key and a.netuid is not None:
            asyncio.run(set_weights(a, board))


if __name__ == "__main__":
    main()
