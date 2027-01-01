"""The validator miners come to, and the miner that comes to it. Real signatures and seals; only the chain is faked."""
import asyncio
import datetime as dt
import json
import time
from types import SimpleNamespace

import bittensor as bt
import httpx
import pytest
from bittensor import timelock
import conftest
from conftest import at, ukpn
from fastapi.testclient import TestClient

from ohmward import chain, mine, round3, rounds, serve
from ohmward.timeline import UTC

VALIDATOR, MINER, STRANGER = (chain.key(f"//{n}") for n in ("v", "m", "s"))


class FakeChain:
    """One fingerprint a miner, and a clock that says when its block was made."""

    def __init__(self, members=(MINER,)):
        self.notes, self.when = {}, dt.datetime.now(UTC)
        neurons = [SimpleNamespace(hotkey=k.ss58_address, uid=i + 1, axon=None, validator_permit=False) for i, k in enumerate(members)]
        neurons.append(SimpleNamespace(hotkey=VALIDATOR.ss58_address, uid=9, axon="127.0.0.2:8808", validator_permit=True, last_update=5))
        self.sent, self.success, self.lands = [], True, True
        self.me = neurons[-1]
        self.join = lambda k: neurons.append(SimpleNamespace(hotkey=k.ss58_address, uid=len(neurons) + 1, axon=None, validator_permit=False))

        async def metagraph(_):
            return SimpleNamespace(neurons=neurons, by_hotkey=lambda h: next((n for n in neurons if n.hotkey == h), None))

        async def commitment(_, hotkey, block=None):
            return self.notes.get(hotkey)

        self.subnets, self.identity = SimpleNamespace(metagraph=metagraph), SimpleNamespace(commitment=commitment)

    async def query(self, *_, **__):
        return self.when.timestamp() * 1000

    async def execute(self, call, *_, **__):
        self.sent.append(call)
        self.me.last_update += self.lands
        return SimpleNamespace(success=self.success, message="already in the pool")

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass


@pytest.fixture
def world(feed, tmp_path, monkeypatch):
    """Minute 30 of this recording is now, and a round has just opened."""
    monkeypatch.setattr(conftest, "T0", dt.datetime.now(UTC).replace(microsecond=0) - dt.timedelta(minutes=30))
    feed.see(0, ukpn("A", estimate=240))
    feed.see(0, ukpn("B", estimate=200))
    feed.passes(0, 30)
    fake = FakeChain()
    monkeypatch.setattr(serve.bt, "Subtensor", lambda *_: fake)

    async def publish(client, netuid, hotkey, text):
        client.notes[hotkey.ss58_address] = SimpleNamespace(data=text, block=7)

    monkeypatch.setattr(chain, "publish_note", publish)
    v = serve.Validator(tmp_path / "live", feed.folder, VALIDATOR, 2, "local")
    v.client, v.open = fake, round3.make(feed.read(until=30), at(30))
    with TestClient(serve.app(v, work=False)) as http:
        yield SimpleNamespace(v=v, http=http, chain=fake, feed=feed)


def post(world, key=MINER, receiver=VALIDATOR, **content):
    body = json.dumps({"round": world.v.open["id"] if world.v.open else "x", "sealed": "ab", **content}).encode()
    headers = bt.http_auth.sign(key, method="POST", path="/answer", body=body, receiver_ss58=receiver.ss58_address)
    return world.http.post("/answer", content=body, headers=headers)


def take_part(world, model=mine.MODELS["example"]):
    """The miner's whole turn, against the validator above."""
    async def go():
        def handler(request):
            r = world.http.request(request.method, request.url.path, content=request.content, headers=dict(request.headers))
            return httpx.Response(r.status_code, content=r.content, headers=r.headers)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            round_ = await mine.fetch(http, "http://x", VALIDATOR.ss58_address)
            await mine.take_part(world.chain, http, MINER, 2, model, "http://x", VALIDATOR.ss58_address, round_)
            return round_
    return asyncio.run(go())


