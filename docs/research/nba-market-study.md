# NBA model and player props against the market

Research report for the Plus100 upgrade. Measured 9 and 10 December 2026.
Everything below is computed from real data: `data/nba/games.csv` (6,636 games since October 2021),
closing lines backfilled from ESPN into `data/nba/lines.csv` (6,628 games), ESPN game logs for
about 330 rotation players a season, and 66,315 ESPN BET player-prop lines in `data/nba/prop_lines.csv.gz`.
Where something is a judgement and not a measurement it is labelled as one.

Contents

1. The short answers
2. Data: what ESPN serves, what was backfilled, what was checked
3. The game model against the closing line
4. Situational effects: rest, home court, absent players
5. Player props
6. Recommendations
7. Defects found in the current product
8. What is unverified and what could go wrong
9. How to reproduce every number

---

## 1. The short answers

| Question | Answer | Sample |
|---|---|---|
| Does ESPN serve historical closing lines? | Yes, for every stored game back to October 2021, free and without a key | 6,636 of 6,636 calls answered; 6,628 usable lines |
| Margin error, model against close | Model MAE 11.05 points, closing spread 10.53 | 5,309 walk-forward games, 2022-23 to 2026-27 |
| Total error, model against close | Model MAE 15.14, closing total 14.24 (playoffs 17.73 against 13.81) | same |
| Betting the model's side when it disagrees with the close by 3+ points | Spread 1,089 wins, 1,122 losses (49.3%), ROI -5.9% at -110. Total 1,646 to 1,621 (50.4%), ROI -3.8% | same |
| Weight the model deserves beside the closing number | Margin -0.015 (95% interval -0.109 to 0.075). Total 0.005 (-0.067 to 0.078). In plain words: zero | same |
| Best market weight in the scanner's own blend | 1.00 for moneyline and spread, 0.95 for totals (the product borrows 0.75 from soccer) | 5,267 to 5,304 games |
| What the scanner's present rule (75% market, edge over 1%) would have flagged | 27% of spreads and 34% of totals, winning 49.2% and 49.5% while claiming 54.3% and 54.5%. ROI -6.1% and -5.5% | 1,438 and 1,785 flagged bets |
| Spread of results around the close | Margin sd 13.54 points, total sd 17.94 points | 5,309 games |
| Back-to-back cost (code assumes 1.4) | 2.63 points (se 0.40) fitted on results; the market charges 2.17 (se 0.11); nothing is left after the close (0.46, se 0.38) | 4,880 regular-season games |
| Cost of an absent player (code assumes 0.55 of his scoring, capped at 10 a side) | 0.085 of his scoring average (se 0.009): about 1.3 points a rotation player, not 10 | 2,417 games, 2024-25 and 2025-26 |
| Props projection against naive baselines | Better than both, by 1 to 2 percent of MAE. Points 5.19 against 5.25 (season mean) and 5.28 (last ten) | 14,264 player-games, 2025-26 |
| Are 60% prop calls right 60% of the time? | Pooled yes, by accident: with the normal curve the over calls near 60% win 54.5 to 56.6% and the under calls 64.3 to 65.3% | rebounds, assists, threes: 985 to 4,333 calls each |
| Best distribution per stat | Negative binomial for rebounds, assists and threes; a skew-corrected normal for points | fitted 2024-25, scored 2025-26 |
| Props projection against a real book's closing prop line | The book wins. Betting the model's side loses 3 to 7% of stakes at the book's prices. Fitted market weight 0.85 to 1.00 | 44,068 ESPN BET lines 2024-25, 10,324 lines 2025-26 |

The honest summary for the design: on NBA sides, totals and the four core props, the product's model
carries no measurable information that the closing market does not already have. It is a sound
description of the game (it beats naive baselines and is well calibrated once repaired), but it is not
a source of edge at the close. The numbers that are worth showing are the market's fair price, the
best price available against it, and whether the user's number beat the closing line.

---

## 2. Data: what ESPN serves, what was backfilled, what was checked

### 2.1 Endpoints (all free, no key, verified by fetching)

| Use | Endpoint | Fields used |
|---|---|---|
| Closing and opening lines of a game | `https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{id}/competitions/{id}/odds?limit=100` | `items[].provider.{id,name}`, `details` ("MIL -1.5"), `spread`, `overUnder`, `overOdds`, `underOdds`, `homeTeamOdds.{moneyLine,spreadOdds,favorite}`, `awayTeamOdds.{...}`, and for the newer feeds `homeTeamOdds.{open,close,current}.{pointSpread,spread,moneyLine}.american` and top-level `{open,close,current}.{total,over,under}.american` |
| Player prop lines of a game | `.../events/{id}/competitions/{id}/odds/{provider}/propBets?limit=1000&page=N` | `items[].athlete.$ref`, `type.{id,name}` (1 points, 2 assists, 3 rebounds, 4 threes; 5, 6, 87 to 91 are steals, blocks and combinations), `current.target.value` (the line), `odds.american.value` (the price), `current.over` or `current.under` (which side; ESPN BET only), `open.target.value` |
| Tip-off times | `https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{team}/schedule?season={year}&seasontype={2 or 3}` | `events[].id`, `events[].date` (UTC), `competitions[0].neutralSite` |
| Today's line | `https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=YYYYMMDD` | `competitions[0].odds[0].{provider,details,overUnder}` |
| Player game logs | `https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{id}/gamelog?season={year}` | per game: minutes, points, rebounds, assists, threes made and attempted, event id, team |
| Rotation sample | `https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/seasons/{season}/types/2/teams/{team}/leaders` | `minutesPerGame` leaders |

Live probes on 10 December 2026:

- Scheduled game 401937107 (NY at CHA, tips 11 December 00:00 UTC): the odds endpoint returns one provider,
  DraftKings (id 100), with `open` and `current` stages, a spread, a total and both moneylines. So a free
  opening and current number exists before tip-off.
- Final game 401937079 (BOS at ATL, 8 December): the same endpoint returns `open`, `close` and `current`.
  Open: home +4.5, total 207.5. Close: home +5.5, total 217.5.
- `propBets` for the same two games: 996 items before the game and 622 after, DraftKings. Each player and
  stat appears as two items with the same line and two prices, but neither item says which is the over.
  The line itself is usable; the sides are not labelled.

### 2.2 What ESPN keeps, by season

| Season | Games | With a line | Source of the row | Books stored (median) | Opening number |
|---|---|---|---|---|---|
| 2021-22 | 1,317 | 1,317 | ESPN's cross-book consensus (provider 1004) | 12 | no |
| 2022-23 | 1,314 | 1,314 | consensus (1004) | 13 | no |
| 2023-24 | 1,313 | 1,313 | DraftKings (40) 1,248; ESPN BET (58) 65 | 10 | 92.5% of rows |
| 2024-25 | 1,315 | 1,314 | ESPN BET (58) | 1 | all |
| 2025-26 | 1,316 | 1,316 | DraftKings (100) 1,063; ESPN BET (58) 253 | 1 | all |
| 2026-27 (to 27 October) | 52 | 52 | DraftKings (100) | 1 | all |

