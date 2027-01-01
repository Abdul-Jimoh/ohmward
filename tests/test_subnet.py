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


def test_a_second_validator_is_one_name_and_one_stake():
    chain, keys = Chain(slot_costs=0.0005), KEYS | {"validator2": "5validator2"}
    asyncio.run(subnet.make(chain, "coldkey", keys, lambda step: True))
    chain.stake, before = 0, len(chain.done)
    how = lambda agree: asyncio.run(subnet.make(chain, "coldkey", keys, agree, roles=subnet.SECOND))
    asked = []
    how(lambda step: asked.append(step) or True)
    assert chain.done[before:] == ["burned_register", "add_stake"] and chain.members[-1] == "5validator2"
    assert [s.intent.hotkey_ss58 for s in asked] == ["5validator2"] * 2 and asked[1].cost == 2
    how(lambda step: pytest.fail("nothing is left to do"))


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


def test_if_the_price_goes_up_while_you_answer_you_are_asked_again():
    chain, asked = Chain(), []

    def agree(step):
        asked.append((step.what, step.cost))
        if len(asked) == 1:
            chain.subnet_costs = 1.4
        return step.cost <= 1

    assert make(chain, agree) is None
    assert asked == [("make the subnet", 1.0), ("make the subnet", 1.4)] and chain.done == []


def test_if_the_price_goes_past_the_limit_while_you_answer_nothing_is_paid():
    chain = Chain()

    def agree(step):
        chain.subnet_costs = 2.0
        return True

    with pytest.raises(SystemExit):
        make(chain, agree)
    assert chain.done == []


def test_a_name_never_costs_more_than_the_price_shown():
    chain, limits = Chain(), []
    real = chain.execute

    async def look(intent, key, policy=None):
        if intent.op == "burned_register":
            limits.append((float(getattr(intent.max_burn_tao, "tao", intent.max_burn_tao)), chain.slot_costs))
        return await real(intent, key, policy)

    chain.execute = look
    make(chain)
    assert len(limits) == 4 and all(abs(most - price) < 1e-9 for most, price in limits)


@pytest.mark.parametrize("problem", [None, RuntimeError("no luck"), subnet.bt.BittensorError("no luck")])
def test_the_password_is_asked_for_before_any_price_is_read(problem, monkeypatch, tmp_path, capsys):
    order, chain = [], Chain()

    class Wallet:
        def __init__(self, name, hotkey):
            self.hotkey_file = SimpleNamespace(exists_on_device=lambda: True)

        def unlock_coldkey(self):
            order.append("password")

    class Subtensor:
        def __init__(self, network):
            order.append(network)

        async def __aenter__(self):
            return chain

        async def __aexit__(self, *_):
            pass

    if problem:
        async def fail(*_, **__):
            raise problem
        chain.execute = fail
    monkeypatch.setattr(subnet.bt, "Wallet", Wallet)
    monkeypatch.setattr(subnet.bt, "Subtensor", Subtensor)
    monkeypatch.setattr(subnet, "addresses", lambda _: (KEYS, "5cold"))
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    monkeypatch.chdir(tmp_path)
    if problem:
        with pytest.raises(SystemExit, match="no luck\nWait a minute"):
            asyncio.run(subnet.make_on_testnet("w"))
    else:
        asyncio.run(subnet.make_on_testnet("w"))
        assert (tmp_path / "data" / "testnet" / "netuid").read_text() == "804\n"
    assert order == ["password", "test"]
