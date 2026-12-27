# Map of this repo

Ohmward is a Bittensor subnet. Miners forecast when power cuts that are off now will end; the power companies' own feeds settle who was right.

## Where things are

| Path | What it is |
|---|---|
| `recorder/record.py` | Polls three UK power-cut feeds every 3 minutes, writes one line per change to `data/raw/` |
| `ohmward/timeline.py` | Raw lines to one timeline per cut. The rules for "ended" and "can't tell" are in its docstring |
| `ohmward/forecast.py` | The published reference forecast, and the chances given to the reference and the company in the exam |
| `ohmward/model.py` | The example miner's model: when a cut ends, and whether it lasts beyond 3 and 6 hours |
| `ohmward/exam.py` | The test on unseen cuts. The pass rule is in its docstring and in `verdict()` |
| `ohmward/scoring.py` | The pay rule. A pure function of rounds, answers and recording |
| `ohmward/rounds.py` | Round files, sealing and opening answers (timelock encryption, public drand beacon) |
| `ohmward/miner.py` | FastAPI miner: signed requests in, sealed answers out, fingerprint on chain |
| `ohmward/validator.py` | `open` a round, `score` rounds, set weights |
| `ohmward/chain.py`, `ohmward/localnet.py` | Chain calls; sets up a subnet on a local chain |
| `ohmward/attack.py` | One owner under many names, simulated through the real pay code |
| `ohmward/replay.py`, `ohmward/measure.py` | Replay recorded cuts through the pay rule; measure the networks' own estimates |
| `data/sample/` | The first 15 hours of the recording, which the two live rounds are scored on. Made by `scripts/bundle.py` |
| `data/practice/` | The recording to 26 December, 13:24 UTC. The reference and the model were chosen on it |
| `data/rounds/` | Rounds that were sealed live. `sealed.json` can be decrypted by anyone |

## Commands

Python 3.10 to 3.14. The first six need nothing installed: they use only the standard library.

```
python3 -m ohmward.replay        # past rounds on recorded cuts: example miners, cheats, the company's estimate
python3 -m ohmward.measure       # how far off the networks' own estimates are
python3 -m ohmward.exam practice # the model against the company's estimate and the reference, on held-out parts of data/practice
python3 -m ohmward.attack        # one owner, many names: share of pay under the old and new rule (a minute or two)
python3 -m ohmward.exam odds      # how likely the exam is to come out each way, if the model is as good as on data/practice
python3 -m ohmward.validator score --recording data/sample

python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest -q    # no network needed
scripts/local.sh up              # local chain (Docker), subnet, three miners
scripts/local.sh round           # needs recorder/record.py running
scripts/local.sh score
scripts/local.sh pause           # stop the chain but keep its blocks; "up" carries on
scripts/local.sh down
```

## README claims and what shows them

| Claim | Check |
|---|---|
| Repeating the reference earns nothing | `tests/test_scoring.py::test_matching_the_reference_earns_nothing` |
| Skipping cuts is worse than repeating the reference | `::test_skipping_a_cut_costs_more_than_copying_the_reference` |
| A miner is paid for what it adds to those ranked above it that day, in new rounds only | `tests/test_ranking.py::test_second_place_is_paid_for_what_it_takes_off_the_average_above_it`, `::test_each_day_is_ranked_by_itself`, `::test_published_rounds_keep_paying_each_miner_for_its_own_minutes` |
| A better newcomer is paid from its first round | `::test_a_better_newcomer_is_paid_from_its_first_round` |
| A guess that is only sometimes lucky isn't paid for its lucky day | `::test_a_guess_that_is_only_sometimes_lucky_isnt_paid_for_its_lucky_day` |
| 5 and 20 names nudged or 3 minutes apart win a weak owner little; random guesses win nothing against skilled miners | `::test_a_weak_owner_wins_little_with_many_names`, `::test_random_guesses_under_many_names_win_nothing` |
| Many names still pay: nudged, taking turns, or no model against weak miners (known holes) | `::test_what_is_left_the_best_owner_still_gains_from_extra_names`, `::test_what_is_left_names_that_take_turns_still_gain`, `::test_what_is_left_no_model_wins_by_luck_against_weak_miners`, `python3 -m ohmward.attack` |
| Same answers share one payment, compared as they are scored | `tests/test_scoring.py::test_identical_miners_share_one_payment`, `::test_answers_that_score_the_same_share_even_if_they_look_different` |
| Nothing is paid until a round closes | `::test_nothing_is_paid_until_the_round_closes` |
| It doesn't matter when a validator does the sums, and two agree | `::test_the_sums_dont_depend_on_when_they_are_done`, `::test_two_validators_with_one_recording_agree` |
| Tiny cuts, and cuts already over at the lock, don't count | `::test_tiny_cuts_and_cuts_that_ended_before_the_lock_dont_count` |
| One phone call can't make a cut count at Northern Powergrid, in new rounds only | `::test_one_phone_call_cant_make_a_cut_count`, `::test_the_published_rounds_still_count_predicted_customers` |
| An end stands once the power was back for an hour, in new rounds and the exam only | `tests/test_scoring.py::test_going_off_again_doesnt_erase_an_end_that_stood_for_an_hour`, `::test_the_published_rounds_still_let_a_reopened_cut_erase_its_end`, `tests/test_exam.py::test_a_cut_that_was_back_for_an_hour_ended_even_if_it_goes_off_again_before_the_question_closes` |
| A recording gap is never read as a restoration | `tests/test_timeline.py`, the three `gap` tests |
| A cut off on both sides of a gap was still off, in new rounds only | `tests/test_scoring.py::test_a_cut_off_on_both_sides_of_a_gap_was_still_off`, `::test_the_published_rounds_keep_the_rule_they_were_published_under` |
| Repeating the company's estimate loses on the practice recording in three of four settings, and is 0.9 minutes ahead in the fourth | `tests/test_forecast.py::test_on_the_practice_recording_the_company_estimate_is_level_with_the_reference_at_best` |
| The model is no better than the reference on the end time, and slightly better on long cuts | `python3 -m ohmward.exam practice` |
| The pass rule, and that luck or guessing short doesn't pass | `tests/test_exam.py` |
| The exam won't open early, or with a changed model | `tests/test_exam.py::test_too_few_cuts_opens_nothing`, `::test_a_changed_model_cant_sit_the_exam`, `::test_the_model_is_the_one_that_was_frozen` |
| Late, altered, mistimed or junk answers are refused, and none of them can end the round | `tests/test_exchange.py` |
| Nobody can open an answer early | `tests/test_exchange.py::test_a_sealed_answer_is_accepted_and_nobody_can_open_it_early` |
| The live rounds' scores | `python3 -m ohmward.validator score --recording data/sample` |
| How far off the networks' estimates are | `python3 -m ohmward.measure` |

