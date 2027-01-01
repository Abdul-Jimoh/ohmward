# Ohmward

One Thursday in July 2026 the power went off at a small café in Sheffield, at half past ten in the morning. The owner says he was told it was an easy fix, done by 10pm. It came back at about nine that night. By then the fridges had been off for ten and a half hours, and he threw away almost 40 kg of meat and cheese, worth nearly £3,000 by his own count ([BBC](https://www.aol.com/articles/cafe-loses-thousands-street-power-134905000.html), [YorkshireLive](https://www.examinerlive.co.uk/whats-on/whats-on-news/fuming-cafe-owner-loses-thousands-34394414)).

A closed fridge keeps food safe for [about four hours](https://www.food.gov.uk/safety-hygiene/food-safety-in-a-power-cut-advice-for-consumers). So anyone who sells fresh food has one question when the lights go out: **is this going to be a long one?** If it is, the stock has to move now.

**Ohmward is being built to answer that.** It is a Bittensor subnet: miners compete to forecast real power cuts while they are still going on, their answers are sealed before anyone can know, and the power companies' own records decide who was right.

On 403 cuts nobody had looked at, our model told the long cuts from the short ones better than the power company's estimate did. It was **not** better at saying when the power would come back. [Both results are below](#the-test-on-unseen-cuts).

*Built for the 2026 Bittensor Global Hackathon, Track 1. It is live on Bittensor's test network as subnet **808**, where it has sealed rounds since 28 December. No miner has earned pay under today's rule yet: [here is why](#what-can-still-be-cheated).*

![A round being sealed: 21 real power cuts, three miners](docs/round.png)

## Try it in one minute

You need Python 3.10 or newer. Nothing to install, no wallet, no sign-up.

```
python3 -m ohmward.replay     # real power cuts, replayed: example miners, cheats, and the company's own estimate
python3 -m ohmward.measure    # how far off the power companies' own estimates were
python3 -m ohmward.exam practice    # our model against the company's estimate, on the recording it was chosen on
```

Then check a round that was sealed live, from the encrypted answers up: [Check our live rounds](#check-our-live-rounds).

## The problem

A shop, café or cold store loses power. If the owner waits and the cut runs long, the stock is lost. If they pay for a generator or a cold van and the lights come back first, the money is wasted. They have to choose early, and the company's estimate is all they have.

Long cuts are common: of the 369 cuts in our test on unseen cuts that we could ask about in time, 137 lasted more than four hours.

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
2. **Ask.** The validator publishes every cut that is off now, with a *reference forecast* beside each. It looks at past cuts that had already lasted as long as this one, and moves the company's estimate by how far off it usually was from there. With no estimate to go on, it uses how much longer those cuts usually ran.
3. **Seal.** Each miner has 90 seconds to answer for the whole list. Answers are encrypted until a set time against [drand](https://drand.love), a public clock nobody controls, and each one's fingerprint goes on chain. Until then nobody else can read them, not even the validator.
4. **Settle.** Forecasts look eight hours ahead. The round closes 75 minutes after that, once restored cuts have had time to reopen, and the companies' records say when each cut ended.
5. **Pay.** *Each day, miners are ranked by how much closer they came than the reference. Each is paid for the minutes they take off the average answer of those ranked above them, and miners who give the same answers share one payment. Nobody is paid until their lead over the reference is clearly bigger than luck.* The first in the ranking is measured against the reference itself. "Clearly bigger" means two things: three times what chance would typically give, counting cut by cut, and two and a half times counting day by day. That takes at least nine different cuts and seven days.

### What stops cheating

| Trick | What happens |
|---|---|
| Repeat the reference | Earns nothing |
| Answer only the easy cuts | Each blank costs 60 minutes, so it is worse than repeating the reference |
| Copy another miner | Their answer is sealed until the round has locked, and a sealed answer names its miner and round |
| Run the same model under many names | A name is paid only for what it adds to those ranked above it, so near-copies earn almost nothing. **Not solved** for names that differ more: see [What can still be cheated](#what-can-still-be-cheated) |
| Let the names take turns, so that some meet only good rounds | Once a miner has been asked, a round it misses counts as repeating the reference. In our simulation this earns nothing, in a storm too. New names that join one after another, with only the lucky ones kept, gain a little: see [What can still be cheated](#what-can-still-be-cheated) |
| Enter many random guesses and hope | A lucky day isn't enough: the lead has to be clearly bigger than chance over many cuts and at least seven days. In our simulation 20 names of random guesses earn nothing, even if the losing ones are replaced every day. **Not solved** while miners are weak: a small fixed correction to the reference can win, under one name or many: see [What can still be cheated](#what-can-still-be-cheated) |
| Always say "soon" or "late" | A round pays only once it closes, so long cuts can't be left out. Said about every cut, under one name, both lose to the reference on the 40-hour recording, by far in our eight-hour rounds. In four-hour rounds "late" loses by only 7 minutes there and is 1.6 minutes ahead on the first 15 hours alone, which is one reason we use eight |
| Phone in a fake fault | Cuts with fewer than 3 customers don't count. Northern Powergrid also lists customers it only predicts are off, dozens from a single call, so there a cut needs 3 confirmed customers or 3 calls too. **Not solved:** repeat calls add up (we saw 4 calls about a cut with 2 customers), so one person could ring three times: see [What can still be cheated](#what-can-still-be-cheated). UK Power Networks doesn't say whether its counts are confirmed |
| Edit an answer after the lock | It no longer matches its fingerprint on chain |

### What can still be cheated

We put made-up miners through the real pay code: three owners, one better than the next, and one of them entering under many names. In other runs an owner with no model at all plays against our real example miner. Each run is two weeks of hourly rounds, made by drawing again from the real cuts of our 40-hour recording. "Stormy" means we made each day's cuts behave alike. That owner's share of the pay:

| | Old rule | New rule |
|---|---|---|
| Best owner, 1 name | 41% | 83% |
| Best owner, 20 names, each answer moved 45 minutes either way | 74% | **91%** |
| Second owner, 1 name | 33% | 19% |
| Second owner, 20 names, each answer moved 45 minutes either way | 65% | **39%** |
| Second owner, 20 names, taking turns | 91% | 0% |
| Weakest owner, 1 name | 27% | 2% |
| Weakest owner, 20 names, taking turns | 87% | 0% |
| No model, 20 names of random guesses, all new every day | 96% | 0% |
| No model, 20 names, each with its own fixed shift of the reference | 29% | **17%** |
| The same over four weeks instead of two | 12% | **30%** |
| No model, 1 name: the reference plus 10 minutes when it is under 150 minutes away | 30% | **76%** |
| The same over four weeks instead of two | 17% | **44%** |
| Stormy: second owner, 1 name | 33% | 9% |
| Stormy: second owner, 20 names, each answer moved 45 minutes either way | 57% | **25%** |
| Stormy: second owner, 20 new names a day, joining one after another | 93% | 0% |
| Stormy: the same, but only the names that are behind are replaced each day | 40% | 14% |
| Stormy: no model, 20 new names a day, each with its own fixed shift | 99% | 0% |
| Stormy: the same, but only the names that are behind are replaced each day | 87% | **8%** |
| The same, when each storm lasts three days | 59% | **21%** |

*`python3 -m ohmward.attack`, 24 runs. The new column is good to about 5 points, except the rows with no model that aren't 0%, which are good to 11 to 19 points.*

- **A good model still gains from extra names whose answers differ.** The average of several slightly different answers from a good model is a bit better than any one of them, and each name is paid for its part.
- **While miners are weak, a trivial correction can take most of the pay.** The luck test asks how steady a lead is, not how big. One name that says "the reference, plus 10 minutes" for cuts expected back soon is only a little ahead, but steadily, so it passes in every simulated run. Our example miner's bigger, bumpier lead passes in about a quarter of the two-week runs and just over half of the four-week ones, which is why the constant's share falls with time. We picked those 10 minutes by trying them on the same cuts the simulation is made of, which flatters it: on the real 40 hours it doesn't pass even cut by cut (1.3, where 3 is needed). But anyone could search the public recording the same way. Against made-up miners with real skill it wins about nothing.
- **An owner with no model can also win by luck.** Each name moves the reference by its own fixed amount, say 60 minutes later. Most fortnights none of them passes; in some, one is ahead day after day and takes the lot. The longer it runs, the more chances it gets: 17% over two weeks, 30% over four. Against made-up miners with real skill this too wins about nothing. Requiring the lead to hold over days is what stopped one stormy day from being enough: before that, 20 new names a day took 56%. A storm that lasts three days still counts as three separate days, and there it takes 21%.
- **New names can pick their moment.** A name isn't marked down for rounds before it was first asked, or no newcomer could ever catch up. So an owner can keep adding names and keep the ones that happened to join at a good time. That gains a little in a storm (9% to 14%).
- **Even with one name each, the best miner takes most of the pay.** Second place earns mostly by being the best on some days.
- **These miners are made up,** and the 40 hours were calm. We tested the pay code, not a chain.

So this rule isn't safe to pay real money with yet.

**The price is a longer wait, and today it means nobody would be paid.** Nobody can be paid before their seventh day. With a round every hour, a made-up newcomer that removes 35% of the reference's miss usually passes on day 7, one that removes 15% on day 8, and one that removes 10% on day 16. Once a miner passes, its earlier rounds count too. Our own example miner is so little ahead that about half the time it would need more than four weeks. Until somebody passes, the subnet pays nobody.

**One person can probably still make a small Northern Powergrid fault count by ringing three times.** Three calls count in place of three confirmed customers, and the feed adds up repeat calls: we saw 4 calls about a cut with 2 customers. Counting confirmed customers only would close this, but it would drop 21 of the 46 settled cuts we recorded there with 3 or more customers listed. Today's rule drops 5.

### When is a cut over?

UK Power Networks publishes a restoration time. Northern Powergrid changes a status. In both cases we wait one hour in case the cut reopens. Once the power has been back for a full hour, that end stands: if it goes off again later, that is a new outage. National Grid never says a cut has ended, so its cuts are recorded but never asked about. If a cut leaves the feed while still off, or it ended while our recorder was down, the answer is "can't tell" and it counts for nobody. A cut that was off both before and after a gap was still off. The full rules are at the top of [timeline.py](ohmward/timeline.py).

## Results so far

### Two live rounds

We sealed two rounds on cuts that were off at the time, then waited more than nine hours for each to close. 41 cuts were listed. 20 count: 15 ended within eight hours and 5 were still off. The other 21 were too small, had already ended, or could not be settled.

| Miner | Round 1 (9 cuts) | Round 2 (11 cuts) | Both | Share of pay |
|---|---|---|---|---|
| Example miner | -32.8 | 85.2 | 32.1 | 50% |
| A copy of the example miner | -33.1 | 85.4 | 32.1 | 50% |
| The reference | 0.0 | 0.0 | 0.0 | 0% |

*Average minutes closer than the reference, per cut. These rounds used our first reference, first example miner and first pay rule, all since replaced. They are always scored by the rules they were published under.*

The example miner lost the first round and won the second. The copy had to split one payment with it, as intended, and the local chain revealed those weights.

**This doesn't show the example miner is good.**
- All of its gain came from the five cuts that lasted beyond eight hours. On the other 15 it did worse than the reference.
- 15 of the 20 came with a company estimate. On those, the company's estimate was off by 153 minutes on average, the reference by 153, and the example miner by 154. It added nothing.
- Our recorder lost its internet for 24 minutes just as round 1 needed a reading, which threw out three cuts. Two of them were still off before and after the gap. Counting those two would turn round 1 from -32.8 to +20.9. We kept the published rule for these two rounds and changed it for new ones.

### The first reference was too weak, so we replaced it

Repeating the power company's public estimate used to earn pay. The reason: we learned the "usual error" from cuts that had ended, then used it on cuts still running, and those tend to run longer. The new reference compares a cut only with past cuts that had lasted as long, and counts the ones still running. If the company's estimate has already passed, it looks at past cuts whose estimate had passed too.

The pay rule replayed over the 40-hour recording, 25 overlapping rounds, 68 different cuts that count:

| Miner | Minutes closer than the reference | Lead, against what chance gives (3 needed) | The same, day by day (2.5 needed) |
|---|---|---|---|
| A copy of the example miner | 2.9 | 0.6 | 0.7 |
| Example miner | 2.8 | 0.6 | 0.7 |
| The reference | 0.0 | 0.0 | 0.0 |
| The company's estimate, unchanged | -3.5 | -0.4 | -1.4 |
| Only the easy cuts | -36.6 | -4.3 | -1.2 |
| Always "late" | -86.7 | -3.8 | -1.1 |
| Always "soon" | -112.9 | -2.2 | -1.3 |

**Nobody is paid here.** Nobody could be: the recording covers three calendar days and seven are needed. But the example miner's lead is also no bigger than luck could give, cut by cut.

**Repeating the company's estimate loses in this table, but not on the unseen cuts.** There it was 4.8 minutes closer than this reference ([the test](#the-test-on-unseen-cuts)). Over every cut we have looked at since, repeating it in the rounds of today's rule would have been 1.9 minutes ahead: 0.6 times what chance gives, where 3 is needed, so it would still have earned nothing. But the reference is meant to be at least as good as what the company says for free, and it isn't. It was chosen on the recording in this table, which flatters it. We are replacing it.

Both the reference and the meaning of "ended" changed on 27 December, when we decided that an end stands once the power has been back for an hour. That moved 33 of the answers above, in 9 cuts, so the forecasts had to learn the new meaning too.

### The test on unseen cuts

From 26 December a second recorder ran in London, and nobody looked at how its cuts ended. What would count as a pass was written down first, at the top of [exam.py](ohmward/exam.py), and the model was frozen. We opened it once, on 1 January, with 403 settled cuts. 174 had lasted over three hours and 114 over six.

| | Company's estimate | Reference | Our model | |
|---|---|---|---|---|
| When it ends, minutes off | **140.4** | 145.2 | 142.7 | **Not passed** |
| Lasts beyond 3 hours, squared error of the chance | 0.2132 | 0.2138 | **0.2125** | **Passed**, |
| Lasts beyond 6 hours, squared error of the chance | 0.2116 | 0.2192 | **0.2041** | both together |

*Lower is better. By the written rule, passing either question passes the test. The recording is now public, so you can work it out again (about half a minute):* `python3 -m ohmward.exam open --recording data/exam`

- **When it ends: we lost.** The company's own estimate was 2.3 minutes closer than our model, and closer than our reference too.
- **Will it be a long one: we won, by a little.** At six hours the model was ahead of both in practically every one of 4,000 random redraws of the cuts. At three hours the lead is thin: it was ahead of the company in only 65% of them.

So the question our miners are paid for is changing, from "when will it end?" to "will it last?". A new test, on cuts that start from 2 January, will be written down before it is opened in the same way. These 403 cuts have been seen, so they can't test anything we change.

The same sums on the recording the model was chosen on, before any of this (`python3 -m ohmward.exam practice`), on parts it hadn't learned from:

| | Company's estimate | Reference | Our model |
|---|---|---|---|
| When it ends, minutes off | 138.7 | 132.8 | 133.5 |
| Lasts beyond 3 hours, squared error of the chance | 0.236 | 0.232 | 0.229 |
| Lasts beyond 6 hours, squared error of the chance | 0.174 | 0.185 | 0.171 |

We also tried the weather: forecast wind, gusts and rain near each cut, using only forecasts already issued when we asked. It didn't help, and wind made the end time worse. The 40 hours were calm, with no lightning near any cut, so this says nothing about storms. The weather data isn't in this repo; it was the German weather service's ICON-D2 forecast, from [Open-Meteo.com](https://open-meteo.com/).

## Check our live rounds

Every round in [data/rounds](data/rounds) holds the list the miners were sent, their encrypted answers, and the opened ones. The recording they are judged by is in [data/sample](data/sample).

```
python3 -m ohmward.validator score --recording data/sample
```

To open the seals yourself instead of trusting ours, install the project (below), delete the `answers.json` files and run it again.

What this does and doesn't prove: the encryption shows nobody could read an answer early. That it was made *before* the outcome rests on the fingerprint's place on the chain, and for these two rounds that chain ran on our own machine.

### The first 64 rounds on testnet

Since 28 December rounds are sealed on testnet, subnet 808, where the fingerprints are on a chain we don't run. We kept them closed while the test on unseen cuts was running, because they ask about the same cuts. The 64 sealed up to midnight on 31 December are now open, in [data/testnet](data/testnet), with our laptop's recording of those days:

```
python3 -m ohmward.validator score --rounds data/testnet/rounds --recording data/testnet/recording
```

46 of them closed while we were recording. Over those, the example miner was 3.8 minutes closer than the reference on average. That is 1.9 times what chance gives, where 3 is needed, so it earned nothing. The other 18 pay nothing because the laptop wasn't recording when they closed.

**These rounds won't pay anybody, whatever they score.** Their reference turned out to be weaker than the company's own estimate, so beating it proves little. They don't count towards the next pay rule's seven days either. Rounds about cuts that started on 2 January or later stay sealed, because those cuts are the next test.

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

**Works:** recording three networks, following each cut to a settled end, sealed rounds with signed requests, scoring two live rounds, weights set and revealed on a local chain, replay. On testnet: a subnet with three miners and a validator, and sealed rounds with their fingerprints on chain.

**Not yet:**
- On testnet, rounds are sealed and the first 64 have been scored, but no weights have been set there yet. All three miners and the only validator are ours and run on one laptop.
- No miner has passed the luck test, so nobody has earned pay under the new rule.
- No page or app. Everything is in the terminal.
- No model that beats the company's estimate on when the power comes back. On long cuts ours is a little ahead, over six days and 403 cuts.
- The reference is weaker than the company's own estimate on the unseen cuts, so it has to be replaced before anyone is paid.
- Miners are asked when a cut will end. The question our model passed the test on, whether a cut lasts, isn't in the rounds yet.
- Many names can still win pay, by differing from each other or, while miners are weak, by luck. A single name with a trivial correction to the reference can too, and three calls from one person may still make a small fault count. All of this is measured [above](#what-can-still-be-cheated).
- Some cuts go off again after more than an hour: eleven of the 237 we saw restored in the 40 hours, some more than once. We count the first end and treat the rest as a new outage. To the shop it may feel like one long cut.

## Data, credits and reuse

- UK Power Networks, [live faults](https://ukpowernetworks.opendatasoft.com/explore/dataset/ukpn-live-faults/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We removed map markers and unchanged rows.
- Supported by Northern Powergrid Open Data, [live power cuts](https://northernpowergrid.opendatasoft.com/explore/dataset/live-power-cuts-data/), [Northern Powergrid Open Data Licence](https://northernpowergrid.opendatasoft.com/p/opendatalicence/). Unchanged rows removed.
- National Grid Electricity Distribution, [live power cuts](https://connecteddata.nationalgrid.co.uk/). Recorded, not redistributed.

All code here was written for this hackathon. It uses the [Bittensor SDK](https://github.com/RaoFoundation/subtensor), FastAPI and httpx. [MIT licence](LICENSE). A map of the code for reviewers is in [AGENTS.md](AGENTS.md).
