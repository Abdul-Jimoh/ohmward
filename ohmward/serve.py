"""A validator that runs by itself: seals a round every hour and whenever a new cut appears, scores, and sets weights.

    python -m ohmward.serve --key wallet/hotkey --netuid 808 --network test --address 1.2.3.4 --weights
    python -m ohmward.serve --key wallet/other --netuid 808 --network test --follow http://1.2.3.4:8808 --weights

Miners come to it, so they need no open port: they fetch the list, put the fingerprint of their sealed answer on chain, and
post the answer, signed. Any miner registered on the subnet may answer. It needs recorder/record.py running beside it.

With --follow it is a second validator. It makes no lists. It fetches the first one's lists and sealed answers, and trusts
neither: it works out the company's chances and the times again, leaves out any cut whose entry isn't what its own recording
saw, checks every fingerprint on chain, opens the seals, and scores from its own recording. What it can't see is an answer the
first one turned away or left out: the miner would have to complain.

What anyone can read, as plain JSON:
    /            what this is            /rounds            every round         /rounds/ID/round.json, sealed.json, answers.json
    /round       the round open now      /scores            the scoreboard      /recording, /recording/FILE
"""
import argparse
import asyncio
import collections
import contextlib
import datetime as dt
import json
import pathlib
import re
import time

import bittensor as bt
import httpx
import uvicorn
from bittensor import timelock
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import chain, round3, rounds
from .timeline import UTC, Recording
from .validator import BURN_UID

PORT = 8808
LONGEST = 200_000             # bytes in one sealed answer's request
SLOWEST = 15                  # seconds a request may take to arrive
TRIES = 5                     # answers one miner may post in a round; the last one counts
STALE = dt.timedelta(minutes=10)
WEIGHTS_EVERY = dt.timedelta(hours=3)
AGAIN = dt.timedelta(minutes=20)   # until weights that failed are sent again: the chain allows one try in 100 blocks
SLACK = 30                    # seconds a miner's clock may be off, and a request may take; the SDK remembers requests for twice this
PER_MINUTE = 240              # requests from one address
ROUND_ID = re.compile(r"\d{8}T\d{6}Z", re.ASCII)
SHARED = re.compile(r"(passes\.log|(ukpn|npg)-\d{4}-\d\d-\d\d\.jsonl)", re.ASCII)  # National Grid's feed isn't ours to pass on


def now():
    return dt.datetime.now(UTC)


def say(text):
    print(f"{now():%Y-%m-%d %H:%M:%S} UTC  {text}", flush=True)


async def get_json(http, url, most=8_000_000, seconds=30):
    """(status, body as JSON) from a server we don't trust: no more than `most` bytes, and no longer than `seconds`."""
    async def go():
        async with http.stream("GET", url) as r:
            got = bytearray()
            async for part in r.aiter_bytes():
                got += part
                if len(got) > most:
                    raise ValueError("too long")
            return r, bytes(got)
    r, got = await asyncio.wait_for(go(), seconds)
    return r, json.loads(got) if r.status_code == 200 else None, got


async def check(client, netuid, round_, hotkey, sealed, block=None):
    """(why it doesn't count or None, block). Its seal opens when the round says, and its fingerprint was on chain by the lock."""
    try:
        opens = timelock.Timelocked.parse(sealed).reveal_round
        expected = chain.note(round_["id"], sealed)
    except Exception:
        return "not a sealed answer", block
    if opens != timelock.round_at(round_["reveal_at"]):
        return "sealed until a different time", block
    if block is None:
        text, block = await chain.published_note(client, netuid, hotkey)
    else:
        text = await chain.note_at(client, netuid, hotkey, block)
    if text != expected:
        return "its fingerprint isn't on chain", block
    if await chain.block_time(client, block) > dt.datetime.fromisoformat(round_["locks_at"]):
        return "its fingerprint came after the lock", block
    return None, block


