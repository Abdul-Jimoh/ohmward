"""A miner: hears the list of open cuts, forecasts when each will end, and hands back a sealed answer.

    python -m ohmward.miner --model simple --key //miner-simple --netuid 2 --port 8101
"""
import argparse
import asyncio
import contextlib
import datetime as dt
import json
import random

import bittensor as bt
import uvicorn
from bittensor import timelock
from fastapi import FastAPI, HTTPException, Request

from . import chain, rounds
from .forecast import lives
from .model import ends
from .timeline import Recording


def answers(model, round_, recording):
    """Each model sees the recording up to the moment the round opened, and no further."""
    moment = dt.datetime.fromisoformat(round_["opened_at"])
    if model == "baseline":
        return {c: dt.datetime.fromisoformat(info["reference"]) for c, info in round_["cuts"].items()}
    guesses = {c: t for c, t in ends(lives(recording, moment), recording, moment).items() if c in round_["cuts"]}
    if model == "copier":  # the same work under a second name, nudged so it isn't identical
        wobble = random.Random(round_["id"])
        guesses = {c: t + dt.timedelta(minutes=wobble.choice((-1, 0, 1))) for c, t in guesses.items()}
    return guesses


def app(model, hotkey, netuid, network, recording_folder, port, ip):
    state = {}

    @contextlib.asynccontextmanager
    async def life(_):
        async with bt.Subtensor(network) as client:
            state["client"] = client
            here = (await client.subnets.metagraph(netuid)).by_hotkey(hotkey.ss58_address)
            if here is None or here.axon != f"{ip}:{port}":  # the chain limits how often an address may be published
                chain.must(await client.execute(bt.ServeAxon(netuid=netuid, ip=ip, port=port), hotkey), "publishing the address")
            print(f"{model} miner {hotkey.ss58_address} on port {port}", flush=True)
            yield

    api = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)

    @api.post("/round")
    async def take_round(request: Request):
        body = await request.body()
        try:
            caller = bt.http_auth.verify(request.headers, body, method="POST", path="/round",
                                         self_hotkey_ss58=hotkey.ss58_address, expected_crypto_type=bt.CRYPTO_SR25519)
        except bt.http_auth.AuthError as x:
            raise HTTPException(401, str(x))
        client = state["client"]
        neuron = (await client.subnets.metagraph(netuid)).by_hotkey(caller.hotkey_ss58)
        if neuron is None or not neuron.validator_permit:
            raise HTTPException(403, "not a validator on this subnet")
        round_ = json.loads(body)
        recording = await asyncio.to_thread(Recording, recording_folder, dt.datetime.fromisoformat(round_["opened_at"]))
        given = answers(model, round_, recording)
        sealed = timelock.encrypt(rounds.payload(round_, hotkey.ss58_address, given), reveal_at=round_["reveal_at"]).hex()
        await chain.publish_note(client, netuid, hotkey, chain.note(round_["id"], sealed))
        print(f"{model}: sealed {len(given)} answers for {round_['id']}", flush=True)
        return {"sealed": sealed}

    return api


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", choices=["baseline", "simple", "copier"], default="simple")
    ap.add_argument("--key", required=True, help="wallet/hotkey, or //Name on a local chain")
    ap.add_argument("--netuid", type=int, required=True)
    ap.add_argument("--network", default="local")
    ap.add_argument("--recording", default="data/raw")
    ap.add_argument("--port", type=int, default=8101)
    ap.add_argument("--ip", default=chain.HERE, help="the address validators should call; leave out on a local chain")
    a = ap.parse_args()
    chain.refuse_dev_key(a.key, a.network)
    rounds.refuse_unseen(a.recording)
    api = app(a.model, chain.key(a.key), a.netuid, a.network, a.recording, a.port, a.ip)
    uvicorn.run(api, host="127.0.0.1" if a.ip == chain.HERE else "0.0.0.0", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