def check(world, sealed, block=None):
    return asyncio.run(serve.check(world.chain, 2, world.v.open, MINER.ss58_address, sealed, block))[0]


def test_a_miner_needs_no_open_port_and_nobody_can_open_its_answer_early(world):
    assert take_part(world)["cuts"].keys() == {"A", "B"}
    sealed = world.v.given[MINER.ss58_address]["sealed"]
    assert check(world, sealed) is None and check(world, sealed, block=7) is None
    with pytest.raises(timelock.TimelockNotReady):
        timelock.decrypt(sealed)


def test_what_makes_an_answer_not_count(world):
    take_part(world)
    sealed = world.v.given[MINER.ss58_address]["sealed"]
    other = timelock.encrypt("x", reveal_at=world.v.open["reveal_at"]).hex()
    assert check(world, other) == "its fingerprint isn't on chain"
    late = timelock.encrypt("x", reveal_at=dt.datetime.now(UTC) + dt.timedelta(days=30)).hex()
    assert check(world, late) == "sealed until a different time"
    assert check(world, "zz") == check(world, "00") == "not a sealed answer"
    world.chain.when = dt.datetime.now(UTC) + dt.timedelta(hours=2)
    assert check(world, sealed) == "its fingerprint came after the lock"


def test_only_registered_miners_who_signed_this_request_for_this_validator(world):
    assert post(world, sealed=with_fingerprint(world)).json() == {"counts": world.v.open["id"]}
    assert post(world, key=STRANGER).status_code == 403
    assert post(world, receiver=STRANGER).status_code == 401
    assert world.http.post("/answer", content=b"{}").status_code == 401
    assert post(world, round="20270101T000000Z").status_code == 409
    world.v.open = None
    assert post(world).status_code == 409 and world.http.get("/round").status_code == 204


def with_fingerprint(world):
    sealed = timelock.encrypt("x", reveal_at=world.v.open["reveal_at"]).hex()
    world.chain.notes[MINER.ss58_address] = SimpleNamespace(data=chain.note(world.v.open["id"], sealed), block=7)
    return sealed


def test_miners_that_arrive_together_are_all_let_in(world, monkeypatch):
    """The first one asks the chain who is registered; the others must wait for that, not be turned away."""
    real, asked = world.chain.subnets.metagraph, []

    async def slow(netuid):
        asked.append(netuid)
        await asyncio.sleep(0.05)
        return await real(netuid)

    world.chain.subnets.metagraph = slow

    async def go():
        return await asyncio.gather(*(world.v.registered(MINER.ss58_address) for _ in range(5)))
    assert asyncio.run(go()) == [True] * 5 and len(asked) == 1


def test_an_answer_without_its_fingerprint_is_refused_at_once_and_doesnt_replace_a_good_one(world):
    good = with_fingerprint(world)
    assert post(world, sealed=good).status_code == 200
    other = timelock.encrypt("y", reveal_at=world.v.open["reveal_at"]).hex()
    r = post(world, sealed=other)
    assert r.status_code == 400 and "isn't on chain" in r.text and world.v.given[MINER.ss58_address]["sealed"] == good


@pytest.mark.parametrize("sealed", ["not hex", 7, None, [1], {"a": 1}])
def test_junk_is_refused(world, sealed):
    assert post(world, sealed=sealed).status_code == 400


def test_nobody_can_flood_it(world, monkeypatch):
    assert world.http.post("/answer", content=b"x" * (serve.LONGEST + 1)).status_code == 413
    good = with_fingerprint(world)
    assert [post(world, sealed=good).status_code for _ in range(serve.TRIES + 1)] == [200] * serve.TRIES + [429]
    monkeypatch.setattr(serve, "PER_MINUTE", 1)
    assert [world.http.get("/").status_code for _ in range(3)][-1] == 429


