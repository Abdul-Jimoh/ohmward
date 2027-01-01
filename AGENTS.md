# Map of this repo

Ohmward is a Bittensor subnet. Miners say whether a power cut that is off now will last beyond 3, 4 and 6 hours; the power companies' own feeds settle who was right.

A round's `rules` number says what was asked and how it is paid. 1: two rounds on a local chain, "when will it end?". 2: the testnet rounds up to 1 January, 19:00 UTC, the same question with a stricter pay rule. 3: "will it last?", the question the README describes. It has run on testnet since 1 January 2027, 19:30 UTC.

## Where things are

| Path | What it is |
|---|---|
| `recorder/record.py` | Polls three UK power-cut feeds every 3 minutes, writes one line per change to `data/raw/` |
| **Rules 3: "will it last?"** | |
| `ohmward/lasting.py`, `reference.json` | The question, the score (5 to 3 against a false "back soon"), and the company's estimate as a chance |
| `ohmward/pay.py` | The pay rule, and the one that was turned down |
| `ohmward/round3.py` | The round's list, answers, outcomes and scoreboard |
| `ohmward/serve.py` | The validator: runs by itself, or follows and checks another one (`--follow`) |
| `ohmward/mine.py`, `scripts/mine.sh` | The miner: fetches lists and sends sealed answers, so it needs no open port |
| `ohmward/longcut.py`, `longcut.json` | The example miner's model. It reads what caused the cut |
| `ohmward/check.py` | Recheck any round of any rules |
| `ohmward/attack3.py` | One owner under many names, through the real pay code, under both pay rules |
| `ohmward/early.py` | How old a cut must be before an answer is any use |
| `ohmward/exam2.py` | The next test on unseen cuts. Its pass rule is in its docstring; everything it uses is frozen |
| `scripts/server.sh` | A validator, its recorder and example miners on a small server |
| `ohmward/site.py` | Writes one settled cut as a replay for the website, with real scores. Refuses cuts kept for the next test |
| `site/choose.js` | For the website, which isn't built yet: which cut the first screen shows, what it asks and the words it may use. Tests: `node --test site/` |
| `JUDGING.md` | Each judging criterion, with links |
| **Both, and rules 1 and 2: "when will it end?"** | |
| `ohmward/timeline.py` | Raw lines to one timeline per cut. The rules for "ended" and "can't tell" are in its docstring |
| `ohmward/forecast.py` | The published reference forecast, and the chances given to the reference and the company in the exam |
| `ohmward/model.py` | The example miner's model: when a cut ends, and whether it lasts beyond 3 and 6 hours |
| `ohmward/exam.py` | The test on unseen cuts. The pass rule is in its docstring and in `verdict()` |
| `ohmward/scoring.py` | The pay rule. A pure function of rounds, answers and recording |
| `ohmward/rounds.py` | Round files, sealing and opening answers (timelock encryption, public drand beacon) |
| `ohmward/miner.py` | Rules 1 and 2. FastAPI miner: signed requests in, sealed answers out, fingerprint on chain |
| `ohmward/validator.py` | Rules 1 and 2. `open` a round, `score` rounds, set weights |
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

Python 3.10 to 3.14. Those starting with `python3` need nothing installed: they use only the standard library.

```
python3 -m ohmward.early         # how old a cut must be before an answer is any use (twenty seconds)
python3 -m ohmward.longcut       # fit the example miner again, and test it on cuts left out (twenty seconds)
python3 -m ohmward.lasting       # work out the company's table again and compare it with reference.json
python3 -m ohmward.attack3 quick # cheats against the pay rule (a minute, 4 runs: too few to catch those that win by luck; without "quick", ten minutes)
python3 -m ohmward.exam2 odds    # how likely the next test is to come out each way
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
.venv/bin/python -m ohmward.check 20261230T090004Z   # recheck a testnet round from the chain up (reads testnet)
scripts/mine.sh                  # mine on testnet: makes a wallet, asks before spending test TAO
scripts/local.sh up              # local chain (Docker), subnet, validator, three miners
scripts/local.sh second          # a second validator that checks the first
scripts/local.sh log
scripts/local.sh down

scripts/testnet.sh check         # reads testnet only, but needs a wallet called ohmward (or WALLET=name)
```

## README claims and what shows them

