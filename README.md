# Ohmward

**When the power goes out, Ohmward forecasts when it will really come back.** It is a Bittensor subnet: miners compete to forecast the end of real power cuts, their answers are sealed before anyone can know, and the power companies' own records decide who was right.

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

A phone mast loses mains power. Someone has to decide, now, whether to send a generator. All they have is the power company's estimate, and it is often far out.

An AT&T patent on this exact decision gives an example: sending a portable generator costs $1,300 on average, and about 40% of trips are wasted because the power is back before the crew arrives ([US 12,323,827](https://patents.google.com/patent/US12323827B2/en)). Those are American figures from one company. We don't have UK ones.

We measured the estimates ourselves. On the night of 24 December we recorded two UK networks for ten and a half hours. Twenty cuts ended with an estimate on show; 18 ended before it. The typical miss was 75 minutes.

The same question comes up for anyone who might send a generator: cold stores, shops, hire firms. We haven't interviewed any of them yet, so who buys first is still open.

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

**The main finding is a fault in our own yardstick.** On our data the reference forecast is worse than the estimate the power company already publishes, so today a miner could repeat that public estimate and be paid. We learn the "usual error" from cuts that have ended, then apply it to cuts that are still running, and those tend to run longer. The reference says "back in 15 minutes" far too often. It has to be fixed before anything goes to testnet.

One replayed round, opened at 22:18 UTC on 24 December, looking 8 hours ahead. 20 cuts were listed and 11 count:

| Miner | Minutes closer than the reference | Share of pay |
|---|---|---|
| The company's estimate, unchanged | 37.7 | 38.2% |
| Example miner | 61.0 | 30.9% |
| A copy of the example miner | 60.7 | 30.9% |
| The reference | 0.0 | 0% |
| Always "soon" | -12.3 | 0% |
| Only the easy cuts | -13.6 | 0% |
| Always "late" | -66.9 | 0% |

- **Good sign:** the example miner also beat the company's own estimate, by about 23 minutes a cut. That is 11 cuts on one night, far too few to rely on.
- **Bad sign:** in shorter rounds (`--horizon 240 --every 30`: 9 overlapping rounds, 23 cuts), always answering "late" earned 27.6% of the pay. A better reference should remove that too.
- **The copy** splits one payment with the miner it copied, as intended.

**Live rounds:** two are sealed, on 20 and 21 cuts that were off at the time. They close at 09:34 and 12:35 UTC on 25 December. Nothing is scored before then.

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
scripts/local.sh score           # score closed rounds, set weights on chain
scripts/local.sh pause           # stop the chain, keep its blocks; "up" carries on
scripts/local.sh down
```

Tests: `.venv/bin/python -m pytest -q` after `up` has made the environment. The local chain's memory keeps growing: with 3 GB ours was killed after 34 minutes, so pause it between rounds. If it stops at once with "Cannot allocate memory", run `sysctl -w vm.overcommit_memory=1` inside Docker's virtual machine.

## What works and what doesn't

**Works:** recording three networks, following each cut to a settled end, sealed rounds with signed requests, the pay rule, weights on a local chain, replay.

**Not yet:**
- No testnet subnet, and only one validator has run.
- No page or app. Everything is in the terminal.
- The reference forecast is too weak, as described above.
- The example miner is simple, and the evidence is thin: one quiet holiday night. The test that decides this project, whether a model beats both the reference and the companies' own estimates on three days of unseen cuts, comes next.
- One owner can still be paid several times, by nudging one model's answers a few minutes per name or by guessing many different ways. In our review, four names 3 minutes apart were each paid in full. This is the biggest hole after the reference.
- An hour's wait misses some reopened cuts: of 109 we saw restored, three reopened later than that, after 69, 111 and 195 minutes.

## Data, credits and reuse

- UK Power Networks, [live faults](https://ukpowernetworks.opendatasoft.com/explore/dataset/ukpn-live-faults/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We removed map markers and unchanged rows.
- Supported by Northern Powergrid Open Data, [live power cuts](https://northernpowergrid.opendatasoft.com/explore/dataset/live-power-cuts-data/), [Northern Powergrid Open Data Licence](https://northernpowergrid.opendatasoft.com/p/opendatalicence/). Unchanged rows removed.
- National Grid Electricity Distribution, [live power cuts](https://connecteddata.nationalgrid.co.uk/). Recorded, not redistributed.

All code here was written for this hackathon. It uses the [Bittensor SDK](https://github.com/RaoFoundation/subtensor), FastAPI and httpx. [MIT licence](LICENSE). A map of the code for reviewers is in [AGENTS.md](AGENTS.md).