Game counts are franchise games (the product's own filter). `games.csv` also holds 7 All-Star exhibition
rows; ESPN has lines for some and the product drops them. One real game has no usable line
(CHI v UTAH, 5 November 2024).

### 2.3 `data/nba/lines.csv` (6,628 rows, 686 KB, keyed by ESPN event id)

`espn_id, tip_utc, provider, spread_home, total, ml_home, ml_away, spread_home_odds, spread_away_odds,
over_odds, under_odds, spread_home_open, total_open, n_books, spread_home_median, total_median`

- `spread_home` is the home side's handicap (negative means home favoured). ESPN's top-level `spread` is
  not consistently signed, so the sign is taken from the `details` text and, failing that, the favourite flags.
- `provider` records which book supplied the row. Order of preference: consensus (1004), DraftKings (40, 100),
  ESPN BET (58), then the others. Prediction sites that ESPN lists beside the books (accuscore 1001,
  teamrankings 1002, betegy 1005) and every "Live Odds" feed are never used.
- `spread_home_median` and `total_median` are the median across all the books ESPN stored for that game.
- Prices are American odds. `tip_utc` is the tip-off time, used for true rest days.

Backfill: `docs/research/nba_lines_backfill.py`, about four requests a second, resumable (each answer is
appended to a raw cache before anything is built). 6,636 calls, all answered 200.

### 2.4 Checks on the lines

- **Is the stored number the closing number?** For the feeds that carry an explicit `close` stage the row
  equals it in 1,631 of 1,631 ESPN BET games, 1,108 of 1,108 DraftKings (100) games and 1,231 of 1,248
  DraftKings (40) games. The consensus rows of 2021-23 have no stages; there the row agrees with the median
  of 12 or 13 books to within half a point in 97.9% of games.
- **Is it a pre-game number, not an in-game one?** Results sit around it as around a pre-game line:
  slope of the margin on the closing spread 1.017 (se 0.025), mean miss 0.0, sd 13.5, and 5.1 to 9.6% of
  results within one point of it in every season (a line captured during a game would pile up near zero).
- **Does it beat the opener?** Yes. On 3,901 games with both, MAE is 10.82 at the close against 11.04 at
  the open for the margin, 14.29 against 14.63 for the total.
- **Caveat.** ESPN BET and the new DraftKings feed only ever show half-point spreads and totals
  (0 integer lines in 2,682 games), so no pushes occur in those seasons. From 2023-24 the "close" is one
  book's number, not a consensus.

### 2.5 `data/nba/prop_lines.csv.gz` (66,315 rows, 420 KB)

`espn_id, athlete_id, stat, line, over_american, under_american, open_line, lines_listed, provider`

One row per game, athlete and stat: ESPN BET's main line (of the ladder ESPN stores, the two-sided line
whose prices are nearest to even) with both prices. 1,155 of 1,314 games of 2024-25 (159 games, mostly
late December 2024 to February 2025, carry no labelled core lines) and 253 games of 2025-26
(21 October to 25 November 2025, after which ESPN's feed is DraftKings without side labels).
Every line is a half-point. Median book margin 6.9%.

Checks that these are pre-game lines: the line's MAE for points is 4.95 against the projection's 5.3 on the
same games, not the far smaller error an in-game line would have; players who then logged under 15 minutes
finished 3.67 points under their line on average (1,033 cases), which an in-game line would have followed
down. `open_line` is not trustworthy as an opening main line (some records open on an alternative rung)
and is not used in the study.

---

## 3. The game model against the closing line

Method. `docs/research/nba_market_eval.py` imports the product's own functions from `backend/nba.py`
(`_fit`, `_elo_pass`, the scoring-rate total) and projects each season with slope, home court and both
spreads fitted only on the seasons before it. Injuries are absent from this walk-forward because ESPN keeps
no historical injury report; section 4.3 fits them another way.

### 3.1 Accuracy

| Sample | Games | Margin MAE model | Margin MAE close | Total MAE model | Total MAE close | Total bias model |
|---|---|---|---|---|---|---|
| All | 5,309 | 11.05 | 10.53 | 15.14 | 14.24 | +0.54 |
| 2022-23 | 1,314 | 10.35 | 9.82 | 14.87 | 14.14 | -0.35 |
| 2023-24 | 1,313 | 11.15 | 10.67 | 15.30 | 14.17 | +2.42 |
| 2024-25 | 1,314 | 11.12 | 10.63 | 15.06 | 14.14 | -0.21 |
| 2025-26 | 1,316 | 11.54 | 11.00 | 15.36 | 14.50 | +0.24 |
| Regular season | 4,974 | 10.96 | 10.43 | 14.97 | 14.27 | -0.27 |
| Playoffs | 335 | 12.39 | 12.03 | 17.73 | 13.81 | +12.63 |

Straight-up winner: model 65.0%, closing favourite 68.1%. Moneyline Brier score: model 0.2163,
de-vigged close 0.2035 (5,304 games). The model and the close differ by 3.06 points on the margin and
4.97 on the total, on average.

### 3.2 Betting the model's side against the closing number at -110

| Market | Gap between model and close | Bets | Won | Lost | Push | Win % | 95% interval | ROI |
|---|---|---|---|---|---|---|---|---|
| Spread | 0 to 1 | 1,124 | 563 | 551 | 10 | 50.5 | 47.6 to 53.5 | -3.5% |
| Spread | 1 to 2 | 1,035 | 506 | 521 | 8 | 49.3 | 46.2 to 52.3 | -5.9% |
| Spread | 2 to 3 | 921 | 446 | 469 | 6 | 48.7 | 45.5 to 52.0 | -6.9% |
| Spread | 3+ | 2,229 | 1,089 | 1,122 | 18 | 49.3 | 47.2 to 51.3 | -5.9% |
| Spread | 5+ | 1,005 | 491 | 507 | 7 | 49.2 | 46.1 to 52.3 | -6.0% |
| Total | 0 to 1 | 696 | 362 | 329 | 5 | 52.4 | 48.7 to 56.1 | 0.0% |
| Total | 1 to 2 | 695 | 347 | 342 | 6 | 50.4 | 46.6 to 54.1 | -3.8% |
| Total | 2 to 3 | 634 | 311 | 318 | 5 | 49.4 | 45.5 to 53.4 | -5.6% |
| Total | 3+ | 3,284 | 1,646 | 1,621 | 17 | 50.4 | 48.7 to 52.1 | -3.8% |
| Total | 5+ | 2,194 | 1,084 | 1,101 | 9 | 49.6 | 47.5 to 51.7 | -5.3% |

Break-even at -110 is 52.38%. No gap size, no season (spread 3+ by season: 48.8, 49.1, 51.6, 47.5%) and
no direction (home 48.0%, away 50.5%, over 50.3%, under 50.4% at 3+) is profitable. The bigger the
disagreement, the more it is the model that is wrong.

### 3.3 The weight the model deserves beside the close

Regression of the result on the closing number and the model's number together (5,309 games):

| Target | Coefficient on the close | Coefficient on the model | Constrained model weight (95% bootstrap) | RMSE close | RMSE model |
|---|---|---|---|---|---|
| Margin | 1.013 (se 0.048) | 0.006 (se 0.060) | -0.015 (-0.109 to 0.075) | 13.54 | 14.11 |
| Total | 1.034 (se 0.042) | -0.122 (se 0.082) | 0.005 (-0.067 to 0.078) | 17.94 | 19.03 |

By season the constrained weight is 0.054, -0.069, 0.046, -0.080 (margin) and -0.034, 0.027, 0.004,
-0.007 (total). In the probability form the scanner uses, `p = w x market + (1 - w) x model`, the Brier
score is best at `w` = 1.00 for the moneyline (0.2035 against 0.2046 at 0.75), 1.00 for the spread and
0.95 for the total.

What the present scanner rule would have done at the closing number, both sides -110:

| Market | Market weight | Edge over | Flagged | Share of games | Claimed win % | Actual win % | ROI |
|---|---|---|---|---|---|---|---|
| Spread | 0.75 | 1% | 1,438 | 27.3% | 54.3 | 49.2 | -6.1% |
| Spread | 0.75 | 3% | 715 | 13.6% | 55.2 | 49.0 | -6.5% |
| Spread | 0.75 | 5% | 319 | 6.1% | 56.1 | 46.4 | -11.4% |
| Total | 0.75 | 1% | 1,785 | 33.8% | 54.5 | 49.5 | -5.5% |
| Total | 0.75 | 3% | 993 | 18.8% | 55.4 | 51.4 | -2.0% |
| Total | 0.75 | 5% | 489 | 9.3% | 56.3 | 52.1 | -0.4% |

### 3.4 Would a better-built version of the same model earn a weight?

Refitted walk-forward (back-to-back fitted on true nights, total with a fitted slope and playoff offset):
total MAE falls from 15.23 to 14.90 (playoffs 17.57 to 13.20), margin MAE from 11.28 to 11.27, on 3,995
games. The weight beside the close stays at zero: margin -0.035 (-0.140 to 0.076), total -0.010
(-0.113 to 0.093). Section 4.3 adds absences known in hindsight; the weight is still not distinguishable
from zero. The repairs are worth making for the honesty of the product's own numbers, not for edge.

### 3.5 Spread of results around the closing numbers

| Sample | Games | Margin sd | Excess kurtosis | Total sd | Excess kurtosis |
|---|---|---|---|---|---|
| All | 5,309 | 13.54 | 0.42 | 17.94 | 0.28 |
| 2022-23 | 1,314 | 12.54 | 0.28 | 18.21 | 1.00 |
| 2023-24 | 1,313 | 13.74 | 0.37 | 17.64 | 0.05 |
| 2024-25 | 1,314 | 13.73 | 0.45 | 17.65 | -0.03 |
| 2025-26 | 1,316 | 14.05 | 0.38 | 18.23 | 0.00 |
| Regular season | 4,974 | 13.41 | 0.42 | 17.97 | 0.30 |
| Playoffs | 335 | 15.32 | 0.24 | 17.41 | -0.04 |

- Margins are more peaked than a normal curve: 20.4% of results land within 3 points of the close against
  17.5% for a normal with sd 13.54, and 32.6% within 5 against 28.8%. Totals follow the normal closely
  (13.9% against 13.3% within 3; 42.9% against 42.3% within 10).
- The sd that best turns a closing spread into a win probability is 12.5 (maximum likelihood on 5,309
  results). The market's own conversion, from 5,304 closing spread and moneyline pairs, is 12.77.
  The product uses its residual sd, 14.0, and is too timid as a result: when it said 74.7% the home side
  won 78.0% (694 games); when it said 26.0%, 17.1% (269 games).
- The total sd rises with the total: 17.29 in the lowest quarter of closing totals (195.5 to 221.5),
  18.77 in the highest (234.5 to 262). Overtime (5.1% of games) adds to it: 17.21 without, 17.94 with.
- The product's total sd is the raw spread of all totals, 19.9. Around the close it is 17.9.

Worth of a better number than the close (both sides pooled; a push counts half):

| Extra points on the closing number | Spread cover % | Total cover % |
|---|---|---|
| 0.5 | 51.78 | 51.20 |
| 1.0 | 53.49 | 52.34 |
| 1.5 | 55.15 | 53.45 |
| 2.0 | 56.85 | 54.51 |
| 3.0 | 59.87 | 56.72 |

At -110 a spread needs about one point better than the consensus close to break even with room to
spare, a total about a point and a half. That is the size of a real edge in this market: a better
number or a better price than the consensus, not a model opinion.

### 3.6 Opening numbers (2023-24 onward, 3,901 games)

| | Margin | Total |
|---|---|---|
| MAE at the open / close / model | 11.04 / 10.82 / 11.33 | 14.63 / 14.29 / 15.23 |
| Mean move, open to close | 1.64 points | 2.89 points |
| Model weight beside the OPEN | 0.175 (0.051 to 0.303) | 0.180 (0.093 to 0.268) |
| Line move per point of model gap | 0.159 (se 0.010) | 0.130 (se 0.010) |
| Model's side at the open, gap 3+ | 755 to 713 (51.4%), ROI -1.8% | 1,180 to 1,098 (51.8%), ROI -1.1% |
| Model's side at the open, gap 5+ | 312 to 289 (51.9%), ROI -0.9% | 803 to 679 (54.2%, interval 51.6 to 56.7), ROI +3.4% |
| Side the line then moved toward (move 2+), graded at the OPEN | 60.9% (1,439 games) | 59.6% (2,495 games) |
| Same, graded at the CLOSE | 51.1% | 51.0% |

Reading: the information is in the move from open to close. The model anticipates a little of it
(the line moves 0.13 to 0.16 of a point toward the model per point of gap) and so has a modest weight
beside the opener, but nothing beside the close. Following a move after it has happened is worth nothing.
See the caveat in section 8: ESPN's "open" is one book's first posted number with no timestamp, and
may predate news the model already holds.

### 3.7 Removing the bookmaker margin

On 6,623 closing two-way moneylines (median margin 4.25%):

| Method | Log loss | Underdogs under 15%: said / won | Underdogs 15 to 25% | Underdogs 25 to 35% |
|---|---|---|---|---|
| Proportional (the product's) | 0.59507 | 11.7% / 9.2% (566) | 20.2 / 21.6 (1,271) | 30.2 / 29.2 (1,744) |
| Additive, which equals Shin's method for two outcomes | 0.59502 | 11.1% / 11.1% (748) | 20.4 / 22.3 (1,285) | 30.3 / 30.3 (1,658) |
| Power | 0.59525 | 10.4% / 11.6% (821) | 20.2 / 23.2 (1,267) | 30.2 / 30.3 (1,655) |

Proportional de-vigging is fine except for long shots under 15%, which it overstates by 2.5 points
(se 1.2). On a price of +750 that is a phantom edge above 20%.

---

## 4. Situational effects

4,880 regular-season non-neutral walk-forward games; 4,879 with a closing line. Rest is counted in US
nights from the tip-off times in `lines.csv`.

### 4.1 Back-to-backs and other rest spots

| Quantity | Points | se | Games |
|---|---|---|---|
| Cost to the tired side, fitted on results beside the Elo gap and home court | 2.63 | 0.40 | 4,880 |
| Home side on a back-to-back / away side on a back-to-back (fitted separately) | -2.56 / +2.69 | 0.54 / 0.52 | 810 / 923 |
| What the closing spread charges for it | 2.17 | 0.11 | 4,879 |
| Left over after the closing spread | 0.46 | 0.38 | 4,879 |
| By season, fitted on results | 2.66, 2.91, 3.17, 1.55 | about 0.8 each | about 1,210 each |
| By season, what the market charged | 2.55, 2.31, 1.91, 1.88 | about 0.2 each | |
| Third game in four nights, on top of the back-to-back | 0.36 | 0.44 | 4,880 |
| Fourth game in six nights, on top | 0.56 | 0.39 | 4,880 |
| Three or more nights of rest, for the rested side | 0.29 | 0.90 | 4,880 |
| Rest advantage as one term, per night (capped at 4 nights) | 1.22 | 0.23 | 4,880 |
| Back-to-back and the total, against the close (home / away tired) | -0.08 / +0.57 | 0.70 / 0.66 | 810 / 923 |

- The assumed 1.4 is about half the fitted value. The effect is symmetric between home and away.
- Three in four, four in six and long rest are not measurable beyond the back-to-back on this sample.
  The single rest-advantage term is mostly the back-to-back in another form (table G5 in the output:
  the residual is not a straight line in the nights).
- No effect on totals.
- Nothing is left against the closing spread in any rest spot, so rest is not a betting angle.
- Accuracy barely moves: walk-forward MAE with no rest term 11.137 / 11.033 / 11.466 over three seasons,
  with the term fitted on earlier seasons 11.030 / 10.955 / 11.477. It matters for the third of games
  with a tired side, not for the headline number.

**The product's back-to-back flag is wrong in one game in five.** `games.csv` stores the UTC date of the
tip-off, so only 24.4% of stored dates equal the US date of the game. Comparing calendar dates then
calls a side tired when it had a day off (a late tip followed by an early tip two nights later) and
misses real back-to-backs (an early tip followed by a late one). On the 4,880 games: 1,733 true team
back-to-backs, 320 missed, 948 flagged that are not; both sides right in 81.1% of games. An independent
recount over all five seasons with US Eastern dates gives 2,155 true, 385 missed, 1,144 false.
The live path has the same fault (`predict` measures rest from the UTC date of the fixture) and prints
"second night of a back-to-back" in the caveats when it is not. Oddly the faulty flag fits as well as the
true one (2.57 against 2.64) because the falsely flagged spot carries a cost of its own, 2.0 points
(se 0.75), which may be travel; that is too thin to model and is noted only so nobody is surprised.

### 4.2 Home court by season

| Season | Games | Home win % | Mean home margin (se) | Market home court (mean closing spread) | Intercept beside the Elo gap (se) | Value the product used that season |
|---|---|---|---|---|---|---|
| 2021-22 | 1,230 | 54.4 | 1.72 (0.44) | 2.27 | | |
| 2022-23 | 1,229 | 58.1 | 2.52 (0.39) | 2.23 | 2.56 (0.37) | 1.75 |
| 2023-24 | 1,228 | 54.3 | 2.14 (0.45) | 2.05 | 2.22 (0.40) | 2.15 |
| 2024-25 | 1,225 | 54.4 | 1.69 (0.45) | 1.89 | 1.61 (0.40) | 2.20 |
| 2025-26 | 1,225 | 55.4 | 1.73 (0.47) | 1.89 | 1.65 (0.42) | 2.12 |

The market's home court has drifted down from 2.27 to 1.89 over five seasons. One season of results
cannot resolve that (se 0.4), so the product's pooled fit (about 2.1) is within noise of the truth but
sits a little above the market. Fitting on the latest three seasons is the simple improvement.

### 4.3 Absent players (the injury pricing the code assumes)

ESPN keeps no injury-report history, so absences were read from box scores: a rotation player (20+ minutes
a game) who is on the team and has no line in a game did not play it. This is hindsight that the injury
report mostly has by tip-off, so it is an upper bound on what the report can add.
`docs/research/nba_injury_fit.py`, 2,417 regular-season games of 2024-25 and 2025-26.

| Quantity | Value | se |
|---|---|---|
| Absent scoring per side on an average night | 27.7 points a game (median 22.9; nobody absent in 16% of team-games) | |
| Margin lost per point a game of absent scoring, beside the Elo projection | 0.085 | 0.009 |
| The same for absences in their first five team games / older absences | 0.098 / 0.071 | 0.012 / 0.013 |
| Players scoring 20+ a game / under 20 (per point a game) | 0.086 / 0.084 | 0.014 / 0.013 |
| Per absent rotation player | 1.27 points | 0.15 |
| What the closing spread charges per point a game (all / fresh / old) | 0.066 / 0.083 / 0.047 | 0.002 / 0.003 / 0.003 |
| Left over after the closing spread (fresh / old) | 0.016 / 0.024 | 0.012 / 0.013 |
| Total lost per point a game of absent scoring, both sides | 0.035 | 0.011 |
| What the closing total charges | 0.049 | 0.003 |

- The product charges 0.55 of the scoring average of a player listed Out, capped at 10 points a side.
  The measured share is 0.085: a 20-point scorer costs about 1.7 points, not 10. The relation is a
  straight line out to a gap of 48 points a game of absent scoring (4.2 to 5.0 points of margin), so a
  cap is not needed at the fitted share.
- Applied to the same hindsight absences, the product's rule makes the margin projection worse
  (MAE 11.47 to 11.66 on 2025-26, 10.99 to 11.58 on 2024-25); a share fitted on the other season makes
  it better (11.29 and 10.85). The close is 10.89 and 10.48.
- Even with absences known in hindsight and the share fitted, the weight beside the closing spread is
  -0.05 (se 0.11) on 2025-26 and 0.20 (se 0.11) on 2024-25. Not distinguishable from zero.
- The same absences that Elo has already lived with for weeks still cost 0.07, so Elo adapts slowly.
- On totals the product removes 0.33 of the absent scoring from the side; the measured figure is about
  0.04 of it from the game total.

---

## 5. Player props

Method. `docs/research/nba_props_eval.py` calls the product's own blend (`nba._blend_stats`: weighted mean
with a 15-game half-life, shrunk toward last season counted as 12 games, last season dropped after 40 games)
and its matchup scaling, and projects every game from earlier games only. Who is evaluated follows the
product's rule without hindsight: for each team and game, the eight players with the most minutes a game
before that game; those of the eight who played are scored.

Sample: 2025-26, 322 players from all 30 franchises, 15,461 regular-season player-games (plus 1,301 in
the playoffs). Tuning season 2024-25: 327 players, 16,074 player-games. Game logs for the twelve minutes
leaders of every franchise, 1,097 logs.

### 5.1 Accuracy against naive baselines (2025-26 regular season, 5+ games played, 14,264 player-games)

| Stat | Mean | Product | Product without matchup scaling | Season-to-date mean | Last 10 mean | Product bias |
|---|---|---|---|---|---|---|
| Points | 14.25 | 5.192 | 5.209 | 5.254 | 5.279 | -0.311 |
| Rebounds | 4.97 | 2.014 | 2.014 | 2.036 | 2.061 | -0.006 |
| Assists | 3.27 | 1.541 | 1.545 | 1.559 | 1.574 | -0.107 |
| Threes | 1.60 | 1.028 | 1.029 | 1.037 | 1.051 | -0.022 |

- The product beats the season mean by 0.9 to 1.2% of MAE and the last-ten mean by 1.6 to 2.3%. It beats
  the season mean on 59 to 66% of players and the last ten on 68 to 74% (246 players with 20+ games).
  An independent recount with different code and a different sample (222 players, 12,535 player-games)
  gives the same ordering: points 5.369 / 5.412 / 5.449.
- In a player's first five games the prior does real work: points 5.356 against 5.817 for the season mean
  (1,197 player-games).
- In the playoffs the projection runs high (points +0.97, assists +0.37; 1,301 player-games) and the
  last-ten mean is as good or better (points 4.999 against 5.093).
- The projection runs about 2% low in the regular season: actual over projected is 1.019 and 1.023 for
  points in the two seasons, 1.019 and 1.033 for assists, 1.029 and 1.015 for threes, 1.015 and 1.000
  for rebounds.
- The matchup scaling is earned but small: its coefficient is 0.98 (se 0.12) for points, 1.12 (0.21)
  rebounds, 1.33 (0.15) assists, 1.01 (0.20) threes, where 1 means the factor is right; it moves a
  projection by 2.5% on average and MAE by 0.3%.

### 5.2 Shrinkage

Grid over half-life (6 to none), prior games (0 to 45) and the stop at 40 games, chosen on 2024-25 and
checked on 2025-26:

| Stat | Best on 2024-25 (half-life, prior games, stop at 40) | 2025-26 MAE best | 2025-26 MAE product (15, 12, stop) | Gain |
|---|---|---|---|---|
| Points | 10, 6, no stop | 5.189 | 5.221 | 0.6% |
| Rebounds | 15, 6, no stop | 2.019 | 2.023 | 0.2% |
| Assists | 10, 6, no stop | 1.540 | 1.547 | 0.5% |
| Threes | 30, 6, no stop | 1.027 | 1.028 | 0.1% |

One setting for all four, half-life 15 with a prior of 6 games and last season kept all year, scores
0.9969 of the product's MAE on 2025-26 (0.9978 on the tuning season). Prior 0 (no last season) is worse
(points 5.250), prior 20 or more is worse (5.269 and up). The honest reading: the product's shrinkage is
already within half a percent of the best in its family. A prior of 6 games is consistently a shade
better than 12 in both seasons and in every third of the season, and there is no reason to stop reading
last season at game 40. Projecting minutes and a per-minute rate separately is no better (0.9986 to 1.0001).

### 5.3 Distribution per stat

Residuals around the projection, 2025-26: variance over mean is 3.5 for points, 1.43 rebounds, 1.37
assists, 1.25 threes (Poisson would be 1). Skewness of the residual 0.45, 0.57, 0.74, 0.88. Zero counts
2.8%, 4.1%, 12.2%, 23.1%.

Fitted dispersion, stable across the two seasons (pooled values are in `data/nba/props_fit.json`):

| Stat | Negative binomial phi (variance = phi x mean): 2024-25 / 2025-26 | Variance as a line in the mean: 2024-25 / 2025-26 | Skew of the standardised miss |
|---|---|---|---|
| Points | 3.58 / 3.56 | 13.6 + 2.24 m / 16.4 + 2.06 m | 0.53 / 0.56 |
| Rebounds | 1.38 / 1.38 | -0.1 + 1.43 m / 0.3 + 1.33 m | 0.77 / 0.81 |
| Assists | 1.26 / 1.28 | 0.3 + 1.21 m / 0.2 + 1.27 m | 0.83 / 0.91 |
| Threes | 1.20 / 1.20 | 0.5 + 0.95 m / 0.4 + 1.01 m | 0.93 / 0.99 |

Scored on 2025-26 with everything fitted on 2024-25 (`nba_props_dist_check.py`; calibration error is the
mean absolute gap between stated and observed over rate, in percentage points):

| Stat | Distribution | Nearest half-point line: calibration error | Over calls near 60%: n, right | Under calls near 60%: n, right | Grid of lines: calibration error | Grid log loss |
|---|---|---|---|---|---|---|
| Points | Normal, the product's sd | 0.90 | none | none | 1.19 | 0.5372 |
| Points | Normal, variance a + b m, level corrected | 2.57 | none | none | 1.46 | 0.5369 |
| Points | Same with the skew term | 0.92 | none | 6 | 0.70 | 0.5361 |
| Points | Negative binomial, phi | 3.62 | none | 3,820, 53.9% | 1.73 | 0.5387 |
| Rebounds | Normal, the product's sd | 3.92 | 509, 55.8% | 476, 65.3% | 2.34 | 0.5342 |
| Rebounds | Normal with the skew term | 0.83 | 15 | 4,442, 60.4% | 0.80 | 0.5300 |
| Rebounds | Negative binomial, phi | 0.48 | none | 3,745, 60.2% | 0.74 | 0.5301 |
| Assists | Normal, the product's sd | 2.75 | 1,844, 56.6% | 1,677, 64.3% | 1.49 | 0.4945 |
| Assists | Normal with the skew term | 1.48 | 411, 60.8% | 3,920, 57.5% | 0.75 | 0.4908 |
| Assists | Negative binomial, phi | 1.83 | 108, 61.1% | 3,551, 56.5% | 0.69 | 0.4912 |
| Threes | Normal, the product's sd | 5.47 | 2,156, 54.5% | 2,177, 64.7% | 2.95 | 0.5175 |
| Threes | Normal with the skew term | 1.35 | 609, 60.6% | 2,373, 61.1% | 1.28 | 0.5111 |
| Threes | Negative binomial, phi | 0.98 | 338, 62.4% | 2,569, 60.3% | 0.76 | 0.5112 |

- **Are 60% calls right 60% of the time?** With the product's normal curve the pooled figure looks
  honest (rebounds 60.4%, assists 60.2%, threes 59.6%) but it hides a bias with a direction: over calls
  near 60% win 54.5 to 56.6%, under calls 64.3 to 65.3%. Counts are skewed, so the median sits below the
  mean and a symmetric curve overstates every over. For points the product never makes a 60% call at its
  own line (its line is the half-point nearest its mean, so every call is 45 to 55%), and those are
  honest (said 48.5%, happened 47.2%; said 51.5%, happened 51.1%).
- **Poisson is not enough.** It is too narrow for all four stats (grid calibration error 9.9 for points,
  2.7 rebounds, 2.4 assists, 2.1 threes).
- **Negative binomial with variance = phi x mean** is the best simple choice for rebounds, assists and
  threes: calibration error under 1 point on the grid, 60% calls right 60.2% (rebounds) and 60.6%
  (threes). Assists come in at 56.6% because the level of the assists projection moved between seasons
  (1.019 to 1.033), which is a fault of the mean, not of the shape.
- **Points** are too symmetric for a negative binomial at phi 3.6 (it overstates unders: said 59.0%,
  right 53.9%). A normal curve whose variance is a line in the mean, with the first skewness correction
  and the level correction, is best (0.70 on the grid). The plain normal without a level correction is
  nearly as good only because two faults cancel (a mean 2% low and a median below the mean).
- A negative binomial whose variance is the fitted line a + b m was also tried and is no better than the
  one-parameter form.
- The product's sd rule (the player's own weighted sd, floored at the median across the two rotations)
  inflates the spread of low-volume players: 6.21 against an actual 5.47 for points projections under
  8.6, 2.37 against 1.97 for rebounds under 3, 1.74 against 1.33 for assists under 1.5.

