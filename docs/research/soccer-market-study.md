# Soccer market study: where an edge can and cannot be found

Researcher report for the Plus100 upgrade. Written 2026-12-10. Every number below was computed from the football-data.co.uk files already in `data/club` and `data/extra` by the scripts in `docs/research/soccer-market-study/`. Raw outputs are saved in `docs/research/soccer-market-study/out/`. Nothing under `backend/`, `frontend/` or `mobile/` was changed.

Conventions used throughout:

- Log-loss is the natural-log score over the three outcomes (lower is better). Brier is the sum of squared errors over the three outcomes. Differences are quoted in units of 1e-4 with a 95% interval in brackets.
- ROI is profit per unit staked with flat one-unit stakes. Intervals are 95%, cluster-robust by match (two bets on the same match are not independent).
- "Recent" means the three full seasons 2022/23, 2023/24, 2024/25 for the main 16 European leagues, and calendar 2022 to 22 July 2025 for the 16 worldwide leagues. The window ends there because the source says its Pinnacle prices are unreliable from 23 July 2025 (section 1.3).
- Tiers: top five (E0, SP1, D1, I1, F1), second tiers (E1, SP2, D2, I2, F2), other European firsts (N1, P1, B1, T1, G1, SC0), worldwide extras (ARG, AUT, BRA, CHN, DNK, FIN, IRL, JPN, MEX, NOR, POL, ROU, RUS, SWE, SWZ, USA).
- CLV (closing line value) of a bet at price O is `O x p_close - 1`, with `p_close` the Pinnacle closing probability after removing the margin by the power method.

## 0. What the designer needs to know

1. **The closing price beats the model everywhere.** On 33,306 recent matches the product's model has log-loss 1.0139 against 0.9920 for Pinnacle's closing price (gap +0.0219 [0.0198, 0.0239]). The model was not better in any of the 32 leagues. It recovers 73% of the market's improvement over base rates (78% in the main 16, 55% in second tiers).
2. **The model deserves zero weight beside a market price. The 75/25 blend is not supported.** A fitted log-linear pool gives the model a negative weight in every tier (about -0.08 to -0.22 beside the close, -0.07 to -0.26 beside the pre-match average). The best linear weight on the market is 1.00 in every tier and every walk-forward season from 2019 to 2026. The shipped 75/25 blend costs +21.8e-4 log-loss [16.7, 26.9] and +13.1e-4 Brier [9.7, 16.4] against the close on recent data. That is not noise.
3. **The scanner rule as shipped selects losing bets.** Simulated on 40,070 matches (2019/20 to October 2026) at the best named sportsbook price it flags 19,210 bets with ROI -7.3% [-10.2, -4.4] and mean CLV -5.3%. The 13,806 bets flagged only because of the model return -9.1% [-12.2, -6.1].
4. **The model alone is anti-predictive as a bet picker.** The larger the model's claimed edge, the worse the return: at the best named sportsbook from 2012/13, edge of at least 0% returns -7.3%, at least 20% returns -10.5%, against -4.4% for betting everything. No league, side, odds range, market (1X2, over/under 2.5, Asian handicap) or walk-forward selection of leagues turned it positive. Of 196 cells examined, 172 are significantly negative and 5 significantly positive (4.9 expected by chance), and all 5 are bets against the model.
5. **Use the power method to remove the margin.** It beats the proportional method on Pinnacle closing odds by 4.9e-4 log-loss [2.9, 7.0] on recent data, leaves less favourite-longshot bias (calibration exponent 1.030 against 1.077) and, most important, changes which bets get flagged: with the proportional method the flagged bets are longshots (average odds 6.3 to 8.3) that lose; with the power method they average odds 3.2 to 3.9 and the claimed edge is honest (realised minus claimed +0.06 points; slope of profit on claimed edge 0.96, se 0.28).
6. **The professional top-down rule is the only thing in this data with a positive sign, and it is modest.** A price above Pinnacle's no-vig price returns roughly what the gap claims. At the anonymous market maximum (cleaned): edge of at least 2% returns +2.5% [-0.8, +5.9] on 9,226 bets pre-match and +3.3% [+1.2, +5.5] on 19,580 bets at the close. At the best of the named mainstream sportsbooks: +0.5% [-6.1, +7.1] on 2,932 bets pre-match, +5.7% [+1.5, +9.9] on 5,844 bets at the close. Pre-match at named books the sample cannot separate a 2% edge from zero.
7. **The market maximum was mostly not a price a mainstream customer could take.** Before 2024/25 the best of five named books matched it only 16% to 20% of the time and sat 2.8% to 3.1% below it on average. In 2024/25, 44% of the flagged maximum prices were 1xBet and 14% were the Betfair Exchange before commission. A 2% haircut on the maximum removes the edge.
8. **CLV predicts return one for one.** Across 99,771 outcomes at the best named sportsbook pre-match price, the slope of profit on CLV is 1.01 (se 0.09) with intercept +0.09%. Bets that beat the close returned +4.7% [+3.1, +6.3]; bets that did not returned -8.8%. CLV needs about 400 bets to pin down to within 1 point; ROI from results needs about 24,000 bets to pin down to within 2 points. CLV should be the report card's headline number.
9. **A pre-match edge decays.** CLV of a flagged pre-match bet is about 0.81 times the claimed edge minus 0.7 points. The whole Pinnacle move from the pre-match snapshot to the close is information (slope 1.02, se 0.06).
10. **Data risk for the build.** football-data.co.uk states that Pinnacle's public feed has been stale since 23 July 2025 and it dropped Pinnacle from its files in 2026. The Betfair Exchange closing price is as accurate as Pinnacle's on the one clean season where both exist (log-loss 0.9822 against 0.9819 on 5,481 matches). The live product must check the freshness of whatever sharp quote it anchors on.

## 1. The data

### 1.1 Source and timing (verified by fetching)

- `https://football-data.co.uk/notes.txt` (fetched 2026-12-10, HTTP 200): column key. "Betting odds for weekend games are collected Friday afternoons, and on Tuesday afternoons for midweek games." Closing odds carry a "C" after the bookmaker code.
- `https://football-data.co.uk/data.php` (fetched 2026-12-10, HTTP 200): "Since 2005/06 average and maximum prices for match betting, total goals and Asian handicap have also been collected from Betbrain (from Oddsportal since 2019/20)." "Since 2019/20 I have collected two sets of odds. The first set is collected after market opening ... The second set are the closing odds." And the warning in section 1.3.

So in this study "pre-match" means a snapshot one to three days before kick-off, and the pre-match maximum, average, Pinnacle and named-book prices are from the same snapshot. All comparisons below pair pre-match with pre-match and close with close.

### 1.2 Which columns exist where

Main 16 leagues (`data/club/<LEAGUE>_<SEASON>.csv`), matches with a value / leagues with the column (full table in `out/columns_main.txt`):

| Seasons | 1X2 pre-match | 1X2 closing | Over/under 2.5 | Asian handicap |
|---|---|---|---|---|
| 2005/06 to 2011/12 | B365 and other named books, BetBrain max and average (BbMx, BbAv) | none | BbMx>2.5, BbAv>2.5 | BbAHh, BbMxAHH |
| 2012/13 to 2018/19 | as above plus Pinnacle (PSH/PSD/PSA) | Pinnacle only (PSCH/PSCD/PSCA) | BetBrain only | BetBrain only |
| 2019/20 to 2023/24 | PS, B365, BW, IW, WH, VC, MaxH, AvgH | PSC, B365C, BWC, IWC, WHC, VCC, MaxC, AvgC | B365, P, Max, Avg, pre-match and closing | AHh, B365AH, PAH, MaxAH, AvgAH, pre-match and closing (AHCh is the closing line) |
| 2024/25 | PS, B365, BW, BF, WH, 1XB, Max, Avg, BFE (Betfair Exchange) | same with C | as above plus BFE | as above plus BFE |
| 2025/26 | PS (2,267 of 5,451 matches, stale), B365, BFD, BMGM, BV, BW, CL, LB, Max, Avg, BFE | same with C | Pinnacle partial and stale | Pinnacle partial and stale |
| 2026/27 (to 26 Oct 2026) | B365, BFD, BV, BW, PP, SKB, Max, Avg, BFE. No Pinnacle. HxG/AxG appear for the first time (1,357 matches) | same with C | B365, Max, Avg, BFE | B365, Max, Avg, BFE |