class Validator:
    def __init__(self, folder, recording, key, netuid, network, weights=False, follow=None):
        self.rounds, self.scores = pathlib.Path(folder) / "rounds", pathlib.Path(folder) / "scores.json"
        self.rounds.mkdir(parents=True, exist_ok=True)
        self.raw, self.key, self.netuid, self.network = pathlib.Path(recording), key, netuid, network
        self.weights, self.follow = weights, follow
        self.open, self.given, self.tries, self.client = None, {}, collections.Counter(), None
        self.looking, self.few = set(), asyncio.Semaphore(8)
        self.members, self.members_at, self.asking = set(), 0.0, asyncio.Lock()
        self.sent = dt.datetime.min.replace(tzinfo=UTC)
        self.listed = {}

    def folders(self, name="round.json"):
        return [d for d in sorted(self.rounds.iterdir()) if ROUND_ID.fullmatch(d.name) and (d / name).exists()]

    async def registered(self, hotkey):
        """Is this one of the subnet's miners? The list is read again at most once a minute, whoever asks."""
        if hotkey not in self.members:
            async with self.asking:  # miners arrive together; one of them asks the chain and the others wait for the answer
                if hotkey not in self.members and (not self.members_at or time.monotonic() - self.members_at > 60):
                    async with bt.Subtensor(self.network) as client:
                        self.members = {n.hotkey for n in (await client.subnets.metagraph(self.netuid)).neurons}
                    self.members_at = time.monotonic()
        return hotkey in self.members

    async def look(self, round_, hotkey, sealed, at):
        """Checks an answer as it arrives and keeps it if it counts. Returns why it doesn't, or None."""
        async with self.few:
            why, block = await asyncio.wait_for(check(self.client, self.netuid, round_, hotkey, sealed), 20)
        if not why:
            self.given[hotkey] = {"sealed": sealed, "received_at": at, "block": block}
        return why

    async def run_round(self, round_):
        folder = self.rounds / round_["id"]
        async with bt.Subtensor(self.network) as self.client:  # first, so that no round is opened while the chain can't be reached
            rounds.write(folder / "round.json", round_)
            say(f"round {round_['id']} open: {len(round_['cuts'])} cuts ({round_['about']})")
            self.given, self.tries, self.open = {}, collections.Counter(), round_
            await asyncio.sleep(max(0, (dt.datetime.fromisoformat(round_["locks_at"]) - now()).total_seconds()))
            self.open = None
            if self.looking:  # answers that came in time but are still being looked up
                await asyncio.wait(self.looking, timeout=20)
            sealed = dict(sorted(self.given.items()))
        rounds.write(folder / "sealed.json", sealed)
        say(f"locked with {len(sealed)} answers")

    def open_seals(self):
        for folder in self.folders():
            if (folder / "sealed.json").exists() and not (folder / "answers.json").exists():
                try:
                    round3.open_sealed(folder)
                except timelock.TimelockNotReady:
                    pass
                except Exception as x:  # drand can't be reached: tried again next time, and no answer is lost
                    say(f"{folder.name} can't be opened yet: {type(x).__name__}: {x}")

    def choose(self, recording, moment, asked):
        """The round to open now, if any: everything once an hour, and in between only the cuts nobody has been asked about."""
        past = self.folders()
        latest = next((x for d in reversed(past) if (x := json.loads((d / "round.json").read_text()))["about"] == "every cut"), None)
        hourly = latest is None or dt.datetime.fromisoformat(latest["opened_at"]).replace(minute=0, second=0) < moment.replace(minute=0, second=0, microsecond=0)
        round_ = round3.make(recording, moment, only=None if hourly else {c.id for c in recording.open_at(moment)} - asked)
        return round_ if round_["cuts"] else None

    def score(self, recording):
        board, judged = round3.score(self.folders("answers.json"), recording, ours=not self.follow)
        rounds.write(self.scores, {"as_of": rounds.iso(recording.last_pass), "rules": round3.RULES, "rounds": len(judged), "miners": board})
        return board

    async def set_weights(self, board):
        async def last_sent():
            me = (await client.subnets.metagraph(self.netuid)).by_hotkey(self.key.ss58_address)
            return me.last_update if me else None

        async with bt.Subtensor(self.network) as client:
            uid = {n.hotkey: n.uid for n in (await client.subnets.metagraph(self.netuid)).neurons}
            weights = {uid[h]: m["share"] for h, m in board.items() if m["share"] and h in uid}
            weights[BURN_UID] = round(weights.get(BURN_UID, 0) + max(0.0, 1 - sum(weights.values())), 6)
            weights = {u: w for u, w in weights.items() if w > 0}
            before = await last_sent()
            result = await client.execute(bt.SetWeights(netuid=self.netuid, weights=weights), self.key)
            if not result.success and await last_sent() == before:  # the SDK can send twice and report the second as a failure
                chain.must(result, "setting weights")
        say(f"weights sent: {weights}")

    async def after(self, recording):
        """Work that can wait until a round is over."""
        await asyncio.to_thread(self.open_seals)
        board = await asyncio.to_thread(self.score, recording)
        if self.weights and now() - self.sent >= WEIGHTS_EVERY:
            self.sent = now() - WEIGHTS_EVERY + AGAIN  # if it fails
            await self.set_weights(board)
            self.sent = now()

    def read(self, seen):
        """The recording, if there has been a new pass since `seen`."""
        log = self.raw / "passes.log"
        if not log.exists() or log.stat().st_mtime <= seen:
            return None, seen
        return Recording(self.raw), log.stat().st_mtime

    def close_abandoned(self):
        """A round we were stopped in the middle of: whatever had arrived is lost, so it is closed with no answers and counts for nobody."""
        for folder in self.folders():
            if not (folder / "sealed.json").exists():
                rounds.write(folder / "sealed.json", {})
                say(f"{folder.name} was cut short, so it counts for nobody")

    async def lead(self):
        self.close_abandoned()
        seen, asked = 0.0, {c for d in self.folders() for c in json.loads((d / "round.json").read_text())["cuts"]}
        while True:
            try:
                recording, seen = await asyncio.to_thread(self.read, seen)
                if recording and recording.last_pass and now() - recording.last_pass < STALE:
                    round_ = self.choose(recording, now().replace(microsecond=0), asked)
                    if round_:
                        await self.run_round(round_)
                        asked |= set(round_["cuts"])
                    if round_ is None or round_["about"] == "every cut":
                        await self.after(recording)
            except Exception as x:  # whatever goes wrong in one round, the next one is tried
                self.open = None
                say(f"went wrong: {type(x).__name__}: {x}")
            await asyncio.sleep(5)

    async def copy(self, http, client, name):
        """One round from the validator we follow. The list has to be a possible one, and every fingerprint is looked up again.
        Whether the list says what the company said is checked against our own recording, when the round is scored."""
        folder = self.rounds / name
        r, theirs, _ = await get_json(http, f"{self.follow}/rounds/{name}/sealed.json")
        if r.status_code == 404:
            return  # not locked yet
        r.raise_for_status()
        r, round_, _ = await get_json(http, f"{self.follow}/rounds/{name}/round.json")
        r.raise_for_status()
        why, sealed = round3.wrong(round_) or ("it belongs to another round" if round_["id"] != name else None), {}
        if why:
            rounds.write(folder / "refused.json", {"why": why, "round": round_})
            return say(f"{name}: list refused, {why}")
        for h, s in theirs.items():
            why, _ = await check(client, self.netuid, round_, h, s["sealed"], s["block"])
            sealed[h] = {"sealed": None, "refused": s["sealed"], "why": why} if why else {k: s[k] for k in ("sealed", "received_at", "block")}
            if why:
                say(f"{name}: {h[:8]} was accepted by {self.follow}, but {why}")
        rounds.write(folder / "round.json", round_)
        rounds.write(folder / "sealed.json", sealed)
        say(f"{name}: {sum(bool(s['sealed']) for s in sealed.values())} answers checked on chain")

    async def trail(self):
        seen = 0.0
        while True:
            try:  # scoring goes on below even if the first validator can't be reached
                async with httpx.AsyncClient(timeout=30) as http:
                    r, listed, _ = await get_json(http, f"{self.follow}/rounds")
                    r.raise_for_status()
                    have = {d.name for d in self.folders("sealed.json") + self.folders("refused.json")}
                    missing = [r["id"] for r in listed if ROUND_ID.fullmatch(r["id"]) and r["id"] not in have]
                    if missing:
                        async with bt.Subtensor(self.network) as client:
                            for name in missing:
                                try:
                                    await self.copy(http, client, name)
                                except Exception as x:  # tried again in a minute; the other rounds don't wait for it
                                    say(f"{name}: {type(x).__name__}: {x}")
            except Exception as x:
                say(f"can't follow {self.follow} just now: {type(x).__name__}: {x}")
            try:
                recording, seen = await asyncio.to_thread(self.read, seen)
                if recording and recording.last_pass:
                    await self.after(recording)
            except Exception as x:
                say(f"went wrong: {type(x).__name__}: {x}")
            await asyncio.sleep(60)