### 5.4 Minutes

- Projected minutes miss by 4.76 on average (sd 6.23); within 3 minutes 41% of the time, off by 8 or
  more 17%.
- If minutes were known, MAE would fall from 5.20 to 4.41 for points, 2.02 to 1.81 rebounds, 1.54 to
  1.43 assists, 1.03 to 0.97 threes. Minutes explain 27.8%, 21.2%, 13.9% and 10.5% of the error variance.
- **Role changes are partly predictable.** When the last three games' minutes differ from the projection,
  about half the gap persists (slope 0.49 on 2024-25, 0.47 on 2025-26). Applying
  `minutes = projection + 0.48 x (last three minus projection)` and scaling every stat with it cuts
  minutes MAE from 4.72 to 4.48 and points MAE from 5.192 to 5.159 overall; where the gap is 6+ minutes
  (12.5% of player-games) points MAE falls from 5.32 to 5.12.
- **Absent teammates.** When one of the team's three leading-minutes players sits, a player beats his
  projection by 6.4% in points, 2.4% rebounds, 7.8% assists, 4.8% threes (5,291 player-games); when two
  or more sit, by 16.5%, 6.3%, 14.2% and 8.5% (1,981). With all three playing he falls 3.6% short.
  The 2024-25 figures are the same (6.2% and 16.5% for points).