def test_it_shares_rounds_and_recording_and_nothing_else(world, feed):
    (feed.folder / "nged-2026-12-24.jsonl").write_text("{}")
    (feed.folder / "secret.txt").write_text("x")
    rounds.write(world.v.rounds / world.v.open["id"] / "round.json", world.v.open)
    get = lambda path: world.http.get(path)
    assert get("/recording").json() == ["passes.log", "ukpn-2026-12-24.jsonl"]
    for bad in ("/recording/nged-2026-12-24.jsonl", "/recording/secret.txt", "/recording/..%2Fsecret.txt", "/rounds/..%2F..%2Fx/round.json",
                f"/rounds/{world.v.open['id']}/other.json", f"/rounds/{world.v.open['id']}/sealed.json"):
        assert get(bad).status_code == 404
    assert get(f"/rounds/{world.v.open['id']}/round.json").json() == world.v.open
    assert get("/rounds").json()[0]["cuts"] == 2


def test_a_list_that_isnt_from_the_validator_on_chain_is_refused(world):
    world.v.key = STRANGER
    with pytest.raises(ValueError, match="isn't signed"):
        take_part(world)


def test_a_round_from_list_to_opened_answers(world, monkeypatch):
    """The lock and the reveal are put a moment away, so the whole round runs. Only the beacon's answer is faked."""
    soon = rounds.iso(dt.datetime.now(UTC) + dt.timedelta(seconds=2))
    round_ = {**world.v.open, "locks_at": soon, "reveal_at": soon}

    async def go():
        job = asyncio.create_task(world.v.run_round(round_))
        await asyncio.sleep(0.2)
        given = mine.answers(mine.MODELS["example"], round_)
        sealed = timelock.encrypt(round3.payload(round_, MINER.ss58_address, given), reveal_at=round_["reveal_at"]).hex()
        world.chain.notes[MINER.ss58_address] = SimpleNamespace(data=chain.note(round_["id"], sealed), block=7)
        assert await world.v.look(round_, MINER.ss58_address, sealed, "now") is None
        assert await world.v.look(round_, STRANGER.ss58_address, sealed, "now") == "its fingerprint isn't on chain"
        await job
        return given
    given = asyncio.run(go())
    folder = world.v.rounds / round_["id"]
    saved = json.loads((folder / "sealed.json").read_text())
    assert saved == {MINER.ss58_address: {"sealed": saved[MINER.ss58_address]["sealed"], "received_at": "now", "block": 7}}

    time.sleep(max(0, (timelock.Timelocked.parse(saved[MINER.ss58_address]["sealed"]).reveal_at - dt.datetime.now(UTC)).total_seconds()))

    def down(_):
        raise ValueError("no internet")
    fetched = []
    monkeypatch.setattr(timelock._core, "get_signature_for_round", down)
    world.v.open_seals()
    assert not (folder / "answers.json").exists()  # tried again later; the answer isn't lost
    monkeypatch.setattr(timelock._core, "get_signature_for_round", lambda n: fetched.append(n) or "signature")
    monkeypatch.setattr(timelock._core, "decrypt_with_signature", lambda sealed, _: round3.payload(round_, MINER.ss58_address, given).encode())
    world.v.open_seals()
    assert len(fetched) == 1 and round3.load(folder)[1] == {MINER.ss58_address: given}


def test_no_round_is_opened_while_the_chain_cant_be_reached(world, monkeypatch):
    async def down(_):
        raise ConnectionError
    monkeypatch.setattr(FakeChain, "__aenter__", down)
    with pytest.raises(ConnectionError):
        asyncio.run(world.v.run_round(world.v.open))
    assert world.v.folders() == []


def test_a_round_cut_short_by_a_restart_is_closed_and_counts_for_nobody(world):
    rounds.write(world.v.rounds / world.v.open["id"] / "round.json", world.v.open)
    world.v.close_abandoned()
    assert json.loads((world.v.rounds / world.v.open["id"] / "sealed.json").read_text()) == {}
    world.v.open = None
    assert world.v.score(world.feed.read()) == {}


