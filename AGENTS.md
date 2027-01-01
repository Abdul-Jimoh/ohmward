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
| `ohmward/chain.py`, `ohmward/subnet.py`, `ohmward/localnet.py` | Chain calls; the steps that make a subnet and fill it; the same steps on a local chain |
| `scripts/local.sh`, `scripts/testnet.sh` | Run a subnet on a local chain, or on testnet |
| `ohmward/hourly.py` | Seals a round on testnet every hour, restarting miners that have died or don't answer |
| `ohmward/attack.py` | One owner under many names, simulated through the real pay code |
| `ohmward/replay.py`, `ohmward/measure.py` | Replay recorded cuts through the pay rule; measure the networks' own estimates |
| `data/sample/` | The first 15 hours of the recording, which the two live rounds are scored on. Made by `scripts/bundle.py` |
| `data/practice/` | The recording to 26 December, 13:24 UTC. The reference and the model were chosen on it |
| `data/exam/` | The unseen recording the exam was opened on, 26 December to 1 January, copied out after it was opened |
| `data/testnet/` | The first 64 rounds sealed on testnet, and the recording they are judged by |
| `data/rounds/` | Rounds that were sealed live. `sealed.json` can be decrypted by anyone |

## Commands

Python 3.10 to 3.14. The first eight need nothing installed: they use only the standard library.

```
python3 -m ohmward.replay        # past rounds on recorded cuts: example miners, cheats, the company's estimate
python3 -m ohmward.measure       # how far off the networks' own estimates are
python3 -m ohmward.exam practice # the model against the company's estimate and the reference, on held-out parts of data/practice
python3 -m ohmward.exam open --recording data/exam   # the exam's result again, from the recording it was opened on (half a minute)
python3 -m ohmward.attack        # one owner, many names, over made-up fortnights: share of pay under the old and new rule (about three minutes)
python3 -m ohmward.exam odds      # how likely the exam is to come out each way, if the model is as good as on data/practice
python3 -m ohmward.validator score --recording data/sample
python3 -m ohmward.validator score --rounds data/testnet/rounds --recording data/testnet/recording   # the first 64 testnet rounds

python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest -q    # no network needed
scripts/local.sh up              # local chain (Docker), subnet, three miners
scripts/local.sh round           # needs recorder/record.py running
scripts/local.sh score
scripts/local.sh pause           # stop the chain but keep its blocks; "up" carries on
scripts/local.sh down

scripts/testnet.sh check         # reads testnet only, but needs a wallet called ohmward (or WALLET=name)
```

## README claims and what shows them