- **Blowouts.** Players projected for 30+ minutes on a favourite of 12 or more play 2.55 minutes and
  score 0.86 points under projection (520 player-games); on the underdog, 2.08 minutes and 0.80 points
  (224). Under a spread of 8 the effect is within noise.

### 5.5 Against a real book's closing prop line

ESPN BET's own main line and prices, 2024-25 (1,100 games, 304 players) with distribution parameters
fitted on the other season; and the first five weeks of 2025-26 (253 games) as a second look.

| Stat | Lines | Mean line / projection / actual | MAE of the line | MAE of the projection | Over rate | Every over ROI | Every under ROI |
|---|---|---|---|---|---|---|---|
| Points 2024-25 | 11,367 | 14.02 / 14.11 / 14.31 | 5.073 | 5.325 | 49.1% | -7.9% | -4.9% |
| Rebounds | 11,366 | 4.97 / 5.03 / 5.09 | 2.005 | 2.045 | 48.1% | -9.4% | -3.6% |
| Assists | 11,338 | 3.16 / 3.29 / 3.31 | 1.533 | 1.559 | 48.8% | -8.0% | -6.0% |
| Threes | 9,997 | 1.73 / 1.85 / 1.89 | 1.199 | 1.178 | 48.9% | -8.5% | -6.0% |

