# Ohmward

The power goes out and a shop's freezers start to warm. Should the owner wait, or pay for a generator? All they have to go on is the power company's estimate, and it is often far out.

**Ohmward forecasts when the power will really come back.** It is a Bittensor subnet: miners compete to forecast the end of real power cuts, their answers are sealed before anyone can know, and the power companies' own records decide who was right.

*Working prototype for Checkpoint #2 of the 2026 Bittensor Global Hackathon, Track 1. It runs on a local chain. It is not on testnet yet.*

![A round being sealed: 21 real power cuts, three miners](docs/round.png)

## Try it in one minute

You need Python 3.10 or newer. Nothing to install, no wallet, no sign-up.

```
python3 -m ohmward.replay     # real power cuts, replayed: example miners, cheats, and the company's own estimate
python3 -m ohmward.measure    # how far off the power companies' own estimates were
```

Then check a round that was sealed live, from the encrypted answers up: [Check our live rounds](#check-our-live-rounds).

## The problem

A shop full of frozen food loses power. If the owner waits and the cut runs long, the stock is lost. If they pay for a generator and the lights come back before it arrives, the money is wasted. They have to choose now, and the company's estimate is all they have.

We measured those estimates ourselves. From the evening of 24 December we recorded two UK networks for 15 hours. 28 cuts ended with an estimate on show; 24 ended before it. The typical miss was 87 minutes.

We have no figures for what a wrong guess costs a shop. The nearest we found is American and about phone masts: an AT&T patent on this same decision gives an example where sending a portable generator costs $1,300 on average, and about 40% of trips are wasted because the power is back before the crew arrives ([US 12,323,827](https://patents.google.com/patent/US12323827B2/en)).

Phone networks, cold stores and generator-hire firms face the same choice. We haven't interviewed anyone yet, shops included, so who buys first is still open.

## Why a subnet

- **The answer doesn't exist yet when miners reply**, so it can't be looked up, and somebody outside the project writes it down.
- **New cases arrive all day**, free and public.
- **Better models are possible.** Researchers cut the error of US utilities' own storm estimates by a median of 36.9% ([paper](https://arxiv.org/abs/2505.00225)). A subnet pays whoever does that best, and keeps paying only while they stay ahead.

## How it works

1. **Record.** A recorder reads three UK power-cut feeds every three minutes and keeps every version.
2. **Ask.** The validator publishes every cut that is off now, with a *reference forecast* beside each: the company's estimate moved by its usual error. (This turned out to be a weak yardstick: see [Results so far](#results-so-far).)
3. **Seal.** Each miner has 90 seconds to answer for the whole list. Answers are encrypted until a set time against [drand](https://drand.love), a public clock nobody controls, and each one's fingerprint goes on chain. Until then nobody else can read them, not even the validator.
4. **Settle.** Forecasts look eight hours ahead. The round closes 75 minutes after that, once restored cuts have had time to reopen, and the companies' records say when each cut ended.
5. **Pay.** *You are paid for the minutes of error you take off the reference forecast, averaged over every cut on the list, and miners who give the same answers share one payment.*

### What stops cheating

| Trick | What happens |
|---|---|
| Repeat the reference | Earns nothing |
| Answer only the easy cuts | Each blank costs 60 minutes, so it is worse than repeating the reference |
| Copy another miner | Their answer is sealed until the round has locked, and a sealed answer names its miner and round |
| Run the same model under many names | Answers that typically score within 2 minutes of each other share one payment. **Not solved:** moving each name's answers by 3 minutes gets round it |
| Always say "soon" or "late" | A round pays only once it closes, so long cuts can't be left out. With today's reference this is not enough: see [Results so far](#results-so-far) |
| Phone in a fake fault | Cuts with fewer than 3 customers don't count. **Not solved:** we include customers the company only predicts are off, and at Northern Powergrid one call can predict dozens |
| Edit an answer after the lock | It no longer matches its fingerprint on chain |

### When is a cut over?

UK Power Networks publishes a restoration time. Northern Powergrid changes a status. In both cases we wait one hour in case the cut reopens. National Grid never says a cut has ended, so its cuts are recorded but never asked about. If a cut leaves the feed while still off, or our recorder had a gap at the wrong moment, the answer is "can't tell" and it counts for nobody. The full rules are at the top of [timeline.py](ohmward/timeline.py).

## Results so far

### Two live rounds

We sealed two rounds on cuts that were off at the time, then waited more than nine hours for each to close. 41 cuts were listed. 20 count: 15 ended within eight hours and 5 were still off. The other 21 were too small, had already ended, or could not be settled.

| Miner | Round 1 (9 cuts) | Round 2 (11 cuts) | Both | Share of pay |
|---|---|---|---|---|
| Example miner | -32.8 | 85.2 | 32.1 | 50% |
| A copy of the example miner | -33.1 | 85.4 | 32.1 | 50% |
| The reference | 0.0 | 0.0 | 0.0 | 0% |

*Average minutes closer than the reference, per cut.*

The example miner lost the first round and won the second. The copy had to split one payment with it, as intended, and the local chain revealed those weights.

**This doesn't show the example miner is good.**
- All of its gain came from the five cuts that lasted beyond eight hours. On the other 15 it did worse than the reference.
- 15 of the 20 came with a company estimate. On those, the company's estimate was off by 153 minutes on average, the reference by 153, and the example miner by 154. It added nothing.
- Our recorder lost its internet for 24 minutes just as round 1 needed a reading, which threw out three cuts. Two of them were still off before and after the gap. Counting those two would turn round 1 from -32.8 to +20.9. We kept the published rule.

### Replayed rounds

The same rule, run over the recording: 6 overlapping rounds, 24 different cuts that count.

| Miner | Minutes closer than the reference | Share of pay |
|---|---|---|
| Example miner | 42.2 | 43.1% |
| A copy of the example miner | 42.1 | 43.1% |
| The company's estimate, unchanged | 6.7 | 13.7% |
| The reference | 0.0 | 0% |
| Only the easy cuts | -23.8 | 0% |
| Always "late" | -31.4 | 0% |
| Always "soon" | -33.1 | 0% |

**The main finding is a fault in our own yardstick: the reference is too weak.**
- Repeating the power company's public estimate earns pay here.
- In shorter rounds (`--horizon 240 --every 30`: 19 rounds, 32 cuts), always answering "late" came top, with 44.4% of the pay.

We learn the "usual error" from cuts that have ended, then apply it to cuts that are still running, and those tend to run longer. This has to be fixed before anything goes to testnet.

## Check our live rounds

Every round in [data/rounds](data/rounds) holds the list the miners were sent, their encrypted answers, and the opened ones. The recording they are judged by is in [data/sample](data/sample).

```
python3 -m ohmward.validator score --recording data/sample
```

To open the seals yourself instead of trusting ours, install the project (below), delete the `answers.json` files and run it again.

What this does and doesn't prove: the encryption shows nobody could read an answer early. That it was made *before* the outcome rests on the fingerprint's place on the chain, and so far that chain ran on our own machine. On testnet, anyone will be able to check it.

## Run the whole subnet

Needs Docker with 3 GB of memory, and Python 3.10 to 3.14.

```
python3 recorder/record.py &     # leave running; a round needs fresh data
scripts/local.sh up              # local chain, a subnet, three miners
scripts/local.sh round           # seal a round on cuts that are off right now
scripts/local.sh score           # score closed rounds, set weights on chain (needs a freshly started chain)
scripts/local.sh pause           # stop the chain, keep its blocks; "up" carries on
scripts/local.sh down
```

Tests: `.venv/bin/python -m pytest -q` after `up` has made the environment. The local chain's memory keeps growing: with 3 GB ours was killed after 34 minutes, so pause it between rounds. If it stops at once with "Cannot allocate memory", run `sysctl -w vm.overcommit_memory=1` inside Docker's virtual machine.

## What works and what doesn't

**Works:** recording three networks, following each cut to a settled end, sealed rounds with signed requests, scoring two live rounds, weights set and revealed on a local chain, replay.

**Not yet:**
- No testnet subnet, and only one validator has run.
- No page or app. Everything is in the terminal.
- The reference forecast is too weak, as described above.
- The example miner is simple, and the evidence is thin: 15 hours over a quiet holiday. The test that decides this project, whether a model beats both the reference and the companies' own estimates on three days of unseen cuts, comes next.
- One owner can still be paid several times, by nudging one model's answers a few minutes per name or by guessing many different ways. In our review, four names 3 minutes apart were each paid in full. This is the biggest hole after the reference.
- An hour's wait misses some reopened cuts: of the first 109 we saw restored, three reopened later than that, after 69, 111 and 195 minutes.

## Data, credits and reuse

- UK Power Networks, [live faults](https://ukpowernetworks.opendatasoft.com/explore/dataset/ukpn-live-faults/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We removed map markers and unchanged rows.
- Supported by Northern Powergrid Open Data, [live power cuts](https://northernpowergrid.opendatasoft.com/explore/dataset/live-power-cuts-data/), [Northern Powergrid Open Data Licence](https://northernpowergrid.opendatasoft.com/p/opendatalicence/). Unchanged rows removed.
- National Grid Electricity Distribution, [live power cuts](https://connecteddata.nationalgrid.co.uk/). Recorded, not redistributed.

All code here was written for this hackathon. It uses the [Bittensor SDK](https://github.com/RaoFoundation/subtensor), FastAPI and httpx. [MIT licence](LICENSE). A map of the code for reviewers is in [AGENTS.md](AGENTS.md).