| Claim, rules 3 | Check |
|---|---|
| Repeating the company's estimate earns exactly nothing; so does a blank | `tests/test_lasting.py::test_repeating_the_companys_estimate_is_the_reference_whatever_it_says`, `tests/test_pay.py::test_repeating_the_reference_and_saying_nothing_both_earn_nothing_and_cost_nothing` |
| The honest chance gets the best score (the pay below first place is another matter, see the limits); a sure, wrong "back soon" costs 5 for every 3 of a sure, wrong "it will last" | `tests/test_lasting.py::test_your_honest_chance_is_the_best_answer`, `::test_a_sure_wrong_back_soon_costs_5_for_every_3_of_a_sure_wrong_it_will_last` |
| The company's table comes from the published recordings | `::test_the_published_table_comes_from_the_published_recordings`, `python3 -m ohmward.lasting` |
| Nobody is paid before seven days and nine cuts | `tests/test_pay.py::test_six_days_are_never_enough_and_seven_equal_ones_are`, `::test_eight_cuts_are_never_enough` |
| A miner is paid for what it adds to those ranked above it; same answers share; the rest goes to the owner's slot | `::test_second_place_is_paid_for_what_it_takes_off_the_average_above_it`, `::test_miners_who_give_the_same_answers_share_one_payment`, `::test_what_nobody_earned_goes_to_nobody`, `tests/test_serve.py::test_what_nobody_earned_goes_to_the_owners_slot` |
| The attack table, and the pay that grows with proof | `python3 -m ohmward.attack3` |
| A miner needs no open port, and nobody can open its answer early | `tests/test_serve.py::test_a_miner_needs_no_open_port_and_nobody_can_open_its_answer_early` |
| Late, altered, mistimed, unsigned or junk answers are refused | `::test_what_makes_an_answer_not_count`, `::test_only_registered_miners_who_signed_this_request_for_this_validator`, `::test_junk_is_refused` |
| A round every hour, and one for each new cut in between | `::test_it_asks_about_everything_once_an_hour_and_new_cuts_in_between` |
| A second validator looks up every fingerprint, refuses an impossible list, and leaves out what its own recording didn't see | `::test_a_second_validator_trusts_no_fingerprint_it_hasnt_looked_up`, `::test_a_second_validator_refuses_an_impossible_list`, `::test_a_second_validator_leaves_out_what_the_company_never_said` |
| A miner won't answer if the seal would open while another round could be open, and a validator that sends junk or never answers doesn't stop the others | `::test_a_miner_wont_seal_to_a_time_that_lets_its_answer_be_read_early`, `::test_a_validator_that_sends_junk_doesnt_stop_the_others`, `::test_a_validator_that_never_answers_doesnt_use_up_the_others_rounds` |
| If drand can't be reached no answer is lost | `::test_a_round_from_list_to_opened_answers` |
| Rechecking catches an altered answer, an impossible list, and a list the recording doesn't bear out | `tests/test_check.py`, `tests/test_round3.py::test_a_list_that_cant_be_real_is_found_out`, `::test_a_list_is_compared_with_what_a_recording_saw` |
| When it is too early to say | `python3 -m ohmward.early`, `tests/test_early.py` |
| The new miner on cuts left out | `python3 -m ohmward.longcut`; squared error: the end of `python3 -m ohmward.early` |
| The next test won't open early or with anything changed | `tests/test_exam2.py` |
| The recorder keeps the time a cut was first marked restored | `tests/test_recorder.py` |

| Claim, rules 1 and 2 | Check |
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

Rules 3:

- On testnet only since 1 January 2027, 19:30 UTC, and with a second validator since 19:59 UTC. Every miner and validator so far is the author's.
- With no good miner there, 20 names with no model that mix the company's estimate with how long past cuts lasted take 17% (+-15) of the pay, 25% (+-18) if those behind are replaced daily. In stormy weeks they take 17% (+-15) with the example miner there too, and 21% (+-15) when storms last three days.
- Below first place the honest chance isn't the best-paid one. With calibrated made-up owners (`attack3`, "exactly right" table), leaning 1.2 times further takes the second from 28% to 31% and the weakest from 10% to 13% (each +-1 to 2, 120 runs); the best stays at 62%. Leaning 1.6 times gains nobody anything.
- In simulated stormy weeks the example miner passes the luck test in few runs, so it earns about 4% there.
- `attack3`'s owners are made up, and it draws again from the cuts in `data/practice` and `data/exam`, nine days.
- `longcut.py`'s form was chosen on the same cuts its figures come from. Each cut's forecast is made without that cut's block of time, but the choice of what to read wasn't.
- `early`: at the ages where the 3 and 4 hour answers are useful, the miner never says "won't last". In the first 90 minutes "won't last beyond 6 hours" is right about as often as it is true of all cuts.
- The live rounds will ask about cuts the next test is also on. The miner, the score and the rule were frozen before any of them began (`exam2.FROZEN`), so live scores can't change them.
- A validator accepts answers over plain HTTP. Lists and answers are signed and answers are sealed, so a listener learns only who answered and when.
- Rechecking reads the chain at old blocks. Testnet's public endpoint still answered for 18 December when tried on 1 January; how long it keeps them isn't ours to promise.
- A validator stopped in the middle of a round closes it with no answers.
- A validator can turn an honest answer away or leave it out, and neither a second validator nor `check` can tell. The miner can: its fingerprint is on chain. A second validator also counts only cuts whose start, estimate and cause it saw itself, so two may differ a little. Two honest recorders gave different starts for 1 cut in 544 when both saw it appear, and for more when one had been down. It doesn't compare customers, calls or repair stage.
- Miners take turns to put one fingerprint each on chain, and a miner has one place for it. Two validators' rounds at the same moment are answered one after the other.

Rules 1 and 2:

- A local chain paused for hours falls behind the drand beacon and can't reveal weights for a long time. Run `scripts/local.sh down` and then `up`.
- On the unseen cuts (403 settled, opened once on 1 January 2027) the company's own estimate beat both the model and the reference on the end time: 140.4, 142.7 and 145.2 minutes off. The model passed on long cuts, clearly at 6 hours and thinly at 3.
- The reference is weaker than the company's estimate there, so it has to be replaced before anyone is paid. Repeating the estimate in hourly rounds on those cuts would have been 1.9 minutes ahead, 0.6 times chance, where 3 is needed.
- No example miner clearly beats the reference on the end time: +2.8 minutes in the default replay, +1.1 with `--horizon 240 --every 30`, and 0.7 worse in `exam practice`.
- Weather was tried on `data/practice` and not used. That test needs downloaded forecasts and isn't in the repo.
- The reference was chosen on `data/practice`, so its lead over the company's estimate there is flattering. With `--horizon 480 --every 30` the company's estimate is still 0.9 minutes ahead. With `--horizon 240 --every 30`, `always-late` is 1.6 minutes ahead of the reference on `data/sample`, far from passing the luck test. Rounds use 480.
- `measure` and the two published rounds take a cut's last end, not the first one that stood for an hour.
- The two live rounds were made with the first reference and first example miner. Both are in the git history at 1d6852d.
- `Recording` ends for Northern Powergrid can't be trusted when the recorder was down at the time; `forecast.lives` treats them as "at least this long".
- On testnet as subnet 808 since 28 December 2026, made with `scripts/testnet.sh make`. Rounds of rules 2 were sealed there by `ohmward/hourly.py`, which was stopped on 1 January. The first 64 are in `data/testnet/rounds` and score the same from `data/testnet/recording` as from the full recording. 18 of them never closed, because the laptop wasn't recording at their closing time. No weights were ever set for these rounds: the first were sent on 1 January by the rules 3 validator, all to uid 0. Later rounds of rules 2 ask about cuts kept for the next test, so they stay sealed and aren't here. The chain accepted weights from a validator with 2 test TAO of stake, and keeps them sealed for about 72 minutes. For rules 2 the miners published 127.0.0.2, which testnet accepts and only the author's machine can reach.
- `subnet.make` can't stop the price of the subnet itself rising in the seconds before the payment lands, and a step the chain accepted but doesn't show yet would be offered again if `make` were re-run at once.
- `validator open` sends its request to whatever address a miner has published, private ones included.
- `sealed.json` records the block each fingerprint was in, but those chains ran on the author's machine (the two rounds were on two different local chains, and the first is gone), so it is not independent proof of time.
- Under rules 2 only one validator ran. Agreement between two was tested on the scoring function, not on a network.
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
- In `test_exchange.py` the chain is faked; signatures and sealing are real. The real path is `scripts/testnet.sh`; `scripts/local.sh` now runs rules 3.
- `data/rounds/*/answers.json` is a convenience copy. Delete it and `score` decrypts `sealed.json` again (needs the SDK and internet access).