(The line is a half-point near the median, so its MAE against a skewed count is not comparable to a
mean for threes; the probability comparison below is the fair one.)

| Stat | Log loss: book, margin removed | Product's normal | Recommended distribution | Coin | Best book weight | Logistic coefficient: book / model |
|---|---|---|---|---|---|---|
| Points | 0.6920 | 0.7209 | 0.7239 | 0.6931 | 1.00 | 1.04 (0.21) / 0.00 (0.04) |
| Rebounds | 0.6868 | 0.7055 | 0.7088 | 0.6931 | 0.85 to 0.90 | 1.00 (0.10) / 0.09 (0.04) |
| Assists | 0.6814 | 0.7036 | 0.7044 | 0.6931 | 0.95 | 1.00 (0.08) / 0.04 (0.04) |
| Threes | 0.6784 | 0.6923 | 0.6912 | 0.6931 | 0.85 to 0.90 | 0.92 (0.08) / 0.10 (0.06) |

The 2025-26 sample agrees: best book weight 0.95, 0.90, 0.95, 0.90; model coefficients 0.05 to 0.10
with standard errors as large.

At the book's line the model's own over probability is worse than a coin for points, rebounds and
assists (log loss above 0.6931): when it said 64% the over came in 50.8% (points), 52.7% (rebounds),
53.9% (assists).