Coverage is complete across all 16 main leagues from 2019/20 (5,200 to 5,712 matches a season; 5,158 to 5,667 with Pinnacle pre-match).

Worldwide extras (`data/extra/<CODE>.csv`, 2012 onwards): closing prices only. PSCH/PSCD/PSCA, MaxCH.., AvgCH.. for every league; BFECH.. from 2024; B365CH.. from 2025. No pre-match prices, no totals, no handicaps. About 4,300 to 4,750 matches a year (`out/columns_extra.txt`).

Rows used: 129,941 matches with a usable Pinnacle closing 1X2 price (2 March 2012 to 22 July 2025).

### 1.3 Three data problems found and how they were handled

1. **Pinnacle is unreliable from 23 July 2025.** The source says: "Since 23/07/2025 Pinnacle's public API for odds delivery has become unreliable meaning their odds are systematically out of date relative to odds for other bookmakers, including both the pre-closing and closing odds." The data agree (`out/pinnacle_staleness.txt`): before that date Pinnacle's close beats the market average close by 6.5e-4 log-loss [3.2, 9.8] (main 16, 16,688 matches from July 2022); after it the advantage is gone (+1.2e-4 [-15.0, +17.3], 2,280 matches), Pinnacle's own pre-match to close move shrinks from 1.98 to 1.59 points and its distance from the average close grows from 0.52 to 0.90 points. Every Pinnacle price from 23 July 2025 is dropped in this study (2,282 main closing rows, 1,686 extra closing rows).
2. **The market maximum contains errors.** 103 Asian handicap "maximum" away prices of 22.00 in late November 2025, and 1X2 maxima far from every other price (for example a 4.75 against an average of 2.68). A maximum is treated as suspect when it is more than 25% above the market average and also more than 2 points of implied probability away from it, or more than double the average (1X2), or more than 15% above the average (two-way markets). That removes 131 of 99,477 pre-match 1X2 prices and 407 closing prices in the main 16. Results are shown cleaned; the raw versions are in `out/s3.txt`.
3. **The market maximum changed composition.** Its book sum (1.000 means no margin) was 1.005 to 1.012 from 2019/20 to 2023/24, then 1.018, 1.032, 1.036 in the following three seasons (`out/max_composition.txt`). In the earlier seasons it is the best of a wide Oddsportal panel; later it is close to the best of the listed books plus the exchange.

## 2. Reproducing the product's model

`build_dataset.py` imports the product's own functions unchanged (`load_club_matches`, `compute_elo`, `compute_strengths`, `fit_elo_goals`, `score_matrix`) and never reads or writes the store cache.

- **Elo.** The reproduced pre-match Elo gap equals the product's stored `pre_elo_diff` on all 182,054 matched rows (maximum absolute difference 0.0), checked against `data/store_cache.pkl`.
- **Elo to goals map.** The product fits it once on all club matches since 2008, which looks ahead for historical matches. Here it is refitted every 1 July on data before that date. The last fit (a 0.275, b 0.655, c 0.213, e 0.646) matches the product's (0.2765, 0.6548, 0.2155, 0.6444).
- **Attack and defence strengths.** `compute_strengths(ref_date=match date)` is called for every one of 4,786 match days, so each match only sees earlier results.
- **Blend.** 75% Elo and 25% strengths, geometric, clipped to [0.15, 4.5], then the product's Dixon-Coles matrix (rho -0.10) for 1X2, over 2.5 and the goal-difference distribution used for Asian handicaps.

Shortcuts, all documented:

1. **No xG blend.** The product mixes Understat xG strengths (55%) into the strengths part for 126 clubs. Only today's snapshot of that file exists, so it cannot be replayed historically. It touches the 25% strengths part of the top five leagues only.
2. **Internal Elo instead of ClubElo.** Live predictions read a club's rating from a ClubElo snapshot (`elo_global`), while the Elo to goals map is fitted on the product's internal Elo. ClubElo's API (`api.clubelo.com`) did not answer from this machine on 2026-12-10 (three attempts, 60 to 75 second timeouts), so the historical ClubElo variant could not be built. Two measured sensitivities on 16,693 recent main-league matches (`out/s6.txt`):
   - In the cached store, ClubElo gaps inside a league are 0.81 times the internal gaps (318 clubs, correlation 0.91). Shrinking the rating gap to 0.81 costs +37.1e-4 log-loss [29.5, 44.7]. The live product is therefore probably less sharp than the reproduction on this count, unless ClubElo ratings are better enough to compensate, which could not be tested.
   - Ratings frozen 30, 60, 100 days before the match cost +19.5e-4 [12.8, 26.2], +24.7e-4 [15.5, 34.0], +39.8e-4 [28.0, 51.6]. The ClubElo file in the repo is dated 2026-08-30.
   - The reproduced model is under-confident (calibration exponent 1.106, se 0.021). Stretching the rating gap by 1.2 improves log-loss by 10.5e-4 [2.3, 18.7]. Even then the gap to the close is 196e-4.
3. **No match context, absences or lineups.** These are user inputs in the product.
4. **Scanner consensus.** The scanner takes the median of each book's de-vigged probability. The files carry the market average price, so the consensus is the average price with the margin removed.

## 3. Pinnacle closing odds under different de-vig methods

Script `s1_calibration.py`, output `out/s1.txt`. The calibration exponent gamma is fitted so that `p^gamma` (renormalised) matches results: 1 is calibrated, above 1 means favourites win more often than stated.

### 3.1 Accuracy by method

| Sample | n | Proportional | Additive | Power | Shin | Power minus proportional (1e-4) |
|---|---|---|---|---|---|---|
| All 32 leagues, 2012 onwards | 129,941 | 0.99607 | 0.99582 | 0.99581 | 0.99586 | -2.6 [-3.5, -1.7] |
| All 32, recent | 33,306 | 0.99253 | 0.99205 | 0.99204 | 0.99214 | -4.9 [-7.0, -2.9] |
| Main 16, recent | 16,693 | 0.97979 | 0.97922 | 0.97922 | 0.97933 | -5.7 [-8.7, -2.7] |
| Top five, recent | 5,330 | 0.96284 | 0.96231 | 0.96236 | 0.96242 | -4.8 [-9.7, +0.2] |
| Second tiers, recent | 6,165 | 1.03610 | 1.03596 | 1.03594 | 1.03598 | -1.6 [-4.8, +1.6] |
| Other European, recent | 5,198 | 0.93038 | 0.92927 | 0.92923 | 0.92949 | -11.5 [-18.8, -4.1] |
| Extras, recent | 16,613 | 1.00534 | 1.00494 | 1.00492 | 1.00501 | -4.2 [-6.9, -1.4] |

Power beats proportional in 23 of 32 leagues on recent data. Additive and power are indistinguishable on accuracy; additive needs clipping because it can go negative on extreme longshots. Shin sits between proportional and power.

Calibration exponent (recent, all leagues): proportional 1.077 (se 0.014), Shin 1.044, additive 1.032, power 1.030 (se 0.013). By tier under power: top five 1.044, second 1.010, other European 1.075, extras 1.010. Some favourite-longshot bias survives every method.

Mean Pinnacle closing margin, recent: top five 2.77%, second tiers 3.28%, other European 3.57%, extras 3.57%.

### 3.2 Favourite-longshot bias (every outcome is one observation, all leagues)