def app(v, work=True):
    visits = collections.Counter()

    @contextlib.asynccontextmanager
    async def life(_):
        job = asyncio.create_task(v.trail() if v.follow else v.lead()) if work else None
        yield
        if job:
            job.cancel()

    api = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)

    @api.middleware("http")
    async def not_too_often(request: Request, go):
        who = (request.client.host if request.client else "", int(time.time() // 60))
        visits[who] += 1
        if visits[who] == 1:
            for old in [k for k in visits if k[1] < who[1]]:
                del visits[old]
        return JSONResponse({"detail": "too many requests"}, 429) if visits[who] > PER_MINUTE else await go(request)

    @api.get("/")
    async def about():
        return {"what": "Ohmward validator: will this power cut last beyond 3, 4 and 6 hours?", "netuid": v.netuid, "network": v.network,
                "hotkey": v.key.ss58_address, "follows": v.follow, "rounds": len(v.folders())}

    @api.get("/round")
    async def open_now():
        if v.follow:
            raise HTTPException(404, "this validator makes no lists")
        if not v.open:
            return Response(status_code=204)
        content = rounds.body(v.open)
        signed = bt.http_auth.sign(v.key, method="GET", path="/round", body=content)
        return Response(content, media_type="application/json", headers=signed)

    @api.post("/answer")
    async def take(request: Request):
        got = bytearray()

        async def read():
            async for part in request.stream():
                got.extend(part)
                if len(got) > LONGEST:
                    raise HTTPException(413, "too long")
        try:
            await asyncio.wait_for(read(), SLOWEST)
        except asyncio.TimeoutError:
            raise HTTPException(408, "too slow")
        try:
            caller = bt.http_auth.verify(request.headers, bytes(got), method="POST", path="/answer", self_hotkey_ss58=v.key.ss58_address,
                                         expected_crypto_type=bt.CRYPTO_SR25519, max_age=SLACK, allowed_skew=SLACK)
        except bt.http_auth.AuthError as x:
            raise HTTPException(401, str(x))
        try:
            x = json.loads(bytes(got))
            name, sealed = x["round"], x["sealed"]
            bytes.fromhex(sealed)
        except (ValueError, KeyError, TypeError, RecursionError):
            raise HTTPException(400, "send the round's id and the sealed answer")
        if not await v.registered(caller.hotkey_ss58):
            raise HTTPException(403, f"{caller.hotkey_ss58} isn't registered on subnet {v.netuid}")
        if not v.open or v.open["id"] != name:
            raise HTTPException(409, "that round has locked")
        v.tries[caller.hotkey_ss58] += 1
        if v.tries[caller.hotkey_ss58] > TRIES:
            raise HTTPException(429, "too many answers to one round")
        job = asyncio.ensure_future(v.look(v.open, caller.hotkey_ss58, sealed, rounds.iso(now())))
        v.looking.add(job)
        job.add_done_callback(v.looking.discard)
        try:
            why = await job
        except Exception as x:
            raise HTTPException(503, f"couldn't look up the fingerprint: {type(x).__name__}")
        if why:
            raise HTTPException(400, why)
        return {"counts": name}

    @api.get("/rounds")
    async def every():
        for d in v.folders():
            if d.name not in v.listed:  # a list never changes, so each is read once
                r = json.loads((d / "round.json").read_text())
                v.listed[d.name] = {k: r[k] for k in ("id", "about", "opened_at", "locks_at", "closes_at")} | {"cuts": len(r["cuts"])}
        return [v.listed[k] for k in sorted(v.listed)]

    @api.get("/rounds/{name}/{file}")
    async def one(name: str, file: str):
        if not ROUND_ID.fullmatch(name) or file not in ("round.json", "sealed.json", "answers.json") or not (path := v.rounds / name / file).exists():
            raise HTTPException(404)
        return FileResponse(path, media_type="application/json")

    @api.get("/scores")
    async def scores():
        return FileResponse(v.scores, media_type="application/json") if v.scores.exists() else {"rounds": 0, "miners": {}}

    @api.get("/recording")
    async def files():
        return sorted(f.name for f in v.raw.iterdir() if SHARED.fullmatch(f.name)) if v.raw.exists() else []

    @api.get("/recording/{file}")
    async def recording(file: str):
        if not SHARED.fullmatch(file) or not (v.raw / file).exists():
            raise HTTPException(404)
        return FileResponse(v.raw / file, media_type="text/plain")

    return api


async def publish_address(v, ip, port):
    """Put our address on chain, where miners look for it. The chain limits how often, so only if it has changed."""
    async with bt.Subtensor(v.network) as client:
        here = (await client.subnets.metagraph(v.netuid)).by_hotkey(v.key.ss58_address)
        if here is None:
            raise SystemExit(f"{v.key.ss58_address} isn't registered on subnet {v.netuid}")
        if here.axon != f"{ip}:{port}":
            chain.must(await client.execute(bt.ServeAxon(netuid=v.netuid, ip=ip, port=port), v.key), "publishing the address")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--key", required=True, help="wallet/hotkey, or //Name on a local chain")
    ap.add_argument("--netuid", type=int, required=True)
    ap.add_argument("--network", default="local")
    ap.add_argument("--recording", default="data/raw")
    ap.add_argument("--folder", default="data/live", help="where rounds and scores are kept")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--address", help="this machine's public address, published on chain for miners to find")
    ap.add_argument("--follow", help="the address of the validator whose rounds to check and score")
    ap.add_argument("--weights", action="store_true", help="set weights on chain")
    a = ap.parse_args()
    chain.refuse_dev_key(a.key, a.network)
    rounds.refuse_unseen(a.recording)
    v = Validator(a.folder, a.recording, chain.key(a.key), a.netuid, a.network, a.weights, a.follow and a.follow.rstrip("/"))
    if a.address:
        asyncio.run(publish_address(v, a.address, a.port))
    uvicorn.run(app(v), host=a.host, port=a.port, log_level="warning", limit_concurrency=1000)


if __name__ == "__main__":
    main()