Betting the model's side at the book's own prices, 2024-25:

| Stat | Probability from | Book weight | Edge over | Bets | Said | Won | ROI (se) |
|---|---|---|---|---|---|---|---|
| Points | product's normal | 0 | 3% | 7,232 | 62.3% | 50.1% | -5.8% (1.1) |
| Points | product's normal | 0.75 | 3% | 958 | 55.5% | 48.7% | -7.2% (3.1) |
| Points | recommended | 0.75 | 3% | 1,087 | 55.9% | 49.5% | -6.1% (2.9) |
| Rebounds | product's normal | 0 | 3% | 6,642 | 60.8% | 50.3% | -4.6% (1.2) |
| Rebounds | recommended | 0.75 | 3% | 926 | 54.9% | 51.1% | -1.3% (3.2) |
| Assists | product's normal | 0 | 3% | 6,801 | 59.6% | 48.6% | -5.5% (1.2) |
| Assists | recommended | 0.75 | 3% | 711 | 53.3% | 49.4% | -1.2% (3.8) |
| Threes | product's normal | 0 | 3% | 5,298 | 58.9% | 49.3% | -5.0% (1.4) |
| Threes | recommended | 0.75 | 3% | 291 | 51.6% | 51.9% | +6.4% (6.1) |

No row with a meaningful sample is profitable. With the product's normal curve the flagged bets are
72 to 78% overs for assists and threes, the side a symmetric curve overstates and the side the public
plays. The recommended distributions remove that lean (33 to 53% overs) and lose less, but still lose.
The book knows who is out and how many minutes a player will get; the projection does not.