| Pinnacle closing odds | n (2012 on) | Observed | Proportional | Power | Blind ROI at the close | n (recent) | Observed | Power | Blind ROI (recent) |
|---|---|---|---|---|---|---|---|---|---|
| 1.00 to 1.25 | 3,988 | 85.2% | 82.6% | 84.6% | -0.2% | 1,130 | 85.1% | 84.7% | -0.7% |
| 1.25 to 1.5 | 12,733 | 72.5% | 70.3% | 71.5% | +0.0% | 3,245 | 73.6% | 71.4% | +1.4% |
| 1.5 to 1.8 | 25,134 | 59.5% | 58.8% | 59.6% | -1.9% | 6,460 | 60.0% | 59.4% | -0.8% |
| 1.8 to 2.2 | 37,765 | 49.2% | 48.7% | 49.2% | -1.8% | 9,808 | 49.2% | 49.2% | -2.2% |
| 2.2 to 2.7 | 44,955 | 40.1% | 40.1% | 40.3% | -2.9% | 11,478 | 39.4% | 40.2% | -4.7% |
| 2.7 to 3.3 | 71,220 | 32.2% | 32.1% | 32.0% | -2.5% | 18,602 | 32.2% | 32.0% | -2.8% |
| 3.3 to 4 | 97,297 | 27.1% | 27.1% | 26.9% | -3.2% | 24,072 | 27.0% | 26.7% | -2.9% |
| 4 to 5 | 45,449 | 21.4% | 22.1% | 21.8% | -6.2% | 12,296 | 21.3% | 21.6% | -6.7% |
| 5 to 7 | 29,976 | 16.1% | 16.9% | 16.4% | -7.5% | 7,750 | 15.6% | 16.3% | -10.8% |
| 7 to 10 | 12,836 | 11.5% | 12.0% | 11.3% | -7.2% | 3,052 | 10.3% | 11.1% | -17.6% |
| 10 to 15 | 5,418 | 7.0% | 8.3% | 7.5% | -17.8% | 1,332 | 6.2% | 7.2% | -27.5% |
| above 15 | 3,052 | 3.3% | 4.9% | 4.2% | -36.8% | 693 | 2.9% | 3.8% | -46.9% |

The proportional method overstates every outcome priced above 4.0 (z from -3.6 to -5.1 on the full sample) and understates short favourites (z +4.7 and +5.8). Power removes most of it; outcomes above 10.0 are still overstated a little (z -1.4 and -2.8). Backing short favourites at Pinnacle's own closing price roughly breaks even; backing longshots loses 18% to 47%.

### 3.3 Draws

Draws happened in 26.40% of recent matches against 25.90% implied under power and 26.21% under proportional. With the favourite-longshot slope fitted alongside, the draw needs a logit intercept of +0.049 (se 0.014) on recent data and +0.030 (se 0.007) from 2012: draws are slightly underpriced by Pinnacle's close, consistently. It is small. Blind returns at the Pinnacle close on recent data: home -3.9%, draw -3.2%, away -7.5%. At the pre-match market maximum from 2019/20 the draw returns +0.2% [-1.7, +2.1]; at the best named sportsbook -3.1% [-4.9, -1.3]. Not a strategy at prices a mainstream customer gets. Per league, the draw residual exceeds two standard errors in 4 of 32 leagues (1.6 expected by chance).

### 3.4 Sharpness of each price (same 33,070 matches, main 16, 2019/20 to 2024/25, power)

| Price | Mean margin | Log-loss | Minus Pinnacle close (1e-4) |
|---|---|---|---|
| Pinnacle close | 3.16% | 0.98746 | 0 |
| Market average close | 5.64% | 0.98781 | +3.5 [1.2, 5.8] |
| Market maximum close | -0.03% | 0.98785 | +3.9 [0.9, 6.9] |
| Bet365 close | 6.11% | 0.98867 | +12.1 [8.2, 16.1] |
| Pinnacle pre-match | 3.54% | 0.99107 | +36.2 [27.1, 45.2] |
| Market average pre-match | 5.79% | 0.99135 | +38.9 [29.8, 48.0] |
| Bet365 pre-match | 6.10% | 0.99206 | +46.0 [36.4, 55.7] |

Two things matter for design. First, timing dominates the choice of book: any closing price beats any pre-match price by about 35e-4, ten times the gap between Pinnacle and the consensus. Second, in a log-linear pool of Pinnacle and the market average, Pinnacle takes all the weight (recent, main 16, closing: 1.83 (se 0.36) against -0.79; pre-match 1.67 against -0.63). A power-de-vigged consensus is a usable second choice (3.5e-4 worse), not an equal.

### 3.5 Two-way markets (main 16, 2019/20 to 2024/25)

