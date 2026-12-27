"""Set up a subnet on a local chain: one validator, three miners. Uses the chain's public development keys.

    python -m ohmward.localnet        prints the netuid it made
"""
import argparse
import asyncio
import sys

import bittensor as bt

from . import chain, subnet

BANK = "//Alice"  # every local chain starts with this account funded


async def setup(network):
    chain.refuse_dev_key(BANK, network)
    hotkeys = {role: chain.key(f"//ohmward-{role}").ss58_address for role in ("owner", *subnet.ROLES)}
    async with bt.Subtensor(network) as client:
        netuid = await subnet.make(client, chain.key(BANK), hotkeys, agree=lambda step: print(step.what, step.cost, file=sys.stderr) or True,
                                   stake=1000, capped=False)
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
