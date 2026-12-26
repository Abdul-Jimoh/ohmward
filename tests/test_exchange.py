"""The exchange between validator and miner, with real signatures and real sealing. Only the chain is faked."""
import asyncio
import datetime as dt
import gzip
import json
from types import SimpleNamespace

import bittensor as bt
import httpx
import pytest
from bittensor import timelock
from conftest import at, ukpn
from fastapi.testclient import TestClient

from ohmward import chain, miner, rounds, validator
from ohmward.timeline import UTC

VALIDATOR, MINER, STRANGER = (chain.key(f"//{n}") for n in ("v", "m", "s"))


class FakeChain:
    def __init__(self):
        self.notes = {}
        neurons = {VALIDATOR.ss58_address: SimpleNamespace(validator_permit=True),
                   STRANGER.ss58_address: SimpleNamespace(validator_permit=False)}

        async def metagraph(_):
            return SimpleNamespace(by_hotkey=neurons.get)

        async def commitment(_, hotkey):
            return self.notes.get(hotkey)

        self.subnets = SimpleNamespace(metagraph=metagraph)
        self.identity = SimpleNamespace(commitment=commitment)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def execute(self, *_):
        return SimpleNamespace(success=True)


@pytest.fixture
def world(feed, monkeypatch):
    feed.see(0, ukpn("A", estimate=240))
    feed.see(0, ukpn("B", estimate=200))
    feed.passes(0, 30)
    fake = FakeChain()
    monkeypatch.setattr(miner.bt, "Subtensor", lambda *_: fake)

    async def publish(client, netuid, hotkey, text):
        client.notes[hotkey.ss58_address] = SimpleNamespace(data=text, block=7)

    monkeypatch.setattr(chain, "publish_note", publish)
    round_ = rounds.make(feed.read(until=30), at(30), [MINER.ss58_address], dt.timedelta(minutes=2), dt.timedelta(minutes=3))
    round_["reveal_at"] = rounds.iso(dt.datetime.now(UTC) + dt.timedelta(hours=1))  # a seal can only open in the future
    api = miner.app("simple", MINER, 2, "local", feed.folder, 8101, "127.0.0.1")
    with TestClient(api) as http:
        yield SimpleNamespace(round=round_, http=http, chain=fake)


def ask(world, signer=VALIDATOR, body=None, receiver=MINER):
    body = body or rounds.body(world.round)
    headers = bt.http_auth.sign(signer, method="POST", path="/round", body=body, receiver_ss58=receiver.ss58_address)
    return world.http.post("/round", content=body, headers=headers)


def check(world, answer, hotkey=MINER):
    return asyncio.run(validator._check(world.chain, 2, world.round, hotkey.ss58_address, answer))


def arrived(sealed, minute=31):
    return {"sealed": sealed, "received_at": rounds.iso(at(minute))}


def test_a_sealed_answer_is_accepted_and_nobody_can_open_it_early(world):
    sealed = ask(world).json()["sealed"]
    assert check(world, arrived(sealed))["block"] == 7
    with pytest.raises(timelock.TimelockNotReady):
        timelock.decrypt(sealed)


@pytest.mark.parametrize("model", ["baseline", "simple", "copier"])
def test_every_example_miner_answers_every_cut(world, feed, model):
    assert set(miner.answers(model, world.round, feed.read(until=30))) == set(world.round["cuts"])


def test_miners_only_answer_validators_who_signed_this_request_for_them(world):
    assert ask(world, signer=STRANGER).status_code == 403
    assert ask(world, receiver=STRANGER).status_code == 401
    assert world.http.post("/round", content=rounds.body(world.round)).status_code == 401


def test_a_miner_reads_nothing_recorded_after_the_round_opened(world, monkeypatch):
    read = []
    real = miner.Recording
    monkeypatch.setattr(miner, "Recording", lambda folder, until=None: read.append(until) or real(folder, until))
    assert ask(world).status_code == 200
    assert read == [at(30)]


def test_late_answers_are_refused(world):
    sealed = ask(world).json()["sealed"]
    assert check(world, arrived(sealed, minute=33))["why"] == "arrived after the lock"


def test_an_answer_that_differs_from_its_fingerprint_is_refused(world):
    ask(world)
    other = timelock.encrypt("something else", reveal_at=world.round["reveal_at"]).hex()
    assert check(world, arrived(other))["why"] == "its fingerprint isn't on chain"


def test_a_seal_that_opens_at_another_time_is_refused(world):
    sealed = timelock.encrypt("x", reveal_at=dt.datetime.now(UTC) + dt.timedelta(days=30)).hex()
    assert check(world, arrived(sealed))["why"] == "sealed until a different time"


@pytest.mark.parametrize("junk", ["zz", "00", "0x", 7, {"a": 1}])
def test_junk_is_refused_without_a_crash(world, junk):
    out = check(world, arrived(junk))
    assert out["sealed"] is None and out["why"]
    json.dumps(out)


def test_development_keys_are_refused_off_the_local_chain():
    with pytest.raises(SystemExit):
        chain.refuse_dev_key("//Alice", "test")
    chain.refuse_dev_key("//Alice", "ws://127.0.0.1:9944")


def reply(handler, seconds=5):
    """What the validator makes of one miner's raw reply."""
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            miner_ = SimpleNamespace(axon="127.0.0.2:8101", hotkey=MINER.ss58_address)
            return await validator._ask(http, VALIDATOR, miner_, b"{}", seconds)
    return asyncio.run(go())


@pytest.mark.parametrize("raw", [b"[]", b"7", b"null", b'"x"', b"{}", b"not json", b"\xff", b"[" * 100_000, b'{"sealed": [[7]]}', b" " * 2_000_000])
def test_no_reply_from_one_miner_can_end_the_round(raw):
    out = reply(lambda _: httpx.Response(200, stream=httpx.ByteStream(raw)))
    assert out["sealed"] is None and out["why"].startswith("no answer")


def test_a_miner_that_stalls_is_left_behind():
    async def slow(_):
        await asyncio.sleep(30)
    assert reply(slow, seconds=0.1)["why"] == "no answer: TimeoutError"


def test_a_good_reply_is_kept():
    assert reply(lambda _: httpx.Response(200, stream=httpx.ByteStream(b'{"sealed": "ab"}')))["sealed"] == "ab"


def test_a_compressed_reply_is_never_unpacked():
    small = gzip.compress(json.dumps({"sealed": "ab"}).encode())
    out = reply(lambda _: httpx.Response(200, stream=httpx.ByteStream(small), headers={"content-encoding": "gzip"}))
    assert out["sealed"] is None


def test_a_restarted_miner_doesnt_publish_the_same_address_again(feed, monkeypatch):
    fake, sent = FakeChain(), []

    async def metagraph(_):
        return SimpleNamespace(by_hotkey=lambda h: SimpleNamespace(axon="127.0.0.2:8101"))

    async def execute(*x):
        sent.append(x)
        return SimpleNamespace(success=True)

    fake.subnets.metagraph, fake.execute = metagraph, execute
    monkeypatch.setattr(miner.bt, "Subtensor", lambda *_: fake)
    for port, times in ((8101, 0), (8102, 1)):
        with TestClient(miner.app("simple", MINER, 2, "local", feed.folder, port, "127.0.0.2")):
            assert len(sent) == times