| Claim | Check |
|---|---|
| Repeating the reference earns nothing | `tests/test_scoring.py::test_matching_the_reference_earns_nothing` |
| Skipping cuts is worse than repeating the reference | `::test_skipping_a_cut_costs_more_than_copying_the_reference` |
| A miner is paid for what it adds to those ranked above it that day, in new rounds only | `tests/test_ranking.py::test_second_place_is_paid_for_what_it_takes_off_the_average_above_it`, `::test_each_day_is_ranked_by_itself`, `::test_published_rounds_keep_paying_each_miner_for_its_own_minutes` |
| Nobody is paid until their lead is 3 times what chance gives, over at least 9 different cuts | `tests/test_proof.py::test_eight_cuts_are_never_enough_and_nine_equal_leads_are`, `::test_a_lead_smaller_than_its_ups_and_downs_isnt_proof`, `::test_asking_about_the_same_cuts_again_isnt_more_proof` |
| The lead must also be 2.5 times what chance gives with each day's cuts added together, which takes at least 7 days | `tests/test_proof_by_day.py::test_six_days_are_never_enough_and_seven_equal_ones_are`, `::test_one_huge_day_isnt_proof`, `::test_just_under_isnt_enough` |
| Days are counted both by when a lead was won and by when that miner was first asked about the cut, and the lead has to hold in both | `::test_one_good_round_isnt_seven_days`, `::test_a_cut_that_lasts_for_days_counts_on_the_first_of_them_only`, `::test_the_same_cuts_a_few_at_a_time_arent_new_luck_every_day`, `::test_a_newcomer_cant_collect_days_from_before_it_came` |
| Once a miner passes, its earlier rounds count too | `tests/test_proof.py::test_a_newcomer_waits_and_then_its_earlier_days_count_too`, `tests/test_proof_by_day.py::test_once_the_lead_holds_the_earlier_days_are_paid_too` |
| A missed round counts as repeating the reference, however it was missed; a blank in an answered round costs an hour | `tests/test_missed.py::test_a_missed_round_counts_as_repeating_the_reference`, `::test_both_ways_of_missing_a_round_pay_the_same`, `::test_leaving_some_cuts_blank_still_costs_an_hour_each` |
| A newcomer isn't marked down for rounds before it was first asked | `tests/test_missed.py::test_rounds_before_a_miner_was_first_asked_arent_held_against_it` |
| The published rounds use none of these checks | `tests/test_proof.py::test_the_published_rounds_need_no_proof`, `tests/test_proof_by_day.py::test_the_published_rounds_dont_use_days`, `tests/test_missed.py::test_the_published_rounds_are_paid_without_stand_ins` |
| Names that take turns win nothing on ordinary days, new names included, and next to nothing in a storm | `tests/test_attack.py::test_taking_turns_wins_nothing`, `::test_taking_turns_wins_nothing_even_for_the_best_owner`, `::test_taking_turns_with_fresh_names_wins_nothing`, `::test_taking_turns_with_fresh_names_wins_next_to_nothing_in_a_storm_too` |
| 20 names saying late, soon or random guesses win nothing, even if replaced daily | `::test_these_guesses_with_no_model_win_nothing` |
| 20 names that each shift the reference by a fixed amount can win by luck against weak miners (known hole) | `::test_what_is_left_a_fixed_shift_can_win_by_luck_while_miners_are_weak` |
| One name with no model and one small constant can beat a weak miner (known hole) | `::test_what_is_left_one_constant_can_beat_a_weak_miner` |
| New names that join one after another gain little, even in a storm | `::test_joining_late_with_new_names_gains_little_even_in_a_storm` |
| The stand-in, the luck test and its day half are each needed | `::test_each_fix_is_needed` |
| Names that pass honestly and then cheat win nothing from it | `::test_names_that_prove_themselves_and_then_cheat_win_nothing_from_it` |
| Nudged names still pay a good miner (known hole) | `::test_what_is_left_nudged_names_still_gain`, `python3 -m ohmward.attack` |
| How long a newcomer waits | `::test_a_strong_newcomer_waits_a_week_and_a_weak_one_much_longer`, the last table of `python3 -m ohmward.attack` |
| Same answers share one payment, compared as they are scored | `tests/test_scoring.py::test_identical_miners_share_one_payment`, `::test_answers_that_score_the_same_share_even_if_they_look_different` |
| Nothing is paid until a round closes | `::test_nothing_is_paid_until_the_round_closes` |
| It doesn't matter when a validator does the sums, and two agree | `::test_the_sums_dont_depend_on_when_they_are_done`, `::test_two_validators_with_one_recording_agree` |
| Tiny cuts, and cuts already over at the lock, don't count | `::test_tiny_cuts_and_cuts_that_ended_before_the_lock_dont_count` |
| One phone call can't make a cut count at Northern Powergrid, in new rounds only | `::test_one_phone_call_cant_make_a_cut_count`, `::test_the_published_rounds_still_count_predicted_customers` |
| An end stands once the power was back for an hour, in new rounds and the exam only | `tests/test_scoring.py::test_going_off_again_doesnt_erase_an_end_that_stood_for_an_hour`, `::test_the_published_rounds_still_let_a_reopened_cut_erase_its_end`, `tests/test_exam.py::test_a_cut_that_was_back_for_an_hour_ended_even_if_it_goes_off_again_before_the_question_closes` |
| A recording gap is never read as a restoration | `tests/test_timeline.py`, the three `gap` tests |
| Reading a recording one pass at a time gives the same cuts as reading it whole | `tests/test_timeline.py::test_reading_one_pass_at_a_time_gives_the_same_cuts_as_reading_everything`, `::test_a_pass_whose_rows_are_split_up_is_still_read_as_one_pass` |
| A cut off on both sides of a gap was still off, in new rounds only | `tests/test_scoring.py::test_a_cut_off_on_both_sides_of_a_gap_was_still_off`, `::test_the_published_rounds_keep_the_rule_they_were_published_under` |
| Repeating the company's estimate loses on the practice recording in three of four settings, and is 0.9 minutes ahead in the fourth | `tests/test_forecast.py::test_on_the_practice_recording_the_company_estimate_is_level_with_the_reference_at_best` |
| On the practice recording the model is no better than the reference on the end time, and slightly better on long cuts | `python3 -m ohmward.exam practice` |
| The exam's result: behind on the end time, passed on long cuts | `python3 -m ohmward.exam open --recording data/exam` |
| The pass rule, and that luck or guessing short doesn't pass | `tests/test_exam.py` |
| The exam won't open early, or with a changed model | `tests/test_exam.py::test_too_few_cuts_opens_nothing`, `::test_a_changed_model_cant_sit_the_exam`, `::test_the_model_is_the_one_that_was_frozen` |
| Late, altered, mistimed or junk answers are refused, and none of them can end the round | `tests/test_exchange.py` |
| Nobody can open an answer early | `tests/test_exchange.py::test_a_sealed_answer_is_accepted_and_nobody_can_open_it_early` |
| A round that hangs or fails doesn't stop the next hour's, miners that don't answer are restarted, and no other program is ever stopped | `tests/test_hourly.py` |
| Making the subnet asks before each step, skips what the chain shows as done, waits until names are cheap, and asks again if a price has gone up | `tests/test_subnet.py` |
| Nothing but the exam reads a folder called london, where the unseen recording is kept: the check is in `timeline.Recording` itself | `tests/test_unseen.py` |
| Old testnet rounds pay nobody whatever they scored, and rounds about cuts kept for the next test stay sealed | `tests/test_old_rounds.py` |
| The live rounds' scores | `python3 -m ohmward.validator score --recording data/sample` |
| How far off the networks' estimates are | `python3 -m ohmward.measure` |

