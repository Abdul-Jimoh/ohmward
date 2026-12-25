"""Set up a subnet on a local chain: one validator, three miners. Uses the chain's public development keys.

    python -m ohmward.localnet        prints the netuid it made
"""
import argparse
import asyncio

import bittensor as bt

from . import chain

BANK = "//Alice"  # every local chain starts with this account funded
OWNER, VALIDATOR = "//ohmward-owner", "//ohmward-validator"
MINERS = ("//ohmward-baseline", "//ohmward-simple", "//ohmward-copier")


async def setup(network):
    chain.refuse_dev_key(BANK, network)
    bank = chain.key(BANK)
    async with bt.Subtensor(network) as client:
        before = {s.netuid for s in await client.subnets.all()}
        chain.must(await client.execute(bt.RegisterSubnet(hotkey_ss58=chain.key(OWNER).ss58_address), bank), "making the subnet")
        netuid = max({s.netuid for s in await client.subnets.all()} - before)
        chain.must(await client.execute(bt.StartCall(netuid=netuid), bank), "starting the subnet")
        for name in (VALIDATOR, *MINERS):
            hotkey = chain.key(name).ss58_address
            chain.must(await client.execute(bt.BurnedRegister(netuid=netuid, hotkey_ss58=hotkey), bank), f"registering {name}")
        chain.must(await client.execute(bt.AddStake(hotkey_ss58=chain.key(VALIDATOR).ss58_address, netuid=netuid,
                                                    amount_tao=1000, slippage_protection=False), bank), "staking")
        ready = await client.block() + 100  # the chain refuses a new validator's weights for this many blocks
        while await client.block() < ready:
            await asyncio.sleep(1)
        return netuid


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--network", default="local")
    print(asyncio.run(setup(ap.parse_args().network)))


if __name__ == "__main__":
    main()
