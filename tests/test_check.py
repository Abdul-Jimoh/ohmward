"""Rechecking a round: a list or an answer that was tampered with is caught."""
import asyncio
import datetime as dt
from types import SimpleNamespace

import pytest

from bittensor import timelock
from ohmward import chain, check, rounds
from ohmward.timeline import UTC
from test_serve import MINER, world  # noqa: F401


def test_an_answer_changed_after_the_lock_is_caught(world):
    round_, fake = world.v.open, world.chain
    real, other = (timelock.encrypt(x, reveal_at=round_["reveal_at"]).hex() for x in "ab")
    fake.notes[MINER.ss58_address] = SimpleNamespace(data=chain.note(round_["id"], real), block=7)
    found = lambda sealed: asyncio.run(check.fingerprints(fake, 2, round_, {MINER.ss58_address: {"sealed": sealed, "block": 7}}))[0][1]
    assert found(real) is None
    assert found(other) == "its fingerprint isn't on chain"
    fake.when = dt.datetime.now(UTC) + dt.timedelta(hours=2)
    assert found(real) == "its fingerprint came after the lock"


def test_a_round_that_is_still_sealed_says_so(world, tmp_path, monkeypatch):
    folder = tmp_path / "theirs"
    rounds.write(folder / "rounds" / world.v.open["id"] / "round.json", world.v.open)
    rounds.write(folder / "rounds" / world.v.open["id"] / "sealed.json", {})
    monkeypatch.setattr(check.bt, "Subtensor", lambda *_: world.chain)
    a = SimpleNamespace(round=world.v.open["id"], source=str(folder), recording=str(world.feed.folder), netuid=2, network="local")
    with pytest.raises(SystemExit, match="sealed until"):
        asyncio.run(check.main_(a))
