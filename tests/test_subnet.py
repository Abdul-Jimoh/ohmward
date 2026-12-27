"""Setting up a subnet: every step looks first, waits for a fair price, and is never done twice. The chain is faked."""
import asyncio
from types import SimpleNamespace

import pytest

pytest.importorskip("bittensor")
from ohmward import subnet  # noqa: E402

KEYS = {role: f"5{role}" for role in ("owner", *subnet.ROLES)}
tao = lambda x: SimpleNamespace(tao=x, rao=int(x * 1e9))


class Chain:
    """Keeps what has been done, and changes when a step is executed."""

    def __init__(self, subnet_costs=1.0, slot_costs=0.05):
        self.owners, self.started, self.members, self.stake, self.done = {7: "somebody else"}, False, [], 0, []
        self.subnet_costs, self.slot_costs, self.policies = subnet_costs, slot_costs, []

        async def cost():
            return tao(self.subnet_costs)

        async def burn(_):
            return tao(self.slot_costs)

        async def metagraph(_):
            there = {h: SimpleNamespace(alpha_stake=tao(self.stake)) for h in self.members}
            return SimpleNamespace(by_hotkey=there.get)

        self.subnets = SimpleNamespace(subnet_registration_cost=cost, burn=burn, metagraph=metagraph)

    async def query_map(self, _):
        return list(self.owners.items())

    async def query(self, item, _):
        return {"SubtokenEnabled": self.started, "BurnIncreaseMult": {"bits": int(1.26 * 2 ** 64)}, "BurnHalfLife": 360}[item[1]]

    async def execute(self, intent, key, policy=None):
        self.done.append(intent.op)
        self.policies.append(policy)
        if intent.op == "register_subnet":
            self.owners[804] = intent.hotkey_ss58
        elif intent.op == "start_call":
            self.started = True
        elif intent.op == "burned_register":
            self.members.append(intent.hotkey_ss58)
            self.slot_costs *= 1.26
        else:
            self.stake = 2
        return SimpleNamespace(success=True, message="")


def make(chain, agree=lambda step: True, **how):
    return asyncio.run(subnet.make(chain, "coldkey", KEYS, agree, **how))


def test_every_step_is_done_once_in_order():
    chain = Chain()
    assert make(chain) == 804
    assert chain.done == ["register_subnet", "start_call"] + ["burned_register"] * 4 + ["add_stake"]
    assert chain.members == [KEYS[r] for r in subnet.ROLES]
    assert make(chain) == 804 and len(chain.done) == 7  # again: nothing left to do


def test_nothing_is_sent_without_a_yes():
    chain = Chain()
    assert make(chain, agree=lambda step: False) is None and chain.done == []


def test_a_no_halfway_keeps_what_is_done_and_can_be_carried_on():
    chain = Chain()
    assert make(chain, agree=lambda step: step.what != "register the simple") == 804
    assert chain.members == [KEYS["validator"], KEYS["baseline"]]
    make(chain)
    assert chain.done.count("register_subnet") == 1 and len(chain.members) == 4


def test_a_dear_subnet_isnt_bought():
    chain = Chain(subnet_costs=2.0)
    with pytest.raises(SystemExit):
        make(chain)
    assert chain.done == []


def test_names_wait_until_all_of_them_are_cheap():
    """At 1 each, four names come to 5.85 together. That is 3.55 halvings from 0.5, at 72 minutes each."""
    chain = Chain(slot_costs=1.0)
    with pytest.raises(SystemExit, match="5.85 together.*256 minutes"):
        make(chain)
    assert chain.done == ["register_subnet", "start_call"]
    chain.slot_costs = 0.5 / 5.86
    assert make(chain) == 804


def test_every_step_has_a_limit_on_its_fee_off_a_local_chain():
    chain = Chain()
    make(chain)
    assert all(p.max_fee_tao is not None for p in chain.policies)


def test_a_step_the_chain_doesnt_show_yet_isnt_paid_for_twice():
    chain = Chain()
    real = chain.execute

    async def slow(intent, key, policy=None):
        got = await real(intent, key, policy)
        if intent.op == "register_subnet":
            del chain.owners[804]
        return got

    chain.execute = slow
    with pytest.raises(RuntimeError, match="doesn't show it yet"):
        make(chain)
    assert chain.done == ["register_subnet"]


def test_a_failed_step_stops_everything():
    chain = Chain()

    async def refuse(*_, **__):
        return SimpleNamespace(success=False, message="no")

    chain.execute = refuse
    with pytest.raises(RuntimeError, match="make the subnet failed: no"):
        make(chain)
