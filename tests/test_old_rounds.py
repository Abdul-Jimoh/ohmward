"""What the scoring command leaves sealed, and when it pays nobody whatever the scores say."""
import asyncio
import datetime as dt
import json
import shutil
import types

import bittensor as bt
import pytest

from ohmward import chain, timeline, validator

ROUNDS = timeline.ROOT / "data" / "rounds"


def args(rounds, **more):
    return types.SimpleNamespace(**{"rounds": str(rounds), "recording": str(timeline.ROOT / "data" / "sample"), "board": None,
                                    "cuts_before": None, "pay_nobody": False, "netuid": 1, "network": "x", "key": "a/b", **more})


def test_a_round_with_one_cut_too_new_is_left_sealed(tmp_path, capsys):
    """Without its opened answers, reading such a round would need the network, so getting through shows it wasn't opened."""
    first, second = sorted(ROUNDS.iterdir())
    shutil.copytree(first, tmp_path / first.name)
    shutil.copytree(second, tmp_path / second.name)
    (tmp_path / second.name / "answers.json").unlink()
    (tmp_path / second.name / "sealed.json").write_text("not read")
    starts = lambda folder: [dt.datetime.fromisoformat(c["started"]) for c in json.loads((folder / "round.json").read_text())["cuts"].values()]
    newest = max(starts(second))
    assert newest > max(starts(first))
    board = validator.score(args(tmp_path, cuts_before=newest))
    assert list(board["rounds"]) == [first.name] and "1 round(s) left sealed" in capsys.readouterr().out


@pytest.mark.parametrize("pay_nobody, sent", [(False, {4: 1.0}), (True, {0: 1.0})])
def test_rounds_that_pay_nobody_send_everything_to_the_owners_slot(monkeypatch, pay_nobody, sent):
    got = []

    class Client:
        def __init__(self, network):
            async def metagraph(netuid):
                return types.SimpleNamespace(neurons=[types.SimpleNamespace(hotkey="good", uid=4)])
            self.subnets = types.SimpleNamespace(metagraph=metagraph)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def execute(self, call, key):
            got.append(call)
            return types.SimpleNamespace(success=True)

    monkeypatch.setattr(bt, "Subtensor", Client)
    monkeypatch.setattr(bt, "SetWeights", lambda netuid, weights: weights)
    monkeypatch.setattr(chain, "key", lambda name: None)
    board = {"closed_rounds": 1, "miners": {"good": {"share": 1.0}}}
    asyncio.run(validator.set_weights(args("", pay_nobody=pay_nobody), board))
    assert got == [sent]