## Known limits

- A local chain paused for hours falls behind the drand beacon and can't reveal weights for a long time. Run `scripts/local.sh down` and `up` before `score`.
- No example miner clearly beats the reference: +2.8 minutes in the default replay, +1.1 with `--horizon 240 --every 30`, and 0.7 worse in `exam practice`.
- Weather was tried on `data/practice` and not used. That test needs downloaded forecasts and isn't in the repo.
- The reference was chosen on `data/practice`, so its lead over the company's estimate there is flattering. With `--horizon 480 --every 30` the company's estimate is still 0.9 minutes ahead. With `--horizon 240 --every 30`, `always-late` earns the most on `data/sample`. Rounds use 480.
- `measure` and the two published rounds take a cut's last end, not the first one that stood for an hour.
- The two live rounds were made with the first reference and first example miner. Both are in the git history at 1d6852d.
- `Recording` ends for Northern Powergrid can't be trusted when the recorder was down at the time; `forecast.lives` treats them as "at least this long".
- Local chain only. `sealed.json` records the block each fingerprint was in, but those chains ran on the author's machine (the two rounds were on two different local chains, and the first is gone), so it is not independent proof of time.
- One validator has run. Agreement between two is tested on the scoring function, not on a network.
- `//Name` keys are public development keys. `chain.refuse_dev_key` stops them being used off a local chain.
- Extra names still pay, in `ohmward.attack`: the best owner goes from 74% to 91% with 20 randomly nudged names; the second from 20% to 43% and the weakest from 3% to 28% with 20 names taking turns.
- "Taking turns" works because `validator.open_round` lists only miners with a published address and `added` measures a name only on rounds it was asked in. Not tried on a chain. A freshly registered name each day does the same.
- An owner with no model takes 96% of the pay from the example miner with 20 names (79% under rules 1), by splitting "always late" across them. Against simulated miners with real skill, random guesses under 20 names earn nothing.
- Whoever does best takes about 91% of the pay in a simulated run, with one name each. If nobody beats the reference, nobody is paid; if somebody does by luck, the shares still add up to 100%.
- Northern Powergrid lists a cut as a row per postcode. If one row turned to restored in a pass where the others didn't change, the whole cut would be read as restored. It never happened in `data/practice` (77 such cuts).
- A cut listed as off at the horizon, then published as restored just before it, then lost in a recording gap, then off again counts as "outlasted" where "can't tell" would be right. The window is a few minutes.
- `score` counts every round in the folder. Nothing drops old rounds, so a miner that leaves keeps its share until they are removed.
- `Cut.counts` accepts 3 calls in place of 3 confirmed customers at Northern Powergrid, and repeat calls add up in the feed (INCD-852057-A: 2 customers, 4 calls), so one person ringing three times may be enough. The two published rounds are scored by the older rule, which counts predicted customers.
- In `test_exchange.py` the chain is faked; signatures and sealing are real. The real path is `scripts/local.sh`.
- `data/rounds/*/answers.json` is a convenience copy. Delete it and `score` decrypts `sealed.json` again (needs the SDK and internet access).