---

## 6. Recommendations

### 6.1 Market weight (fitted)

| Market | Present | Recommended | Evidence |
|---|---|---|---|
| NBA moneyline | 0.75 borrowed from soccer | 1.00 | best Brier at 1.00, 5,304 games |
| NBA spread | 0.75 | 1.00 | model weight -0.015 (-0.109 to 0.075), 5,309 games |
| NBA total | 0.75 | 1.00 | model weight 0.005 (-0.067 to 0.078); best blend 0.95, not different from 1 |
| Player points | 0.75 | 1.00 | best 1.00 and 0.95 on two samples; model coefficient 0.00 (se 0.04) |
| Player rebounds, threes | 0.75 | 0.90 | best 0.85 to 0.90 on two samples |
| Player assists | 0.75 | 0.95 | best 0.95 on both samples |

Consequence: a "value" flag on NBA sides and totals can only come from the best available price against
the de-vigged consensus of the books, never from the model disagreeing with the market. The model's
number should be shown as context ("our rating says X, the market says Y") and the gap explained
(rest, absences), not sold as an edge. The weight can be refitted at build time from `games.csv` and
`lines.csv` (the whole walk-forward runs in 2.4 seconds on a laptop), which keeps it a measurement.

### 6.2 Fit at build time

| Quantity | Now | Do this | Today's fitted value |
|---|---|---|---|
| Back-to-back cost | 1.4 assumed | Fit one symmetric term on results beside the Elo gap, on true US nights | 2.63 (se 0.40); the market's price, 2.17 (se 0.11), is a tighter cross-check |
| Game date | UTC date of the tip | Store the US date (the scoreboard day being scanned) or the tip time; convert the stored rows with `lines.csv` `tip_utc` | 75.6% of stored dates are a day late |
| Home court | fitted on all seasons | Fit on the latest three seasons | about 1.8; market 1.89 |
| Win probability sd | residual sd of the margin (14.0) | Fit a separate sd by maximum likelihood on wins and losses | 12.2 for the model's margin, 12.5 for a closing spread |
| Margin sd around a market number | 14.0 | Fit from `lines.csv` | 13.5 (regular season 13.4, playoffs 15.3 on 335 games) |
| Cover probability at alternative spreads | normal | Use the empirical distribution of result minus closing spread from `lines.csv` (5,309 values), or the table in 3.5 | one point is worth 3.5 points of probability near the number |
| Total projection | (offence + defence) / 2 per side | Fit `league + a + b x (projection - league)`; the averaging halves every team's deviation | b about 1.47 (1.37 to 1.59 by training window) |
| Playoff totals | regular-season rates | Fit a playoff offset | -11.5 to -12.6 points |
| Total sd | raw sd of totals (19.9) | Residual sd around the number in use | 17.9 around a closing total; rises with the total (17.3 to 18.8) |
| Third in four nights, four in six, long rest | not modelled | Leave out | not measurable beyond the back-to-back |
| Back-to-back on totals | not modelled | Leave out | -0.08 and +0.57, se 0.7 |

Not fittable at build (no history is stored), so ship the measured constant with its sample and start
logging so it can be refitted:

| Quantity | Now | Measured | Note |
|---|---|---|---|
| Cost of an absent player | 0.55 of his scoring (Out), 0.25 (Doubtful or Questionable), 0.12 (Day-To-Day), cap 10 a side | 0.085 of his scoring for a player who does not play (se 0.009; 0.098 in his first five games out, 0.071 after), no cap needed | 2,417 games, absences read from box scores. Doubtful and Questionable cannot be measured without the report; scale them by the chance of sitting (an assumption until the report is logged) |
| Absent scoring and the total | 0.33 off the side's points | 0.035 off the game total (se 0.011) | same sample |

Log the ESPN injury report at prediction time each day (ESPN keeps no history) so both can be refitted
on what was actually known before tip-off.

### 6.3 Props

| Stat | Distribution | Parameters (pooled 2024-25 and 2025-26, in `data/nba/props_fit.json`) | Level correction |
|---|---|---|---|
| Points | Normal with variance = a + b x mean and the first skewness correction | a 14.97, b 2.158, skew 0.543 | x 1.021 |
| Rebounds | Negative binomial, variance = phi x mean | phi 1.38 | x 1.008 |
| Assists | Negative binomial, variance = phi x mean | phi 1.26 | x 1.026 |
| Threes | Negative binomial, variance = phi x mean | phi 1.20 | x 1.023 |

All four need only `math` (the negative binomial mass uses `math.lgamma`); no new dependency.

- Shrinkage: half-life 15 games, last season worth 6 games, last season kept all year. One setting for
  all four stats. The gain over the present 15 / 12 / stop-at-40 is 0.3% of MAE, so this is tidying, not
  a breakthrough.
- Minutes: add `0.48 x (last three games' minutes minus projected minutes)` and scale every stat with
  the corrected minutes. Gain 0.6% of points MAE overall, 3.8% where the role changed by 6+ minutes.
- Drop the floor of each sd at the median across the two rotations; the fitted variance replaces it.
- Show the book's line when one exists, not the half-point nearest our mean, and price that line.
  ESPN's free `propBets` feed gives DraftKings lines before the game (sides unlabelled, so the line is
  usable for display and for pricing our probability, but the over and under prices are not).
- Say so when a leading teammate is out: the projection is then 6% (one out) to 16% (two or more) too
  low for points. Either scale by those measured factors or suppress the "value" flag for that team.
- Playoffs: the projection runs high by about 1 point; label playoff props as less reliable or use the
  last-ten mean.

### 6.4 Minimum edge thresholds

These are judgements built on the measured calibration error of the market's fair price. They could not
be fitted for profit because no history of prices across several books was available.

| Market | Minimum edge on the blended probability | Why |
|---|---|---|
| Spread and total | 3% | The consensus line is a coin flip to within 1.4 points (home covers 50.3% of 5,267, overs 50.5% of 5,276; favourites by spread size 48.0 to 52.1%). 1.4 points of probability is 2.7% of stake at -110. In numbers: about a point of spread or a point and a half of total better than the consensus, or +106 where the consensus is even |
| Moneyline | 3%, and no flag on a side under 15% unless the margin is removed additively | Proportional de-vig overstates long shots under 15% by 2.5 points |
| Player props | 5%, both sides priced, at least three books on the same line | Book margin 6.9%; the de-vigged prop price is off by 1 to 2 points by bucket (said 52.1% happened 50.0%; said 47.4% happened 45.6%) |

The present bar (1%, or 2.5% for outcomes under 25%) flagged 27 to 34% of NBA games at a 75% market
weight and those bets lost 5.5 to 6.1%.

### 6.5 What the report card should show

Each number with its sample and date, refreshed at build time from `games.csv` and `lines.csv`.