def test_it_asks_about_everything_once_an_hour_and_new_cuts_in_between(feed, tmp_path):
    v, asked = serve.Validator(tmp_path / "live", feed.folder, VALIDATOR, 2, "local"), set()
    feed.see(0, ukpn("A"))
    feed.see(0, ukpn("B"))
    feed.passes(0, 30)

    def turn(minute):
        round_ = v.choose(feed.read(until=minute), at(minute), asked)
        if round_:
            asked.update(round_["cuts"])
            rounds.write(v.rounds / round_["id"] / "round.json", round_)
        return round_ and (round_["about"], sorted(round_["cuts"]))
    feed.see(36, ukpn("C", received=30))
    feed.passes(33, 90)
    assert turn(30) == ("every cut", ["A", "B"])
    assert turn(33) is None
    assert turn(36) == ("new cuts", ["C"])
    assert turn(39) is None
    assert turn(60) == ("every cut", ["A", "B", "C"])


def test_what_nobody_earned_goes_to_the_owners_slot(world, monkeypatch):
    monkeypatch.setattr(serve.bt, "SetWeights", lambda netuid, weights: weights)
    send = lambda shares: asyncio.run(world.v.set_weights({h: {"share": s} for h, s in shares.items()}))
    send({MINER.ss58_address: 0.0})
    send({MINER.ss58_address: 0.4})
    send({MINER.ss58_address: 0.5, "gone": 0.5})
    assert world.chain.sent == [{0: 1.0}, {1: 0.4, 0: 0.6}, {1: 0.5, 0: 0.5}]


def test_weights_that_landed_arent_sent_again_whatever_the_sdk_says(world):
    world.chain.success = False
    asyncio.run(world.v.set_weights({}))
    world.chain.lands = False
    with pytest.raises(RuntimeError, match="setting weights failed"):
        asyncio.run(world.v.set_weights({}))


def test_a_refused_answer_is_sent_again_while_the_round_is_open(world, monkeypatch):
    sends = []

    def handler(request):
        if request.url.path == "/answer":
            sends.append(1)
            if len(sends) == 1:
                return httpx.Response(503, text="couldn't look up the fingerprint")
        r = world.http.request(request.method, request.url.path, content=request.content, headers=dict(request.headers))
        return httpx.Response(r.status_code, content=r.content, headers=r.headers)
    real = httpx.AsyncClient
    monkeypatch.setattr(mine.httpx, "AsyncClient", lambda **_: real(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(mine, "LOOK", 0)
    asyncio.run(asyncio.wait_for(mine.mine(MINER, 2, "local", mine.MODELS["example"], once=True), 10))
    assert len(sends) == 2 and MINER.ss58_address in world.v.given


def test_a_second_validator_trusts_no_fingerprint_it_hasnt_looked_up(world, tmp_path, feed):
    take_part(world)
    sealed, when = (world.v.given[MINER.ss58_address][k] for k in ("sealed", "received_at"))
    name = world.v.open["id"]
    rounds.write(world.v.rounds / name / "round.json", world.v.open)
    rounds.write(world.v.rounds / name / "sealed.json", {
        MINER.ss58_address: {"sealed": sealed, "received_at": when, "block": 7},
        STRANGER.ss58_address: {"sealed": sealed, "received_at": when, "block": 7}})
    second = serve.Validator(tmp_path / "second", feed.folder, VALIDATOR, 2, "local", follow="http://x")

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda q: httpx.Response((r := world.http.get(q.url.path)).status_code, content=r.content))) as http:
            await second.copy(http, world.chain, name)
    asyncio.run(go())
    got = json.loads((second.rounds / name / "sealed.json").read_text())
    assert got[MINER.ss58_address]["sealed"] == sealed
    assert got[STRANGER.ss58_address]["sealed"] is None and got[STRANGER.ss58_address]["why"] == "its fingerprint isn't on chain"


