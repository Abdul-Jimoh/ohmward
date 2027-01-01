# Ohmward

One Thursday in July 2026 the power went off at a small café in Sheffield, at half past ten in the morning. The owner says he was told it was an easy fix, done by 10pm. It came back at about nine that night. By then the fridges had been off for ten and a half hours, and he threw away almost 40 kg of meat and cheese, worth nearly £3,000 by his own count ([BBC](https://www.aol.com/articles/cafe-loses-thousands-street-power-134905000.html), [YorkshireLive](https://www.examinerlive.co.uk/whats-on/whats-on-news/fuming-cafe-owner-loses-thousands-34394414)).

A closed fridge keeps food safe for [about four hours](https://www.food.gov.uk/safety-hygiene/food-safety-in-a-power-cut-advice-for-consumers). So anyone who sells fresh food has one question when the lights go out: **is this going to be a long one?** If it is, the stock has to move now.

**Ohmward answers that.** It is a Bittensor subnet: miners compete to say whether a real power cut will last beyond 3, 4 and 6 hours, while it is still going on. Their answers are sealed before anyone can know, and the power companies' own records decide who was right.

On 403 cuts nobody had looked at, our model told the long cuts from the short ones better than the power company's estimate did, by a little. It was **not** better at saying when the power would come back. [Both results are below](#the-first-test-on-unseen-cuts).

*Built for the 2026 Bittensor Global Hackathon, Track 1. It is live on Bittensor's test network as subnet **808**, where it has sealed rounds since 28 December. The first ones asked when a cut would end. The question on this page has been asked there since 1 January, 19:30 UTC. No miner has earned pay on testnet yet: [here is why](#nobody-has-been-paid-on-testnet-yet).*

![A round being sealed: 21 real power cuts, three miners](docs/round.png)

*A round from 25 December, when we still asked for the end time.*

## Try it in one minute

You need Python 3.10 or newer. Nothing to install, no wallet, no sign-up.

```
python3 -m ohmward.early                            # how old must a cut be before our answer is any use?
python3 -m ohmward.exam open --recording data/exam  # the first test on unseen cuts, worked out again
python3 -m ohmward.attack3 quick                    # a small run of cheats against the pay rule (a minute)
```

Then [check a live round](#check-any-round-yourself), from the encrypted answers up, or [mine](#mine-with-one-command). How this meets each judging criterion, with links: [JUDGING.md](JUDGING.md).

## The problem

A shop, café or cold store loses power. If the owner waits and the cut runs long, the stock is lost. If they pay for a generator or a cold van and the lights come back first, the money is wasted. They have to choose early, and the company's estimate is all they have.

Long cuts are common: in our first test, 174 of the 367 cuts we could ask about in time lasted more than three hours.

We measured those estimates ourselves. From the evening of 24 December we recorded two UK networks for 40 hours, with about six hours of gaps. 79 cuts ended with an estimate on show; 67 ended before it. The typical miss was 87 minutes.

We don't claim Ohmward would have saved the café's stock. It was told an end time that turned out to be about right, and what it lost shows what a long cut costs, not that the estimate was wrong. A forecast also only helps if the shop can act on it.

We have no figures for what a wrong guess typically costs a shop. The nearest we found is American and about phone masts: an AT&T patent on this same decision gives an example where sending a portable generator costs $1,300 on average, and about 40% of trips are wasted because the power is back before the crew arrives ([US 12,323,827](https://patents.google.com/patent/US12323827B2/en)).

Phone networks, cold stores and generator-hire firms face the same choice. We haven't interviewed anyone yet, shops included, so who buys first is still open.

## Why a subnet

- **The answer doesn't exist yet when miners reply**, so it can't be looked up, and somebody outside the project writes it down.
- **New cases arrive all day**, free and public.
- **Better models are possible.** Researchers cut the error of US utilities' own storm estimates by a median of 36.9% ([paper](https://arxiv.org/abs/2505.00225)). A subnet pays whoever does that best, and keeps paying only while they stay ahead.

## How it works

1. **Record.** A recorder reads three UK power-cut feeds every three minutes and keeps every version.
2. **Ask.** Once an hour the validator publishes every cut that is off, and between hours it asks about each new cut within minutes of it appearing. Beside each cut is the chance that the *company's own estimate* gives for 3, 4 and 6 hours. This comes from [a fixed table](ohmward/reference.json): how often past cuts of the same age went on past the line when the company was saying the same thing.
3. **Seal.** Miners fetch the list, so they need no server and no open port. They have 90 seconds to send back a chance for each line, or "too early to say". Answers are encrypted until a set time against [drand](https://drand.love), a public clock nobody controls, and each one's fingerprint goes on chain. Until then nobody else can read them, not even the validator.
4. **Settle.** The companies' records say which cuts lasted. A round closes about seven hours after it opens.
5. **Pay.** *Each day, miners are ranked by how much better their answers were than the company's estimate. Each is paid for what it adds to the average answer of those ranked above it, and miners who give the same answers share one payment. Nobody is paid until their lead is clearly bigger than luck.* "Clearly bigger" means two things: three times what chance would typically give, counting cut by cut, and two and a half times counting day by day. That takes at least nine different cuts and seven days. What nobody has earned goes to the subnet owner's slot, which is the network's way of paying nobody.

**A false "back soon" costs more than a false "it will last".** One loses the stock, the other a van hire. Being sure and wrong costs 5 in the first case for every 3 in the second. For this score, and for whoever is ranked first, your honest chance is the best answer. Below first place that isn't quite so: [see below](#what-can-still-be-cheated).

**Repeating the company's estimate earns exactly nothing**, because that is what miners are measured against. So does leaving a cut blank, saying "too early", or missing a round.

### When is it too early to say?

"Too early to say" is a real answer. We only say a cut will last, or won't, when the model is at least 70% sure. On recorded cuts that were left out while it learned:

| Will it last beyond... | Age of the cut | We give an answer for | Right | Always saying "it will last" |
|---|---|---|---|---|
| 3 hours | 90 minutes to 2 hours | 26% of cuts | 79% | 65% |
| | 2 to 2½ hours | 78% | 82% | 77% |
| 4 hours | 2 to 2½ hours | 29% | 85% | 61% |
| | 2½ to 3 hours | 57% | 83% | 73% |
| | 3 to 3½ hours | 83% | 88% | 83% |
| 6 hours | 3 to 3½ hours | 36% | 82% | 61% |
| | 3½ to 4 hours | 50% | 87% | 68% |
| | 4 to 5 hours | 74% | 85% | 78% |

*The whole table, with the company's estimate held to the same bar:* `python3 -m ohmward.early`

- **For a fridge's four hours, the answer starts to be useful about two hours in,** and by two and a half we can say something about more than half of cuts. That leaves an hour and a half to move the stock.
- **At those ages the answer is nearly always "it will last".** We are almost never sure that a cut will be over in time.
- **In the first hour and a half we have nothing useful to say.** We do say "won't last beyond 6 hours" about most new cuts and are right three times in four, but three in four is simply how many don't.
- The model's form was chosen on these same cuts, so new ones may come out worse.

### What stops cheating

| Trick | What happens |
|---|---|
| Repeat the company's estimate | Earns exactly nothing |
| Answer only the easy cuts | Gains are added up, not averaged, so a skipped cut adds nothing |
| Copy another miner | Their answer is sealed until the round has locked, and a sealed answer names its miner and round |
| Run the same model under many names | A name is paid only for what it adds to those ranked above it |
| Let the names take turns, or keep adding new ones | A missed round counts as repeating the estimate, and every name has to pass the luck test by itself |
| Enter many random guesses and hope | A lucky day isn't enough: the lead must be clearly bigger than chance over many cuts and at least seven days |
| Phone in a fake fault | Cuts with fewer than 3 customers don't count. Northern Powergrid also lists customers it only predicts are off, so there a cut needs 3 confirmed customers or 3 calls too. **Not solved:** see below |
| Edit an answer after the lock | It no longer matches its fingerprint on chain |
| A validator that lies about a cut's start, estimate or cause, or about when an answer came | Anyone can [recheck a round](#check-any-round-yourself). A second validator does so with its own recording, and leaves out any cut it saw differently. **Not solved:** nobody else can see an answer the validator turned away, except the miner who sent it |
| A validator that tries to read answers early | A miner won't answer a list unless the seal opens 90 seconds after the lock, when every round open at the time has locked |

### What can still be cheated

We put made-up owners through the real pay code: two weeks of hourly rounds, made by drawing again from the cuts in our recordings. This is the share of the pay one owner wins with 20 names. Beside it is the rule we tried instead, **pay that grows with proof**: a small share from two thirds of the way to proven, rising to full pay.

| Owner | Nothing until proven (our rule) | Grows with proof |
|---|---|---|
| No model, random guesses or always "late" or "soon" | 0% | 0% |
| No model, each name shifts the estimate by its own fixed amount, our example miner also there | 0% | 0 to 1% |
| The same, nobody else there | 4% | **18%** |
| The same, names that are behind replaced every day | 4% | **24%** |
| No model, each name mixes in how long past cuts lasted, our example miner also there | 1% | 2% |
| The same, nobody else there | **17%** | **29%** |
| The same, names that are behind replaced every day | **25%** | **41%** |
| Stormy weeks, our example miner also there: fixed shifts | 0 to 1% | 1% |
| The same, mixing in past cuts | **17%** | **16%** |
| Storms that last three days, our example miner also there: fixed shifts | 7 to 10% | 12 to 23% |
| The same, mixing in past cuts | **21%** | **26%** |
| Second-best of three owners with a model: 1 name, then 20 | 2%, then 5% | 2%, then 5% |

*`python3 -m ohmward.attack3`, 24 runs, about ten minutes. Figures above 3% are good to between 2 and 18 points; the command prints each one's range.*

- **We turned down pay that grows with proof.** It would have paid our example miner from about day 4 instead of day 10. But when no good miner is there, an owner with no model and 20 names would win four to six times as much by shifting the estimate.
- **While there is no good miner, 20 names with no model can still win up to a quarter of the pay** by mixing the estimate with how long past cuts lasted. With our example miner there, they win about 1% in ordinary weeks. In stormy ones, where each day's cuts behave alike, it seldom passes the luck test either, and they win 17 to 21%.
- **Below first place, leaning further than you believe can pay.** You are paid for moving the average of those above you. With three owners whose chances are exactly right for what they know, the second goes from 28% to 31% of the pay by stretching every answer 1.2 times as far from the company's estimate, and the third from 10% to 13%. The first gains nothing. Stretching 1.6 times gains nobody anything.
- **The best miner takes most of the pay,** nearly all of it when the others are timid, as in the table above.
- **One person can probably still make a small Northern Powergrid fault count by ringing three times.** The feed adds up repeat calls: we saw 4 calls about a cut with 2 customers. Counting only confirmed customers would close this, but would drop 21 of the 46 settled cuts we recorded there in our first 40 hours with 3 or more customers listed. Today's rule drops 5.
- **These owners are made up** and the cuts come from nine days. We tested the pay code, not a chain.

So this rule isn't safe to pay real money with yet.

### When is a cut over?

UK Power Networks publishes a restoration time. Northern Powergrid changes a status. In both cases we wait one hour in case the cut reopens. Once the power has been back for a full hour, that end stands: if it goes off again later, that is a new outage. National Grid never says a cut has ended, so its cuts are recorded but never asked about. If a cut leaves the feed while still off, or it ended while our recorder was down, the answer is "can't tell" and it counts for nobody. A cut that was off both before and after a gap was still off. The full rules are at the top of [timeline.py](ohmward/timeline.py).

## Results so far

### The first test on unseen cuts

From 26 December a second recorder ran in London, and nobody looked at how its cuts ended. What would count as a pass was written down first, at the top of [exam.py](ohmward/exam.py), and the model was frozen. We opened it once, on 1 January, with 403 settled cuts. Counting those we could ask about in time, settled or not, 174 had lasted over three hours and 114 over six.

| | Company's estimate | Reference | Our model | |
|---|---|---|---|---|
| When it ends, minutes off | **140.4** | 145.2 | 142.7 | **Not passed** |
| Lasts beyond 3 hours, squared error of the chance | 0.2132 | 0.2138 | **0.2125** | **Passed**, |
| Lasts beyond 6 hours, squared error of the chance | 0.2116 | 0.2192 | **0.2041** | both together |

*Lower is better. By the written rule, passing either question passes the test. The recording is now public, so you can work it out again (about half a minute):* `python3 -m ohmward.exam open --recording data/exam`

- **When it ends: we lost.** The company's own estimate was 2.3 minutes closer than our model, and closer than our reference too.
- **Will it be a long one: we won, by a little.** At six hours the model was ahead of both in practically every one of 4,000 random redraws of the cuts. At three hours the lead is thin: it was ahead of the company in only 65% of them.

So we changed the question miners are paid for, from "when will it end?" to "will it last?", and made the company's own estimate the thing to beat.

### The new example miner

It reads what the company says caused the cut. When the power was switched off for safety, or is being routed round the fault, it is usually back sooner than the estimate suggests. On recorded cuts left out while it learned, squared error of the chance, lower is better (`python3 -m ohmward.early`, at the end):

| Will it last beyond | Company's estimate | New miner |
|---|---|---|
| 3 hours | 0.217 | 0.210 |
| 4 hours | 0.211 | 0.199 |
| 6 hours | 0.194 | 0.183 |

Under the pay rule its lead is 3.6 times what chance gives, cut by cut, and about the 2.5 needed day by day (`python3 -m ohmward.longcut`). **This flatters it:** we chose what it reads by looking at these same cuts.

### The next test, written down first

So it gets a new test, on cuts that start from 2 January. The pass rule is at the top of [exam2.py](ohmward/exam2.py), and the miner, the score and the company's table are frozen: if any of them changes, the test won't open. It is opened once, at 800 cuts or after 14 January. Judged from past cuts we'd expect it to pass, but that estimate is as flattering as the figures above.

### Nobody has been paid on testnet yet

| Rounds | Question | Result |
|---|---|---|
| 2, on a local chain, 25 December ([data/rounds](data/rounds)) | When will it end? | Under our first pay rule the example miner and its copy split the pay. All their gain came from five cuts that lasted over eight hours |
| 64, on testnet, 28 December to midnight on 31 December UTC ([data/testnet](data/testnet)) | When will it end? | 46 closed while we were recording. The example miner's lead was 1.9 times what chance gives, where 3 is needed, so it earned nothing |
| Since 1 January, 19:30 UTC, on testnet | Will it last? | Running now. Nobody can be paid in the first seven days |

**Those 64 rounds pay nobody, whatever they scored.** The first test showed that what they were measured against was weaker than the company's own free estimate. They don't count towards the new rule's seven days either.

Later rounds of the older question stay sealed for now, because they ask about cuts the next test is on. The older question, its two pay rules and their attacks are still in the code: see [AGENTS.md](AGENTS.md).

## Mine with one command

```
git clone https://github.com/Abdul-Jimoh/ohmward && cd ohmward
scripts/mine.sh                        # our example miner, under your name
scripts/mine.sh --model my_model.py    # your own forecasts
```

No server and no open port. The first time it makes a wallet, and asks before spending any test TAO, which has no value. Your model is one Python function: it is given a cut from the list and returns a chance for each line. How to write it is at the top of [mine.py](ohmward/mine.py). Until the new rounds start on testnet, it waits for the first one.

## Check any round yourself

Install once with `python3 -m venv .venv && .venv/bin/pip install -e .`, then:

```
.venv/bin/python -m ohmward.check 20261230T090004Z   # one of the 64 on testnet
.venv/bin/python -m ohmward.check                    # the newest closed round of the new kind, once they start
.venv/bin/python -m ohmward.check all                # every round, and the scoreboard
```

It reads each answer's fingerprint back from the chain and checks that it came before the lock, opens the seals itself, compares the list with the recording, reads how each cut ended, and adds up the scores. The recording is the validator's own unless you give yours with `--recording`.

For the two rounds of 25 December the chain ran on our own machine and is gone, so their fingerprints can't be looked up. To score older rounds all together:

```
python3 -m ohmward.validator score --recording data/sample
python3 -m ohmward.validator score --rounds data/testnet/rounds --recording data/testnet/recording
```

## Run the whole subnet

Needs Docker with 3 GB of memory, and Python 3.10 to 3.14.

```
scripts/local.sh up        # a local chain, a subnet, the recorder, a validator that runs by itself, three miners
scripts/local.sh second    # a second validator, which checks the first one's rounds
scripts/local.sh log       # watch. The first round opens within three minutes
scripts/local.sh down
```

On a server: [scripts/server.sh](scripts/server.sh). Tests: `.venv/bin/pip install -e '.[dev]' && .venv/bin/python -m pytest -q`. The local chain's memory keeps growing: with 3 GB ours was killed after 34 minutes. If it stops at once with "Cannot allocate memory", run `sysctl -w vm.overcommit_memory=1` inside Docker's virtual machine.

## What works and what doesn't

**Works:** recording three networks and following each cut to a settled end. On a local chain: rounds every hour and for each new cut, three miners with no open port, a second validator that checks the first, weights set. On testnet: a validator on a small server that seals a round every hour and for each new cut, with our three example miners beside it, every fingerprint on chain, and weights sent, which pay nobody so far. A second validator on its own server has followed the first since 1 January, 19:59 UTC: it keeps its own recording, checks every answer on chain itself, and sends its own weights.

**Not yet:**
- On testnet all three miners and both validators are ours. The miners and the first validator share one server. Nobody else has mined or validated yet.
- No miner has been paid on testnet. Under the new rule that takes at least seven days of rounds.
- No page or app. Everything is in the terminal.
- No model that beats the company's estimate on when the power comes back. On whether a cut lasts ours is a little ahead, and the next test will show whether that holds.
- We haven't interviewed a shop, or anyone else who would buy this.
- Twenty names with no model can still win pay while there is no good miner, and three calls from one person may make a small fault count. Both are measured [above](#what-can-still-be-cheated).
- Some cuts go off again after more than an hour: eleven of the 237 we saw restored in our first 40 hours, some more than once. We count the first end and treat the rest as a new outage. To the shop it may feel like one long cut.

## Data, credits and reuse

- UK Power Networks, [live faults](https://ukpowernetworks.opendatasoft.com/explore/dataset/ukpn-live-faults/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We removed map markers and unchanged rows.
- Supported by Northern Powergrid Open Data, [live power cuts](https://northernpowergrid.opendatasoft.com/explore/dataset/live-power-cuts-data/), [Northern Powergrid Open Data Licence](https://northernpowergrid.opendatasoft.com/p/opendatalicence/). Unchanged rows removed.
- National Grid Electricity Distribution, [live power cuts](https://connecteddata.nationalgrid.co.uk/). Recorded, not redistributed.

All code here was written for this hackathon. It uses the [Bittensor SDK](https://github.com/RaoFoundation/subtensor), FastAPI and httpx. [MIT licence](LICENSE). A map of the code for reviewers is in [AGENTS.md](AGENTS.md).
