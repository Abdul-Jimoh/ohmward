"""The few chain operations Ohmward needs, on whichever network it is pointed at."""
import hashlib
import pathlib

import bittensor as bt
from bittensor.keyfiles import Keypair

HERE = "127.0.0.2"  # the chain refuses 127.0.0.1 as a miner's address, so local miners publish this in its place


def key(name):
    """//Name is a public development key, for local chains only. wallet/hotkey loads that hotkey from disk."""
    if name.startswith("//"):
        return Keypair.create_from_uri(name)
    wallet, _, hotkey = name.partition("/")
    return bt.Wallet(name=wallet, hotkey=hotkey or "default").hotkey


def refuse_dev_key(name, network):
    if name.startswith("//") and not ("127.0.0.1" in network or "localhost" in network or network == "local"):
        raise SystemExit(f"{name} is a public development key: anyone can spend from it. Use a wallet on {network}.")


def refuse_unseen(recording):
    """The recording the exam is on (data/local/london) is never used for rounds: nobody looks at how its cuts ended."""
    if "london" in str(pathlib.Path(recording).resolve()).lower():
        raise SystemExit(f"{recording} is the unseen recording. It is kept for the exam and never used for rounds")


def must(result, what):
    if not result.success:
        raise RuntimeError(f"{what} failed: {result.message}")
    return result


def fingerprint(sealed_hex):
    return hashlib.sha256(bytes.fromhex(sealed_hex.removeprefix("0x"))).hexdigest()


def note(round_id, sealed_hex):
    """What a miner publishes on chain: proof that this exact sealed answer existed at that block."""
    return f"ohmward:{round_id}:{fingerprint(sealed_hex)}"


async def publish_note(client, netuid, hotkey, text):
    data = text.encode()
    call = bt.calls.Commitments.set_commitment(netuid=netuid, info={"fields": [[{f"Raw{len(data)}": data}]]})
    return must(await client.submit_call(call, hotkey, signer="hotkey"), "publishing the answer's fingerprint")


async def published_note(client, netuid, hotkey_ss58):
    """(text, block) of the miner's latest commitment, or (None, None)."""
    c = await client.identity.commitment(netuid, hotkey_ss58)
    return (c.data, c.block) if c else (None, None)
