"""Mine: fetch each round, forecast, seal, and send the answer. No open port, no server and no recording needed.

    scripts/mine.sh                                   sets everything up, then runs this on testnet
    python -m ohmward.mine --wallet ohmward-miner     the same by hand
    python -m ohmward.mine --model my_model.py        with your own forecasts

The first time it makes a wallet and registers it on the subnet, asking before it spends any test TAO, which has no value.
Your own model is a Python file with one function:

    def answer(cut, moment):    # one cut from the round's list, and when the round opened
        return {"3": 62, "4": 55, "6": None}    # the chance in whole percent that it lasts beyond each line; None for "too early to say"

`cut["reference"]` holds the lines you are asked about and the chance that earns nothing. Start from ohmward/longcut.py.
"""
import argparse
import asyncio
import collections
import contextlib
import datetime as dt
import importlib.util
import json
import pathlib
import time

import bittensor as bt
import httpx
from bittensor import timelock
from bittensor.result import RpcConnectionError

from . import chain, longcut, round3, rounds
from .serve import SLACK, get_json, now, say

NETUID = 808
LOOK = 5           # seconds between looks for a new round
TRIES = 3          # times to send an answer to one round, if it is refused or the chain is slow
ON_CHAIN = 75      # seconds to wait for a fingerprint to be final on chain. Testnet took 33 to 45
LONGEST = 25       # seconds a validator may take to accept an answer
REST = 600         # seconds to leave a validator alone that took longer, so that it can't use up everybody else's rounds
MOST = 0.1         # test TAO we agree to pay for a place on the subnet
FAUCET = "Test TAO is free: ask in the Bittensor community's Discord, or open an issue at github.com/Abdul-Jimoh/ohmward with your address."


def company(cut, moment):
    return dict(cut["reference"])


MODELS = {"example": longcut.answer, "company": company}


def load(name):
    """One of ours by name, or the `answer` function of a file."""
    if name in MODELS:
        return MODELS[name]
    spec = importlib.util.spec_from_file_location("my_model", pathlib.Path(name).resolve())
    if spec is None or not pathlib.Path(name).exists():
        raise SystemExit(f"no model called {name}, and no such Python file")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.answer


def answers(model, round_):
    """{cut: {line: percent}}. A cut the model fails on, or says nothing about, is left blank rather than losing the round."""
    moment, out = dt.datetime.fromisoformat(round_["opened_at"]), {}
    for c, info in round_["cuts"].items():
        try:
            said = model(json.loads(json.dumps(info)), moment) or {}
            good = {str(h): min(100, max(0, round(p))) for h, p in said.items() if p is not None and str(h) in info["reference"]}
        except Exception as x:
            say(f"the model failed on {c}: {type(x).__name__}: {x}")
            continue
        if good:
            out[c] = good
    return out


async def validators(client, netuid):
    """{hotkey: address} of the validators that publish one."""
    graph = await client.subnets.metagraph(netuid)
    return {n.hotkey: f"http://{n.axon.replace(chain.HERE + ':', '127.0.0.1:')}" for n in graph.neurons if n.validator_permit and n.axon}


async def fetch(http, url, validator):
    """The round this validator has open, or None. Its signature shows the list is really from the validator on chain. It is
    refused if it isn't a possible list, or if it would let an answer be read while some other round could still be open."""
    r, round_, content = await get_json(http, f"{url}/round", most=3_000_000, seconds=15)
    if r.status_code != 200:
        return None
    signer = bt.http_auth.verify(r.headers, content, method="GET", path="/round", self_hotkey_ss58=validator, require_receiver=False,
                                 expected_crypto_type=bt.CRYPTO_SR25519, max_age=SLACK, allowed_skew=SLACK)
    if signer.hotkey_ss58 != validator:
        raise ValueError("the list isn't signed by that validator")
    if why := round3.wrong(round_):
        raise ValueError(f"not answering: {why}")
    if not now() - round3.LOCK < dt.datetime.fromisoformat(round_["opened_at"]) < now() + dt.timedelta(seconds=SLACK):
        raise ValueError("not answering: that round isn't open now, by this computer's clock")
    return round_


class TooSlow(Exception):
    """The validator hung. A slow chain isn't its fault and doesn't raise this."""


async def take_part(client, http, hotkey, netuid, model, url, validator, round_):
    given = answers(model, round_)
    sealed = timelock.encrypt(round3.payload(round_, hotkey.ss58_address, given), reveal_at=round_["reveal_at"]).hex()
    await asyncio.wait_for(chain.publish_note(client, netuid, hotkey, chain.note(round_["id"], sealed)), ON_CHAIN)
    content = json.dumps({"round": round_["id"], "sealed": sealed}).encode()
    headers = bt.http_auth.sign(hotkey, method="POST", path="/answer", body=content, receiver_ss58=validator)
    try:
        r = await asyncio.wait_for(http.post(f"{url}/answer", content=content, headers=headers), LONGEST)
    except (asyncio.TimeoutError, httpx.TimeoutException):
        raise TooSlow("took too long to accept an answer, so it is left alone for ten minutes")
    if r.status_code != 200:
        raise ValueError(f"refused: {r.text[:200]}")
    say(f"{round_['id']}: answered {len(given)} of {len(round_['cuts'])} cuts, sealed until {round_['reveal_at'][11:19]} UTC")