- **Over/under 2.5**, 33,198 matches, mean Pinnacle closing margin 3.38%. Log-loss: proportional 0.67091, power 0.67079. Calibration exponent: proportional 1.074 (se 0.029), power 1.011 (se 0.027). Overs happened 50.24% against 49.96% implied. Blind returns at the close: over -2.9%, under -4.2%.
- **Asian handicap**, 33,260 matches, mean Pinnacle closing margin 2.55%. Blind returns at the close: home side -3.2% [-4.2, -2.3], away side -0.9% [-1.9, +0.0]. At proportional fair odds the away side returns +1.2% [+0.3, +2.2] and the home side -1.2%. This is the same draw effect seen in 3.3 (a draw beats a home favourite's handicap). The home line moved between the snapshot and the close in 38.3% of matches.

## 4. The model against the market

Script `s2_model_vs_market.py`, output `out/s2.txt`.

### 4.1 Accuracy on the same matches (recent, Pinnacle closing price, power)

| Group | n | Base rates | Model | Pinnacle close | Model minus market | Brier model | Brier market | Top pick right, model | Top pick right, market | Share of market skill |
|---|---|---|---|---|---|---|---|---|---|---|
| All 32 | 33,306 | 1.0730 | 1.0139 | 0.9920 | +0.0219 [0.0198, 0.0239] | 0.6071 | 0.5925 | 49.4% | 51.0% | 73% |
| Main 16 | 16,693 | 1.0728 | 0.9999 | 0.9792 | +0.0206 [0.0180, 0.0233] | 0.5975 | 0.5835 | 50.7% | 52.3% | 78% |
| Top five | 5,330 | 1.0725 | 0.9840 | 0.9624 | +0.0217 [0.0171, 0.0262] | 0.5867 | 0.5720 | 52.9% | 54.7% | 80% |
| Second tiers | 6,165 | 1.0764 | 1.0542 | 1.0359 | +0.0183 [0.0139, 0.0227] | 0.6353 | 0.6229 | 45.5% | 46.9% | 55% |
| Other European | 5,198 | 1.0658 | 0.9516 | 0.9292 | +0.0224 [0.0176, 0.0271] | 0.5637 | 0.5487 | 54.7% | 56.4% | 84% |
| Extras | 16,613 | 1.0730 | 1.0280 | 1.0049 | +0.0231 [0.0200, 0.0261] | 0.6168 | 0.6015 | 48.0% | 49.6% | 66% |

The Elo-only version (what the product's own report card scores) is within 0.001 of the blend everywhere. The model has lower log-loss than the close in 0 of 32 leagues on recent data. Against pre-match prices on 16,656 recent main-league matches: model 0.9997, Pinnacle pre-match 0.9829, market average pre-match 0.9833, Bet365 pre-match 0.9840. The model is 0.016 behind even the softest pre-match price.

The same holds from 2012 (129,193 matches): model 1.0166, close 0.9957.

### 4.2 The weight the model deserves

**Log-linear pool** `p proportional to market^a x model^b`, fitted by maximum likelihood (recent data; b is the model's weight):

| Market price | All | Main 16 | Top five | Second | Other European | Extras |
|---|---|---|---|---|---|---|
| Pinnacle close | -0.080 (se 0.034) | -0.130 (0.052) | -0.220 (0.097) | -0.093 (0.086) | -0.121 (0.090) | -0.047 (0.046) |
| Market average pre-match | n/a | -0.134 (0.048) | -0.263 (0.091) | -0.113 (0.078) | -0.070 (0.084) | n/a |

The weight is negative in every cell. From 2012 it is -0.097 (se 0.018, z -5.5, 129,193 matches) and it survives adding a curvature term for the market's own favourite-longshot bias. In plain terms: when the model rates an outcome 10 or more points above the market, the outcome happens 1.2 points less often than the market says (26.7% implied, 25.5% observed, 17,530 outcomes); when the model is 10 or more points below, it happens 1.1 points more often (56.5% implied, 57.6% observed, 25,421 outcomes). The market knows what the ratings know and has not moved quite far enough away from them.

**Walk-forward** (weights fitted on all earlier seasons, scored on the next one, test seasons 2019 onwards). The fitted model weight never left the range -0.07 to -0.21 in any tier or season. Out-of-sample log-loss of the pool minus the market alone, recent test seasons: all leagues -1.1e-4 [-2.9, +0.7]; main 16 -2.4e-4 [-4.7, -0.05]; top five -4.1e-4 [-8.1, -0.1]; second tiers -0.9e-4 [-4.8, +3.0]; other European -2.3e-4 [-6.5, +1.8]; extras +0.2e-4 [-2.5, +2.9]. Any gain comes from a negative weight on the model, and it is tiny.

**Linear pool** `w x market + (1 - w) x model`, the scanner's form:

| Market price, window | Group | n | Cost of w = 0.75 in log-loss (1e-4) | Cost in Brier (1e-4) | Best w |
|---|---|---|---|---|---|
| Pinnacle close, recent | All 32 | 33,306 | +21.8 [16.7, 26.9] | +13.1 [9.7, 16.4] | 1.00 |
| | Top five | 5,330 | +26.6 [14.9, 38.3] | +17.4 [9.7, 25.1] | 1.00 |
| | Second tiers | 6,165 | +17.0 [5.9, 28.1] | +10.5 [3.0, 17.9] | 1.00 |
| | Other European | 5,198 | +27.1 [15.1, 39.2] | +17.2 [9.5, 25.0] | 1.00 |
| | Extras | 16,613 | +20.4 [12.8, 28.1] | +11.4 [6.3, 16.4] | 1.00 |
| Market average pre-match (proportional), 2022/23 to Oct 2026 | Main 16 | 23,497 | +18.8 [14.2, 23.4] | +12.7 [9.6, 15.9] | 1.00 |

Chosen walk-forward on earlier seasons, the best linear market weight is 1.00 in every tier for every test season from 2019 to 2026.

**The scanner's own evidence, re-measured.** The comment above `FITTED_MARKET_WEIGHT = 0.75` in `backend/bestbets.py` says the blend was fitted on 10,205 matches (July 2024 to June 2025), validated on 4,227 (July 2025 to January 2026), that "0.75 costs only +0.0008" Brier and that this is "within measurement noise". Using the price column the product stores, the sample sizes reproduce exactly (`out/s7.txt`). On the fit window the Brier cost is +11.9e-4 [6.4, 17.3]; on the validation window +6.5e-4 [-2.0, +15.0]; on July 2022 to January 2026 (35,174 matches) +12.3e-4 [9.3, 15.2]. The small validation window cannot see the cost; three and a half seasons can. Best weight 1.00 in each.

**Over/under 2.5** (main 16). Recent log-loss: base rates 0.6929, model 0.6836, Pinnacle close 0.6704 (16,640 matches). Model weight beside the close: -0.224 (se 0.089) from 2019/20, -0.153 (se 0.125) recent. The 75/25 blend costs +13.9e-4 [8.4, 19.4]. The model's mean over probability is 49.3% against 51.2% observed and 50.4% implied.

**Answer.** The 75/25 blend is not supported in any tier, for 1X2 or totals. The data support 100/0.

## 5. The top-down strategy

Scripts `s3_topdown.py`, `s3b_topdown_realistic.py`, `s7_extras.py`. Rule: bet an outcome when `price x fair probability - 1 >= t`, where the fair probability is Pinnacle's price from the same snapshot with the margin removed by the power method.

### 5.1 1X2 pre-match, main 16, 2019/20 to 2024/25 (33,159 matches)

| Price taken | Threshold | Bets | Win rate | Avg odds | Claimed edge | ROI | 95% interval | Mean CLV | Recent bets | Recent ROI |
|---|---|---|---|---|---|---|---|---|---|---|
| Market maximum (cleaned) | every outcome | 99,346 | 33.4% | 3.78 | -1.6% | -1.9% | [-2.4, -1.4] | -1.6% | | |
| | 0% | 28,379 | 41.4% | 3.15 | 1.8% | +1.6% | [+0.0, +3.1] | +1.3% | 11,741 | +3.3% [+0.8, +5.8] |
| | 1% | 16,696 | 39.5% | 3.41 | 2.8% | +1.9% | [-0.3, +4.2] | +2.0% | 6,533 | +2.7% [-0.9, +6.3] |
| | 2% | 9,226 | 36.1% | 3.82 | 3.9% | +2.5% | [-0.8, +5.9] | +2.6% | 3,398 | +2.8% [-2.8, +8.4] |
| | 3% | 5,102 | 32.5% | 4.34 | 5.0% | +2.6% | [-2.4, +7.6] | +3.2% | 1,854 | +5.5% [-2.8, +13.9] |
| | 5% | 1,706 | 27.7% | 5.68 | 7.4% | +5.8% | [-4.8, +16.4] | +3.7% | 643 | +0.2% [-15.9, +16.3] |
| Best named sportsbook | every outcome | 99,477 | 33.3% | 3.66 | -4.5% | -4.8% | [-5.3, -4.3] | -4.4% | | |
| | 0% | 9,129 | 40.8% | 3.46 | 2.1% | +2.9% | [-0.3, +6.1] | +0.9% | 3,809 | +4.6% [-0.2, +9.5] |
| | 1% | 4,996 | 36.1% | 4.00 | 3.5% | +2.1% | [-2.6, +6.8] | +1.6% | 2,003 | +3.8% [-3.7, +11.3] |
| | 2% | 2,932 | 32.0% | 4.51 | 4.9% | +0.5% | [-6.1, +7.1] | +2.3% | 1,084 | +0.5% [-10.4, +11.4] |
| | 3% | 1,831 | 30.3% | 4.97 | 6.4% | +2.6% | [-6.4, +11.5] | +3.4% | 670 | +4.3% [-10.7, +19.4] |
| | 5% | 840 | 29.6% | 5.85 | 9.5% | +6.7% | [-7.4, +20.7] | +5.3% | 294 | +5.3% [-19.6, +30.2] |
| Bet365 only | 0% | 3,749 | 35.5% | 3.70 | 2.0% | +6.2% | [+0.7, +11.6] | +0.2% | 1,632 | +11.0% [+2.7, +19.3] |
| | 2% | 1,294 | 27.0% | 4.46 | 4.3% | +1.8% | [-8.4, +12.1] | +0.7% | 471 | +4.5% [-13.0, +22.1] |

"Best named sportsbook" is the highest price among the mainstream books listed by name in each file (Bet365, bwin, Interwetten, William Hill, VC Bet to 2023/24; Bet365, bwin, Betfair sportsbook, William Hill in 2024/25), never Pinnacle, the exchange or 1xBet. 4.9 books per match on average. The best named price on flagged bets was Bet365 42%, William Hill 18%, VC Bet 16%, Interwetten 13%, bwin 8%.

Reading the table honestly:

- The sign is positive almost everywhere and the size is in line with the claim. Across all outcomes the slope of profit on claimed edge is 0.96 (se 0.28) at the maximum and 1.01 (se 0.32) at the named best price: the fair price is unbiased.
- Only the widest rules reach significance at the maximum. At the named books nothing does: 2,932 bets at average odds 4.5 give an interval of plus or minus 6.6 points, which cannot tell a true +2% from zero.
- Flagged bets beat the close: 66% of maximum-price bets at 2% and above had positive CLV, mean +2.6%.
- By season at the maximum, 2% rule: 2019 -4.0%, 2020 +4.6%, 2021 +5.0%, 2022 +3.3%, 2023 +3.1%, 2024 -1.7%. By league: 9 of 16 positive, 1 above two standard errors. Named best price by league: 9 of 16 positive, none beyond two standard errors either way. No league effect.
- By tier (named best, 2%): top five -1.4%, second tiers +0.3%, other European +2.0%. All noise.

### 5.2 Odds range matters

At the 2% rule, 2019/20 to 2024/25:

| Odds | Market maximum: bets, ROI | Best named sportsbook: bets, ROI |
|---|---|---|
| 1 to 2 | 1,683, +4.7% [+1.0, +8.5] | 405, +5.8% [-1.5, +13.0] |
| 2 to 3.5 | 3,869, +6.7% [+2.3, +11.1] | 1,141, +0.4% [-7.6, +8.5] |
| 3.5 to 6 | 2,734, -4.2% [-10.6, +2.2] | 796, -1.3% [-13.7, +11.2] |
| above 6 | 1,027, -1.7% [-20.4, +17.0] | 590, -0.7% [-23.7, +22.4] |

Realised return minus claimed edge, every outcome, by odds: the only band clearly off is 7 to 10, at -10.8 points [-18.6, -3.0] (named best) and -8.8 points [-16.8, -0.8] (maximum). This matches section 3.2: even the power method leaves longshots a little overstated. With an odds cap of 4.0 and edges of 10% and above set aside as probable errors:

| Rule | Bets | Win rate | Avg odds | ROI | Mean CLV | Recent bets, ROI |
|---|---|---|---|---|---|---|
| Maximum, edge 2% to 10%, odds up to 4 | 7,207 | 41.6% | 2.80 | +4.1% [+1.1, +7.2] | +2.6% | 2,567, +6.6% [+1.3, +12.0] |
| Maximum, edge 0% to 10%, odds up to 4 | 24,285 | 45.5% | 2.55 | +2.4% [+1.0, +3.8] | +1.3% | 10,048, +4.3% [+2.0, +6.7] |
| Named best, edge 0% and above, odds up to 4 | 7,338 | 46.5% | 2.55 | +2.9% [+0.1, +5.7] | +0.9% | 3,076, +4.2% [-0.2, +8.5] |
| Named best, edge 2% to 10%, odds up to 4 | 1,852 | 39.7% | 2.82 | -0.7% [-6.8, +5.3] | +1.9% | 670, -0.2% [-10.5, +10.0] |

The odds cap was chosen after looking at the split, so treat its extra return as a hypothesis. It is supported by an independent fact (the longshot bias in 3.2) but it has not been tested on fresh data.

How often: at the named books a 2% to 10% edge appears on 8.2 bets per 100 matches (8.1% of matches); with the odds cap 5.6 per 100. At the maximum, 27 per 100.

### 5.3 At the close

| Price taken (against Pinnacle closing no-vig) | Sample | Threshold | Bets | ROI | Claimed |
|---|---|---|---|---|---|
| Closing maximum, cleaned | Main 16, 2019/20 to 2024/25 | 0% | 40,769 | +2.6% [+1.4, +3.9] | 2.7% |
| | | 2% | 19,580 | +3.3% [+1.2, +5.5] | 4.7% |
| | | 5% | 6,390 | +5.8% [+1.3, +10.2] | 7.9% |
| Closing maximum, raw | All 32, 2019 to July 2025 | 2% | 34,039 | +4.3% [+2.7, +6.0] | 5.6% |
| Best named sportsbook close | Main 16, 2019/20 to 2024/25 | 0% | 13,526 | +3.3% [+0.8, +5.7] | 3.0% |
| | | 2% | 5,844 | +5.7% [+1.5, +9.9] | 5.8% |
| | | 5% | 2,191 | +10.7% [+3.1, +18.4] | 10.1% |
| | Recent | 2% | 1,868 | +11.7% [+4.1, +19.2] | 5.3% |
| Bet365 close only | Main 16, 2019/20 to 2024/25 | 2% | 1,271 | +7.0% [-3.3, +17.3] | 4.4% |

Closing maximum, 2% rule, by tier (all 32 leagues): top five +1.9% [-1.8, +5.6] on 8,284 bets, second tiers +4.1% [+0.4, +7.8] on 5,868, other European +6.9% [+2.7, +11.2] on 5,764, extras +4.8% [+2.3, +7.3] on 14,123. By season from 2012: positive in 12 of 14.

The closing comparison is the strongest evidence in the study that a price above the sharp no-vig price is worth roughly its face value. It is also the hardest to act on: these are prices at slower books in the last minutes, the bets are limited and such accounts get restricted. Nothing in the files measures either.

### 5.4 Over/under 2.5 and Asian handicap (main 16, 2019/20 to 2024/25)

| Market, price taken | Threshold | Bets | Win rate | Avg odds | ROI | Claimed | Mean CLV |
|---|---|---|---|---|---|---|---|
| O/U 2.5, pre-match maximum (cleaned) | 0% | 11,534 | 54.9% | 1.89 | +1.4% [-0.3, +3.1] | 1.2% | +1.5% |
| | 1% | 5,028 | 54.8% | 1.93 | +2.9% [+0.2, +5.5] | 2.3% | +2.6% |
| | 2% | 2,073 | 54.3% | 1.99 | +4.7% [+0.4, +9.1] | 3.4% | +3.3% |
| | 3% | 873 | 54.4% | 2.10 | +8.9% [+1.9, +15.9] | 4.8% | +4.6% |
| O/U 2.5, closing maximum (cleaned) | 2% | 8,839 | 52.7% | 2.03 | +3.6% [+1.5, +5.6] | 4.0% | |
| O/U 2.5, Bet365 pre-match | 2% | 81 | 44.4% | 2.75 | +9.1% [-20.5, +38.7] | 7.9% | +4.7% |
| AH, pre-match maximum (cleaned) | 0% | 14,575 | 51.9% | 1.98 | +2.7% [+1.3, +4.1] | 1.1% | -0.0% |
| | 2% | 2,324 | 53.4% | 2.00 | +6.6% [+3.0, +10.2] | 3.2% | +1.6% |
| AH, closing maximum (cleaned) | 2% | 9,105 | 50.5% | 2.04 | +2.6% [+0.8, +4.4] | 4.4% | |
| AH, Bet365 pre-match | 2% | 107 | 53.7% | 2.04 | +7.8% [-8.8, +24.4] | 5.4% | +2.7% |

(For handicaps "win rate" counts a half win as 0.75 and a push as 0.5.)

- Totals behave like 1X2: realised close to claimed, intervals just clear of zero at the maximum.
- The pre-match Asian handicap result is too good (realised twice the claim, CLV near zero on the widest rule) and is driven by away sides (+9.3% [+4.3, +14.4] against +3.7% for home sides). Part of it is the away-side bias of section 3.5. Part may be the maximum being quoted at a line that differs from Pinnacle's. Do not rely on it.
- Bet365 alone offers a totals or handicap price above Pinnacle's fair price about once in 400 matches. Too few bets to judge. For these markets the files have no other named book.

### 5.5 Which de-vig method flags honest bets (1X2 pre-match maximum, 2019/20 to 2024/25)

| Method | Bets at 2% and above | Avg odds | ROI | Mean CLV | Realised minus claimed, all outcomes | Slope of profit on claim |
|---|---|---|---|---|---|---|
| Proportional | 13,080 | 6.26 | -1.3% [-5.0, +2.5] | +0.2% | -1.10 points | 0.65 (se 0.29) |
| Shin | 9,482 | 4.53 | +1.6% [-2.1, +5.3] | +2.4% | -0.15 points | 0.99 (se 0.29) |
| Power | 9,313 | 3.90 | +2.2% [-1.1, +5.6] | +2.7% | +0.06 points | 0.96 (se 0.28) |
| Additive | 9,208 | 3.85 | +2.6% [-0.8, +6.0] | +2.6% | -0.06 points | 0.97 (se 0.27) |

The proportional method flags 40% more bets, the extra ones being longshots with no closing value. It matters more when the anchor is the consensus, whose margin is twice Pinnacle's (`out/s6.txt`, 40,070 matches, best named sportsbook price against the market average):

| Consensus de-vig | Rule | Bets | Avg odds | ROI | Mean CLV |
|---|---|---|---|---|---|
| Proportional (as shipped) | the scanner's bar | 7,173 | 8.35 | -5.2% [-11.1, +0.6] | -2.9% |
| Shin | the scanner's bar | 2,201 | 4.79 | -3.8% [-11.6, +4.0] | +3.0% |
| Power | the scanner's bar | 2,149 | 3.80 | -3.0% [-9.7, +3.6] | +3.4% |
| Power | edge 0% and above | 5,369 | 3.50 | +0.2% [-3.8, +4.2] | +1.7% |

With the consensus as anchor the power method turns clearly negative closing value into positive closing value. The return is still not distinguishable from zero at named books.

### 5.6 Were the maximum prices obtainable?

- Named books against the maximum (`out/max_composition.txt`): the best of the named books equalled the maximum for 16% of prices in 2023/24 and 20% in 2024/25, and was 3.1% and 2.8% lower on average. By 2025/26 it equals the maximum 69% of the time (the maximum is now built from fewer books).
- Who quoted the flagged maximum in 2024/25 (966 flagged prices): 1xBet 44.1%, Betfair Exchange 13.7% (before commission), Bet365 10.9%, Betfair sportsbook 9.6%, William Hill 3.1%, bwin 1.4%, none of the listed books 30.1%.
- Price haircut on the 2% rule (9,313 raw bets): full maximum +2.2% [-1.1, +5.6]; 1% worse +1.2%; 2% worse +0.2%; 3% worse -0.8%.
- The same flagged bets settled at other prices: Bet365 -4.4% [-7.5, -1.4], market average -5.6%, Pinnacle -5.4%. The maximum is 6.7% to 7.7% better than those on the flagged bets.
- Not in the data at all: stake limits, account restriction, whether the price was still there when a customer clicked.

The maximum-price results are an upper bound on a world with access to every book. The named-book results are the realistic case.

### 5.7 The exchange as anchor

On the one clean season with both (2024/25, 5,481 matches), the Betfair Exchange closing price, normalised (mean book sum 1.0065), scores 0.9822 against Pinnacle's 0.9819: difference +2.8e-4 [-3.7, +9.3]. The exchange close is as sharp. Best named sportsbook close against the exchange closing fair price, 2024/25 to October 2026 (11,938 matches): 2% rule 925 bets, +2.2% [-8.1, +12.6], claimed 4.4%. The pre-match exchange snapshot is a poor anchor: its book sum averages 1.0205 (thin, days ahead) and bets flagged against it have negative closing value (-1.5% at the 2% rule).

## 6. Closing line value and return

Script `s4_clv.py`, output `out/s4.txt`. Main 16, 2019/20 to 2024/25, every outcome of every match at each pre-match price (no selection).

| Price taken | Outcomes | Mean CLV | Share with CLV above 0 | ROI of all | ROI when CLV above 0 | ROI when CLV at or below 0 | Slope of profit on CLV | Intercept |
|---|---|---|---|---|---|---|---|---|
| Pinnacle pre-match | 99,471 | -4.3% | 29.8% | -4.7% | +4.0% [+2.4, +5.7] | -8.4% | 0.91 (se 0.10) | -0.13% |
| Market average pre-match | 99,774 | -6.8% | 20.1% | -7.1% | +3.5% [+1.6, +5.4] | -9.8% | 0.91 (0.10) | -0.26% |
| Bet365 pre-match | 99,582 | -6.8% | 21.3% | -7.1% | +5.0% [+3.0, +6.9] | -10.3% | 1.00 (0.10) | +0.14% |
| Best named sportsbook | 99,771 | -4.4% | 29.9% | -4.7% | +4.7% [+3.1, +6.3] | -8.8% | 1.01 (0.09) | +0.09% |
| Market maximum (cleaned) | 99,640 | -1.6% | 44.6% | -1.9% | +5.8% [+4.5, +7.2] | -8.1% | 1.01 (0.10) | +0.11% |

Return by CLV band at the best named sportsbook price:

| CLV | Bets | ROI | Mean CLV |
|---|---|---|---|
| below -10% | 23,188 | -19.3% | -17.4% |
| -10% to -6% | 15,471 | -8.0% | -7.8% |
| -6% to -4% | 9,955 | -3.9% | -5.0% |
| -4% to -2% | 10,877 | -1.5% | -3.0% |
| -2% to 0% | 10,413 | +0.7% | -1.0% |
| 0% to 2% | 8,863 | -1.0% | +1.0% |
| 2% to 4% | 6,479 | +3.2% | +2.9% |
| 4% to 6% | 4,451 | +2.7% | +4.9% |
| 6% to 10% | 5,032 | +6.4% | +7.7% |
| above 10% | 5,042 | +16.6% | +17.9% |

Findings:

- **One point of CLV is one point of expected return.** Slope 0.91 to 1.01, intercept within 0.3 points of zero, on about 100,000 outcomes per price. Same for totals (slope 1.08, se 0.10 at Pinnacle's pre-match price; 1.10 at Bet365's). For Asian handicaps on the 62% of matches where the line did not move the slope is 0.63 (se 0.11); the matches where the line moved, which carry the big CLV, are excluded, so this understates it.
- **Bets that beat the close win in every tier, side and season.** Named best price, CLV above 0: top five +2.6%, second tiers +3.7%, other European +8.2%; home +4.3%, draw +3.7%, away +6.0%; every season 2019 to 2024 positive (+2.6% to +7.9%).
- **CLV is known only afterwards.** It is a scoring rule, not a selection rule. What it gives the product is a fast, honest report card.
- **Noise.** One 1X2 bet at average odds 3.66 has a return standard deviation of 1.58 units; its CLV has a standard deviation of 10.1%. To pin ROI to plus or minus 2 points from results takes about 24,000 bets (8,600 at odds below 2.5; 59,000 at odds above 5). To pin mean CLV to plus or minus 1 point takes about 400.
- **The move is information.** Between the snapshot and the close, Pinnacle's fair probability moves 2.04 points on average (more than 2 points for 38% of outcomes). The slope of results on the move is 1.02 (se 0.06), and in a pool of the two prices the close takes 1.02 and the earlier price 0.00 (se 0.07). An earlier price has nothing the close lacks.
- **Decay of a flagged edge.** For top-down bets at the named best price, CLV is about 0.81 x claimed edge - 0.71 points (se of slope 0.02). A 2% pre-match edge is worth about 0.9% by the close, a 3% edge about 1.7%.

## 7. Where the model beats the market

Script `s5_model_edge.py`, output `out/s5.txt`. Short answer: nowhere in this data.

### 7.1 The scanner's rule as shipped

`p = w x consensus + (1 - w) x model`; value when `p x best price - 1` exceeds 1% (2.5% for outcomes under 25%). Consensus is the market average with the margin removed proportionally, as the scanner does. Main 16, 2019/20 to October 2026, 40,070 matches.

| Best price taken | Market weight w | Bets | Avg odds | ROI | Mean CLV | Recent bets (2022/23 on), ROI |
|---|---|---|---|---|---|---|
| Best named sportsbook | 1.0 | 7,173 | 8.35 | -5.2% [-11.1, +0.6] | -2.9% | 3,243, -10.5% |
| | 0.9 | 10,456 | 7.48 | -7.2% [-11.7, -2.7] | -4.1% | 4,973, -11.3% |
| | **0.75 (shipped)** | **19,210** | **5.90** | **-7.3% [-10.2, -4.4]** | **-5.3%** | **9,963, -10.2% [-14.1, -6.3]** |
| | 0.5 | 32,097 | 4.92 | -7.5% [-9.5, -5.6] | -5.6% | 17,900, -9.2% |
| | 0.0 (model alone) | 44,998 | 4.42 | -7.4% [-9.0, -5.9] | -5.5% | 26,148, -9.0% |
| Market maximum (cleaned) | 0.75 | 38,040 | 5.24 | -5.8% [-7.6, -3.9] | -2.4% | 19,837, -7.9% |
| Bet365 | 0.75 | 11,247 | 5.49 | -7.2% [-10.9, -3.4] | -6.6% | 5,938, -11.3% |

Of the 19,210 bets flagged at the shipped weight, 5,404 would also be flagged by the consensus alone (ROI -2.5% [-9.6, +4.6]) and 13,806 are flagged only because of the model (ROI -9.1% [-12.2, -6.1], CLV -6.3%). By season at the named best price: +2.3%, -4.2%, -10.0%, -3.9%, -14.2%, -11.3%, -11.2%, -9.8% for 2019 to 2026. By tier: top five -6.8%, second tiers -4.5%, other European -11.0%.

Two separate faults: the model share adds bets with negative closing value, and proportional de-vigging of a 6% margin makes the consensus itself favour longshots (section 5.5).

### 7.2 The model alone, by threshold (1X2)

| Price taken, sample | Every outcome | Edge 0%+ | 2%+ | 5%+ | 10%+ | 15%+ | 20%+ |
|---|---|---|---|---|---|---|---|
| Best named sportsbook pre-match, main 16, 2012/13 to Oct 2026 (79,203 matches) | -4.4% | -7.3% | -7.6% | -8.4% | -9.4% | -9.9% | -10.5% |
| bets | 237,609 | 98,690 | 84,450 | 67,353 | 47,253 | 33,763 | 24,623 |
| Same, recent (2022/23 on) | -5.7% | -8.7% | -9.1% | -9.9% | -11.8% | -13.4% | -15.2% |
| Pinnacle pre-match, main 16, 2012/13 to 2024/25 (71,660 matches) | -4.1% | -6.8% | -7.3% | -7.6% | -8.7% | -9.9% | -10.3% |
| Market maximum pre-match (cleaned), main 16, 2019/20 on (40,073 matches) | -2.4% | -3.9% | -4.1% | -5.4% | -6.2% | -7.0% | -7.9% |
| Pinnacle close, extras, 2012 to July 2025 (56,963 matches) | -3.9% | -5.5% | -6.0% | -6.7% | -7.5% | -8.1% | -8.7% |
| Closing maximum (cleaned), extras, 2012 on (62,821 matches) | -1.0% | -2.4% | -2.5% | -3.0% | -3.8% | -4.6% | -5.0% |

Every interval excludes zero (z between -4 and -14). The return falls as the claimed edge rises, at every price and in both groups of leagues. Mean CLV of model bets is worse than that of betting everything (-4.8% against -3.7% at the named best price for the 5% rule). The Elo-only variant is the same (-7.8% at 5%).

Splits of the 5% rule at the named best price from 2012/13: top five -7.7%, second tiers -8.1%, other European -9.8%; home -7.0%, draw -8.0%, away -10.4%; odds 1 to 2 -4.1%, 2 to 3.5 -8.2%, 3.5 to 6 -7.6%, above 6 -11.3%. All significantly negative.

### 7.3 Totals and handicaps from the model's score matrix (main 16, 2019/20 on)

| Market, price | Every outcome | Model edge 0%+ | 5%+ | 10%+ |
|---|---|---|---|---|
| O/U 2.5, Pinnacle pre-match | -3.8% | -5.8% | -6.4% | -6.2% |
| O/U 2.5, Bet365 pre-match | -5.6% | -7.9% | -8.7% (18,134 bets) | -8.0% |
| O/U 2.5, maximum (cleaned) | -2.3% | -3.6% | -4.5% (25,351 bets) | -4.4% |
| AH, Pinnacle pre-match | -2.4% | -4.4% | -3.9% | -4.5% |
| AH, Bet365 pre-match | -3.0% | -4.8% | -4.5% (21,232 bets) | -4.7% |
| AH, maximum (cleaned) | -1.3% | -3.0% | -2.9% (25,113 bets) | -2.6% |

No side (over, under, home, away) and no tier is positive. In every row the model's picks do worse than betting everything.

### 7.4 Leagues and cells chosen on past seasons, tested on the next

For each test season from 2016, keep the leagues (or league-by-side cells) where the model's 5% bets made money over all earlier seasons, then book the next season.

| Selection | Units kept per season | Bets | ROI out of sample | All other units |
|---|---|---|---|---|
| Main 16 by league, Pinnacle pre-match | 2, 2, 1, 1, 1, 1, 0, 0, 0 | 2,348 | -5.5% [-13.1, +2.1] | -8.0% |
| Main 16 by league and side | 12, 10, 6, 7, 8, 5, 4, 5, 4 | 6,954 | -7.4% [-11.8, -2.9] | -8.0% |
| Main 16 by league, named best price | 1, 2, 1, 1, 0, 0, ... | 1,432 | -7.9% [-18.0, +2.2] | -8.5% |
| All 32 by league, Pinnacle close | 3, 3, 2, 3, 2, 2, 1, 2, 2, 1 | 5,538 | -7.2% [-12.1, -2.3] | -7.7% |
| All 32 by league and side | 22 falling to 10 | 14,808 | -6.6% [-9.5, -3.6] | -7.9% |

Past-profitable leagues are as bad as the rest. The number of "profitable so far" leagues shrinks to zero as history accumulates, which is what noise does. Per league at the Pinnacle close (5% rule, 2012 on): 1 of 32 positive (Austria, +1.0% [-5.9, +7.9]), 23 of 32 significantly negative; in the recent window 1 positive (German second tier, +1.2%, z 0.25); none positive in both.

### 7.5 The opposite bet, and the model as a filter

Main 16, 2019/20 to 2024/25, bets on outcomes where Pinnacle's pre-match fair probability is above the model's:

| Gap (market minus model) | Bets | Win rate | Named best price | Market maximum (cleaned) | Pinnacle pre-match |
|---|---|---|---|---|---|
| 3 points or more | 23,504 | 47.5% | -0.3% [-1.8, +1.1] | +1.9% [+0.4, +3.4] | -0.8% |
| 6 points or more | 11,984 | 53.7% | +1.0% [-0.8, +2.9] | +3.1% [+1.2, +5.0] | +0.6% |
| 10 points or more | 4,772 | 58.4% | +1.4% [-1.3, +4.0] | +3.4% [+0.7, +6.0] | +0.7% |
| 15 points or more | 1,224 | 64.4% | +5.1% [+0.4, +9.8] | +7.0% [+2.2, +11.7] | +4.0% [-0.6, +8.6] |
| Model above market by 6 or more | 10,767 | 26.3% | -11.2% [-14.3, -8.1] | -8.0% | -10.4% |

Backing what the market rates far above the ratings is the mirror image of the negative pool weight, and these bets are mostly favourites (average odds 1.7 to 2.1), where the longshot bias also helps. Their mean CLV is about zero at the maximum and negative at named books, so the return is a pricing bias, not information ahead of the close. It is post hoc, small at named books, and one of the five positive cells in the count below. It should not be surfaced as a strategy. It does confirm the direction: when ratings and market disagree, side with the market.

As a filter on top-down bets at the named best price (edge 0% and above, 9,130 bets, +2.9%): where the model agrees +1.7% [-5.6, +9.0] on 2,720 bets; where the model disagrees +3.5% [+0.2, +6.8] on 6,410 bets. The model's agreement adds nothing.

### 7.6 Multiple testing

196 cells with at least 100 bets were examined in section 7 (thresholds, prices, tiers, sides, odds ranges, markets, leagues). Significantly negative at the 5% level: 172. Significantly positive: 5, against 4.9 expected by chance, and all five are "market above model" cells. There is no cell where following the model has positive out-of-sample return.

## 8. Recommendations for the product

### 8.1 De-vig method

Use the **power method** everywhere a margin is removed: find k so that the sum of `(1/odds)^k` is 1, by bisection (60 halvings, vectorised numpy, a few microseconds per market, no new dependency; reference implementation `devig_power` in `lib.py`). Apply it per bookmaker before taking the median across books. Evidence: 3.1, 3.2, 5.5. For two-way markets it is equally cheap and brings the calibration exponent from 1.07 to 1.01. Do not add a further recalibration layer: a fitted exponent on top of power gained nothing out of sample (recalibrated market equals market to four decimals in `out/s2.txt`).

Anchor order for the fair probability:

1. A sharp book's current price (Pinnacle), power de-vigged, only if its quote is fresh (check the feed's last-update time against the other books; see risk 1).
2. Betfair Exchange prices close to kick-off, normalised, only when the book sum is tight (below about 1.02).
3. The median of the power-de-vigged probabilities of at least five books. About 3.5e-4 log-loss worse than Pinnacle; fine for display and as a weaker anchor.

### 8.2 Market weights, per tier

Set the market weight to **1.00 and the model weight to 0** in every tier for 1X2, totals and handicaps whenever a market price exists. If the build keeps a fitted weight, fit it at build time like this and show the result:

- Per tier, on the trailing three seasons with closing prices, fit the log-linear pool `market^a x model^b` by Newton steps (`logpool_fit` in `lib.py`, numpy only, under a second for 130,000 matches).
- Constrain b to be at least 0. On current data the unconstrained b is negative in all four tiers (top five -0.22, second -0.09, other European -0.12, extras -0.05), so the constrained fit returns 0 and the product shows "market 100%, model 0%".
- Re-fit each build so that a future, better model can earn weight by measurement. A sensible bar for giving it any: constrained b above 0 by two standard errors (about 0.10 to 0.19 depending on tier) and a walk-forward log-loss gain whose interval excludes zero.

What the model is still for: fixtures with no market, markets the feed does not price (correct score, both teams to score, scorers), explanations, and the qualitative read. For derived markets, start from the market: solve the two goal expectations so the score matrix reproduces the no-vig 1X2 and over/under 2.5, then read the other markets off that matrix. A cheap honest improvement to the model itself: it is under-confident (exponent 1.106), and stretching the rating gap by about 1.2 gains 10e-4 log-loss; fit that factor at build time.

### 8.3 Minimum-edge thresholds

For the "best price against fair price" scanner:

| Setting | Value | Why |
|---|---|---|
| Show as value | edge of 2% or more | A 2% claim keeps about 0.9% by the close (CLV is 0.81 x claim - 0.7); below about 1% nothing is left |
| Label "thin" | 1% to 2% | Positive sign in the data, not worth a recommendation |
| Odds limit | fair probability of 25% or more (odds up to about 4.0) | Longshots stay overstated even under power; odds 7 to 10 realised 9 to 11 points under the claim. Chosen post hoc, so label it a rule of caution |
| Upper limit | treat 10% or more as "check this price" | In the files most such prices were errors, stale lines or books a customer cannot use |
| Minimum books behind the anchor | sharp book fresh, or at least five books | Section 3.4 |
| Stale-anchor guard | no flag if the anchor quote is older than the best price by more than a few minutes | Risk 1 |

The current rule (1%, or 2.5% under 25%, on a proportional consensus blended with the model) should go.

Expected volume with named mainstream books: about 8 flagged bets per 100 matches, 5 to 6 with the odds limit.

A note on win rate. The owner's aim is a high win rate with steady profit. Win rate is set by the odds chosen, not by skill: flagged bets at odds up to 2 won 66% to 69% of the time, flagged bets overall 32% to 41%. The odds limit above raises the win rate of what is shown (about 40% to 46%) and lowers variance. It does not change the edge per unit staked, which is the 2% to 3% the price gap claims, at best.

### 8.4 Markets and leagues to surface first

Markets, in order:

1. **1X2** (three-way). Most books, best anchor, most evidence.
2. **Over/under 2.5 goals.** Clean calibration under power, lower margin than 1X2 at the best price (every-outcome return -1.9% at the maximum against -1.9% for 1X2, but -3.8% against -4.7% at Pinnacle), honest claimed edges.
3. **Asian handicap / spreads.** Lowest margin (Pinnacle 2.55%; every outcome at the maximum returns -0.9%), but quarter-line settlement, lines that move in 38% of matches and the data-quality doubts in 5.4. Third.

Leagues, in order:

1. **Top five** (E0, SP1, I1, D1, F1). Lowest margins (2.8% at Pinnacle; the best closing price across books has a book sum of 0.992), most books behind the anchor.
2. **Second tiers and other European firsts** (E1, SP2, D2, I2, F2, N1, P1, B1, T1, G1, SC0). Margins 3.3% to 3.6%. The closing top-down returns were larger here (+4.1% and +6.9% against +1.9% in the top five), which fits softer pricing, but pre-match at named books no tier is distinguishable from zero.
3. **Worldwide extras.** Only closing prices in the files, so nothing pre-match could be tested. Surface after the first two.

The Odds API lists a sport key for all 16 main leagues and 15 of the 16 extras (`GET /v4/sports?all=true`, free, checked 2026-12-10: 68 soccer keys, 38 in season; no key for Romania). Do not claim league-specific edges: none survived (5.1, 7.4).

### 8.5 The report card

Lead with closing line value, then calibration, then results with their interval. Recompute every figure at build time from the files; the values below are today's.

Suggested blocks and wording (no promise of profit, no em dashes):

- **How good is the market?** "Closing prices called the result right 51.0% of the time on 33,306 matches from 2022 to mid 2025. Their probability score (log-loss) was 0.992, against 1.073 for league base rates."
- **How good is our model?** "Our ratings model scored 1.014 on the same matches. The closing price was more accurate in all 32 leagues we track. We use the model to explain a match and to price markets the books do not offer. We do not use it to claim an edge over the market."
- **What we flag.** "We flag a price when the best sportsbook price is at least 2% better than the fair price implied by the sharpest book, after removing that book's margin."
- **What flagged prices did in the past (named mainstream books, 2019/20 to 2024/25, three days before kick-off).** "2,932 flagged bets. 32.0% won at average odds of 4.50. Return +0.5% per unit staked, 95% interval -6.1% to +7.1%. 66% of them beat the closing price (measured on the wider market-best sample), by 2.3% on average at these books." Show the interval every time.
- **Closing line value, live.** "Since launch: N flagged bets, average closing line value X% (95% interval a to b), share that beat the close Y%." Add: "In our 2019 to 2025 data each 1% of closing line value was worth about 1% of return (slope 1.01, 99,771 prices)."
- **Results, live.** "Return so far: R% on N bets (95% interval c to d). With fewer than about 9,000 bets at short odds, or 24,000 at typical odds, results alone cannot confirm a 2% edge."
- **Honest limits, always shown.** "Best prices move and may be gone when you look. Sportsbooks limit accounts that win. Past returns are not a forecast."

Benchmark fix for the existing "book accuracy" figure: `Store._live_eval` compares the model with `oddsH/D/A`, which is Pinnacle pre-match in the main leagues (stale since July 2025, absent in 2026/27) and falls back to Bet365. Score against the closing market average (`AvgCH/AvgCD/AvgCA`, present in every file through 2026/27) with the power method, and against `BFECH..` where present. That needs six extra float columns in `_CLUB_COLS` for recent seasons only.

## 9. Risks and what could not be verified

1. **Sharp anchor freshness.** The source reports Pinnacle's public odds feed stale from 23 July 2025. Whether The Odds API's Pinnacle quotes are fresh could not be checked (odds endpoints cost credits and were not called). A stale anchor produces false edges: the build must compare last-update times.
2. **Obtainability.** Limits, restrictions and price availability are not in the data. Named-book results use a snapshot one to three days before kick-off at up to five UK-facing books; US books (the scanner queries regions us and us2) are not in these files at all.
3. **Statistical power.** No pre-match named-book rule has an interval clear of zero. The case for the top-down rule rests on (a) unbiased fair prices across about 100,000 outcomes, (b) the closing comparisons, (c) CLV. A true edge near 2% at named books is plausible, not proven.
4. **Post hoc choices.** The odds cap, the 10% upper limit and the error filter were set after seeing this data.
5. **Model fidelity.** No historical xG blend and no historical ClubElo (API unreachable). Measured sensitivities suggest the live model is, if anything, weaker than the reproduction. A much better model could change section 4; the build-time fit in 8.2 would show it.
6. **Asian handicap maxima** may mix lines; the pre-match handicap result is not trusted.
7. **Pinnacle window.** O/U and handicap Pinnacle prices exist only from 2019/20 to 2024/25 (six seasons); 1X2 closing from 2012.
8. **Consensus proxy.** The scanner's median of per-book probabilities was approximated by the market average price.
9. **Product data freshness.** `data/elo/clubelo.csv` is dated 2026-08-30; if production cannot reach ClubElo either, live ratings for 318 European clubs are frozen (cost measured at +25e-4 to +40e-4 log-loss for 60 to 100 days).

## 10. Reproduce

```
PY=.venv/bin/python
D=docs/research/soccer-market-study
$PY $D/build_dataset.py  /path/soccer.pkl      # about 110 s, 189 MB, product functions imported unchanged
$PY $D/build_softbest.py /path/soft.pkl        # best named sportsbook 1X2 prices
$PY $D/s1_calibration.py        /path/soccer.pkl                 > out/s1.txt
$PY $D/s2_model_vs_market.py    /path/soccer.pkl                 > out/s2.txt
$PY $D/s3_topdown.py            /path/soccer.pkl                 > out/s3.txt
$PY $D/s3b_topdown_realistic.py /path/soccer.pkl /path/soft.pkl  > out/s3b.txt
$PY $D/s4_clv.py                /path/soccer.pkl /path/soft.pkl  > out/s4.txt
$PY $D/s5_model_edge.py         /path/soccer.pkl /path/soft.pkl  > out/s5.txt
$PY $D/s6_fidelity.py           /path/soccer.pkl /path/soft.pkl  > out/s6.txt
$PY $D/s7_extras.py             /path/soccer.pkl /path/soft.pkl  > out/s7.txt
$PY $D/check_pinnacle_staleness.py /path/soccer.pkl
```

All scripts use numpy and pandas only. Each analysis script runs in 1 to 17 seconds. `lib.py` holds the de-vig methods (proportional, additive, power, Shin), scoring rules, cluster-robust intervals, the pool fits and Asian handicap settlement, and drops Pinnacle prices from 23 July 2025.