def follow(world, tmp_path, round_):
    """A second validator that copies this round from the first."""
    rounds.write(world.v.rounds / round_["id"] / "round.json", round_)
    rounds.write(world.v.rounds / round_["id"] / "sealed.json", {})
    second = serve.Validator(tmp_path / "second", world.feed.folder, VALIDATOR, 2, "local", follow="http://x")

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda q: httpx.Response((r := world.http.get(q.url.path)).status_code, content=r.content))) as http:
            await second.copy(http, world.chain, round_["id"])
    asyncio.run(go())
    return second


def test_a_second_validator_refuses_an_impossible_list(world, tmp_path):
    lied = json.loads(json.dumps(world.v.open))
    lied["cuts"]["A"]["reference"]["6"] = 1
    second = follow(world, tmp_path, lied)
    assert second.folders() == [] and len(second.folders("refused.json")) == 1  # and it isn't fetched again


def test_a_second_validator_leaves_out_what_the_company_never_said(world, tmp_path):
    """The list is possible in itself, but the estimate in it is made up. Our own recording shows it."""
    lied = json.loads(json.dumps(world.v.open))
    lied["cuts"]["A"]["estimate"] = at(45).isoformat()
    lied["cuts"]["A"]["reference"] = {h: round3.reference_of(lied["cuts"]["A"], at(30), int(h)) for h in ("3", "4", "6")}
    assert round3.wrong(lied) is None
    second = follow(world, tmp_path, lied)
    folder = second.rounds / lied["id"]
    rounds.write(folder / "answers.json", {"m": {"text": round3.payload(lied, "m", {"A": {"6": 99}, "B": {"6": 99}})}})
    world.feed.passes(33, 440)
    both, one = (round3.score([folder], world.feed.read(), ours=ours)[0]["m"]["asked"] for ours in (True, False))
    assert (both, one) == (2, 1)


@pytest.mark.parametrize("sent", [[1], 7, None, {}, {"id": "x"}])
def test_a_validator_that_sends_junk_doesnt_stop_the_others(world, monkeypatch, sent):
    asked = []

    async def validators(*_):
        return {STRANGER.ss58_address: "http://bad", VALIDATOR.ss58_address: "http://good"}

    def handler(request):
        if request.url.host == "bad":
            asked.append(1)
            body = json.dumps(sent).encode()
            return httpx.Response(200, content=body, headers=bt.http_auth.sign(STRANGER, method="GET", path="/round", body=body))
        r = world.http.request(request.method, request.url.path, content=request.content, headers=dict(request.headers))
        return httpx.Response(r.status_code, content=r.content, headers=r.headers)
    real = httpx.AsyncClient
    monkeypatch.setattr(mine, "validators", validators)
    monkeypatch.setattr(mine.httpx, "AsyncClient", lambda **_: real(transport=httpx.MockTransport(handler)))
    asyncio.run(asyncio.wait_for(mine.mine(MINER, 2, "local", mine.MODELS["example"], once=True), 10))
    assert asked and MINER.ss58_address in world.v.given


def test_a_validator_that_never_answers_doesnt_use_up_the_others_rounds(world, monkeypatch):
    sent = []

    async def validators(*_):
        return {STRANGER.ss58_address: "http://bad", VALIDATOR.ss58_address: "http://good"}

    async def handler(request):
        if request.url.host == "bad":
            if request.url.path == "/answer":
                sent.append(1)
                await asyncio.sleep(60)
            body = rounds.body(world.v.open)
            return httpx.Response(200, content=body, headers=bt.http_auth.sign(STRANGER, method="GET", path="/round", body=body))
        r = world.http.request(request.method, request.url.path, content=request.content, headers=dict(request.headers))
        return httpx.Response(r.status_code, content=r.content, headers=r.headers)
    real = httpx.AsyncClient
    monkeypatch.setattr(mine, "validators", validators)
    monkeypatch.setattr(mine, "LONGEST", 0.5)
    monkeypatch.setattr(mine, "LOOK", 0.05)
    monkeypatch.setattr(mine.httpx, "AsyncClient", lambda **_: real(transport=httpx.MockTransport(handler)))

    async def go():
        job = asyncio.create_task(mine.mine(MINER, 2, "local", mine.MODELS["example"]))
        await asyncio.sleep(2.5)
        job.cancel()
    asyncio.run(go())
    assert len(sent) == 1 and MINER.ss58_address in world.v.given  # the bad one is left alone after its first go


