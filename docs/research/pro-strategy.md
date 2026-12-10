# How consistently profitable bettors operate, and what Plus100 should build from it

Researcher report, 2026-12-10. Scope: the ten strategy topics in the brief, a prioritised feature list, a glossary.

Evidence tags used throughout:

- **[M]** measured in this research on real data. The script is named; all scripts are in `docs/research/pro-strategy-scripts/`. Every script was run at least twice on 2026-12-10 and gave byte-identical output each time (except `devig_timing.py`, whose timings vary by a few percent).
- **[V]** verified by fetching the primary source on 2026-12-10 (URL in section 15).
- **[R]** reported by a secondary source or a search summary; I could not confirm it against the primary.
- **[A]** an assumption, convention or approximation. Must be labelled as such if it reaches the product.

Standard errors are shown as "se". A result within about 2 se of its benchmark is not distinguishable from that benchmark.

---

## 0. The conclusions a designer needs

1. **The right target is price, not win rate.** A bet is good when the price is longer than the fair price. Win rate follows from the prices you choose: soccer outcomes priced 1.25 to 1.5 won 73.6% of the time and returned +1.1% at Pinnacle's close, outcomes priced 10+ won 5.4% and returned -26.4% [M]. The product should rank by edge and report break-even win rate next to every price.
2. **The closing price of a sharp book is the yardstick.** On 223,197 real soccer prices, each 1% of closing line value (CLV) was worth about 1% of realised return (slope 1.10) [M]; Buchdahl found a slope of almost exactly 1.00 on 87,960 prices [V]. CLV separates skill from luck in roughly 50 to 400 bets; results need 1,400 to 36,000 [M].
3. **Top-down works, bottom-up has to prove itself.** Taking Pinnacle's no-vig price as the truth and betting the best available price when it is 2%+ better returned +4.59% (se 0.95) on 20,743 soccer bets [M] and +6.41% (se 1.34) on 6,797 tennis bets [M]. The same test with a consensus of ordinary books as the truth returned about zero at 1% and 2% thresholds (+0.52% and +0.45%, se 0.82 and 1.28) [M].
4. **The scanner's current rule would have lost money on this data.** A consensus anchor de-vigged proportionally, betting the best price at a 1% threshold (the logic in `backend/bestbets.py` minus its model term), flagged 54,404 soccer bets at average odds 6.30 and returned -5.23% (se 0.95) [M]. The cause is the proportional de-vig, which overstates longshots. Switching to a sharp anchor, the power de-vig and a 5.0 price cap turns the same data positive.
5. **One book is not enough.** Restricted to a single soft book (Bet365), the sharp-anchor rule found 0.03 bets per match and returned -1.17% (se 3.36) [M]. Line shopping is where the money is: the best price was 6.6% above the average price in soccer and 7.9% in tennis [M].
6. **Stake small.** Quarter Kelly kept the chance of a 50% drawdown at 4% even when the edge was overstated 2.5 times; full Kelly made it 71% [M]. Default to quarter Kelly with a hard cap, or flat 1% units.
7. **Narrative angles do not survive.** Revenge, bounce-back, letdown, bye weeks, Thursday games and "covered last week" all sat between 49.4% and 52.3% against the NFL closing spread, none significantly above the 52.38% break-even [M]. Quantifiable information does better: wind of 15+ mph (unders 57%), a backup quarterback's first start (covers 45.9%), an NBA team on a back-to-back against a rested opponent (covers 46.1%) [M]. All three are candidates to track, not proven edges. NFL rules do not carry over to college football: the same teaser legs covered 71.5% there, under break-even at any price on offer [M].
8. **Chasing a move after the soft book has moved is too late, and fading it is worse.** Following steam at the closing price lost 7.0% in soccer and hit 52.0% in the NBA; fading lost 10.3% and hit 48.0% [M]. College football and NBA totals show the same thing: the side the line moved toward won 55% to 60% at the opening number and 50% to 51% at the closing number [M].
9. **Honest expectations.** Verified long-run records of the top-down method are 3% to 5% return on turnover [V]. Of 6,044 tipsters betting at Pinnacle prices, 35.4% were in profit after eight months, fewer than the 41.6% chance alone would give [V]. Books limit accounts that beat the close [V]. No tool can promise profit.
10. **Free data covers most of this.** The Odds API with a `bookmakers=` list (10 books count as one region) gives a sharp anchor plus soft prices for 3 credits per sport scan [V]. ESPN's public scoreboard gives DraftKings open and current lines for NFL, NBA, college football and soccer at no cost [V]. nflverse and football-data.co.uk publish closing lines for free [V].

---

## 1. Closing line value as the yardstick

### 1.1 What the evidence says

- **Buchdahl, football-data.co.uk, "pinnacle_efficiency"** [V]: 87,960 pairs of pre-closing and closing Pinnacle soccer prices (2012-13 to 2015-16). The ratio of the price taken to the closing price predicted level-stakes returns with "almost perfect 1:1" slope.
- **Buchdahl for Pinnacle, "What can closing odds tell us about profit expectation?"** [V]: 132,645 matches; where the opening to closing ratio was 1.05 returns were about 105%, where 1.10 about 110%. Across 162,672 matches the ratio had a standard deviation of 0.12; for prices near 1.90 it was about 0.08. Of 50,149 opening prices between 1.70 and 2.10 only seven shortened by a factor of 1.40 or more, which is why a tipster claiming a 38% yield at those prices is not credible.
- **Our measurement** [M, `soccer_market.py` section 3]: every 1X2 outcome at Bet365's pre-closing price against Pinnacle's closing price de-vigged with the power method, 223,197 bets, 2012-13 to 2025-26.

| CLV bucket | Bets | Mean CLV | Realised return (se) |
|---|---|---|---|
| below -10% | 65,952 | -17.58% | -19.62% (0.64) |
| -10% to -6% | 42,104 | -7.89% | -7.11% (0.71) |
| -6% to -4% | 24,879 | -5.00% | -3.83% (0.90) |
| -4% to -2% | 23,909 | -3.02% | -1.96% (0.92) |
| -2% to 0% | 20,553 | -1.04% | -0.93% (0.96) |
| 0% to +2% | 15,047 | +0.94% | +0.67% (1.15) |
| +2% to +4% | 10,304 | +2.93% | +2.37% (1.42) |
| +4% to +6% | 6,830 | +4.92% | +1.05% (1.75) |
| +6% to +10% | 7,128 | +7.72% | +4.84% (1.89) |
| above +10% | 6,491 | +16.91% | +18.89% (2.54) |

  Slope of realised return on CLV across 40 quantile buckets: 1.10 (intercept +0.24%). Bets with positive CLV: mean +5.30%, realised +4.34% (n=45,800). Bets with negative CLV: mean -9.64%, realised -9.89% (n=177,397).
- **NBA, in points** [M, `nba_rest_ats.py` section 3]: in 2,588 games where the spread moved a point or more between ESPN's opening and closing line, the side the line moved toward covered 59.0% (se 1.0) at the opening number and 52.0% (se 1.0) at the closing number. Beating the close by a point or more is worth about nine points of cover rate; taking the same side late is worth nothing after the vig.
- **College football and NBA totals, same test** [M, `cfb_market.py` section 4, `nba_totals.py` section 3]: college spreads that moved a point or more (1,994 games, 2023 to 2026): 55.3% (se 1.1) at the opening number, 50.1% at the close. NBA totals that moved two points or more (2,388 games): 60.2% (se 1.0) at the opening number, 51.2% at the close. NBA totals move more than spreads: two points or more in 65% of games.
- **The closing price is the better forecast** [M]: Pinnacle log loss 0.98964 at the close against 0.99275 one to two days earlier (n=73,909 soccer matches); NBA closing spread mean absolute error 10.69 points against 10.92 for the opener (n=3,587).

### 1.2 How to compute it

For a moneyline, 1X2 or any priced outcome:

```
p_close  = no-vig probability of the outcome from the sharp book's closing prices (power de-vig, section 2.4)
CLV      = decimal_odds_taken * p_close - 1
```

This is the expected return of the bet if the no-vig close is the truth. Do not compare against the raw closing price: Unabated makes the same point, noting that without a vig-free close you must subtract the vig (about 4.5% at -110) from the answer [V].

For spreads and totals where the line itself moved, report two numbers: the move in points, and CLV as a price after converting the closing line to the line taken. The conversion uses the chance of the result landing on each number crossed. Measured values: section 7.1 for the NFL (3 is worth 8.9%, 7 is worth 6.5%), section 7.2 for college football (3 is worth 6.9%, 7 is worth 6.6%), section 7.3 for the NBA (each number about 3.0% to 3.6%). For totals use a normal approximation with the measured standard deviation (NFL 13.4 points, NBA 18.0 points, which gives about 3.0% and 2.2% per point) [A, labelled approximation].

### 1.3 Sample sizes: skill or luck

[M, `staking_sim.py` section 3] Bets needed for the mean to sit two standard errors above zero:

| True edge | From results (flat stakes at -110, sd per bet 0.95) | From CLV (sd per bet 0.10) | From CLV near even money (sd 0.075) |
|---|---|---|---|
| 1% | 36,324 | 400 | 225 |
| 2% | 9,069 | 100 | 57 |
| 3% | 4,025 | 45 | 25 |
| 5% | 1,444 | 16 | 9 |
| 10% | 356 | 4 | 3 |

The CLV standard deviations are measured on the soccer sample above (0.098 all prices, 0.075 for prices 1.8 to 2.2). Buchdahl gives the same figures: about 1.00 for even-money results, about 0.1 for CLV, "perhaps as few as just 50" bets to show significance [V].

A real 3% bettor still has a losing run of 500 bets 22.9% of the time and of 1,000 bets 15.4% of the time [M]. Results alone cannot tell a user whether the system works inside a season. CLV can.

### 1.4 Where CLV fails

- **Illiquid markets.** Unabated: "CLV doesn't mean anything in props", because few market-making books price them and limits are low [V]. Its own example is early-season college basketball ("an inefficient market") [V]; by the same reasoning, treat CLV in lower leagues and early-season college football with caution [A, my extension].
- **A soft book's own close is a weak yardstick.** Use the sharp no-vig close when it exists.
- **Arbitrage distorts the sharp close slightly.** Buchdahl's 26,960-bet record returned 4.90% against 4.13% expected at bet time and 2.88% expected at the close; he suggests arbitrage money pushes Pinnacle's close past fair value [V]. Treat CLV as the conservative estimate.
- **Originators may not show CLV at first**, because the market has not yet learned their information [V, Buchdahl CLV guide]. This matters for our own models: a model with no CLV after a few hundred bets is not adding information the market lacks.

