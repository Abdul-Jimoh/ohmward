# Ohmward against each judging criterion

What we have, what shows it, and what is missing. The order and weights are the hackathon's own, for Track 1. New here? Start with the [README](README.md).

## Market relevance and commercial potential (15%)

**The commodity:** an early, honest chance that a power cut will last beyond 3, 4 or 6 hours. 4 hours is about how long [a closed fridge keeps food safe](https://www.food.gov.uk/safety-hygiene/food-safety-in-a-power-cut-advice-for-consumers).

| Point | Where |
|---|---|
| The need: a Sheffield café lost nearly £3,000 of food in a cut of ten and a half hours | [README, first paragraph](README.md) |
| Long cuts are common: of 367 cuts we could ask about in time, 174 lasted more than three hours | `python3 -m ohmward.exam open --recording data/exam` |
| What people have today is the company's estimate, and it typically misses by 87 minutes | `python3 -m ohmward.measure` |
| How much better we are so far: a little, and only on whether a cut lasts | [The first test on unseen cuts](README.md#the-first-test-on-unseen-cuts) |
| How early our answer is useful: for the four-hour question, from about two hours in | [When is it too early to say?](README.md#when-is-it-too-early-to-say) |

**Missing:** we haven't interviewed a buyer, and we have no figure for the size of the market.

## Incentive mechanism design (30%)

**In one sentence:** miners are paid for how much better they do than the company's own free estimate, each for what it adds to those ranked above it, and nobody is paid until their lead is clearly bigger than luck.

| Point | Where |
|---|---|
| Nobody knows the answer when miners reply, and the power company, not us, writes it down | [How it works](README.md#how-it-works) |
| Repeating the free estimate earns exactly nothing | [lasting.py](ohmward/lasting.py), `tests/test_lasting.py`, `tests/test_pay.py` |
| A false "back soon" costs more than a false "it will last" (5 to 3), and the honest chance still gets the best score | [lasting.py](ohmward/lasting.py), `tests/test_lasting.py` |
| Answers can't be read before the round locks, copied, or changed after | [serve.py](ohmward/serve.py), `tests/test_serve.py` |
| The pay rule | [pay.py](ohmward/pay.py), `tests/test_pay.py` |
| One owner with 20 names, through the real pay code, in ordinary and stormy weeks | `python3 -m ohmward.attack3 quick` (a minute) |
| A rule we tried and turned down because cheats earned more under it | [What can still be cheated](README.md#what-can-still-be-cheated) |

**Missing:** while there is no good miner, 20 names with no model can win up to a quarter of the pay. Miners below first place can gain by leaning further than they believe. Three phone calls from one person can probably make a small fault count.

## Suitability for Bittensor (10%)

| Point | Where |
|---|---|
| New cases all day, answers that don't exist yet, and a free outside record of who was right | [Why a subnet](README.md#why-a-subnet) |
| Better models are possible: researchers cut US utilities' own error by a median of 36.9% in storms | [the paper](https://arxiv.org/abs/2505.00225) |
| Anyone can compete with one command, no server and no open port | [scripts/mine.sh](scripts/mine.sh), [mine.py](ohmward/mine.py) |
| Fingerprints, registration, weights and the validator's address are all on chain | [chain.py](ohmward/chain.py), [serve.py](ohmward/serve.py) |

**Missing:** every miner so far is ours.

## Technical execution (25%)

| Point | Where |
|---|---|
| Testnet subnet **808**, with rounds sealed since 28 December | [data/testnet](data/testnet) |
| Recheck a testnet round, from the chain and the encrypted answers up | `python -m ohmward.check 20261230T090004Z` ([how to install](README.md#check-any-round-yourself)) |
| The whole subnet on your machine: a validator that runs by itself, a second one that checks it, three miners | [scripts/local.sh](scripts/local.sh) |
| A test on unseen data, its pass rule written first, both results published | `python3 -m ohmward.exam open --recording data/exam` |
| The next test, already written down and frozen | [exam2.py](ohmward/exam2.py) |
| Over 400 tests, and each README claim matched to what shows it | [AGENTS.md](AGENTS.md), [tests](tests) |

**Missing:** the testnet rounds so far ask the older question, when a cut will end. The question described here has run on a local chain and is not on testnet yet. No weights have been set on testnet.

## Scalability and economic sustainability (10%)

| Point | Where |
|---|---|
| The data is free and public, and a validator is light: the recorder and the validator are meant to run on a small server with 1 GB of memory | [scripts/server.sh](scripts/server.sh) |
| A second country or company means one more feed and one more reader. Three UK networks are read today, two of them asked about | [record.py](recorder/record.py), [timeline.py](ohmward/timeline.py) |
| Miners need no hardware to start, and a good newcomer's earlier rounds are paid once it is proven | [pay.py](ohmward/pay.py) |

**Missing:** no income yet, so today it would rest on emissions alone. Only one network's terms, UK Power Networks' (CC BY 4.0), are clear to us for commercial use. The other two have to be confirmed first.

## Go-to-market strategy (10%)

This part is a plan. None of it has happened.

1. **Who:** people who must choose early between waiting and paying to move or power something. Shops and cafés with fridges, cold stores, generator-hire firms, phone networks. Which buys first is still open.
2. **What they would buy:** an alert for their own address. "There is a cut. It will probably last beyond four hours", or "too early to say". For larger firms, the same by API for many sites.
3. **How we would charge:** a monthly fee for each site. We haven't tested a price.
4. **How to reach the first ten:** start with businesses on the two networks we already ask about, and with generator-hire firms, whose customers ask this question.
5. **Before mainnet:** a miner that passes on new cuts, validators run by other people, the two open tricks above closed, and data terms confirmed for commercial use.

**Missing:** interviews, a price, a first customer.