def test_a_slow_chain_isnt_held_against_the_validator(world, monkeypatch):
    """On testnet a fingerprint takes longer to be final than a validator may take to answer. Here both are 100 times faster."""
    async def publish(client, netuid, hotkey, text):
        await asyncio.sleep(0.45)
        client.notes[hotkey.ss58_address] = SimpleNamespace(data=text, block=7)
    monkeypatch.setattr(chain, "publish_note", publish)
    monkeypatch.setattr(mine, "LONGEST", mine.LONGEST / 100)
    monkeypatch.setattr(mine, "ON_CHAIN", mine.ON_CHAIN / 100)
    assert take_part(world) and MINER.ss58_address in world.v.given


def test_a_miner_wont_seal_to_a_time_that_lets_its_answer_be_read_early(world):
    honest = world.v.open
    opened = dt.datetime.fromisoformat(honest["opened_at"])
    for round_ in ({**honest, "reveal_at": honest["locks_at"]}, {**honest, "locks_at": honest["opened_at"], "reveal_at": honest["locks_at"]},
                   round3.make(world.feed.read(until=27), opened - dt.timedelta(minutes=3))):
        world.v.open = round_
        with pytest.raises(ValueError, match="not answering"):
            take_part(world)
    assert world.v.given == {}


def test_your_own_model(tmp_path, world):
    file = tmp_path / "mine.py"
    file.write_text(f"def answer(cut, moment):\n    if cut['estimate'] == '{at(200).isoformat()}':\n        1 / 0\n    return {{'3': 62.4, '4': None, '5': 9, '6': 120}}\n")
    assert mine.answers(mine.load(str(file)), world.v.open) == {"A": {"3": 62, "6": 100}}  # B makes it fail, and is left blank
    with pytest.raises(SystemExit):
        mine.load("nothing.py")


def test_registering_asks_first_and_tries_again_if_the_chain_drops_it(world, monkeypatch):
    fake, asked, tries = world.chain, [], []
    wallet = SimpleNamespace(hotkey=STRANGER, coldkeypub=STRANGER, unlock_coldkey=lambda: None)

    async def quick(*_):
        pass

    async def price(_):
        return SimpleNamespace(tao=0.0005)

    async def balance(*_, **__):
        return SimpleNamespace(tao=1.0)

    async def execute(call, *_, **__):
        tries.append(call)
        if len(tries) == 2:
            fake.join(STRANGER)
        return SimpleNamespace(success=len(tries) == 2, message="it would expire")
    fake.subnets.burn, fake.read, fake.execute = price, balance, execute
    monkeypatch.setattr(mine.asyncio, "sleep", quick)
    monkeypatch.setattr("builtins.input", lambda q: asked.append(q) or "no")
    with pytest.raises(SystemExit, match="nothing was spent"):
        asyncio.run(mine.join(wallet, 2, "test"))
    assert not tries
    monkeypatch.setattr("builtins.input", lambda q: "yes")
    asyncio.run(mine.join(wallet, 2, "test"))
    assert len(tries) == 2 and {t.max_burn_tao.tao for t in tries} == {0.0005}
    asyncio.run(mine.join(wallet, 2, "test"))  # already there: nothing is asked or paid
    assert len(tries) == 2