## Known limits

- A local chain paused for hours falls behind the drand beacon and can't reveal weights for a long time. Run `scripts/local.sh down` and `up` before `score`.
- On the unseen cuts (403 settled, opened once on 1 January 2027) the company's own estimate beat both the model and the reference on the end time: 140.4, 142.7 and 145.2 minutes off. The model passed on long cuts, clearly at 6 hours and thinly at 3.
- The reference is weaker than the company's estimate there, so it has to be replaced before anyone is paid. Repeating the estimate in hourly rounds on those cuts would have been 1.9 minutes ahead, 0.6 times chance, where 3 is needed.
- No example miner clearly beats the reference on the end time: +2.8 minutes in the default replay, +1.1 with `--horizon 240 --every 30`, and 0.7 worse in `exam practice`.
- Weather was tried on `data/practice` and not used. That test needs downloaded forecasts and isn't in the repo.
- The reference was chosen on `data/practice`, so its lead over the company's estimate there is flattering. With `--horizon 480 --every 30` the company's estimate is still 0.9 minutes ahead. With `--horizon 240 --every 30`, `always-late` is 1.6 minutes ahead of the reference on `data/sample`, far from passing the luck test. Rounds use 480.
- `measure` and the two published rounds take a cut's last end, not the first one that stood for an hour.
- The two live rounds were made with the first reference and first example miner. Both are in the git history at 1d6852d.
- `Recording` ends for Northern Powergrid can't be trusted when the recorder was down at the time; `forecast.lives` treats them as "at least this long".
- On testnet as subnet 808 since 28 December 2026, made with `scripts/testnet.sh make`. Rounds are sealed there by `ohmward/hourly.py`. The first 64 are in `data/testnet/rounds` and score the same from `data/testnet/recording` as from the full recording. 18 of them never closed, because the laptop wasn't recording at their closing time. No weights have been set yet; for these rounds `scripts/testnet.sh score` sends them all to uid 0. Later rounds ask about cuts kept for the next test, so they stay sealed and aren't here. Whether 2 test TAO of stake is enough for the weights to count is unknown until the first are sent. The miners publish 127.0.0.2, which testnet accepts and only the author's machine can reach.
- `subnet.make` can't stop the price of the subnet itself rising in the seconds before the payment lands, and a step the chain accepted but doesn't show yet would be offered again if `make` were re-run at once.
- `validator open` sends its request to whatever address a miner has published, private ones included.
- `sealed.json` records the block each fingerprint was in, but those chains ran on the author's machine (the two rounds were on two different local chains, and the first is gone), so it is not independent proof of time.
- One validator has run. Agreement between two is tested on the scoring function, not on a network.
- `//Name` keys are public development keys. `chain.refuse_dev_key` stops them being used off a local chain.
- Extra names still pay, in `ohmward.attack`. With 20 names whose answers are each moved 45 minutes either way, the best owner goes from 83% to 91%, the second from 19% to 39%, the weakest from 2% to 9%. Moved by random amounts: 88%, 30%, 5%.
- The luck test rewards a steady lead, not a big one. One name saying "the reference, plus 10 minutes if it is under 150 minutes away" takes 76% (+-17) from the example miner over two simulated weeks, 44% (+-19) over four. The constant was picked on the cuts the simulation redraws, which flatters it; on `data/practice` itself its lead is 1.3 times chance. Against the made-up skilled miners it takes about 0%.
- An owner with no model whose 20 names each shift the reference by a fixed amount takes 17% (+-15) from the example miner on ordinary days, and 8% (+-11) in a storm ("stormy": a day's cuts are made alike) if the names that are behind are replaced daily. It grows with time: 30% (+-18) over four weeks. Against the made-up skilled miners it takes about 0%. No fixed shift passes on `data/practice`.
- The day half of the luck test counts days as separate. A storm that lasts several days, or runs past midnight UTC, still counts as more than one. With three-day storms an owner with no model and fixed shifts takes 21% (+-17) from the example miner; joining late gains nothing.
- Rounds before a name was first asked don't count against it, so new names can join at a good time: stormy, with the names that are behind replaced daily, the second owner goes from 9% to 14% and the weakest from 1% to 4%. Same answers are grouped only if most of the rounds compared asked both; comparing just the shared rounds would let a name asked once tie two others together (`tests/test_ranking.py::test_a_name_asked_once_cant_tie_two_miners_together`).
- The attack simulation draws again from the 68 cuts of a calm 40 hours, and its skilled miners are made up. It runs the pay code, not a chain.
- Nobody passes the luck test on `data/practice`: the example miner's lead is 0.6 times what chance gives, where 3 is needed, and that recording is too short for the day half. In simulated weeks it passes by day 28 about half the time. Until somebody passes, weights go to uid 0, the subnet owner's slot.
- A lead is added up over every round in the folder, so a miner that passed and then got worse keeps its pass until its losses use it up. It still earns only on days it beats the reference.
- `times_chance` counts a cut once for each id. A network that listed one fault under several ids would count as several cuts.
- Northern Powergrid lists a cut as a row per postcode. If one row turned to restored in a pass where the others didn't change, the whole cut would be read as restored. It never happened in `data/practice` (77 such cuts).
- A cut listed as off at the horizon, then published as restored just before it, then lost in a recording gap, then off again counts as "outlasted" where "can't tell" would be right. The window is a few minutes.
- `score` counts every round in the folder. Nothing drops old rounds, so a miner that leaves keeps its share until they are removed.
- `Cut.counts` accepts 3 calls in place of 3 confirmed customers at Northern Powergrid, and repeat calls add up in the feed (INCD-852057-A: 2 customers, 4 calls), so one person ringing three times may be enough. The two published rounds are scored by the older rule, which counts predicted customers.
- In `test_exchange.py` the chain is faked; signatures and sealing are real. The real path is `scripts/local.sh`.
- `data/rounds/*/answers.json` is a convenience copy. Delete it and `score` decrypts `sealed.json` again (needs the SDK and internet access).