Game model (walk-forward; today's values on 5,309 games, 2022-23 to 2026-27):

- Margin MAE: model 11.05, closing spread 10.53.
- Winner picked: model 65.0%, closing favourite 68.1%.
- Moneyline Brier: model 0.2163, close 0.2035.
- Total MAE: model 15.14, closing total 14.24.
- Record of the model's side against the closing spread when 3+ points apart: 1,089 to 1,122 (49.3%),
  ROI -5.9% at -110. Totals: 1,646 to 1,621 (50.4%), ROI -3.8%.
- Fitted weight of the model beside the close: margin -0.015 (-0.109 to 0.075), total 0.005
  (-0.067 to 0.078).
- Calibration of the win probability by decile.

Props (today's values on 2025-26):

- MAE against the season mean and the last-ten mean per stat (5.19 / 5.25 / 5.28 for points, and so on),
  14,264 player-games.
- Calibration of the over probability, over calls and under calls shown separately.
- Against book lines where they exist: log loss of the book against ours, and the record of our side
  (2024-25: 49 to 52% on 44,068 lines, ROI -3 to -7%).

Going forward, for every bet the product flags (this is the yardstick professionals use):

- The price and number at the time of the flag and at the close; share of flags that beat the close;
  mean closing line value in points and in cents.
- Record and ROI with the count and a 95% interval, never a win rate without its sample.

Keep `lines.csv` current: one call to the odds endpoint per finished game during the normal refresh
(about ten a day) appends the close and the open.

---

## 7. Defects found in the current product

1. **Dates.** `games.csv` holds UTC dates; rest days and the back-to-back flag are wrong in 19% of
   games, in the fit and live, and the caveat text tells users a side is on a back-to-back when it had
   a day off (948 of 2,361 flags).
2. **Back-to-back** priced at 1.4; fitted 2.6.
3. **Injuries** priced at about six times their measured cost; one scorer listed Out moves the margin by
   up to 10 points. Applied to real absences the rule makes the projection worse.
4. **Totals** are compressed toward the league mean by the averaging of offence and defence (fitted
   slope about 1.47), and playoff totals are 12.6 points too high (MAE 17.7 against the market's 13.8).
5. **Total sd** is the raw spread of totals (19.9), not the spread around a projection (17.9 to 19.0).
6. **Win probability** uses the residual sd (14.0) where 12.2 fits; favourites are under-called by 3 to
   9 points of probability at the extremes.
7. **Market weight** 0.75 is borrowed from soccer; fitted on the NBA it is 1.00, and at 0.75 the scanner
   flags a third of games as value with a realised loss of 5.5 to 6.1%.
8. **Props curve.** The normal curve overstates overs on rebounds, assists and threes by about 5 points
   at 60% calls; the sd floor inflates the spread of low-volume players.
9. **Props line.** Each prop is priced at the half-point nearest our own mean, so points calls are
   always 45 to 55% and say little; the book's line is what a user can bet.
10. **Long-shot de-vig.** Proportional removal of the margin overstates sides under 15%.

---

## 8. What is unverified and what could go wrong

- **ESPN's API is unofficial.** It has no documentation or guarantee; providers have changed three times
  in five seasons (consensus, DraftKings, ESPN BET, DraftKings). The backfill may not be repeatable later.
- **"Close" has no timestamp.** It equals the explicit `close` stage where one exists and behaves like a
  pre-game number, but how many minutes before tip-off it was taken is not known. From 2023-24 it is one
  book's number; ESPN BET and the new DraftKings feed show half-points only.
- **"Open" is one book's first posted number.** It can be a look-ahead line posted days early at low
  limits (one game on 8 December 2026 opened at a total of 207.5 and closed at 217.5). The model's
  weight beside the opener (0.18) and the 54.2% on totals at a gap of 5+ may reflect newer information
  in the model, not skill, and nobody could have bet size at those numbers. Treat as a lead, not a result.
- **Injuries.** The walk-forward has no injury term. The absence fit reads box scores, which is hindsight
  and counts rest and coach's decisions as absences; two seasons only. The share for Doubtful and
  Questionable is not measured.
- **Prop lines are one book** (ESPN BET), 1,408 games, with a hole from late December 2024 to February
  2025. DraftKings prop items carry no over or under label. No history across several books exists
  here, so the value of shopping prop prices between books, the one untested source of edge, is unmeasured.
- **Edge thresholds** in 6.4 are reasoned from calibration error, not optimised.
- **Sample of players.** The twelve minutes leaders of each franchise from ESPN's season leaders list;
  rookies and players with under five games are outside it.
- **The current season** has 52 games in `games.csv` (to 27 October 2026); nothing here speaks to
  2026-27 form.
- **Level corrections** for props moved by up to 1.5 points between seasons (assists 1.019 to 1.033);
  they should be refitted each season, and the absent-teammate effect is the likelier cause.
- **Scoring environment.** The margin sd has risen each season (12.5, 13.7, 13.7, 14.1); constants
  fitted here will drift and belong in the build, not in the code.

---

## 9. How to reproduce every number

All scripts are in `docs/research/`, use only pandas-free standard Python plus numpy and requests, and
import `backend/nba.py` read-only. Outputs of the runs behind this report are in
`docs/research/nba-market-study-output/`.

| Step | Command | Output |
|---|---|---|
| Lines backfill (18 minutes, resumable) | `python docs/research/nba_lines_backfill.py fetch <raw.jsonl>`, then `tips <raw.jsonl>`, then `build <raw.jsonl>` | `data/nba/lines.csv` |
| Game model against the close | `python docs/research/nba_market_eval.py [out.json]` | `market_eval.txt` (tables A to K) |
| De-vig comparison | `python docs/research/nba_devig_check.py` | `devig_check.txt` |
| Player logs (1,097 calls) | `python docs/research/nba_props_fetch.py <logs_dir>` | `leaders_<season>.json`, `log_<athlete>_<season>.json` |
| Prop lines backfill | `python docs/research/nba_proplines_backfill.py fetch 2025 <raw25.jsonl>`, `fetch 2026 <raw26.jsonl>`, `build <raw25.jsonl> <raw26.jsonl>` | `data/nba/prop_lines.csv.gz` |
| Props study | `python docs/research/nba_props_eval.py <logs_dir>` | `props_eval.txt` (tables P, S, M, L) |
| Extra distribution check | `python docs/research/nba_props_dist_check.py <logs_dir>` | `props_dist_check.txt` |
| Pooled props constants | `python docs/research/nba_props_constants.py <logs_dir>` | `data/nba/props_fit.json` |
| Absent players | `python docs/research/nba_injury_fit.py <logs_dir> [minutes bar, default 20]` | `injury_fit_20min.txt`, `injury_fit_28min.txt`, `injury_fit_all.txt` |

The raw caches (15 MB of odds, 20 MB of game logs, 21 MB of prop items) are scratch files and are not in
the repository; the scripts rebuild them. Files added under `data/nba/`: `lines.csv`,
`prop_lines.csv.gz`, `props_fit.json`. `games.csv` was not modified.
