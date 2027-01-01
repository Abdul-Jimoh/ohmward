"""Make a subnet and fill it: the owner, one validator, three miners. The same steps on a local chain and on testnet.

    python -m ohmward.subnet check                  what exists on testnet and what is left to do. Reads only, uses no key
    python -m ohmward.subnet make --wallet NAME     do what is left, asking before each step. Needs the wallet's password
    python -m ohmward.subnet second --wallet NAME   register a second validator, validator2, and stake behind it, asking in the same way

Each step first looks at the chain and is skipped if it is already done, so "make" can be run again after a failure. Give
the chain a minute first: a step it accepted but doesn't show yet would be offered again. The price is read again after you
agree, and if it has gone up you are asked again. Only a rise in the seconds before the payment lands could get past that,
and only for the subnet itself: a name's price has a limit the chain enforces.
It works on testnet only: test TAO has no value. Nothing here can spend on the main network.
"""
import argparse
import asyncio
import dataclasses
import json
import math
import pathlib

import bittensor as bt

from . import chain

ROLES = ("validator", "baseline", "simple", "copier")  # the first one is staked behind
SECOND = ("validator2",)
MOST_FOR_THE_SUBNET = 1.5  # test TAO. It costs 1 unless somebody has just made another
MOST_FOR_THE_NAMES = 0.5   # together. On a new subnet the first one costs 1, but the price halves about every 72 minutes
MOST_FOR_A_FEE = 0.05
STAKE = 2.0                # behind the validator, so that its weights count


@dataclasses.dataclass
class Step:
    what: str
    intent: object
    cost: float         # test TAO, before the network's small fee
    too_dear: str = ""  # why it should wait, if it should


async def find(client, owner_hotkey):
    """The netuid of the subnet this hotkey owns, or None."""
    owned = [int(n) for n, h in await client.query_map(("SubtensorModule", "SubnetOwnerHotkey")) if str(h) == owner_hotkey]
    return max(owned, default=None)


async def next_step(client, hotkeys, stake=STAKE, roles=ROLES):
    """(netuid, the first thing not done yet). The step is None when everything is. hotkeys: {role: address}, with "owner"."""
    netuid = await find(client, hotkeys["owner"])
    if netuid is None:
        cost = (await client.subnets.subnet_registration_cost()).tao
        return None, Step("make the subnet", bt.RegisterSubnet(hotkey_ss58=hotkeys["owner"]), cost,
                          f"more than {MOST_FOR_THE_SUBNET}. Try again in an hour" if cost > MOST_FOR_THE_SUBNET else "")
    if not await client.query(("SubtensorModule", "SubtokenEnabled"), [netuid]):
        return netuid, Step("start the subnet", bt.StartCall(netuid=netuid), 0.0)
    graph = await client.subnets.metagraph(netuid)
    left = [role for role in roles if graph.by_hotkey(hotkeys[role]) is None]
    if left:
        cost = (await client.subnets.burn(netuid)).tao
        rise = (await client.query(("SubtensorModule", "BurnIncreaseMult"), [netuid]))["bits"] / 2 ** 64
        halves = int(await client.query(("SubtensorModule", "BurnHalfLife"), [netuid]))
        return netuid, Step(f"register the {left[0]}", bt.BurnedRegister(netuid=netuid, hotkey_ss58=hotkeys[left[0]], max_burn_tao=cost),
                            cost,
                            wait_for_names(cost, len(left), rise, halves))
    if graph.by_hotkey(hotkeys[roles[0]]).alpha_stake.rao == 0:
        return netuid, Step(f"stake behind the {roles[0]}", bt.AddStake(hotkey_ss58=hotkeys[roles[0]], netuid=netuid,
                                                                        amount_tao=stake, slippage_protection=False), stake)
    return netuid, None


def wait_for_names(cost, left, rise, halves):
    """Why the names still to be registered should wait, or "". Each registration multiplies the price by `rise`, and it
    halves every `halves` blocks of 12 seconds."""
    total = cost * sum(rise ** i for i in range(left))
    if total <= MOST_FOR_THE_NAMES:
        return ""
    minutes = math.ceil(halves * math.log2(total / MOST_FOR_THE_NAMES) / 5)
    return f"the {left} left would cost {total:.2f} together, and we pay at most {MOST_FOR_THE_NAMES}. Try again in {minutes} minutes"