async def mine(hotkey, netuid, network, model, url=None, once=False):
    done, tried, quiet, one_at_a_time, resting = {}, collections.Counter(), {}, asyncio.Lock(), {}

    async def visit(client, http, validator, address):
        if time.monotonic() < resting.get(validator, 0):
            return
        try:
            round_ = await fetch(http, url or address, validator)
            if round_ and done.get(validator) != round_["id"] and tried[validator, round_["id"]] < TRIES:
                tried[validator, round_["id"]] += 1
                async with one_at_a_time:  # the chain keeps one fingerprint for each miner
                    try:
                        await take_part(client, http, hotkey, netuid, model, url or address, validator, round_)
                    except TooSlow:
                        resting[validator] = time.monotonic() + REST
                        raise
                done[validator] = round_["id"]
            quiet.pop(validator, None)
        except RpcConnectionError:
            raise
        except Exception as x:  # whatever one validator sends, the others are still asked
            if quiet.get(validator) != (why := f"{type(x).__name__}: {x}"):
                say(f"{validator[:8]}: {why}")
                quiet[validator] = why

    while True:
        try:
            async with bt.Subtensor(network) as client, httpx.AsyncClient(timeout=LONGEST + 5) as http:
                known, looked = await validators(client, netuid), dt.datetime.now()
                if not known:
                    say("no validator has published an address yet; looking again every minute")
                    await asyncio.sleep(60)
                    continue
                say(f"mining as {hotkey.ss58_address} on subnet {netuid}. Waiting for the next round (one an hour, and one for each new power cut)")

                async def watch(validator, address):  # each at its own pace, so a slow one holds up nobody
                    while dt.datetime.now() - looked < dt.timedelta(hours=1) and not (once and done):
                        await visit(client, http, validator, address)
                        if not (once and done):
                            await asyncio.sleep(LOOK)
                watching = [asyncio.create_task(watch(v, address)) for v, address in known.items()]
                try:
                    finished, _ = await asyncio.wait(watching, return_when=asyncio.FIRST_COMPLETED if once else asyncio.FIRST_EXCEPTION)
                    for task in finished:
                        task.result()
                finally:
                    for task in watching:
                        task.cancel()
                    await asyncio.gather(*watching, return_exceptions=True)
                if once and done:
                    return
        except Exception as x:
            say(f"lost the chain ({type(x).__name__}: {x}); trying again in ten seconds")
            await asyncio.sleep(10)


async def join(wallet, netuid, network):
    """Register this wallet's hotkey, if it isn't yet, asking first."""
    async with bt.Subtensor(network) as client:
        while (await client.subnets.metagraph(netuid)).by_hotkey(wallet.hotkey.ss58_address) is None:
            cost = (await client.subnets.burn(netuid)).tao
            have = (await client.read("balance", coldkey_ss58=wallet.coldkeypub.ss58_address)).tao
            if cost > MOST:
                raise SystemExit(f"a place on subnet {netuid} costs {cost:.4f} test TAO just now. Try again in an hour")
            if have < cost + 0.001:
                print(f"\nA place on the subnet costs {cost:.4f} test TAO and a small fee. This wallet has {have:.4f}.\n{FAUCET}\n"
                      f"Your address: {wallet.coldkeypub.ss58_address}\nWaiting for it to arrive (Ctrl-C to stop; you can run this again).", flush=True)
                while (await client.read("balance", coldkey_ss58=wallet.coldkeypub.ss58_address)).tao < cost + 0.001:
                    await asyncio.sleep(30)
                continue
            if input(f"Register on subnet {netuid} for {cost:.4f} test TAO and a small fee? Type yes: ").strip().lower() != "yes":
                raise SystemExit("nothing was spent")
            coldkey = wallet.unlock_coldkey()  # once; given the wallet, the SDK would ask for the password at every try
            for _ in range(TRIES):  # a registration is sent encrypted and can expire before it lands. Never more than the price agreed to
                result = await client.execute(bt.BurnedRegister(netuid=netuid, hotkey_ss58=wallet.hotkey.ss58_address, max_burn_tao=cost), coldkey,
                                              policy=bt.Policy(max_fee_tao=0.05))
                await asyncio.sleep(15)
                if (await client.subnets.metagraph(netuid)).by_hotkey(wallet.hotkey.ss58_address) is not None:
                    return say("registered")
                say("not registered yet" + ("" if result.success else f": {result.message}"))
            raise SystemExit("it didn't work this time. Run this again: it carries on from what the chain shows")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wallet", default="ohmward-miner", help="made if it doesn't exist")
    ap.add_argument("--hotkey", default="default")
    ap.add_argument("--key", help="wallet/hotkey that is already registered, or //Name on a local chain. Skips the setting up")
    ap.add_argument("--model", default="example", help="example, company, or your own Python file")
    ap.add_argument("--netuid", type=int, default=NETUID)
    ap.add_argument("--network", default="test")
    ap.add_argument("--validator", help="call this address instead of the one on chain")
    ap.add_argument("--once", action="store_true", help="answer one round and stop")
    a = ap.parse_args()
    if a.network == "finney":
        raise SystemExit("this is for testnet only")
    model = load(a.model)
    if a.key:
        chain.refuse_dev_key(a.key, a.network)
        hotkey = chain.key(a.key)
    else:
        wallet = bt.Wallet(name=a.wallet, hotkey=a.hotkey)
        if not wallet.coldkeypub_file.exists_on_device():
            print(f"Making a wallet called {a.wallet}. Write down the words it shows: they are the only way to get it back.")
            wallet.create_new_coldkey()
        if not wallet.hotkey_file.exists_on_device():
            wallet.create_new_hotkey(suppress=True)
        asyncio.run(join(wallet, a.netuid, a.network))
        hotkey = wallet.hotkey
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(mine(hotkey, a.netuid, a.network, model, a.validator and a.validator.rstrip("/"), a.once))


if __name__ == "__main__":
    main()