---

## 2. Top-down betting

### 2.1 The method and its record

Take the sharpest book's price, strip its margin, treat the result as the true probability, and bet any other book whose price is longer than fair.

- **Buchdahl, "The Wisdom of the Crowd" (PDF)** [V]: 22,318 matches, 2012-13 to 2014-15. Betting all outcomes at Pinnacle's estimated fair prices returned +0.08% on 66,954 bets, so the fair prices are fair. Betting the best market price whenever it exceeded Pinnacle's fair price returned 3.40% on 22,281 bets against an average advantage of 2.23%.
- **His live record** [V]: nearly 20,000 published selections since 2015 returned 3.4% on turnover against 4.0% expected. Including three earlier seasons, 26,960 selections at 2%+ expected value returned 4.90% at average odds 3.83.
- **Kaunitz, Zhong and Kreiner (2017), arXiv 1710.02824** [V]: 479,440 matches, 818 leagues, 32 bookmakers. A consensus-price rule returned 3.5% on 56,435 simulated bets at closing prices, 5.5% on 407 paper trades and 8.5% on 265 real bets (672 combined: 6.2%, p = 0.089, not significant on its own). Their accounts were limited within months and the experiment stopped.
- **Our backtest, soccer 1X2** [M, `soccer_market.py` section 4, `rule_comparison.py`], prices taken one to two days before kick-off, 73,896 matches:

| Rule | Bets | Avg odds | Win rate | Expected | CLV | Realised (se) |
|---|---|---|---|---|---|---|
| Consensus anchor, proportional de-vig, best price, edge > 1% (today's scanner logic without the model term) | 54,404 | 6.30 | 20.3% | +5.90% | -0.76% | -5.23% (0.95) |
| Same with power de-vig | 29,023 | 3.49 | 40.1% | +2.88% | +2.21% | +0.07% (0.90) |
| Pinnacle anchor, power, best price, edge >= 2%, price <= 5.0 | 20,743 | 2.83 | 42.1% | +3.75% | +2.99% | +4.59% (0.95) |
| Same with worst-case de-vig | 15,562 | 3.15 | 36.4% | +3.86% | +3.27% | +4.77% (1.19) |
| Pinnacle anchor, edge >= 3%, price <= 5.0 | 11,353 | 2.94 | 40.8% | +4.83% | +3.88% | +6.71% (1.33) |
| Pinnacle anchor, edge >= 2%, price <= 2.5 | 8,904 | 1.89 | 57.5% | +3.48% | +3.13% | +4.58% (1.00) |
| Pinnacle anchor, edge >= 2%, price <= 5.0, **Bet365 only** | 2,160 | 3.47 | 30.6% | +3.69% | +1.41% | -1.17% (3.36) |

  The Pinnacle-anchor rule also held in the recent half of the sample (2020-21 on: +4.13%, n=6,759).
- **Over/under 2.5 goals** [M, `soccer_anchor.py`]: Pinnacle anchor, best price, edge >= 2%: 2,085 bets, expected +4.05%, CLV +3.73%, realised +3.48% (se 2.55). Bet365 alone was off Pinnacle on only 431 prices in 35,275 matches.
- **Tennis** [M, `tennis_market.py`], 15,319 ATP and WTA matches, 2021 to February 2024: Pinnacle anchor, best price, edge >= 2%, price <= 5.0: 6,797 bets, expected +5.24%, realised +6.41% (se 1.34), win rate 55.1%. At Bet365 alone, edge >= 1%: 1,569 bets, expected +3.25%, realised +4.15% (se 2.87).

Caveats that must travel with these numbers: the "best price" column is optimistic (it can include Pinnacle itself, exchange prices before commission, and prices that were not all live at the same moment); books that limit winners are not modelled; soccer pre-close prices are one to two days old, tennis prices are near the close.

### 2.2 How much of a logged edge is real

- In the single-book soccer test the scanner expected +3.69% and the bets closed at +1.41%: 38% of the edge survived [M]. At the best price 80% survived (+2.99% of +3.75%) [M].
- Buchdahl, "Pinnacle's Limit as a Confidence Meter" [V]: 61,979 settled value bets logged by users of an alert tool, May 2025 to October 2026. Retention (average CLV divided by average logged EV) was 30% when Pinnacle's limit was under $250 and 78% when it was $2,000 to $5,000. Bets logged more than 24 hours before the start kept 6%, 12%, -1%, 3%, 11% and 26% of their logged EV across the six limit bands; bets logged under an hour before kept 67% to 99%. His advice: "Treat logged EV as an upper bound".
- As much as a third of bets with positive expected value at bet time have none by the close [V, Buchdahl].

Design consequence: the number the scanner shows is "edge against the sharp price right now", an upper bound. The tracked CLV is the truth serum.

### 2.3 Which books are sharp, and what The Odds API carries

Unabated [V]: market-making books ("Circa Sports, Bookmaker, Pinnacle and others") run price discovery at low opening limits; retail books ("DraftKings, Caesars, BetMGM and others") limit sharp bettors and take their cues from the market makers. "Pinnacle is still the main market maker for the highly efficient sports like NFL and EPL. CRIS holds the title for most other US sports." Circa "is attempting to be influential in college sports." Ed Miller: only a small number of sportsbooks are "truly influential in setting lines and moving markets" [V, Yahoo Sports interview]. Exchanges aggregate the same information in the open.

Measured accuracy at the close, soccer 1X2, 7,764 matches in 2024-25 and 2025-26 [M, `soccer_exchange.py`]:

| Source | Overround | Log loss (power de-vig) |
|---|---|---|
| Pinnacle | 3.47% | 0.98535 |
| Betfair Exchange | 0.68% | 0.98555 |
| Market average | 5.98% | 0.98546 |
| Bet365 | 6.45% | 0.98677 |
| 50/50 pool of Pinnacle and Betfair | | 0.98530 |

Pinnacle and Betfair differ by 0.65 points of probability on average. When a linear pool of Pinnacle and a soft book was fitted on seasons to 2021-22, the best weight on Pinnacle was 1.00 against Bet365 and against the market average before the close [M, `soccer_anchor.py`]. The accuracy gap between sharp and soft is small in log loss; what makes top-down pay is price dispersion at the soft books, not a large forecasting advantage.

Availability through The Odds API, from its bookmaker list fetched 2026-12-10 [V]:

| Book | Role | Key | Region | Note |
|---|---|---|---|---|
| Pinnacle | sharp anchor, all five sports | `pinnacle` | eu | "Odds are from public website which may incur a delay" |
| Betfair Exchange | sharp anchor, strongest in soccer and tennis | `betfair_ex_eu`, `betfair_ex_uk`, `betfair_ex_au` | eu, uk, au | back prices; `h2h_lay` also offered |
| Matchbook, Smarkets | exchanges | `matchbook`, `smarkets` | eu/uk, uk | thinner |
| Circa Sports | US market maker | `circasports` | us | paid plans only |
| Bookmaker / BetCRIS | US market maker | not listed | | not available |
| BetOnline, LowVig | reduced-juice offshore | `betonlineag`, `lowvig` | us (BetOnline also eu) | sharper than retail by reputation [R] |
| Novig, ProphetX, Kalshi, Polymarket | US exchanges and prediction markets | `novig`, `prophetx`, `kalshi`, `polymarket` | us_ex | useful second anchor for US sports [R] |
| DraftKings, FanDuel, BetMGM, BetRivers, Bovada, Hard Rock Bet, theScore Bet, Fliff | retail, where the bets are placed | `draftkings`, `fanduel`, `betmgm`, `betrivers`, `bovada`, `hardrockbet`, `espnbet`, `fliff` | us, us2 | Caesars and Fanatics are paid plans only |
| Bet365 | retail | only `bet365_au` | au | paid plans only |

Two facts about cost [V, API guide]: cost is markets times regions, and "every group of 10 bookmakers is the equivalent of 1 region" when the `bookmakers` parameter is used. So one call with `bookmakers=pinnacle,betfair_ex_eu,draftkings,fanduel,betmgm,betrivers,hardrockbet,espnbet,bovada,betonlineag` and `markets=h2h,spreads,totals` costs 3 credits and returns the sharp anchor and nine places to bet. Today's scanner uses `regions=us,us2`, which costs twice as much per market and contains no sharp book.

Not verified: that Pinnacle's row is populated for every sport and market in the API response (checking needs a paid odds call, which this research was not allowed to make). The docs state that spreads and totals are "mainly available for US sports and bookmakers" [V].

Pinnacle closed its free public odds feed in 2025 [V, Buchdahl's notice]. football-data.co.uk's files carry Pinnacle for 100% of matches to 2024-25, 42% in 2025-26 and 0% in 2026-27; Betfair Exchange closing prices are present from 2024-25 (94% to 100%) [M]. For soccer history after 2025 the Betfair Exchange close is the anchor to use, and on the measurement above it is as good.

### 2.4 De-vig methods and when the choice matters

For quoted decimal odds o_i, raw q_i = 1/o_i, overround S = sum(q_i).

| Method | Formula | Behaviour |
|---|---|---|
| Multiplicative (proportional) | p_i = q_i / S | simplest; overstates longshots, understates favourites |
| Additive | p_i = q_i - (S - 1)/n | corrects the bias; can go negative for extreme longshots |
| Power | p_i = q_i^k, k >= 1 solved so the p_i sum to 1 | never leaves 0 to 1; allows for favourite-longshot bias |
| Shin | p_i = (sqrt(z^2 + 4(1 - z) q_i^2 / S) - z) / (2(1 - z)), z solved | insider-trading model; equals additive for two outcomes |
| Odds ratio | p_i = q_i / (c + q_i - c q_i), c solved | between multiplicative and power |
| Worst case | lowest p_i across the methods above | a conservative convention: an edge must survive every method [A] |

All are a few lines of numpy bisection (`common.py`), no extra dependency.

Evidence:

- Clarke, Kovalchik and Ingram (2017), three sports: the power method "universally outperforms the multiplicative method and outperforms or is comparable to the Shin method"; Shin and additive are equivalent with two competitors [V, abstract].
- Soccer 1X2, Pinnacle close, 74,513 matches [M]: log loss multiplicative 0.98895, additive 0.98866, power 0.98865, Shin 0.98871, odds ratio 0.98874. Outcomes the multiplicative method priced under 10% were given 7.13% and happened 5.46% of the time.
- The gap is in the tails: at quoted odds of 10 or more the multiplicative probability is 14% higher (relative) than the power probability for Pinnacle and 27% to 30% higher for a 6% overround book [M].
- Tennis, two-way, Pinnacle, 15,355 matches [M]: favourites the multiplicative method put at 93.1% were 94.8% under the power method and won 96.6% (n=651). Between 50% and 70% the methods agree within 0.6 points.
- In the backtest the multiplicative method flagged 5,479 "2% edges" at one soft book where the power method flagged 3,030; the extra bets were longshots [M].

When it matters: three-way or multi-way markets, prices longer than about 5.0, books with a large overround. When it does not: two-way spreads and totals near even money, where every method agrees to a tenth of a point.

Whelan (CEPR DP17948) makes the related point that because margins are heavier on longshots, average realised losses exceed what the overround implies [V, abstract]. We see it directly: Pinnacle soccer overround 2.82%, blind return -4.06%; Pinnacle tennis overround 2.69%, blind return -4.67%; Bet365 tennis 5.33% and -7.49% [M].

---

## 3. Line shopping and price sensitivity

Break-even win rates and what a few cents are worth [M, arithmetic, `staking_sim.py`]:

| Price | Decimal | Break-even | Return of a 53% bettor | Return of a 55% bettor |
|---|---|---|---|---|
| -120 | 1.833 | 54.55% | -2.83% | +0.83% |
| -115 | 1.870 | 53.49% | -0.91% | +2.83% |
| -110 | 1.909 | 52.38% | +1.18% | +5.00% |
| -105 | 1.952 | 51.22% | +3.48% | +7.38% |
| +100 | 2.000 | 50.00% | +6.00% | +10.00% |
| +105 | 2.050 | 48.78% | +8.65% | +12.75% |

Five cents (from -110 to -105) is worth about 2.3 points of return at any realistic win rate. A 53% bettor triples their return by getting -105 instead of -110. Two-way hold: -110/-110 is 4.55%, -105/-105 is 2.38%, -115/-115 is 6.52%, -120/-120 is 8.33%.

What half a point is worth:

- **NFL** [M, `nfl_market.py`, 7,469 games 1999 to 2026]: section 7.1. Half a point across 3 is worth about 20 cents of price, across 7 about 14 cents, across 10 about 11 cents, across 6, 4 or 14 about 6 to 7 cents, across 1 about 3 cents.
- **NBA** [M, `nba_rest_ats.py`, 6,093 games]: no key numbers. A closing spread on a whole number pushed 3.59% of the time (n=1,616); neighbouring margins each land 3.2% to 3.7%. Half a point is worth about 1.5 to 1.8 points of win probability, 6 to 7 cents.

What shopping is worth, measured:

- Soccer 1X2, 40,080 matches [M]: the best price was 6.60% above the average price (median 5.38%; 4.06% for outcomes under 2.2). Betting every outcome blindly lost 7.37% at the average price and 1.49% at the best price.
- Tennis, 15,443 matches [M]: best price 7.89% above average (median 5.82%). Blind return -7.34% at the average, -1.30% at the best.
- Against Pinnacle's no-vig close, the best early soccer price sat at -1.22% and the average early price at -7.27% [M]. Shopping alone gets a bettor from the worst of the market to within about a point of fair.

Typical overround by book and market [M]:

| Market | Pinnacle | Bet365 | Market average | Best price across books |
|---|---|---|---|---|
| Soccer 1X2 | 2.82% | 6.29% | 5.93% | 0.45% |
| Soccer Asian handicap | 2.54% | 3.67% | 4.74% | 0.61% |
| Soccer over/under 2.5 | 3.38% | 5.55% | 5.84% | 1.05% |
| Tennis match winner | 2.69% | 5.33% | 5.48% | -0.26% |

NBA closing lines listed by ESPN (DraftKings, ESPN BET, consensus; 6,628 games): 4.7% to 4.8% on spreads and totals, 4.2% to 4.4% on moneylines [M]. NFL closing prices in the nflverse file: 2.73% spreads, 2.94% totals, 2.78% moneylines, which are reduced-juice prices rather than retail [M, `nfl_extra.py`].

---

## 4. Staking

Kelly stake for decimal odds d and win probability p: f = (p d - 1) / (d - 1). A 55% bet at -110 is a 5% edge and a 5.5% Kelly stake.

Exact growth by fraction [M, `staking_sim.py` section 5]: half Kelly keeps 74.9% of full Kelly's growth, quarter Kelly 43.7%, three-quarter Kelly 93.7%. Betting 1.5 times Kelly gives the same growth as half Kelly with far more risk, and twice Kelly gives none. Thorp (2006) gives the continuous-time versions: half Kelly "has 3/4 the growth rate but much less chance of a big loss", and the chance of ever losing half the starting capital is 1/2 at full Kelly and 1/8 at half Kelly [V].

Monte Carlo, 1,000 bets at -110, 10,000 paths [M, section 4]:

| Scenario | Staking | Median end bank | Chance of ending down | Chance of a 50% drawdown | Median worst drawdown |
|---|---|---|---|---|---|
| Edge 5%, known exactly | full Kelly (5.5%) | 3.97x | 20.5% | 42.5% | 76.3% |
| | half Kelly | 2.81x | 10.9% | 9.6% | 47.2% |
| | quarter Kelly | 1.83x | 7.2% | 0.4% | 26.0% |
| | flat 1% of starting bank | 1.50x | 4.3% | 0.2% | 16.0% |
| Believes 5%, truth is 2% | full Kelly | 0.82x | 54.9% | 71.4% | 86.0% |
| | half Kelly | 1.21x | 40.9% | 31.9% | 57.3% |
| | quarter Kelly | 1.20x | 33.6% | 4.2% | 32.8% |
| | flat 1% | 1.19x | 24.3% | 2.6% | 22.2% |
| Believes 5%, truth is 0% | full Kelly | 0.26x | 79.2% | 86.9% | 92.2% |
| | quarter Kelly | 0.92x | 59.0% | 13.1% | 39.5% |
| | flat 1% | 1.00x | 49.2% | 9.3% | 28.9% |

Section 2.2 showed that logged edges are overstated by a factor of 1.3 to 3. Full Kelly on a logged edge is therefore over-betting, and over-betting is what ruins winning bettors. Buchdahl shows the same thing: overstating a 2.5% edge as 5% turns "an advantage betting system into a coin-tossing machine" [V]. Baker and McHale (2013): "the size of the bet should be shrunk in the presence of this parameter uncertainty" [V, abstract]. Thorp makes the same case: over-betting "is much more harmful than underbetting", so fractional Kelly "is prudent to the extent the results of the Kelly calculations reflect uncertainties" [V].

Several bets at once [M, `kelly_simultaneous.py`, exact]: for independent bets the correction is negligible (10 simultaneous 3% edges at -110: 0.99 times the single-bet Kelly each). The real limits are correlation and total exposure: two bets on the same outcome at two books should together equal one Kelly stake, and ten quarter-Kelly bets at a 3% edge put 8.3% of the bank at risk at once.

Losing runs are normal [M]: a 55% bettor's longest losing run in 1,000 bets has a median of 8 and a 90th percentile of 10; at a 40% win rate 12 and 16; at 30%, 17 and 22.

Risk of ruin for flat stakes [M, `risk_of_ruin.py`; formula is the standard diffusion approximation, checked against simulation]. A bettor who stakes one fixed unit from a bank of B units, with expected profit mu and variance s2 per bet, loses the whole bank with probability about exp(-2 mu B / s2). At -110, s2 is about 0.91.

| True edge | Bank of 20 units | 50 units | 100 units | Bank needed for a 1% risk |
|---|---|---|---|---|
| 1% | 64% | 33% | 11% | 209 units |
| 2% | 41% | 11% | 1.2% | 104 units |
| 3% | 27% | 3.6% | 0.1% | 69 units |
| 5% | 11% | 0.4% | under 0.1% | 42 units |

Simulated values over 10,000 bets agree within about a point from 2% upward (41.0%, 10.3%, 0.9% for the 2% row). Longer prices need more: at +150 a 3% edge needs 116 units for a 1% risk, at +400 it needs 314. With no edge the risk is 100%. This is the arithmetic behind a 1% unit: a 100-unit bank survives a real 2% edge 99 times in 100, and a 20-unit bank (5% stakes) fails 4 times in 10 with the same edge.

What professionals use: Unabated's bankroll article says many pros "use a very conservative staking strategy", fractional Kelly or a very small flat percentage, and that getting the bet down while the price exists matters more than the exact size; its suggested compromise is to size from an estimated edge and only re-size at set intervals [V].

Recommended defaults for the product [A, conventions supported by the simulations above, to be labelled as defaults the user can change]:

- Unit = 1% of the bankroll the user enters. Re-base the unit weekly, not after every bet.
- Suggested stake = quarter Kelly on the edge against the sharp no-vig price, capped at 1.5 units per bet.
- Bets on the same game count as one position: at most 2 units per game.
- At most 10 units open at once.
- Shrink further by market confidence (section 5): half size for derivatives and props, half size when the bet is more than 24 hours from the start.

---

## 5. Market selection

What is efficient: closing main lines (spread, total, moneyline, 1X2, Asian handicap) in the big leagues. Favourites covered 48.8% and home teams 49.0% against 7,236 NFL closing spreads; NBA favourites covered 50.0% of 6,027 [M]. Levitt (2004) found that 285 contest bettors making 19,770 NFL picks were indistinguishable from coin tossers [V].

What is softer, and why:

| Market | Evidence | Why | Catch |
|---|---|---|---|
| Player props | Unabated: few market makers, low limits, "not a lot of sharp money" [V] | each prop is priced by a model with little money correcting it | limits are small; CLV is not a reliable yardstick; scanning needs one API call per event |
| Derivatives (halves, quarters, team totals, alternate lines, teasers) | Miller and Davidow call the range of products a book offers without fully understanding them its "attack surface" [R]; teasers in section 7.1 | priced by formula from the main line | books price them wider |
| Lower leagues | Pinnacle's overround is 2.73% in the big five top flights, 3.25% in second tiers, 3.59% in small top flights; Bet365 prices 2%+ above Pinnacle's fair price occur on 0.8%, 1.6% and 2.0% of outcomes [M] | less money, less information | wider margins, lower limits, noisier anchor; the single-book backtest by tier was inconclusive (-2.77%, se 4.56, n=1,136 for second tiers) |
| Openers | lines move a point or more in 73% of NBA games between open and close [M] | posted at low limits to buy information [V, Unabated] | you need your own information to beat them; a top-down edge logged a day early mostly evaporates [V] |
| Parlays and same-game parlays | Illinois parlay hold reported at 13% to 22% by month in 2025 against roughly 5% to 10% on straight bets; Nevada parlay win 31% against 5.6% for other bets since 1984 [R, trade press] | margin compounds per leg; correlation is priced in the book's favour | avoid unless every leg is individually +EV |
| Longshots | soccer prices 10+ returned -26.4% at Pinnacle (n=6,099); tennis 5+ returned -27.2% (n=2,584); NFL moneylines 5+ returned -14.8% (se 9.0, n=588) [M] | favourite-longshot bias: margin is loaded onto long prices | demand a bigger edge and never use proportional de-vig |

The soccer Asian handicap is the cleanest soccer market: lowest margin at every book [M], and Hegarty and Whelan find no favourite-longshot bias in it on the same matches where 1X2 shows one [V, author's summary].

Limits. Retail books limit winners. Massachusetts regulators' data: 0.64% of all accounts were limited as of 10 December 2024; of those, 12.7% were cut to under 1% of the default maximum and 57.6% to between 1% and 24%; bettors who consistently beat the closing line were more likely to be limited [V, trade press report of the commission's data]. Kaunitz and colleagues were limited within months of real betting [V]. Pinnacle and the exchanges are the venues that do not limit for winning, and they are the hardest to beat. Sport-by-sport Pinnacle limits could not be verified from a primary source.

---

## 6. Timing

Facts:

- Lines get more accurate toward the close (section 1.1).
- Limits rise toward the close, and logged edges are more real when limits are high and the start is near (section 2.2).
- A bettor with real information does best early: the side the NBA line later moved toward covered 59.0% at the opener [M]. A bettor without it does not: in soccer the average early price sat 7.27% below fair and the average closing price 6.78% below [M], so timing alone is worth half a point.

Steam (a fast move at sharp books):

- Real as information. Buchdahl, 10,180 English matches: prices that shortened still returned -4.50% at the close against -10.53% for those that drifted [V]; ours: -6.99% against -10.28% at Bet365's close (n=32,383 and 36,292), with a baseline of -7.27% [M].
- Not profitable to chase once the soft book has moved: 52.0% in the NBA at the closing spread (se 1.0), below break-even [M].
- Profitable only in the window before the soft book reacts. That window is the top-down scanner. Buchdahl's sample of 952 such bets shortened by 3.94% on average at the book where they were placed [V].

Myths:

- **Fading the move / "reverse line movement".** Betting against the move hit 48.0% in the NBA and lost 10.3% to 14.0% in soccer depending on the size of the move [M]. Reverse line movement also needs public bet percentages, which no free source provides reliably. Do not build it.
- **Fade the public.** Ed Miller: the lines at the books that matter reflect professional money, not public opinion; "It may be slightly better to be against the public than with it on average, but this idea by itself is not enough to be profitable" [V].
- **Momentum and trend following.** Moskowitz (2021) finds "strong evidence of momentum" in a large set of liquid betting contracts, but the returns "fail to overcome transactions costs" [V, abstract]. Real patterns in prices can exist and still be too small to pay the vig.
- **Cash out to lock in a win.** "Sportsbooks will apply more vig to bets that are branded as cash outs" [V, Miller].

Practical rule for the product: scan close to the start (inside six hours where the budget allows), label anything logged more than 24 hours out as low confidence, and always show how far the price has moved since the open.

---

## 7. Sport specifics that can be quantified

### 7.1 NFL

All NFL figures [M] from the nflverse games file, 7,469 games with a closing spread and total, 1999 to 2026 (`nfl_market.py`, `nfl_extra.py`).

**Key numbers.** Share of games decided by exactly N points:

| Margin | 1999 to 2014 | 2015 to 2026 (longer extra point) | All |
|---|---|---|---|
| 3 | 15.3% | 14.9% | 15.2% |
| 7 | 9.3% | 8.6% | 9.0% |
| 6 | 5.3% | 6.9% | 6.0% |
| 10 | 6.0% | 4.8% | 5.5% |
| 4 | 5.1% | 4.7% | 4.9% |
| 14 | 4.7% | 5.1% | 4.9% |
| 1 | 3.9% | 4.4% | 4.1% |

**Value of a half point** (chance the favourite's margin lands exactly on the number when the closing spread is within half a point of it):

| Number | Lands on it | n | Half point is worth about |
|---|---|---|---|
| 3 | 8.9% (se 0.6) | 2,445 | 20 cents |
| 7 | 6.5% (se 0.7) | 1,156 | 14 cents |
| 10 | 5.2% (se 1.0) | 520 | 11 cents |
| 6 | 3.5% (se 0.6) | 1,011 | 7 cents |
| 14 | 3.3% (se 1.3) | 183 | 7 cents |
| 4 | 3.0% (se 0.5) | 1,337 | 6 cents |
| 1 | 1.7% (se 0.5) | 769 | 3 cents |

Since 2015 the 6 and the 7 have gained (4.9% and 7.3%) and the 1 has nearly vanished (0.9%).

**Favourite's straight-up win rate by closing spread**: 1 to 2.5: 52.9%; 3: 58.5%; 3.5 to 6.5: 66.8%; 7: 76.0%; 7.5 to 9.5: 75.8%; 10 to 13.5: 83.0%; 14+: 91.3%. Spread error standard deviation 13.2 points, total error 13.4.

**Teasers and the Wong criteria.** Stanford Wong's rule (Sharp Sports Betting, 2000) is to tease six points only through both the 3 and the 7: underdogs of +1.5 to +2.5 and favourites of -7.5 to -8.5; his backtest gave 76.1% per leg [V, Unabated's account of the book]. Break-even per leg in a two-team teaser is the square root of the break-even for the ticket:

| Two-team price | Break-even per leg |
|---|---|
| +100 | 70.71% |
| -110 | 72.37% |
| -120 | 73.85% |
| -130 | 75.18% |
| -135 | 75.79% |

Six-point teaser legs against the closing line, pushes excluded:

| Legs | 1999 to 2014 | 2015 to 2026 | All |
|---|---|---|---|
| Wong favourites (-7.5 to -8.5) | 72.8% (n=235) | 72.9% (n=273) | 72.8% (n=508, se 2.0) |
| Wong underdogs (+1.5 to +2.5) | 73.1% (n=409) | 77.7% (n=530) | 75.7% (n=939, se 1.4) |
| All Wong legs | 73.0% (n=644) | 76.1% (n=803, se 1.5) | 74.7% (n=1,447, se 1.1) |
| Wong legs, game total 44 or lower | | | 75.1% (n=766) |
| Wong legs, game total 49 or higher | | | 69.4% (n=219) |
| Every other leg | 68.1% | 69.2% | 68.6% (n=13,231) |

Reading: at 74.7% a two-team Wong teaser is worth about +2% at -120 and about -1% at -130, with an uncertainty of roughly 3 points either way. US books now charge -120 to -134 for a fixed-price two-team teaser, and none of the ten checked still offered -110; three of them (BetRivers, ESPN BET, Fanatics) price teasers as a parlay of alternate spreads, which charges most for exactly these legs [V, Action Network]. Wong teasers are a price-shopping exercise with at best a thin edge. Teasing anything else loses about 9 points per ticket at -120.

**Wind and totals** (outdoor or open roof, wind recorded):

| Wind | Under hits | n | Actual total minus closing total |
|---|---|---|---|
| 0 to 9 mph | 48.8% (se 0.9) | 3,283 | +1.14 |
| 10 to 14 mph | 53.8% (se 1.4) | 1,208 | +0.12 |
| 15 to 19 mph | 57.3% (se 2.2) | 490 | -1.61 |
| 20+ mph | 56.0% (se 3.7) | 184 | -1.09 |

Caveat: the file records game-day wind, a bettor only has the forecast, so this overstates what was knowable. Temperature showed nothing (under rate 48.6% to 52.9% across five bands) and domes went over slightly (under 48.4%, n=1,853).

**Quarterback changes.** Using a definition with no hindsight (the previous game's quarterback had started every game so far, at least three, and today's starter has not started this season): those teams covered 45.9% (n=427, se 2.4) and missed the closing spread by 2.05 points on average (se 0.63); the closing line had moved about 2.5 points against them week on week (rough, opponents differ). The pattern holds in both halves (1999 to 2012: -1.74 points; 2013 to 2026: -2.38). Any quarterback change at all: 49.0% (n=1,313), priced. This suggests the market has under-adjusted for a backup's first start; it is one cut of the data and should be tracked, not sold.

**Rest and byes**: team off a bye against a team on normal rest covered 50.7% (n=742); team with three or more extra days 51.2% (n=1,343); Thursday home teams 50.3% (n=310). The bye is priced: the average closing line for home teams off a bye is +3.11 against +2.16 for all home teams.

**Home field** has fallen: home margin +2.84 points in 1999 to 2005, +2.45 in 2013 to 2018, +0.97 in 2019 to 2022 and +1.98 in 2023 to 2026. The market followed (average closing home spread 2.41, then 1.59). A model with a fixed three-point home edge is wrong by a point or more.

**Moneylines**: no clear favourite-longshot bias except at the extreme (favourites -3.50%, underdogs -2.99%; prices of 5+ returned -14.8%, se 9.0) [M, 5,473 games 2006 to 2026].

### 7.2 College football

[M] `cfb_margins.py` (6,026 FBS against FBS games, 2019 to 2026, results) and `cfb_market.py` (5,998 of them with a closing spread from ESPN's archive, a consensus of a median of 8 retail books per game; 2,768 with an opening spread, 2023 to 2026).

- **The closing spread is unbiased.** Favourites covered 49.7% (n=5,909), home teams 50.3%, home underdogs 50.8% (n=2,092). By size of spread: 48.7% up to 6.5, 50.6% for 7 to 13.5, 50.3% for 14 to 20.5, 48.7% for 21 to 27.5 and 53.3% (se 2.7, n=332) for 28 or more. Nothing clears 52.38% with significance.
- **Games are wilder than the NFL.** Spread error standard deviation 15.3 points (NFL 13.2), total error 15.9 (NFL 13.4); half of games are decided by 14 or more; home margin +4.40.
- **Key numbers are weaker at 3 and the same at 7.**

| Number | Lands on it when the spread is within half a point | n | Half point worth about | NFL for comparison |
|---|---|---|---|---|
| 3 | 6.9% (se 0.8) | 1,109 | 15 cents | 8.9%, 20 cents |
| 7 | 6.6% (se 0.9) | 799 | 14 cents | 6.5%, 14 cents |
| 10 | 3.7% (se 0.9) | 461 | 8 cents | 5.2%, 11 cents |
| 14 | 3.8% (se 0.9) | 451 | 8 cents | 3.3%, 7 cents |
| 21 | 6.5% (se 1.7) | 200 | 14 cents | not measured |
| 4 | 2.8% (se 0.6) | 716 | 6 cents | 3.0%, 6 cents |
| 6 | 1.8% (se 0.5) | 602 | 4 cents | 3.5%, 7 cents |

- **Teasers do not transfer.** The NFL Wong legs covered 71.5% in college football (n=1,165, se 1.3): favourites of -7.5 to -8.5 covered 70.5% (n=407), underdogs of +1.5 to +2.5 covered 72.0% (n=758). That is under the 72.37% needed even at -110, a price no US book offers. Every other leg covered 64.9%. The product should not offer a college teaser checker.
- **Lines move as much as in the NBA.** A point or more in 73% of games, three or more in 23%; the closing number is the better forecast (mean absolute error 11.96 against 12.12 for the opener). The side the line moved toward covered 55.3% at the opening number and 50.1% at the close (section 1.1).
- **Byes are priced.** A team off a bye against a team on a normal week covered 50.5% (n=884, se 1.7).
- **Moneylines carry a strong favourite-longshot bias.** Mean overround 4.39% (n=5,899), yet betting every outcome lost 6.30%. Prices of 5.0 to 10.0 returned -17.8% (se 6.5, n=1,137) and 10.0 or longer -21.8% (se 13.1, n=714); prices of 1.1 to 1.3 returned -2.3% (se 1.1, n=1,787).
- **Not measured**: weather, quarterback changes (no starter data in the free files) and lower-division softness. These lines are retail closes, so nothing here shows what a sharp close would say. Unabated calls early-season college basketball an inefficient market where CLV cannot be trusted [V]; early-season college football probably shares that property [A].

### 7.3 NBA

[M] `nba_rest.py` (6,196 regular-season games, 2021-22 to 2026-27, results only), `nba_rest_ats.py` (6,093 with ESPN closing lines) and `nba_totals.py` (6,109 with a closing total).

- **On the scoreboard**: home court +1.97 points (se 0.27); home team on a back-to-back -2.50 (se 0.45); away team on a back-to-back +2.24 to the home side (se 0.43); three or more days of rest is worth nothing measurable (+0.42 and -0.57, se 0.43). 22.5% of home and 25.3% of away team-games are back-to-backs.
- **Against the closing spread**: home team on a back-to-back against a rested visitor covered 44.2% (n=711, se 1.9); the reverse case, home rested against a visitor on a back-to-back, home covered 52.3% (n=883). Betting against the team on the back-to-back: 53.9% (n=1,594, se 1.2). About a point was left unpriced on each side (-0.97, se 0.43 and +0.89, se 0.41). Ashman, Bowman and Lambrinos (2010) found the same pattern over 19 earlier seasons [V, abstract].
- Caution: 53.9% is 1.3 se above the 52.38% break-even, the lines are ESPN-listed retail closes rather than a sharp close, and it is one of several cuts tried. A candidate to track with CLV, nothing more.
- **Lines move a lot**: a point or more in 73% of games and two or more in 37%, mostly on injury and rest news. Stale prices after a late scratch are where retail books are most often wrong, but catching them needs polling the API cannot afford on 500 credits.
- **Totals**: closing total error standard deviation 18.0 points; overs 50.5% (n=6,060). Rest is priced: with one team on a back-to-back overs hit 52.2% (n=1,599, se 1.2), with both 47.5% (n=648, se 2.0), with neither 50.4%. None clears 52.38%.
- **Pace and recent scoring are priced.** The files carry no possessions, so the proxy is the combined score of each team's previous ten games. It correlates 0.82 with the closing total, and when recent games ran six or more points above the closing total the over hit 49.4% (n=767); six or more below, 52.5% (n=629, se 2.0). A hot or cold scoring run is not an edge on its own.
- **Totals move more than spreads**: two points or more in 65% of games, four or more in 32% (n=3,681). The move is information (section 1.1), and it is gone by the close.
- **Travel and time zones**: not measured here (the files carry no venue coordinates). Ashman and colleagues found the back-to-back effect larger after eastward travel [V, abstract].

### 7.4 Soccer

- **Asian handicap** is the lowest-margin market at every book and free of favourite-longshot bias (sections 3 and 5).
- **Draw pricing**: at Pinnacle's close home returned -3.30%, the draw -2.65% and away -6.23%; at the best price the draw returned -0.07% (se 0.87) and away -2.51% [M, 74,513 and 40,080 matches]. The draw is the least overpriced leg and away longshots the most.
- **Favourite-longshot bias** in 1X2: section 5.
- **Lower-league softness**: section 5. Wider margins and more off-market prices, no demonstrated extra profit at a single book.
- **xG regression**: not measured. The plan was to test it on understat's free per-match xG, the source the product already uses, but understat.com answered every request with a "We will come back soon" page on 2026-12-10 (checked at about 06:30 local time, three URL patterns). The published evidence is mixed: a 2023 PLOS ONE study reports xG as a better predictor of a team's future success than traditional statistics [R, search summary; the article page sat behind a browser check], while Shaw (2022) states that "no xG model has been shown to be superior to Dixon-Coles in predicting the future" [V]. Treat xG as an input the soccer model must earn with its own out-of-sample test, not as a known edge.

### 7.5 Tennis

[M] `tennis_facts.py` (29,534 ATP and 27,831 WTA tour-level matches, 2015 to 2026, results only), `tennis_models.py` (the same files from 2009, for ratings) and `tennis_market.py` (16,070 matches with odds, 2021 to February 2024).

- **Serve by surface.** ATP service points won: hard 64.3%, clay 62.0%, grass 66.0% (holds 80.3%, 76.3%, 83.4%). WTA: 56.9%, 55.5%, 58.8% (holds 65.4%, 61.9%, 68.4%). The spread between surfaces is as large as the spread between good and average servers, which is the case for surface-specific ratings.
- **Surface-specific Elo helps only as a blend.** Scored on 24,265 ATP matches from 2015 (ratings built from 2009, K = 250 / (matches + 5)^0.4): all-surface Elo log loss 0.6176, surface-only Elo 0.6271, a 50/50 blend 0.6129 (65.7% winners against 64.2% for the official ranking). WTA, 22,251 matches: 0.6247, 0.6367, 0.6220. A surface-only rating is worse than ignoring surface, because it throws away most of a player's matches.
- **The serve point model holds up.** If every service point is won independently with probability p, a game is held with probability G(p) = p^4 (1 + 4q + 10q^2) + 20 p^3 q^3 p^2 / (1 - 2pq), q = 1 - p. Applied to each player's own serve-point rate in 60,294 ATP player-matches, G predicts a 78.98% hold rate against 79.35% actual; WTA 64.98% against 65.03% (54,144 player-matches). Servers hold slightly more than the model says at the top end (93.0% against 92.3% for players winning 70% to 75% of serve points). One point of serve-points-won is worth about 1.7 points of hold rate near 64% and 2.3 near 56%, so small errors in p matter. Averaging p across players before applying G overstates holds by about 1.4 points (80.78% against 79.35%); apply it per match-up.
- **Best of five.** The better-ranked player won 71.2% of best-of-five matches against 63.1% of best-of-three; with a ranking ratio above five, 86.5% against 77.4%. By price, Pinnacle favourites won 73.6% in best of five (mean price 1.37) against 66.3% in best of three (mean price 1.50). A model fitted on best-of-three must convert to best-of-five explicitly. Measured on the blended Elo: favourites it rated 65% to 80% won 66.7% in best of three (n=6,968) and 75.1% in best of five (n=1,612); those rated 80% or more won 80.9% and 89.9% [M, `tennis_models.py`].
- **Can a rating beat the market?** Kovalchik (2016) tested 11 published models on 2,395 ATP matches from 2014 with bookmakers as the benchmark: the best, an Elo rating, was 75% accurate on top players, "competitive with the bookmakers", and every model was 10 to 20 points less accurate on lower-ranked players [V, abstract]. Competitive is not better. On different samples, so only indicative, Pinnacle's closing price scored a log loss of 0.583 (15,355 matches) against 0.613 for the blended Elo above [M].
- **Favourite-longshot bias is strong.** Pinnacle: prices under 1.2 returned +0.30% (se 0.70, n=2,334), prices of 5+ returned -27.16% (se 4.42, n=2,584). Bet365: -1.12% and -34.10%. Forrest and McHale (2007) report the same bias across the whole range of odds [R].
- **Retirements.** 2.81% of ATP and 3.02% of WTA matches ended by retirement and 0.65% and 0.74% by walkover; ATP Grand Slams 3.67%. 83% (ATP) and 77% (WTA) of retirements came after a full set. The player who retired was the pre-match favourite in 41.3% of retirements, while favourites lose only 31.5% of completed matches (n=470): retirement risk falls disproportionately on favourite backers.
- **Void rules differ by book** [V, Action Network; R for Pinnacle]: some books stand all bets after the first ball, some require one completed set (FanDuel; Pinnacle per its help centre as quoted in search results), DraftKings uses one set for ATP events and majors and the full match for WTA events, and some void the loser's tickets while paying the winner's. A top-down comparison across two books with different rules is not comparing the same bet. The product must show the rule next to the price.
- **Fatigue.** With only the ranking gap controlled, each extra hour the better-ranked player spent on court in the previous round went with a 4.2 point lower win chance (se 0.54, n=10,134 ATP; 4.0 points for WTA). This is confounded with form and there were no odds in that file, so whether the market prices it is unknown.
- **Lower tours.** The Odds API lists 26 ATP and 27 WTA tournament keys (Slams, Masters and selected 500 and 250 events) and no Challenger or ITF keys [V, `/v4/sports?all=true`]. Of the 26 match alerts the ITIA received in the third quarter of 2025, 13 were at Challenger level, 12 at ITF World Tennis Tour level and 1 at a Grand Slam [V]. Lower tours are softer and also carry integrity risk and tiny limits. Leave them out.

---

## 8. Qualitative handicapping

**Narrative angles, tested against the NFL closing spread** [M, `nfl_market.py` section 7, regular season, pushes excluded; break-even 52.38%]:

| Angle | Cover rate | n | se |
|---|---|---|---|
| Lost by 21+ last week ("bounce back") | 52.2% | 1,185 | 1.5 |
| Won by 21+ last week ("letdown"; the angle says fade) | 49.4% | 1,184 | 1.5 |
| Covered last week ("hot team") | 49.8% | 6,516 | 0.6 |
| Lost to this opponent earlier in the season ("revenge") | 52.3% | 1,281 | 1.4 |
| Divisional home underdog | 49.4% | 980 | 1.6 |
| Off a bye against normal rest | 50.7% | 742 | 1.8 |
| Thursday home team | 50.3% | 310 | 2.8 |
| Home underdog (any) | 50.2% | 2,522 | 1.0 |

None clears break-even with significance. Lookahead spots need next week's opponent strength and were not tested; there is no reason to expect a different answer. The same holds in college football, where a team off a bye covered 50.5% (n=884) and no band of favourites cleared break-even [M, `cfb_market.py`].

**Why trends fail**: a trend like "12-3 against the spread in their last 15 as a road underdog" is a small sample chosen after the fact from thousands of possible cuts. Levitt's bettors, who used exactly this kind of reasoning, were indistinguishable from coin tossers [V].

**What survives scrutiny** has three properties: it changes the true probability by an amount that can be measured, it is known before the market has fully reacted, and it can be checked afterwards with CLV.

| Input | Measured size | Source | How a pro uses it |
|---|---|---|---|
| Starting quarterback out | line moves about 2.5 points; teams still missed by 2.05 (se 0.63) on a backup's first start [M] | ESPN injuries endpoint [V, checked 2026-12-10: NFL 32 teams, 800 rows, 8.8 MB of JSON (367 KB gzipped); NBA 95 rows, 1.1 MB; the college football endpoint returned 3 stale rows, so there is no free college injury feed there] | adjust the number, then compare with the market's adjustment |
| NBA back-to-back | 2.2 to 2.5 points on the scoreboard; about 1 point unpriced in this sample [M] | schedule (ESPN) | a rating adjustment, never a pick on its own |
| Wind 15+ mph | totals finish 1.1 to 1.6 points under the close [M] | Open-Meteo forecast API [V, free, no key; check licence terms for commercial use] | lower the total projection before the market does |
| Lineup and injury news | lines move a point or more in 73% of NBA games [M] | ESPN | speed: the value exists between the news and the soft book's move |
| Motivation, travel, altitude, "must win" | not measured | | treat as a reason to check the price, never as a quantity |

The honest framing for the product: qualitative information is an input to the number, shown as a labelled adjustment with its measured size and sample, and judged by whether bets that used it beat the close.

---

## 9. Record keeping and evaluation

Log per bet:

| Field | Why |
|---|---|
| placed_at (UTC), sport, league, event id, start time | timing analysis; hours to start |
| market, selection, line taken, decimal odds taken, book | the bet |
| stake in currency and in units, bankroll at the time | staking review |
| fair probability at bet time, its source (sharp book and de-vig method), edge at bet time | expected value as logged |
| model probability if a model was used, and whether model and market agreed | to grade the model separately |
| Pinnacle limit or exchange liquidity if returned (`includeBetLimits`) | confidence marker [V, Buchdahl] |
| closing line and closing prices at the same book and at the sharp book, capture time and source | CLV |
| result, profit, void or push flag, retirement rule applied | results |
| tags: reason for the bet (top-down, model, weather, injury, teaser) | which ideas work |

Report:

- **Return on turnover** with a 95% interval: mean profit per unit staked plus or minus 1.96 times its standard deviation divided by the square root of the number of bets.
- **Mean CLV** with the same interval, and the share of bets that beat the close. Verdict text from the z-score: under 50 bets or between -2 and +2, "too early to tell"; above +2, "beating the close"; below -2, "behind the close".
- **Expected against actual profit** on one chart: cumulative stake times edge at bet time, cumulative stake times CLV, cumulative actual profit. Buchdahl's record is presented exactly this way [V].
- **Retention**: mean CLV divided by mean logged edge. Under about 50% means the logged edges are flattering [V, Buchdahl].
- **Drawdown**: current and worst peak-to-trough in units, next to what the simulation says is normal for this staking (median worst drawdown over 1,000 bets at quarter Kelly with a true 5% edge: 26%; 90th percentile 39%) [M].
- **Breakdowns** by sport, market, book, price band, hours before start and tag, each with n and an interval so small cells are not over-read.

---

## 10. What realistic outcomes look like

- **Edges are small.** Verified top-down records: 3.4% on about 20,000 live bets, 4.9% on 26,960 [V]; our backtests 4.6% (soccer) and 6.4% (tennis) at the best price before limits [M]. A 55% record at -110 is a 5% return and is elite.
- **Most bettors lose about the margin.** 1,073,029 picks by 6,044 Pyckio tipsters at Pinnacle prices returned -2.17% in aggregate against -2.36% expected from chance; 35.4% of tipsters were ahead after eight months against 41.6% expected by chance [V]. 48 tennis tipsters, 7,170 bets: 59.1% of their prices beat the close, yet they returned -0.94% because beating the closing price is not the same as beating the no-vig closing price [V].
- **"Win rate" is the wrong target.** A tipster with 66% winners at average odds of 1.66 makes about 10%, and one with 80% winners at 1.20 loses [V, Buchdahl's worked example; arithmetic]. The break-even win rate at the price is the bar, and the table in section 3 shows that five cents of price is worth more than a point of win rate.
- **What a user who wants a high win rate can honestly be given**: a filter for shorter prices. The sharp-anchor rule restricted to prices of 2.5 or shorter won 57.5% of 8,904 soccer bets and returned +4.58%, the same return as the unrestricted rule with far smaller swings [M]. Short prices also sit on the right side of the favourite-longshot bias.
- **Variance is large.** With a real 3% edge, one 500-bet season in four or five loses money [M].
- **Winners get limited** at retail books (section 5). A method that depends on soft books has a finite life per account.
- **Edges decay.** A recent analysis of Buchdahl's data reports that Pinnacle-based value bets since 2023-24 returned 1.9% on 6,806 bets against 4.2% expected [R]. Our 2020-21 onward split was still +4.13% at the best price [M].

What no tool can promise: that any bet wins; that a measured historical edge persists; that the price shown is still available or that the book will accept the stake; that an account stays unrestricted; that a model beats the closing line. The product can promise only to show its working: the price, the fair price and its source, the sample behind every number, and the user's own CLV.

---

## 11. Prioritised feature list

Data rule for every feature: free public data or The Odds API inside 500 credits a month. Credit costs are from the API guide [V]. Wording is product copy: no em dashes, no emojis, no promise of profit. Prices, edges and counts of the user's own bets inside the wording examples are placeholders to be filled from live data; every quoted sample size and historical rate is a measured figure from this report.

Speed [M, `devig_timing.py`, timed on the research laptop, so the server will differ in absolute terms]: the power de-vig of 10,000 three-way markets takes about 16 ms vectorised in numpy and about 0.2 ms for one market; the multiplicative method takes 0.1 ms for 10,000. A full scan of one sport is a few hundred markets, so all of M1, M2, M4 and M7 can be computed in well under 50 ms from one cached odds response. The slow part is the network call, which should happen on a schedule and be served from a snapshot (with its timestamp shown), never per page view. The sport tables in M9 are static files.

### Must have

**M1. Fair price from a sharp anchor on every scanned bet**

- Behaviour: each price shows the fair price, the edge against it and where the fair price came from ("Pinnacle, margin removed").
- Data: one Odds API call per sport scan with `bookmakers=pinnacle,betfair_ex_eu,` plus up to eight books the user can bet at, `markets=h2h,spreads,totals` (3 credits; soccer `h2h,totals` 2 credits; tennis `h2h` 1 credit).
- Compute: power de-vig of the anchor's prices for the same market and line; edge = price times fair probability minus 1. If both Pinnacle and Betfair Exchange quote, average their fair probabilities (the 50/50 pool had the best log loss [M]). If neither quotes, fall back to the consensus of all books with the power de-vig and say so. Two guards: (1) compare spreads and totals only at the same line. A half point across the 3 is worth about 20 cents in the NFL, more than most edges, so when the anchor's line differs from the book's line either convert with the measured push rates (N2) or do not flag. (2) An exchange price used as a place to bet must be reduced by the exchange's commission before the edge is computed; as an anchor it is used as quoted.
- Flag rule: edge of 2% or more and price of 5.0 or shorter with a sharp anchor [M, +4.59%, se 0.95]; 3% or more when only a consensus anchor exists [M, +3.59%, se 1.87 at 3% against about zero at 1% to 2%]; longer prices only when the edge also survives the worst-case de-vig.
- Wording: "Fair price 2.10 (Pinnacle, margin removed). This price is 3.1% better than fair right now. An edge at bet time is an upper bound: in our soccer test about 4 in 5 of it survived to kick-off at the best price and 2 in 5 at a single book."

**M2. Line shopping table with hold and break-even**

- Behaviour: for each market, every book's price side by side, best price highlighted, the book's hold, and the break-even win rate at the best price.
- Data: same call as M1. ESPN's scoreboard adds DraftKings open and current prices for NFL, NBA, college football and soccer at no cost [V].
- Compute: hold = 1 minus 1 over the sum of inverse prices; break-even = 1 over decimal odds.
- Wording: "Best price -105 at BetRivers. Break-even 51.2%. The same bet at -110 needs 52.4%."

**M3. Bet log with closing line value**

- Behaviour: one tap logs a scanned bet (or manual entry). After the start the bet shows its closing price, CLV, and result. A running panel shows mean CLV, its interval and a plain verdict.
- Data: closing prices, in order of preference: (1) a sharp close from one event-level Odds API call shortly before the start, 1 credit per logged event with one market; (2) free closes: ESPN DraftKings current line at start for NFL, NBA, college football and soccer [V]; nflverse `spread_line`, `total_line`, moneylines [V, updated through 2026-12-07 when fetched]; football-data.co.uk closing columns `BFECH/BFECD/BFECA`, `B365CH..`, `AvgCH..`, `MaxCH..` [V]. Label which source graded each bet. Results from ESPN (The Odds API scores endpoint costs 1 to 2 credits).
- Compute: section 1.2 and section 9.
- Wording: "Closing line value: +2.4% on 86 bets (plus or minus 1.9%). You are beating the closing price. This is the best early sign of an edge; it is not a guarantee of profit." And for small samples: "Too early to tell. About 100 bets are needed to confirm a 2% edge from closing prices, and about 9,000 from results alone."

**M4. Staking guide**

- Behaviour: user enters a bankroll; each flagged bet shows a suggested stake in units and currency; an exposure bar shows units open against the cap.
- Data: none beyond M1.
- Compute: quarter Kelly on the edge against the sharp fair price, capped (defaults in section 4, all user-editable and labelled as defaults).
- Wording: "Suggested stake 0.8 units (quarter Kelly, capped at 1.5). Defaults, not advice. In simulation quarter Kelly kept the chance of halving the bankroll under 5% even when the edge was overstated 2.5 times; full Kelly made it 71%."

**M5. Results dashboard that separates luck from skill**

- Behaviour: return on turnover with interval, CLV, expected against actual profit chart, retention, drawdown, breakdowns.
- Data: the bet log.
- Compute: section 9.
- Wording: "Return +3.1% on 412 bets. The range consistent with luck alone is -6% to +12%, so results cannot yet confirm an edge."

**M6. Market-first use of our own models**

- Behaviour: where a sharp anchor exists the edge is computed against it, and the model appears as a second opinion ("model: 54%, market: 51%"). A bet is flagged on the model's view only in markets where the model has earned it.
- Data: model outputs; the bet log.
- Compute: track CLV of model-driven flags separately per sport and market. Promote a model from "second opinion" to "can flag" when its flags show mean CLV above zero by two standard errors on at least 200 bets [A, threshold is a convention]. Linear pooling showed a soft source added nothing to Pinnacle before the close [M]; whether our models add anything is for the per-sport research to show.
- Wording: "The model disagrees with the market by 3 points. Models earn trust here by beating the closing price; this one is still on trial (41 bets)."

**M7. Confidence labels by market and timing**

- Behaviour: each flagged bet carries High, Medium or Low confidence with the reason.
- Data: market type, hours to start, number of books quoting, whether a sharp anchor quoted, `includeBetLimits` where returned.
- Compute: High = main line, sharp anchor, inside 6 hours. Medium = main line 6 to 24 hours out, or Asian handicap and totals with a sharp anchor. Low = more than 24 hours out, consensus anchor only, props, derivatives, lower leagues [A, tiers; grounded in Buchdahl's retention table [V] and Unabated on props [V]].
- Wording: "Low confidence: more than 24 hours before the start. In a sample of 61,979 logged value bets almost none of the early edge survived to the close."

**M8. Price movement indicator**

- Behaviour: open, current and (after the start) closing line for each game, with an arrow and size of the move.
- Data: ESPN scoreboard `pointSpread/total/moneyline` objects carry `open` and `close` for DraftKings [V]; our own snapshots from each scan. Caveat [V, live check 2026-12-10]: in the NFL the ESPN `open` looks like a look-ahead number posted long before game week (the posting time is not given). In this week's 15 games it differed from the current line by a median of 3.5 points and by 7 or more in four games, with the favourite flipped in five. For the NFL and college football show our own first snapshot of the week as the opener, and label ESPN's number "first posted line". For the NBA the ESPN opener is a day-before number and can be used as is.
- Compute: difference in points and in no-vig probability.
- Wording: "Opened -2.5, now -4. The move has already happened; taking the same side now has not been profitable in our tests, and betting against it did worse."

**M9. Sport-specific numbers that are measured**

- NFL: half-point value table and a "this line sits on a key number" note; teaser checker that accepts only Wong legs, asks for the price and shows break-even per leg against the measured 74.7% (n=1,447); wind flag for outdoor games from the forecast; backup quarterback flag.
- NBA: rest flags (back-to-back worth about 2.2 to 2.5 points on the scoreboard) feeding the rating, shown as an adjustment.
- Soccer: Asian handicap shown first where quoted; 1X2 longshots (price above 5.0) hidden by default.
- Tennis: surface and best-of-five shown; each book's retirement rule shown beside its price; longshots hidden by default.
- College football: its own half-point table (3 is worth about 15 cents, 7 about 14, against 20 and 14 in the NFL); no teaser checker (the NFL legs covered 71.5% of 1,165, under break-even at every price on offer); moneyline longshots (price above 5.0) hidden by default.
- Data: nflverse games file, ESPN, Open-Meteo, the tables in section 7. The tables are static measurements: store them as small JSON files with their sample sizes and the date measured, and rebuild them once a season with the scripts in section 15.
- Wording example: "Buying the half point from -3 to -2.5 is worth about 20 cents. This book charges 25. Not worth it." And: "Wind forecast 18 mph. In 490 past games with 15 to 19 mph the total finished 1.6 points under the closing number on average. Measured on game-day wind, so the forecast is a weaker signal."

**M10. Context notes on every game (the qualitative layer)**

- Behaviour: each game card lists the things that change the true number, in three groups. "Measured": the factor, its measured size and its sample. "Known, not measured": listed as a reason to check the price, with no number attached. "Tested, no edge": the narrative angles from section 8, shown so the user stops paying for them.
- Data: ESPN injuries (NFL, NBA), ESPN schedule for rest and byes, Open-Meteo forecast for outdoor NFL games, starting quarterback from ESPN, surface and format for tennis, our own line snapshots. No free feed for college injuries or tennis fitness.
- Compute: rule-based flags from the tables in sections 7 and 8, each with n and standard error stored beside it. A note never changes the flagged edge unless the adjustment has been promoted through the candidate tracker (N6). Parse the NFL injuries response once per refresh, keep only starters and status, and drop the rest (8.8 MB of JSON does not belong in a 512 MB process for long).
- Wording: "Measured: visitors are on the second night of a back-to-back. Worth about 2.2 points on the scoreboard in 6,196 games; the closing line has usually priced most of it." "Known, not measured: must-win spot for the home side." "Tested, no edge: revenge game. Teams in this spot covered 52.3% of 1,281, which is break-even."

**M11. Plain statement of limits, and the glossary**

- Behaviour: a short page and a line under the scanner.
- Wording: "Plus100 compares prices and shows its working. It cannot know results. Most bettors lose over time. Books may restrict accounts that win. Bet only what you can afford to lose."

### Nice to have

**N1. Teaser shopper across books**: list each book's two and three team teaser prices (manual table; the API does not carry teaser prices) and the break-even per leg. NFL only. Wording: "At -130 a two-team teaser needs 75.2% per leg. These legs have covered 74.7% of 1,447 since 1999."

**N2. Alternate line pricer**: convert a fair price at one line to a fair price at another using the measured push probabilities (NFL and college football, which differ: sections 7.1 and 7.2) or per-point values (NBA). Feeds CLV for moved lines and half-point decisions.

**N3. Props on demand**: user picks one game; one event-level call per market (1 credit each) prices props across books; edge against the book consensus with the power de-vig, always Low confidence, no CLV verdict. Show the monthly credit meter. Wording: "Props are thinly traded. Closing prices are not a reliable yardstick here, so these are graded on results only."

**N4. Parlay honesty check**: for any parlay the user builds, show the combined hold and the fair price from the legs' no-vig probabilities. Wording: "This three-leg parlay pays +550. Fair is about +640. The book keeps 12%."

**N5. Limit and liquidity marker**: where `includeBetLimits=true` returns exchange liquidity, show it and use it in M7.

**N6. Candidate-edge tracker**: a public scoreboard of the three quantified candidates (wind, backup quarterback, back-to-back) with live sample, cover rate and CLV, so they are promoted or retired on evidence.

**N7. Second anchor for US sports**: add `novig`, `prophetx` or `kalshi` (us_ex) to the anchor pool once their coverage is confirmed with one test call.

Not recommended: reverse line movement or "public money" indicators (no reliable free data, and fading moves lost in every test); steam alerts (need polling the budget cannot fund); lower-tier tennis; any "lock", "guaranteed" or win-rate-ranked list.

---

## 12. Glossary for the product

- **Closing line value (CLV)**: how the price you took compares with the fair price when betting closed. Positive means you beat the market. Over many bets it is the best early sign of an edge.
- **Hold**: the share of all money staked that a book expects to keep on a market. A -110 / -110 market has a 4.5% hold.
- **Margin, vig, juice**: the book's fee built into its prices. The reason the two sides of a bet add up to more than 100%.
- **No-vig price (fair price)**: the price with the book's margin removed. What the bet would pay if the book took no fee.
- **Edge**: how much better your price is than the fair price, as a percentage. An edge of 3% means an expected return of 3 cents per dollar staked, if the fair price is right.
- **Break-even win rate**: how often a bet at this price must win to make no profit and no loss. At -110 it is 52.4%.
- **Unit**: your standard stake, set as a small fixed share of your bankroll (1% by default). Results in units can be compared across bankroll sizes.
- **Kelly**: a formula for the stake that grows a bankroll fastest when the edge is known exactly. Because edges are estimates, Plus100 suggests a quarter of it.
- **Key number**: a margin of victory that happens far more often than its neighbours. In the NFL, 3 (15% of games) and 7 (9%).
- **Teaser**: a parlay where every spread is moved in your favour, usually by 6 points, for a lower payout. Every leg must win.
- **Sharp book**: a book that takes large bets from winning bettors and moves its prices on them, so its prices are the most accurate. Pinnacle is the standard example.
- **Top-down**: betting by comparing prices across books against a sharp book's fair price, instead of predicting the game yourself.
- **Steam**: a fast price move that starts at sharp books and spreads to the rest.
- **Push**: the result lands exactly on the line and the stake is returned.
- **Asian handicap**: a soccer spread with no draw outcome, including quarter-goal lines that split the stake across two lines.

---

## 13. Credit budget sketch (500 credits a month)

Verified cost rules [V]: `/v4/sports` and `/v4/sports/{key}/events` are free (both returned `x-requests-last: 0` today; 486 of 500 credits remained). `/odds` costs markets times regions, with 10 named bookmakers counting as one region. Event-level odds cost unique markets returned times regions. Scores cost 1, or 2 with `daysFrom`. Historical odds are paid plans only. Soccer leagues and tennis tournaments are each their own sport key (38 soccer keys active today).

A month with all five sports in season [A, schedule is a proposal]:

| Sport | Scans | Credits each | Per month |
|---|---|---|---|
| NFL | 3 a week (Wednesday, Saturday, Sunday morning) | 3 | 39 |
| College football | 2 a week (Thursday, Saturday morning) | 3 | 26 |
| NBA | 1 a day, a few hours before the first tip | 3 | 90 |
| Soccer | 5 leagues, 2 a week | 2 | 87 |
| Tennis | 2 tournament keys, 1 a day for about 24 days | 1 | 48 |
| Total scheduled | | | 290 |
| Reserve: sharp closing snapshot for events with a logged bet, on-demand refresh, props | 1 per event | | 210 |

Everything else (results, schedules, DraftKings open and current lines, injuries, weather, closing lines for the NFL and soccer) comes from free sources.

---

## 14. What I could not verify

- Whether Pinnacle and Betfair Exchange rows are populated for every sport and market in live Odds API responses (needs one paid call per sport). Until checked, M1 needs the consensus fallback.
- Which book is sharpest per US sport by measurement. The statements in 2.3 are Unabated's, not ours; historical multi-book US odds are paid data.
- Sport-by-sport Pinnacle limits.
- The text of Miller and Davidow's and Wong's books. Their ideas are represented through Unabated's account of Wong [V], a Yahoo Sports interview with Miller [V], and descriptions of the book [R]. Legal Sports Report's excerpts returned HTTP 403.
- Baker and McHale (2013), Moskowitz (2021), Kovalchik (2016), Clarke and colleagues (2017), Ashman and colleagues (2010), Whelan (CEPR DP17948): abstracts only, not the full papers. Forrest and McHale (2007) and the 2023 PLOS ONE xG study: search summaries only [R]. Štrumbelj (2014), often cited for Shin's method beating simple normalisation, was not reached at all and is not relied on.
- Parlay hold figures: trade press, not the regulators' own tables [R].
- xG regression: not measured, because understat.com served a maintenance page for every request on 2026-12-10. The product's xG refresh depends on that one source.
- NBA pace was measured only through a scoring proxy (no possessions data); NBA travel, college football weather and quarterback changes were not measured.
- College football and NBA lines are ESPN-archived retail lines. The college opener exists for 2023 to 2026 only, and when ESPN's "open" was posted is not recorded (see the NFL caveat in M8).
- tennis-data.co.uk returned HTTP 403 to direct download today, so it cannot be relied on as a live source of tennis closing prices; the tennis odds files used here (2021 to February 2024, tennis-data.co.uk column format) were already in the shared scratchpad and I did not verify the mirror they came from.
- The tennis match files are third-party GitHub mirrors of Jeff Sackmann's dataset (the copies in the shared scratchpad carry the readme of `Aneeshers/tennis-sackmann-archive`). Their licence is CC BY-NC-SA 4.0, which is non-commercial and share-alike: fine for research, a question to settle before a paid product ships anything derived from them. The 2026 file ends on 2026-05-25 (1,449 matches), so tennis figures labelled "to 2026" cover five months of that year.
- ESPN's scoreboard showed no odds for tennis (off season, one event), so a free tennis price source is unconfirmed.
- NBA closing lines are ESPN-listed retail closes; the back-to-back result should be re-tested against a sharp close.
- NFL wind is game-day observation, not forecast.
- The "best price" backtests include prices that may not have been obtainable together, and no account limits.

---

## 15. Sources and reproduction

Primary sources fetched 2026-12-10:

- Buchdahl, The Wisdom of the Crowd (PDF): https://www.football-data.co.uk/The_Wisdom_of_the_Crowd.pdf
- Buchdahl, Wisdom of the Crowd selections page and Pinnacle feed notice: https://www.football-data.co.uk/wisdom_of_crowd_bets.php
- Buchdahl blog: https://football-data.co.uk/blog/pinnacle_efficiency.php , /closing_odds.php , /pinnacle_limit.php , /wisdom_of_crowd_betting_system_closing_odds.php , /opening_price_wisdom.php , /steamers_and_drifters.php , /kelly_staking.php , /luck_skill_sports_betting.php , /sports-betting_winners_and_losers.php , /beat_the_market.php , /sports_betting_random.php , /unwise_points_spread.php
- Buchdahl for Pinnacle: https://www.pinnacle.com/betting-resources/en/betting-strategy/what-can-closing-odds-tell-us-about-profit-expectation/xqp2jmbsbhbwep88
- Buchdahl, CLV guide: https://www.pinnacleoddsdropper.com/guides/closing-line-value--clv-demystified-by-expert-joseph-buchdahl
- football-data.co.uk column notes: https://www.football-data.co.uk/notes.txt
- Unabated: https://unabated.com/post/what-is-the-unabated-line , /post/who-sets-the-sports-betting-line-market-makers , /post/getting-precise-about-closing-line-value , /post/profitable-nfl-teaser-bets , /post/misconceptions-about-bankroll-management
- Levitt (2004), Economic Journal 114: https://pricetheory.uchicago.edu/levitt/Papers/LevittWhyAreGamblingMarkets2004.pdf
- Thorp (2006), The Kelly Criterion in Blackjack, Sports Betting and the Stock Market, Handbook of Asset and Liability Management vol. 1, ch. 9 (the paper's own sections 7.1 to 7.3): https://gwern.net/doc/statistics/decision/2006-thorp.pdf
- Baker and McHale (2013), Decision Analysis 10(3), abstract: https://econpapers.repec.org/RePEc:inm:ordeca:v:10:y:2013:i:3:p:189-199
- Kovalchik (2016), Journal of Quantitative Analysis in Sports 12(3), abstract: https://econpapers.repec.org/RePEc:bpj:jqsprt:v:12:y:2016:i:3:p:127-138:n:1
- Moskowitz (2021), Journal of Finance 76(6), abstract: https://econpapers.repec.org/RePEc:bla:jfinan:v:76:y:2021:i:6:p:3153-3209
- Shaw (2022), The Conversation, on xG against Dixon-Coles: https://theconversation.com/a-brief-history-of-statistics-in-football-why-actual-goals-remain-king-in-predicting-who-will-win-194314
- Kaunitz, Zhong, Kreiner (2017): https://arxiv.org/abs/1710.02824
- Clarke, Kovalchik, Ingram (2017), American Journal of Sports Science 5(6), doi 10.11648/j.ajss.20170506.12
- Whelan, CEPR DP17948 abstract: https://ideas.repec.org/p/cpr/ceprdp/17948.html ; Hegarty and Whelan summary: https://karlwhelan.com/sports-betting-asian-handicap-vs-1x2/
- Ashman, Bowman, Lambrinos (2010) abstract: https://econpapers.repec.org/RePEc:sae:jospec:v:11:y:2010:i:6:p:602-613
- Ed Miller interview: https://sports.yahoo.com/books-to-read-why-the-logic-of-sports-betting-is-a-must-have-155411907.html
- Action Network, teaser prices: https://www.actionnetwork.com/education/which-sportsbooks-have-the-best-nfl-teaser-prices ; tennis rules: https://www.actionnetwork.com/tennis/tennis-betting-rules-player-retires-rain-weather-delay
- Massachusetts limiting data: https://www.sportsbettingdime.com/news/industry/analysis-massachusetts-sports-betting-player-limitation-numbers-are-low-but-consistent-winners-more-likely-to-be-limited/
- ITIA third quarter 2025: https://itia.tennis/news/itia-news/itia-quarterly-update-quarter-3-2025/
- The Odds API: https://the-odds-api.com/liveapi/guides/v4/ , https://the-odds-api.com/sports-odds-data/bookmaker-apis.html , update intervals and betting markets pages; free calls made: `GET /v4/sports?all=true` and `GET /v4/sports/{americanfootball_nfl, americanfootball_ncaaf, basketball_nba, soccer_epl}/events` (each returned `x-requests-last: 0`; 31, 49, 14 and 20 events)
- Free data endpoints checked: https://github.com/nflverse/nfldata/raw/master/data/games.csv ; https://site.api.espn.com/apis/site/v2/sports/{football/nfl, basketball/nba, football/college-football, soccer/eng.1, tennis/atp}/scoreboard ; https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries ; https://api.open-meteo.com/v1/forecast (`hourly=wind_speed_10m,wind_gusts_10m,temperature_2m,precipitation&wind_speed_unit=mph`) ; ESPN archived lines per game: `sports.core.api.espn.com/v2/sports/football/leagues/college-football/events/{id}/competitions/{id}/odds` (used by `docs/research/cfb_backfill.py` to build `data/cfb/lines.csv`)
- Not reachable today: https://understat.com/getLeagueData/{league}/{season} (maintenance page), https://pmc.ncbi.nlm.nih.gov/articles/PMC10075453/ (browser check), tennis-data.co.uk (HTTP 403)

Scripts (`docs/research/pro-strategy-scripts/`, pandas and numpy only, run from the repo root with `.venv/bin/python`):

| Script | Input | What it measures |
|---|---|---|
| `common.py` | `data/club/*.csv` | loaders and the six de-vig methods |
| `soccer_market.py` | `data/club` | de-vig comparison, favourite-longshot bias, CLV against return, top-down backtests, tiers, line shopping, margins, steam |
| `soccer_anchor.py` | `data/club` | weight on the sharp price, over/under top-down, early best price |
| `soccer_exchange.py` | `data/club` | Betfair Exchange against Pinnacle as anchor |
| `rule_comparison.py` | `data/club` | today's scanner rule against the proposed rule |
| `nfl_market.py`, `nfl_extra.py` | nflverse `games.csv` (path as argument) | key numbers, half points, teasers, wind, rest, angles, moneylines, home field, quarterback changes |
| `nba_rest.py`, `nba_rest_ats.py` | `data/nba/games.csv`, `data/nba/lines.csv` | rest on the scoreboard and against the spread, open to close, value of a point |
| `tennis_facts.py` | folder of Sackmann-format match files | retirements, best of five, serve by surface, fatigue |
| `tennis_market.py` | folder of tennis-data.co.uk format files | margins, favourite-longshot bias, de-vig, top-down, line shopping |
| `cfb_margins.py` | `data/cfb/games.csv` | college football margins |
| `cfb_market.py` | `data/cfb/games.csv`, `data/cfb/lines.csv` | college football against the closing spread: baselines, key numbers, teaser legs, opener to close, byes, moneylines |
| `nba_totals.py` | `data/nba/games.csv`, `data/nba/lines.csv` | NBA totals: rest, recent scoring, opener to close |
| `tennis_models.py` | folder of Sackmann-format match files | independent-points serve model against actual holds; all-surface, surface-only and blended Elo; best-of-five calibration |
| `risk_of_ruin.py` | none | risk of ruin for flat stakes, formula against simulation |
| `devig_timing.py` | none | run time of the de-vig methods |
| `staking_sim.py`, `kelly_simultaneous.py` | none | break-even, sample sizes, Kelly simulations |

Column conventions: football-data.co.uk `PSH/PSD/PSA` (Pinnacle pre-close), `PSCH..` (Pinnacle close), `B365H..`/`B365CH..`, `AvgH..`/`AvgCH..`, `MaxH..`/`MaxCH..`, `BFEH..`/`BFECH..` (Betfair Exchange), `FTR`. nflverse: `spread_line` positive means the home team is favoured, `result` is home minus away, `total_line`, `home_moneyline`, `away_moneyline`, `home_rest`, `away_rest`, `roof`, `wind`, `temp`, `home_qb_name`, `away_qb_name`. `data/nba/lines.csv`: `spread_home` negative means the home team is favoured, `spread_home_open`, `total`, `total_open`, `ml_home`, `ml_away`. `data/cfb/lines.csv`: `spread` is the home spread (negative means the home team is favoured), `open_spread`, `total`, `home_ml`, `away_ml`, `books`. Sackmann format: `surface`, `best_of`, `score`, `winner_id`, `loser_id`, `w_svpt`, `w_1stWon`, `w_2ndWon`, `w_SvGms`, `w_bpSaved`, `w_bpFaced` and the `l_` equivalents.