async def make(client, coldkey, hotkeys, agree, stake=STAKE, capped=True, roles=ROLES):
    """Do every step that isn't done, if agree(step) says so. Returns the netuid, or None if stopped before there is one.
    capped=False is for local chains, where a subnet costs 1,000 of the chain's play money."""
    last = None
    while True:
        netuid, step = await next_step(client, hotkeys, stake, roles)
        if step is None:
            return netuid
        if step.what == last:
            raise RuntimeError(f"the chain accepted '{step.what}' but doesn't show it yet. Run this again in a minute")
        if capped and step.too_dear:
            raise SystemExit(f"stopped before paying to {step.what}: {step.too_dear}")
        if not agree(step):
            return netuid
        _, now = await next_step(client, hotkeys, stake, roles)  # the answer may have taken a while
        if now is None or now.what != step.what or now.cost > step.cost:
            continue  # ask again, at today's price
        step = now
        chain.must(await client.execute(step.intent, coldkey, policy=bt.Policy(max_fee_tao=MOST_FOR_A_FEE) if capped else None), step.what)
        last = step.what


def address(path):
    return json.loads(path.read_text())["ss58Address"]


def addresses(wallet):
    """{role: address} from the wallet's public files. Opens no key and asks for no password."""
    folder = pathlib.Path(bt.Wallet(name=wallet).hotkey_file.path).parent
    files = {role: folder / f"{role}pub.txt" for role in ("owner", *ROLES, *SECOND)}
    return {role: address(f) for role, f in files.items() if f.exists()}, address(folder.parent / "coldkeypub.txt")


async def check(wallet):
    hotkeys, coldkey = addresses(wallet)
    async with bt.Subtensor("test") as client:
        cost = (await client.subnets.subnet_registration_cost()).tao
        newest = max(int(b) for _, b in await client.query_map(("SubtensorModule", "NetworkRegisteredAt")))
        waited = await client.block() - newest
        limit = int(await client.query(("SubtensorModule", "NetworkRateLimit")))
        made, most = len(await client.subnets.all()), int(await client.query(("SubtensorModule", "SubnetLimit")))
        balance = await client.read("balance", coldkey_ss58=coldkey)
        print(f"wallet {wallet}: {balance.tao:.4f} test TAO")
        print(f"a new subnet costs {cost:.4f} test TAO. {made} of {most} places are taken. "
              + ("One can be made now" if waited >= limit else f"The next can be made in {limit - waited} blocks, about {(limit - waited) / 5:.0f} minutes"))
        missing = [r for r in ("owner", *ROLES) if r not in hotkeys]
        print("keys still to make: " + (", ".join(missing) or "none"))
        if "owner" in hotkeys:
            netuid = await find(client, hotkeys["owner"])
            print(f"our subnet: {netuid if netuid is not None else 'none yet'}")
            if not missing:
                step = (await next_step(client, hotkeys))[1]
                print("next step: " + (f"{step.what}, {step.cost:.4f} test TAO" + (f" (wait: {step.too_dear})" if step.too_dear else "")
                                       if step else "nothing, it is all done"))


async def make_on_testnet(wallet, roles=ROLES):
    for role in roles:
        w = bt.Wallet(name=wallet, hotkey=role)
        if not w.hotkey_file.exists_on_device():
            w.create_new_hotkey(suppress=True)
            print(f"made the key {wallet}/{role}")
    hotkeys, _ = addresses(wallet)
    if "owner" not in hotkeys:
        raise SystemExit(f"the wallet {wallet} has no hotkey called owner")

    def agree(step):
        return input(f"{step.what}: {step.cost:.4f} test TAO and a small fee. Type yes to go on: ").strip().lower() == "yes"

    owner = bt.Wallet(name=wallet, hotkey="owner")
    owner.unlock_coldkey()  # now, so that no price goes stale while the password is typed
    async with bt.Subtensor("test") as client:
        try:
            netuid = await make(client, owner, hotkeys, agree, roles=roles)
        except (RuntimeError, bt.BittensorError) as x:
            raise SystemExit(f"{x}\nWait a minute, then run this again: it carries on from what the chain shows as done")
        if roles == SECOND and (await next_step(client, hotkeys, roles=roles))[1]:
            raise SystemExit("stopped before it was finished. Run this again to carry on")
    if netuid is not None:
        folder = pathlib.Path("data/testnet")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "netuid").write_text(f"{netuid}\n")
        print(f"testnet netuid {netuid}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=["check", "make", "second"])
    ap.add_argument("--wallet", default="ohmward")
    a = ap.parse_args()
    asyncio.run(check(a.wallet) if a.do == "check" else make_on_testnet(a.wallet, SECOND if a.do == "second" else ROLES))


if __name__ == "__main__":
    main()
