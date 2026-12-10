# The shared market engine (`backend/edge.py`): design, evidence and prototype

Research report, 10 December 2026. One engine prices every market of every sport:
soccer, NBA, NFL, college football, tennis and player props.

- Prototype (standard library and numpy only, no network): `docs/research/edge_prototype.py`
- Measurements on real prices and results: `docs/research/market_engine_study.py`
- Related: `docs/research/pro-strategy.md` (how professionals work), `docs/contract/CONTRACT.md` section 5 (row shape)

How to read the evidence tags:
**[M]** measured here on real data (sample given), **[V]** verified by fetching the source today,
**[P]** a risk or budget policy (a choice, not an estimate), **[A]** an assumption that nothing here could test.
Log loss differences are quoted in units of 0.0001 with their standard error; lower is better.

---

## 0. What a builder needs to know

1. **Ask for ten named books, not regions.** `bookmakers=pinnacle,draftkings,fanduel,betmgm,betrivers,espnbet,hardrockbet,bovada,betonlineag,lowvig`
   costs the same as one region [V] and adds a sharp anchor. Today's `regions=us,us2` costs two regions and
   contains no sharp book [V].
2. **Remove the margin per book with a method chosen per sport** [M]: power for soccer and tennis, Shin for
   college football, proportional for NBA and NFL. The proportional method used everywhere today overstates
   longshots: on soccer it turned the market part of today's rule into a loser (18,874 bets, return -5.65%).
3. **The fair price is a weighted median in which the sharp books hold 45% of the vote** [M]. The sharp number
   stands unless every other book sits on the same side of it. With no sharp book it is the plain median, the
   bar rises and long prices are cut off.
4. **A bet is "value" when the best price beats the fair price by at least 2% and by at least 1.0 point of
   probability, at odds no longer than 10** (1.5 points and odds no longer than 5 without a sharp book) [M].
   On 61,652 soccer matches this selected 4,333 bets that returned +8.06% (se 1.92) and beat the sharp close by
   4.95% on average; both halves of the sample were positive. These are historical, in-sample figures with
   prices assumed available. They are not a forecast.
5. **Three books make a market** [M]. Bets picked against a median of two books beat the close 48% of the
   time; against three, 71%.
6. **A price far from the pack is a warning, not a rejection** [M]. In simultaneous real prices those bets were
   the best ones. The engine flags them `check_price` and shows the shortest price still worth taking
   (`playable_to`). Only a price more than 10 points out is treated as an error.
7. **A line only one or two books hang is priced from the market's main line** through the sport's own score
   distribution (`shift_line`). That is how a book still on +3 when the market is +2.5 gets found.
8. **Stake a quarter of Kelly, at most 2% a bet, one stake per game and subject, at most 10% a day** [P],
   with the measured consequences in section 5.
9. **The model is a second opinion.** It moves the probability by its fitted weight and sets the grade:
   A when market and model each clear the bar on their own, B when the market does and the model is absent or
   not against, C when only the model sees it or the two disagree. The market-only edge is always reported
   separately (`price_vs_fair_pct`).
10. **One paid scan is shared by every visitor**, served for 12 hours (24 when nothing starts within a day)
    with one more look in the last 3 hours before the first start, behind a guard that keeps 12 credits for
    every later day of the month [P]. Today every click spends credits: up to 22 for a soccer sweep.
11. **Closing line value is captured free** for NBA, NFL and college football (ESPN's core odds resource keeps
    the DraftKings close [V]) and for soccer (football-data.co.uk closing columns [V]). Tennis has no free
    closing source that could be verified.

---

## 1. The engine today

Read in `backend/bestbets.py` (`collect_groups`, `grade_groups`, `best_bets`, `_targeted`) and
`backend/nba.py` (`grade_odds`, `grade_prop_event`, `grade_props`).

| Step | What the code does |
|---|---|
| Group | per event, `(market, line)`; spreads keyed by the home side's signed line; props by `(player, line)` |
| De-vig | proportional: `p_i = (1/o_i) / sum(1/o)` per book, complete quotes only |
| Consensus | plain median of the de-vigged probabilities across books |
| Price | best price across books |
| Blend | `0.75 * market + 0.25 * model` (`FITTED_MARKET_WEIGHT`, fitted on soccer, borrowed for the NBA) |
| Stake | quarter Kelly, no cap |
| Bar | edge above 1%, or above 2.5% when the blended probability is under 0.25 |
| Scope | only propositions the model can price (half lines only) |
| Books | `regions=us,us2` (props: `us`) |
| Cache | none: every request calls The Odds API |

What that costs, from the code and the verified cost rule (section 2.1):

| Request | Calls | Credits per click |
|---|---|---|
| Soccer sweep | one `h2h` call per competition that has fixtures, 11 competitions, 2 regions | up to 22 (10 today: 5 of the 11 have a match within 48 hours [V]) |
| Soccer, one match | `h2h,totals,btts,spreads`, 2 regions | 8 |
| NBA slate | `h2h,spreads,totals`, 2 regions | 6 |
| NBA props, one game | 4 markets, 1 region | 4 |

Five hundred credits buy about 23 full soccer sweeps or 83 NBA scans a month.

What the measurement says [M]. The market part of today's rule (proportional de-vig, plain median of the
retail books, bar 1% or 2.5%), run on 61,652 soccer matches with the best of five retail prices:
18,874 bets at mean odds 7.31, claimed edge +6.54%, realised **-5.65%** (se 1.71), CLV -3.04%.
On closing prices (23,681 matches): 6,593 bets, realised -4.26% (se 2.84). The model term of the live rule is
not in this test; the point is that the market term on its own selects longshots whose probability the
proportional method overstates. `docs/research/pro-strategy.md` reaches the same result on a wider sample
(54,404 bets, -5.23%).

Two smaller findings:
- `odds_error` maps HTTP 429 to "quota". The provider documents 429 as the rate limit
  (`EXCEEDED_FREQ_LIMIT`) and reports an exhausted quota as `OUT_OF_USAGE_CREDITS` in the `error_code` field
  of the JSON body [V]. An invalid key returned `401` with
  `{"message": ..., "error_code": "INVALID_KEY", "details_url": ...}` when tried today [V]. The new client
  should map on `error_code`, not on the status alone.
- The NBA and props graders skip nothing for staleness, line mismatch across books is handled (good), and a
  game that has started is kept out only by the `commenceTimeFrom` filter.

---

## 2. The Odds API v4, verified

Fetched today and compared with copies saved earlier the same day (identical):
`https://the-odds-api.com/liveapi/guides/v4/`,
`https://the-odds-api.com/sports-odds-data/bookmaker-apis.html`,
`https://the-odds-api.com/sports-odds-data/betting-markets.html`,
`https://the-odds-api.com/sports-odds-data/update-intervals.html`,
`https://the-odds-api.com/liveapi/guides/v4/api-error-codes.html`,
`https://the-odds-api.com/historical-odds-data/`, the home page (plans) and the per-sport pages.

### 2.1 Endpoints and credit rules [V]

| Endpoint | Returns | Cost |
|---|---|---|
| `GET /v4/sports` (`all=true` for out of season) | sport keys with `key, group, title, description, active, has_outrights` | 0 |
| `GET /v4/sports/{sport}/events` | `id, sport_key, sport_title, commence_time, home_team, away_team`; filters `commenceTimeFrom`, `commenceTimeTo`, `eventIds` | 0 |
| `GET /v4/sports/{sport}/odds` | every listed event with bookmaker prices; featured markets only (`h2h, spreads, totals, outrights`) | markets x regions |
| `GET /v4/sports/{sport}/events/{id}/odds` | one event, any market key | unique markets returned x regions |
| `GET /v4/sports/{sport}/events/{id}/markets` | which market keys each book has for the event | 1 |
| `GET /v4/sports/{sport}/scores` | live and recent scores | 1, or 2 with `daysFrom` |
| `GET /v4/sports/{sport}/participants` | teams or players | 1 |
| `GET /v4/historical/...` | past snapshots | 10 x markets x regions, paid plans only (`HISTORICAL_UNAVAILABLE_ON_FREE_USAGE_PLAN`) |

Rules that shape the design, quoted from the guide:
- "cost = [number of markets specified] x [number of regions specified]". The cost does not depend on how many
  events or books come back.
- `bookmakers`: "Every group of 10 bookmakers is the equivalent of 1 region ... Bookmakers can be from any
  region." If both are given, `bookmakers` takes priority.
- "If no events are returned, the request will not count against the usage quota." For the per-event
  endpoint: "Responses with empty data do not count", and markets with no data are not charged.
- Every response carries `x-requests-remaining`, `x-requests-used`, `x-requests-last`.
- Credits reset on the first of every month (FAQ). The free plan is 500 credits a month, "Most bookmakers".
- Rate limit: 30 requests a second; the advice is to combine markets in one call and to cache `/sports` for
  about an hour and `/events` for about ten minutes.
- Responses can be gzip compressed (`Accept-Encoding: gzip`, 80 to 90% smaller); `requests` asks for it by default.

Checked live today with the project key: 2 `/sports` calls and 39 `/events` calls all returned
`x-requests-last: 0`, and `x-requests-remaining` stayed at 486 (14 used this month). Response times were
99 to 179 ms.

### 2.2 What the free endpoints say today [V]

- 188 sport keys in all, 72 active. Soccer: 68 keys, 38 active, 23 with a match in the next 48 hours.
- Tennis: 53 keys (26 ATP, 27 WTA), none active (off season). Every tournament is its own key and the men's
  and women's draws are separate keys (`tennis_atp_aus_open_singles`, `tennis_wta_aus_open_singles`), so a
  combined event costs two calls.
- `americanfootball_nfl`: 31 events listed, 15 in the next 7 days. `americanfootball_ncaaf`: 49 listed, 4 in
  the next 7 days (bowl season). `americanfootball_ncaaf_fcs` is a separate key. `basketball_nba`: 14 events,
  13 in the next 24 hours.

The events call is how the engine decides, at no cost, whether a paid scan is worth making and which
league keys have fixtures in the window.

### 2.3 Bookmakers by region [V]

| Region | Books (key) | Notes |
|---|---|---|
| `us` (12, 9 on the free plan) | `betonlineag, betmgm, betrivers, betus, bovada, draftkings, fanduel, lowvig, mybookieag`; paid plans only: `williamhill_us` (Caesars), `circasports`, `fanatics` | |
| `us2` (12, 10 on the free plan) | `ballybet, betanysports, betparx, betwhale, espnbet` (now theScore Bet), `fliff, hardrockbet, hardrockbet_az, hardrockbet_fl, hardrockbet_oh`; paid only: `courtside, rebet` | the three Hard Rock state keys are "only populated if odds differ from the hardrockbet key" |
| `us_dfs` (5) | `prizepicks, underdog, pick6, parlayplay`; paid only: `dabble_us_dfs` | "odds are indicative only" |
| `us_ex` (7) | `novig, prophetx, kalshi, polymarket, polymarket_us, betopenly, limitless` | exchanges and prediction markets |
| `uk` (21) | `sport888, betano_uk, betfair_ex_uk, betfair_sb_uk, betfred_uk, betvictor, betway, boylesports, casumo, coral, grosvenor, ladbrokes_uk, leovegas, livescorebet, matchbook, paddypower, skybet, smarkets, unibet_uk, virginbet, williamhill` | |
| `eu` (26) | `onexbet, sport888, betclic_fr, betanysports, betfair_ex_eu, betonlineag, betsson, betvictor, codere_it, coolbet, everygame, gtbets, leovegas_se, marathonbet, matchbook, mybookieag, nordicbet, pinnacle, pmu_fr, tipico_de, unibet_fr, unibet_nl, unibet_se, williamhill, winamax_de, winamax_fr` | Pinnacle: "Odds are from public website which may incur a delay" |
| `au` (15) | `betfair_ex_au, betr_au, betright, ladbrokes_au, neds, picklebet_au, playup, pointsbetau, sportsbet, swiftbet, tab, tabtouch, unibet`; paid only: `bet365_au, dabble_au` | |
| others | `ca` (10), `de` (6), `fi` (3), `fr` (5), `se` (13) | |

Which of them are sharp or reduced margin:

| Class | Keys | Basis |
|---|---|---|
| Sharp market maker | `pinnacle` (eu) | [M] best single predictor on soccer (61,652 matches) and tennis (15,319 matches), section 3.4 |
| Sharp market maker | `circasports` (us) | [A] by reputation; paid plans only, so absent on the free plan |
| Exchanges, peer to peer | `betfair_ex_uk/eu/au, matchbook, smarkets, novig, prophetx, kalshi, polymarket, polymarket_us, betopenly, limitless` | [M] Betfair is as accurate as Pinnacle at the soccer close but erratic earlier (section 3.4) |
| Reduced margin | `lowvig, betonlineag, betanysports` | [A] by reputation; LowVig is BetOnline's reduced-margin brand |
| Retail, where bets are placed | `draftkings, fanduel, betmgm, betrivers, espnbet, hardrockbet, bovada, ...` | |
| Not offered | Bookmaker/CRIS; Bet365 outside `bet365_au` (paid) | |

The guide's own example for the `bookmakers` parameter is
`/v4/sports/basketball_nba/odds?...&markets=h2h&bookmakers=draftkings,fanduel,pinnacle` [V], so Pinnacle can be
named for a US sport. Whether its row is filled for every sport and market on the free plan can only be seen
with a paid call, which this research was not allowed to make (section 13).

### 2.4 Markets by sport [V]

Featured markets, available from the bulk `/odds` call: `h2h` (moneyline, three-way with `Draw` for soccer),
`spreads`, `totals`, `outrights`. Exchanges add `h2h_lay` automatically. Everything else needs the per-event
call. The docs note that spreads and totals are "mainly available for US sports and bookmakers" and that
additional markets are "limited to US sports and selected bookmakers".

| Sport (keys) | Bulk call | Per-event call |
|---|---|---|
| Soccer (`soccer_epl`, `soccer_spain_la_liga`, ... 68 keys) | `h2h` (3 outcomes), `spreads`, `totals` | `btts`, `draw_no_bet`, `h2h_3_way`, `double_chance`, `alternate_spreads`, `alternate_totals`, `team_totals`, `alternate_team_totals`, halves (`h2h_h1`, `totals_h1`, `btts_h1` ...), `alternate_totals_corners`, `alternate_spreads_corners`, `alternate_totals_cards`, `alternate_spreads_cards`, `alternate_team_totals_corners`, `corners_1x2`, `correct_score`, `correct_score_h1`, `halftime_fulltime`, `to_qualify`. Player props for EPL, Ligue 1, Bundesliga, Serie A, La Liga and MLS from US books: `player_goal_scorer_anytime`, `player_first_goal_scorer`, `player_last_goal_scorer`, `player_shots`, `player_shots_on_target`, `player_assists` (each with `_alternate` where listed), `player_to_receive_card`, `player_to_receive_red_card` |
| NBA (`basketball_nba`) | `h2h`, `spreads`, `totals` | `alternate_spreads`, `alternate_totals`, `team_totals`, `alternate_team_totals`, quarters and halves (`h2h_q1`, `spreads_h1`, `totals_q1` ...). Props: `player_points`, `player_rebounds`, `player_assists`, `player_threes`, `player_blocks`, `player_steals`, `player_blocks_steals`, `player_turnovers`, `player_points_rebounds_assists`, `player_points_rebounds`, `player_points_assists`, `player_rebounds_assists`, `player_field_goals`, `player_frees_made`, `player_frees_attempts`, `player_first_basket`, `player_first_team_basket`, `player_double_double`, `player_triple_double`, `player_method_of_first_basket`, first-quarter versions, and `_alternate` versions of the main ones |
| NFL (`americanfootball_nfl`) and college football (`americanfootball_ncaaf`) | `h2h`, `spreads`, `totals` | alternates, team totals, quarters and halves. Props (one list for NFL, NCAAF and CFL): `player_pass_yds`, `player_pass_tds`, `player_pass_attempts`, `player_pass_completions`, `player_pass_interceptions`, `player_pass_longest_completion`, `player_rush_yds`, `player_rush_attempts`, `player_rush_longest`, `player_rush_tds`, `player_receptions`, `player_reception_yds`, `player_reception_longest`, `player_reception_tds`, `player_pass_rush_yds`, `player_rush_reception_yds`, `player_pass_rush_reception_yds`, the matching touchdown sums, `player_anytime_td`, `player_1st_td`, `player_last_td`, `player_tds_over`, `player_kicking_points`, `player_field_goals`, `player_pats`, `player_sacks`, `player_solo_tackles`, `player_tackles_assists`, `player_defensive_interceptions`, `player_pass_yds_q1`, and `_alternate` versions |
| Tennis (`tennis_atp_*`, `tennis_wta_*`) | `h2h` (match winner); `spreads` (games) and `totals` (games) with "limited coverage" | `h2h_s1`, `h2h_s2`, `spreads_s1`, `totals_s1`, `alternate_set_spreads`, `alternate_set_totals`, `alternate_totals_s1`, `alternate_totals_s2`. No tennis player props are listed |

Outcome shape: `{"name", "price", "point"?, "description"?}`. Spreads carry the team's own signed `point`;
totals carry `Over`/`Under` with the line; player props and team totals put the player or team in
`description`. Alternate "milestone" lines and several yes/no props are quoted one-sided (Over or Yes only),
which cannot be de-vigged and are skipped by the engine.

### 2.5 Freshness and intervals [V]

- Pre-match update interval: 60 seconds for featured and additional markets, 20 seconds for exchanges,
  5 minutes for outrights. It shortens from six hours before the start.
- "The market-level last_update field shows the last time our system saw odds for that market from the
  bookmaker. When a market is suspended or closed, its last_update stops advancing, and the market is removed
  from the API response after about 15 minutes. The bookmaker-level last_update field is deprecated."
- "If commence_time is less than the current time, the event is in-play." The start time can be offset from
  the advertised one.
- The provider publishes real sample payloads (2021 and 2022 snapshots) at
  `https://public-odds-api-sample-data.s3.amazonaws.com/historical-nfl.json` (also `-epl`, `-bundesliga`,
  `-afl`) [V]. In them, 781 book quotes across 64 events, the stalest book of an event was never more than
  413 seconds behind the freshest [M].

---

## 3. The fair price

### 3.1 Removing one book's margin

For decimal prices `o_i`, raw `q_i = 1/o_i`, booksum `B = sum(q_i)`.

| Method | Formula | Solved by |
|---|---|---|
| Proportional (multiplicative) | `p_i = q_i / B` | closed form |
| Additive | `p_i = q_i - (B - 1)/n` | closed form; falls back to proportional if any `p_i <= 0` |
| Power | `p_i = q_i^k`, `k >= 1` such that `sum(p_i) = 1` | bisection on `k` (bracket doubled from [1, 2], 50 halvings) |
| Shin | `p_i = (sqrt(z^2 + 4(1 - z) q_i^2 / B) - z) / (2(1 - z))`, `z` such that `sum(p_i) = 1` | bisection on `z` in [0, 0.9], 50 halvings |

With two outcomes Shin and additive are the same thing (largest difference on 35,472 real markets:
3.6e-16) [M]. All four are vectorised in `devig_matrix` with numpy only: 10,000 three-way markets take 14 ms
for power and 11 ms for Shin [M]. A book whose booksum is at or below 1 has no margin to model and is
returned normalised. No scipy is needed.

### 3.2 Which method: measured against results [M]

Three-way soccer 1X2 (football-data.co.uk files in `data/club`, 16 leagues, 2012 to 2026). Difference in log
loss from the proportional method:

| Prices | Matches | Median hold | Additive | Power | Shin |
|---|---|---|---|---|---|
| Pinnacle, closing | 74,513 | 2.61% | -2.90 (0.59) | **-3.02 (0.61)** | -2.41 (0.43) |
| Bet365, closing | 40,074 | 5.69% | -5.86 (1.58) | **-6.31 (1.68)** | -5.33 (1.14) |
| William Hill, pre-match | 69,469 | 6.43% | -8.41 (1.33) | **-9.50 (1.39)** | -7.51 (0.95) |
| Bet365, pre-match | 79,069 | 5.82% | -5.49 (1.08) | **-6.09 (1.13)** | -5.00 (0.78) |
| Market average, closing | 40,081 | 5.66% | -7.53 (1.40) | -7.47 (1.50) | -6.30 (1.02) |

Calibration shows where the gain comes from. Bet365 pre-match, mean probability minus how often it happened:
outcomes the proportional method puts at 5 to 10% are overstated by 1.67 points (power: 0.28; se 0.34), at
10 to 20% by 1.31 (power: 0.18; se 0.21), and favourites above 70% are understated by 4.04 (power: 1.00;
se 0.48). Every method beats proportional by 4 to 7 standard errors; power is best or equal best in four of
five rows.

Two-way markets:

| Market | Markets | Median hold | Side above 70% | Shin (= additive) | Power | Power against Shin |
|---|---|---|---|---|---|---|
| Soccer over/under 2.5, Pinnacle closing | 35,472 | 3.23% | 3.3% | -0.71 (0.42) | -0.85 (0.64) | |
| Soccer over/under 2.5, Bet365 closing | 40,070 | 5.45% | 4.1% | -1.24 (0.59) | -1.34 (0.92) | |
| NBA moneyline, ESPN closing line 2021 to 2026 | 6,623 | 4.08% | 40.4% | -0.50 (2.93) | +1.80 (4.82) | +2.30 (1.90) |
| NFL moneyline, nflverse 2006 to 2026 | 5,472 | 2.41% | 36.8% | -1.38 (1.86) | -1.47 (2.93) | -0.08 (1.07) |
| College football moneyline, ESPN line 2019 to 2026 | 6,483 | 4.16% | 59.0% | **-11.08 (4.64)** | -6.96 (9.44) | +4.12 (5.17) |
| Tennis match winner, Pinnacle 2021 to Feb 2024 | 15,354 | 2.60% | 39.6% | -4.26 (1.14) | **-6.04 (1.82)** | -1.78 (0.68) |
| Tennis match winner, Bet365 | 15,377 | 5.14% | 41.7% | -8.64 (2.14) | **-10.67 (3.59)** | -2.03 (1.47) |
| Tennis match winner, market average | 15,439 | 5.24% | 38.2% | -10.97 (2.17) | **-14.49 (3.68)** | -3.51 (1.54) |

Reading it:
- **Tennis** has a clear favourite-longshot bias and power removes it best. Market-average outsiders the
  proportional method puts under 10% are overstated by 4.80 points (se 0.72); power leaves 1.31.
- **College football** has one too (proportional overstates outsiders under 10% by 1.74 points, se 0.62, and
  those at 10 to 20% by 2.47, se 0.93). Shin removes it (0.03 and 0.84); power goes too far (-1.34 under 10%).
- **NBA and NFL** show nothing distinguishable from noise. In the NBA, power is visibly miscalibrated
  (outsiders at 10 to 20% understated by 2.34 points, se 1.12) while proportional is within 0.5 points in
  every band, so proportional stays.
- **Soccer totals** sit near even money (a side above 70% in 3 to 4% of markets), so the method barely matters.

Decision: `DEVIG_BY_SPORT = {"soccer": "power", "tennis": "power", "cfb": "shin", "nba": "multiplicative",
"nfl": "multiplicative"}`, Shin for a sport not listed.

### 3.3 When the methods differ materially

Computed with the prototype on standard quotes. The last column is what the gap does to the outsider's edge at
its own price (`delta p x odds`):

| Two-way quote | Hold | Outsider: proportional | Shin | Power | Power minus proportional | Shift in the outsider's edge |
|---|---|---|---|---|---|---|
| -110 / -110 | 4.55% | 50.00% | 50.00% | 50.00% | 0.00 | 0.0% |
| -150 / +130 | 3.36% | 42.02% | 41.74% | 41.60% | -0.42 | -1.0% |
| -200 / +170 | 3.57% | 35.71% | 35.19% | 34.92% | -0.80 | -2.2% |
| -300 / +250 | 3.45% | 27.59% | 26.79% | 26.37% | -1.22 | -4.3% |
| -450 / +350 | 3.88% | 21.36% | 20.20% | 19.56% | -1.80 | -8.1% |
| -800 / +550 | 4.10% | 14.75% | 13.25% | 12.34% | -2.42 | -15.7% |
| -1400 / +800 | 4.26% | 10.64% | 8.89% | 7.73% | -2.91 | -26.2% |

| Three-way quote | Hold | Longest price: proportional | Power | Shift in its edge |
|---|---|---|---|---|
| 2.40 / 3.30 / 2.95 | 5.54% | 32.02% (away) | 31.93% | -0.3% |
| 1.50 / 4.33 / 6.50 | 4.89% | 14.63% | 13.76% | -5.7% |
| 1.25 / 6.00 / 11.0 | 5.44% | 8.60% | 7.35% | -13.7% |
| 1.12 / 9.00 / 21.0 | 4.91% | 4.53% | 3.33% | -25.3% |

On real prices [M]: for a 5 to 6% hold book the power probability is lower than the proportional one by
1.1 to 1.6 points for outcomes priced between 5% and 20%, and higher by 3.0 to 3.5 points for favourites above
70%. For Pinnacle (2.6% hold) the gaps are about half that.

The rule of thumb that follows: the choice is immaterial for spreads, totals and props near even money
(under 0.5% of edge inside about -150/+130), and it decides the answer for any outsider longer than about
3.5 and any favourite shorter than about 1.4. Since the bar is 2%, the wrong method manufactures or hides
"value" from roughly +170 outward. This is the mechanism behind the losing longshots in section 1.

### 3.4 Combining books: measured [M]

Soccer 1X2, pre-match, 61,652 matches priced by all six of Pinnacle, Bet365, Bwin, William Hill, Interwetten
and BetVictor (2012 to 2023), power de-vig, log loss against Pinnacle alone:

| Single book | Median hold | Worse than Pinnacle by |
|---|---|---|
| Pinnacle | 2.69% | 0 |
| BetVictor | 4.78% | +3.79 (1.20) |
| Bet365 | 5.81% | +7.59 (1.51) |
| Bwin | 6.37% | +8.71 (1.57) |
| William Hill | 6.37% | +11.61 (1.68) |
| Interwetten | 7.38% | +19.39 (2.05) |

| Way of combining | Worse than Pinnacle alone by | RMSE to Pinnacle's close (points) |
|---|---|---|
| Pinnacle alone | 0 | 2.586 |
| Weighted median, sharp share 0.50 | +0.32 (0.18) | 2.582 |
| **Weighted median, sharp share 0.45** | **+0.85 (0.36)** | 2.586 |
| Weighted mean, sharp share 0.50 | +2.02 (0.57) | 2.601 |
| Plain median of all six | +3.50 (0.88) | 2.632 |
| Plain mean of all six | +4.46 (0.94) | 2.652 |
| Median of the five retail books (no sharp book) | +5.44 (1.11) | 2.676 |

A linear pool `w * sharp + (1 - w) * retail mean` fitted on seasons to 2017 puts all the weight on the sharp
book (`w = 1.00`), and on seasons from 2018 the sharp book alone still beats the half-and-half pool by 1.36
(0.73). At the close (23,681 matches, 2019 to 2023) the picture is the same: retail median +3.88 (1.75),
weighted median at 0.45 +0.24 (0.61). On tennis (15,319 matches priced by all three sources): Bet365 +9.86
(3.76) and the market average +4.62 (3.47) against Pinnacle.

So the sharp book is the best forecaster. Why not use it alone? Because what matters is which bets the fair
price selects. Same matches, final bar of section 5, best of five retail prices:

| Fair price | Bets | Realised (se) | CLV (se) | Beat the close | 2012-17 | 2018-23 |
|---|---|---|---|---|---|---|
| Sharp book alone | 5,705 | +6.33% (1.70) | +4.36% (0.12) | 74% | +7.09% | +4.26% |
| **Weighted median, sharp share 0.45** | 4,333 | **+8.06% (1.92)** | **+4.95% (0.14)** | 76% | +8.00% | +8.22% |
| Weighted median, sharp share 0.50 | 4,801 | +7.62% (1.83) | +4.76% (0.13) | 76% | +7.92% | +6.78% |
| Plain median of all six | 2,770 | +6.76% (2.36) | +5.58% (0.18) | 78% | +8.52% | +1.98% |
| Retail median, no sharp book (1.5 points, odds to 5) | 1,718 | +7.14% (2.70) | +5.51% (0.23) | 78% | +6.77% | +8.06% |

All five retail books sit on the same side of the sharp book in 27.3% of outcomes; those are the only cases
where the weighted median and the sharp book differ. The extra 1,372 bets the sharp book alone would add
carry about half the closing line value of the rest. The weighted median also protects against the one
documented weakness of the anchor: Pinnacle's row comes "from public website which may incur a delay".

**The rule.** Every book has one vote. When sharp books are present they share 45% of the total vote. The
fair probability of each outcome is the weighted median of the de-vigged probabilities, renormalised to sum
to one. In words: the sharp number stands unless every other book sits on the same side of it, and then the
nearest other book is used. Books priced by one trading team (`FAMILY`) share one vote. Exchanges and pick'em
sites do not vote.

**Degrading without a sharp book.** The weights become equal and the rule is the plain median. The measured
cost is a weaker anchor (+5.44), so the bar rises: with the bar left at 1.0 point and odds to 10 the no-sharp
rule returned +1.14% (se 2.35) on 3,108 bets; at 1.5 points and odds to 5 it returned +7.14% (se 2.70) on
1,718, positive in both halves. Rows carry `flags: ["no_sharp"]` so the client can say so.

**Exchanges** [M]. Betfair's closing price is as accurate as Pinnacle's (7,764 matches, 2024 to 2026: +1.5
(se 3.7), within 5 points of Pinnacle on 99.1% of matches). One to two days earlier it is not: 5.7% of
matches have an outcome more than 5 points away from Pinnacle and the log loss is +64.6 (13.2) worse; on the
94% within 5 points it is level (+0.6, se 3.6). The feed shows a price without the money behind it, so by
default exchanges neither vote nor count as a price to take (`use_exchanges=False`).

**Is the sharp book still the sharp book?** [M] Bet365 against Pinnacle, pre-match, by period: +5.80 (2.35)
in 2012 to 2015, +9.11 (3.17) in 2019 to 2021, +11.12 (4.51) in 2024-25, and -0.09 (6.83) on the 2,267
matches of 2025-26 that still carry Pinnacle. Pinnacle's median hold in these files rose from 2.49% to about
4.6% from 2024-25. The last sample is too small to conclude anything, but the anchor's lead should be
re-measured from the engine's own log (section 8) rather than assumed forever.

### 3.5 Hold

Each row reports `hold_pct`, the median single-book hold on the proposition (`1 - 1/B`; -110/-110 is 4.55%),
and `best_hold_pct`, the hold if the best price were taken on every outcome. A negative `best_hold_pct` means
the books disagree enough to form an arbitrage, which is more often a stale or mistaken quote than free
money. On the six-book soccer sample the median hold at best prices was 1.91% and 6.22% of matches showed an
arbitrage [M]. A book charging more than 15% on a proposition does not vote [P].

---

## 4. Guards

| Guard | Rule in the prototype | Basis |
|---|---|---|
| In play | `commence_time <= now`: the event is skipped (`"in play"`) | [V] provider's definition |
| Stale or suspended quote | a market whose `last_update` is more than 600 s behind the freshest quote of the event is dropped from the vote and from the prices to take | [V] 60 s refresh, suspended markets stop advancing and leave after about 15 minutes; [M] 0 of 781 real quotes exceeded 413 s |
| Incomplete quote | a book must quote every outcome of the proposition (3 for soccer `h2h`, 2 elsewhere; `n_outcomes(market)` from the sport, else the size most books quote) | three-way and two-way prices are never mixed |
| One-sided market | fewer than two outcomes: skipped | no margin can be removed |
| Different lines | the proposition key is `(market, line, subject)`: spreads by the home side's signed line, totals by the line, props by player and line. Home -2.5 and Home -3 never pool | [V] outcome shape |
| Alternate lines | `alternate_spreads` and `spreads` at the same line are one proposition; the better price is kept | |
| Asian quarter lines | lines such as -0.25 or 2.75 are skipped | the stake is split over two lines, so the price is not one yes-or-no price |
| Whole-number lines | flagged `push`. Two-way prices at a whole line are prices given no tie, so de-vigged probabilities are conditional on no push; the model returns `(p_win, p_push)` and `ev_per_100 = edge x (1 - p_push)` | Kelly is unchanged by a push |
| Too few books | fewer than 3 voting books: flagged `thin`, never value | [M] below |
| High-margin book | hold above 15%: no vote, still a price to take | [P] |
| Pick'em sites, lay prices | `us_dfs` books ignored; `*_lay` markets ignored | [V] "indicative only"; a lay price is not a price to back |
| Exchanges | excluded unless asked for | [M] section 3.4 |
| One trading team | `FAMILY`: one vote for the Hard Rock state copies; LowVig with BetOnline | [V] for Hard Rock; [A] for LowVig |
| Far from the pack | best price more than 4.5 implied-probability points beyond the median of the other books, or a market-only edge above 10%: flagged `check_price`, still value | [M] below |
| Probable error | more than 10 points beyond the other books: flagged `price_error`, never value | [P], informed by [M] below |
| Long odds | above 10.0 (5.0 without a sharp book): flagged `long_odds`, not graded | [M] section 5 |

**How many books** [M]. Median of `k` retail books as the fair price, best price among the same `k`, no-sharp
bar, every subset of five books, 61,652 matches:

| Books | Bets per subset | Realised | CLV | Beat the close |
|---|---|---|---|---|
| 2 | 157 | +2.74% | +1.04% | 48% |
| 3 | 1,039 | +5.78% | +4.27% | 71% |
| 4 | 1,229 | +8.04% | +5.66% | 78% |
| 5 | 1,718 | +7.14% | +5.51% | 78% |

With two books the "fair price" is half made of the price being bet. With a sharp book, the sharp book plus
two others already works (1,012 bets per subset, CLV +5.81%, 79%). Hence one constant, `min_books = 3`, for
main markets and props alike. Accuracy of the consensus itself: one retail book is +10.22 worse than the
sharp book on average (worst +19.39), the median of three +6.00, of five +5.44.

**Prices far from the pack** [M]. On 184,956 real best prices the distance of the best retail price beyond
the median of the other four books was: median 1.28 points, 95th percentile 3.04, 99th 4.14, 99.5th 4.64,
99.9th 6.11, 99.99th 10.76, largest 28.41. What happened to the 4,333 bets the rule selects, by that distance:

| Distance (points) | Bets | Realised (se) | CLV | Beat the close |
|---|---|---|---|---|
| 0 to 2 | 404 | -0.45% (6.25) | +2.77% | 66% |
| 2 to 3 | 1,345 | +7.73% (3.68) | +3.66% | 73% |
| 3 to 4.5 | 1,820 | +9.94% (2.95) | +4.95% | 77% |
| 4.5 to 6 | 570 | +2.44% (4.54) | +6.70% | 83% |
| 6 to 8 | 140 | +23.72% (9.53) | +10.34% | 89% |
| 8 and more | 54 | +35.30% (17.35) | +20.84% | 94% |

Bets with either warning flag: 845 (19.5% of the selection), realised +11.16% (se 4.55), CLV +8.65%; without:
3,488, +7.31% (se 2.11), CLV +4.05%. In prices captured at one moment, the outliers are where the value is.
So the engine does not hide them. What it cannot know is whether the price is still there and on the same
terms: these files are simultaneous snapshots, while a shared scan can be hours old and the outlier is the
first price to be corrected. Hence a warning, the `playable_to` price, and a hard stop only beyond 10 points,
where sportsbooks' obvious-error rules make a bet likely to be voided [A].

---

## 5. Edge, the bar and staking

Definitions, for the best takeable price `o` on an outcome with fair probability `p`:

```
edge            = p * o - 1                    (expected profit per unit staked)
price_vs_fair   = p_market * o - 1             (the market-only, top-down edge)
model_edge      = p_model * o - 1
ev_per_100      = 100 * edge * (1 - p_push)    (money back on a push earns nothing)
kelly           = (p * o - 1) / (o - 1)        (full Kelly share of bankroll)
playable_to     = the shortest price that still clears the bar at p
```

**The bar** [M]. `value` needs `edge >= 2%` and `p - 1/o >= 1.0 point` (the same as `edge >= o` percent, so
longer prices need more), at `o <= 10`. Without a sharp book: 1.5 points and `o <= 5`. Rules compared on the
same 61,652 matches, best of five retail prices, sharp-weighted fair price:

| Rule | Bets | Mean odds | Realised (se) | CLV | 2012-17 | 2018-23 |
|---|---|---|---|---|---|---|
| Flat 1% | 12,155 | 3.72 | +1.56% (1.48) | +2.76% | +2.03% | +0.48% |
| Flat 2% | 7,061 | 4.21 | +4.33% (2.12) | +4.01% | +4.47% | +4.02% |
| Flat 3% | 4,413 | 4.71 | +5.40% (2.91) | +5.22% | +7.84% | +0.07% |
| Steps 2/3/5% by price, odds to 10 | 5,089 | 2.81 | +5.46% (1.90) | +4.66% | +5.83% | +4.43% |
| **2% and 1.0 point, odds to 10** | 4,333 | 2.51 | **+8.06% (1.92)** | +4.95% | +8.00% | +8.22% |
| 2% and 1.5 points, odds to 10 | 2,709 | 2.23 | +8.33% (2.17) | +5.80% | +9.07% | +6.08% |
| 2% and 1.0 point, odds to 5 | 4,133 | 2.30 | +8.16% (1.82) | +4.73% | +7.64% | +9.76% |
| 2% and 1.0 point, odds to 3 | 3,354 | 1.98 | +4.64% (1.71) | +4.48% | +4.91% | +3.61% |

Why long prices are cut. Claimed edges of 2% or more by price band (sharp-weighted fair price): odds 1.5 to 2:
+4.08% (2.43); 2 to 3: +4.72% (2.66); 3 to 5: +10.06% (3.90); 5 to 10: +7.98% (7.22); above 10: **-25.47%**
(17.08) on 479 bets. With the retail median as the fair price: 3 to 5: +1.29% (3.74); 5 to 10: -6.68% (6.33);
above 10: -39.17% (14.78). With Pinnacle alone: above 10: -30.38% (14.69).

Tennis, as a check on a different sport with one sharp and one retail book (15,320 matches, Bet365 price
against Pinnacle's fair price, power de-vig): the adopted bar selected 802 bets and returned +5.69% (se 4.27);
with the proportional de-vig the same bar returned +0.79% (se 4.45). Same sign, not significant on its own.

Honesty about these numbers: the rule was chosen after looking at this sample (ten rules compared), every
price is assumed takeable at any size, limits and voided bets are not modelled, and the sample ends in 2023.
The split halves and the tennis check argue it is not pure curve fitting; they do not make it a promise.
`pro-strategy.md` reports +4.59% (se 0.95) on 20,743 bets for a simpler Pinnacle-anchored rule on a wider
sample, and published long-run records of 3 to 5% on turnover.

**Staking** [P, with measured consequences]. On the 4,333 selected bets:

| Policy | Bankroll after 12 seasons | Deepest drawdown | Worst day |
|---|---|---|---|
| Full Kelly, no caps | x111,211 | 71.8% | -46.6% |
| Half Kelly, no caps | x1,302 | 41.3% | -23.3% |
| Quarter Kelly, no caps | x50.9 | 22.6% | -11.7% |
| Quarter Kelly, 3% a bet, 10% a day | x33.6 | 20.6% | -6.2% |
| **Quarter Kelly, 2% a bet, 10% a day** | **x22.9** | **20.1%** | **-6.2%** |
| Quarter Kelly, 2% a bet, 6% a day | x16.8 | 18.9% | -4.8% |

The multiples are in-sample and unrealistic as forecasts (prices assumed available at any size); the
drawdowns are the reason for the policy. Growth kept rising up to 1.5 times Kelly in this sample because the
realised edge happened to exceed the claimed one. That is not something to stake on: the fair price itself
moves by 2.59 points (standard deviation) between the pre-match snapshot and the close, and
`pro-strategy.md` shows half the edge being imaginary turns full Kelly into a loser. Quarter Kelly is kept as
a risk policy. Under it: the median stake is 0.86% of bankroll, 12.6% of stakes exceed 2% (the cap binds on
one bet in eight), the median betting day carries 2.31% in total, 5.1% of betting days exceed 10% (the daily
cap binds about one day in twenty) and the largest uncapped day was 21.3%.

`stake_plan(rows)`:
1. `stake = min(0.25 x kelly, 2%)` on the blended probability.
2. Correlated picks count once: of the picks on one game about the same subject (the game itself, or one
   player) only the strongest is staked; the others keep `value: true`, get `stake_pct: 0` and the flag
   `same_game`. All stakes on one game together stay within 2%.
3. All stakes on one calendar day (UTC) are scaled down together when they exceed 10%.

In the soccer sample two outcomes of the same match were flagged together in 30 of 4,303 matches; in US
sports a moneyline and a spread on the same side will often flag together, which is what rule 2 is for.
The client may let the user change the Kelly fraction; `quarter_kelly_pct` stays in the row for the clients
that already use it.

---

## 6. The model as a second opinion

- `model_prob(market, line, subject, name, point)` returns `None` (no view), a probability, or
  `(p_win, p_push)` on a whole-number line. Leave it out for a market-only scan. Unlike today, a proposition
  the model cannot price is still graded on the market alone.
- `market_weight` is a number or `{market key: number, "*": default}`: the share of the market's fair price in
  `p_blend = w * p_market + (1 - w) * p_model`. It is fitted per sport and market by the sport's own
  researcher against results or the closing line (`stats.ols_two`), never guessed by the engine. The soccer
  note in `bestbets.py` already says the best weight against the close is 1.0; a weight of 1.0 is a valid
  answer and the model then only sets the grade.
- Three edges are reported: `price_vs_fair_pct` (market only), `model_edge_pct` (model only), `edge_pct`
  (blend). `value` uses the blend and the bar.

Grades, for rows that are value:

| Grade | Condition | Reading |
|---|---|---|
| A | market-only edge clears the bar and the model's own edge clears the bar | two independent opinions each call it a bet |
| B | market-only edge clears the bar; no model view, or a model edge between 0 and the bar | the market sees it and the model is not against |
| C | the market-only edge does not clear the bar (only the model sees it), or the model's edge is negative | one opinion, or a disagreement |

This matches CONTRACT.md section 5. The quality of the anchor is not folded into the grade; it is carried by
the flags (`no_sharp`, `thin`, `line_shift`, `check_price`) and by the higher bar, so that one thing is said
in one place. Rows are sorted value first, then grade, then edge.

Why the market leads [M]: nothing in the data supports a model outvoting a sharp-anchored consensus. The best
linear pool of sharp and retail prices already puts all its weight on the sharp book; a public-data model is
further from the information frontier than a retail book. The model's proper uses are the grade, markets the
books price thinly, and prices taken early before the market has formed.

---

## 7. One market, several lines

US books often split across two numbers (NFL -2.5 and -3; NBA totals half a point apart). Treated strictly
as different markets, the minority line has one or two books, is `thin`, and can never be value, yet "the
market is -2.5 and one book still hangs +3" is the most common real edge in spread sports.

`shift_line(p0, line0, line1, prob)` carries the market's fair probability from the main line to another
one. `prob(mu, line)` is the sport's own fitted distribution: the probability that the reference side (the
home team at its handicap, or the Over) wins given no push when the expected margin or total is `mu`. The
engine finds the `mu` that reproduces the market at `line0` by bisection and reads the same distribution at
`line1`. Key numbers and pushes are therefore handled by whoever fitted the distribution
(`stats.margin_pmf` with key-number weights, `stats.total_pmf`), not by the engine.

In `grade_event`, when the sport passes `line_prob(market, subject, mu, line)`: for each market and subject,
the main line is the solid group with a sharp book and the most voters; any group with too few books borrows
its fair price from the main line and is flagged `line_shift`. Without `line_prob` such groups stay `thin`.

The same function gives closing line value when the line moved (`clv_at_line`), replacing a plain-normal
approximation that is poor around 3 and 7 in football.

[A] The idea is standard practice and the arithmetic is checked in the prototype, but no multi-book line
history was available to measure how such bets fare. The sport researchers have measured what the numbers
are worth (NFL: landing on 3 is worth about 8.9%, on 7 about 6.5%, in `pro-strategy.md` section 1.2).

---

## 8. Closing line value

Formulas (for the side and line that were bet):

```
p_close      = margin-free closing probability, de-vigged with the sport's method
CLV (price)  = odds_taken * p_close - 1        = odds_taken / fair_closing_odds - 1
CLV (prob)   = p_close - 1 / odds_taken        (points of probability past break-even)
beat_close   = odds_taken * p_close > 1
```

When the line moved, first carry `p_close` to the line that was bet with `shift_line`, then apply the same
formulas, and show the move in points beside it. `clv()`, `clv_at_line()` and `reprice_line()` (a normal
fallback) are in the prototype.

Why track it [M]. On the selected soccer bets the standard deviation of one bet's return is about 126% and of
one bet's CLV about 9.2%. A true 5% edge shows at two standard errors after roughly 2,500 results, a mean CLV
of 2% after roughly 85 bets. Among bets with a claimed edge of 3 to 6%, 71% beat the close and mean CLV was
3.93% of a claimed 4.16%.

Free closing references, verified today:

| Sport | Source | What it holds | Caveat |
|---|---|---|---|
| NBA, NFL, college football | `https://sports.core.api.espn.com/v2/sports/{football or basketball}/leagues/{nfl, college-football, nba}/events/{id}/competitions/{id}/odds` | `items[]` per provider with `open`, `close`, `current`: `homeTeamOdds.close.pointSpread.american` (line), `.spread.american` (price), `.moneyLine.american`, `awayTeamOdds.close...`, and `close.total.american`, `close.over.american`, `close.under.american` | provider is DraftKings today, one retail book, not a consensus. Present for finished games (checked: NFL 401873098, NBA 401937079, college 401869545) |
| same, before the game | `https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/scoreboard` | `competitions[0].odds[0]` with `provider`, `spread`, `overUnder`, `moneyline`, `pointSpread`, `total` | every upcoming game had odds (NFL 15 of 15, NBA 13 of 13); finished games had none (0 of 12, 0 of 2, 0 of 5), so the core resource is the one to read afterwards |
| Soccer | football-data.co.uk season files already downloaded by `data_store` | this season: `BFECH/BFECD/BFECA` (Betfair Exchange close), `AvgCH/D/A`, `MaxCH/D/A`, `B365CH/D/A`; totals `BFEC>2.5`, `AvgC>2.5`, `B365C>2.5` (and `<2.5`); handicap `AHCh` with `BFECAHH/A`, `AvgCAHH/A`, `B365CAHH/A` | no Pinnacle close this season (`PSCH` filled for 55% of 2025-26 Premier League rows, absent in 2026-27); files update a few times a week, so soccer CLV arrives days later |
| Tennis | none verified | tennis-data.co.uk answered 403 to this client today | use the engine's own last scan |

`espn_close(item)` in the prototype reads one ESPN item into margin-free closing probabilities; it was run on
the three real items above.

How good the soccer references are [M], against Pinnacle's close: market average close +2.93 (se 1.25) in log
loss and 0.75 points RMSE (35,545 matches); Bet365's close +11.89 (2.04) and 1.19 points; Betfair Exchange
close, normalised proportionally, +1.5 (3.7) (7,764 matches). Use `BFEC*` first and `AvgC*` (power de-vig)
when it is missing. The Bet365 figure is the warning for the ESPN route: one retail book's close is a noisier
yardstick than a sharp one, so label it "against the DraftKings close".

Recommended order of closing references: (1) the engine's own last stored scan if it was taken within the
final 3 hours (it holds the sharp-weighted consensus and costs nothing extra because the late look is cached
anyway); (2) ESPN's DraftKings close for NBA, NFL and college football, football-data for soccer; (3) none:
show the result only. Store which reference was used with each bet. The same stored scans let the builder
re-fit `sharp_share` and the bar per sport once a few hundred closes are logged.

---

## 9. Credits and caching

### 9.1 What a scan costs under this design

`scan_cost(n_markets, n_regions, n_bookmakers)`; ten named books are one region [V].

| Call | Markets | Credits | Today |
|---|---|---|---|
| NBA slate | `h2h,spreads,totals` | 3 x 1 = **3** | 6 |
| NFL week | `h2h,spreads,totals` | **3** | not built |
| College football week | `h2h,spreads,totals` | **3** | not built |
| Soccer, one league key | `h2h,totals` | 2 x 1 = **2** | 2 for `h2h` alone |
| Tennis, one tournament key (men and women are separate keys) | `h2h` | **1** | not built |
| NBA props, one game | 4 markets | **4** | 4 |
| Soccer, extras for one match (`btts`, `draw_no_bet`) | 2 markets | **2** | 8 with the main markets |
| `/sports`, `/events` | | **0** | 0 |

The size of the slate does not change the price: 15 NFL games or 1 cost the same 3 credits.

### 9.2 A month that fits [A: the scan counts are a plan, not a measurement]

500 credits over 30 days is 16.7 a day. All five sports in season at once:

| Sport | Planned paid scans | Credits |
|---|---|---|
| NBA | one a day, plus a late look on 12 days: 42 x 3 | 126 |
| NFL | 4 a week (Thursday, Saturday, Sunday twice): 17 x 3 | 51 |
| College football | 3 a week: 13 x 3 | 39 |
| Soccer | 5 league keys, 2 scans a week each: 43 x 2 | 86 |
| Tennis | 2 tournament keys, one a day for 20 days: 40 x 1 | 40 |
| Slates in total | | **342** |
| Left for props and single-match looks | 158, for example 39 games of NBA props at 4 | 158 |

Out of season months have more room (no football from February to August, no NBA from July to September,
no tennis in late November and December).

### 9.3 The shared scan

`SharedScan.get(key, cost, remaining, today)` with `key = (sport key, markets, books)`:

- `scan_fresh(fetched_at, first_start, now)`: a stored scan is served for 12 hours; for 24 hours when nothing
  started within a day of it; and it stops being fresh once the first start is less than 3 hours away if it
  was taken before that window (one late look, when prices move most).
- Under constant traffic a sport with a nightly slate settles at two paid scans a day (three on the first
  day): checked in the prototype by stepping a clock minute by minute for five days.
- Only the first visitor after expiry pays; everyone else gets `cached: true` and `cache_age_s`. One lock per
  key so two simultaneous visitors pay once.
- Write the entry through to the durable key/value table the app already has (the Supabase table used for
  `fpl_state`, local file as fallback) so a cold start on the free host does not cost a second scan.

The ceiling matters. Under constant traffic on everything, two scans a day per key would be NBA 180, NFL up
to 180, college up to 180, five soccer leagues 600 and two tennis keys 120 credits in 30 days: more than
twice the quota. No cache policy can keep five sports fresh on 500 credits under heavy use. So there is a
guard, and its failure mode is an older scan, never an overspent month or an empty board:

- `budget_ok(remaining, cost, today, keep_back)`: a paid call is allowed only if, after it,
  `remaining >= 12 x (days left after today) + keep_back`. `remaining` is the provider's own
  `x-requests-remaining` (also returned by the free `/sports` call), so the guard needs no stored state.
  Twelve a day is the planned baseline above (342 / 30 = 11.4) rounded up. Unused credits carry over.
  Today (486 left, 21 days after today): 486 - 252 = 234 spendable. On the first of a 31-day month: 140.
- Props and single-match calls pass `keep_back=30` [P] so optional calls cannot starve a slate scan.
- When the guard refuses, the last scan is served with its age and `error: "budget"`; the client shows
  "Prices as of 14:05" and the row's `playable_to` tells the user what price is still worth taking.

What else to cache:

| Item | Where | How long |
|---|---|---|
| `/sports` (which keys are active) | memory | 6 hours (free) |
| `/events` per key (is there a slate, which leagues have fixtures in the window) | memory | 10 minutes (free; the provider's own suggestion) |
| Paid odds payload per key | memory and durable table | `scan_fresh` |
| Graded rows | recompute from the payload | grading 1,636 prices takes 8 ms [M] |
| Props payload per game | memory and durable table | until the game starts, at most 12 hours |
| Last scan before each start (the closing reference) | durable table, fair probabilities only | kept |
| ESPN scoreboard / core odds | memory | 5 minutes / for good once the game is final |

Request hygiene: always send `commenceTimeFrom` and `commenceTimeTo` (48 hours for NBA, soccer and tennis,
7 days for NFL and college) to keep the payload small on a 512 MB host; `oddsFormat=decimal`; check the free
events list first and skip the paid call when it is empty.

### 9.4 Default books

`DEFAULT_BOOKS = pinnacle, draftkings, fanduel, betmgm, betrivers, espnbet, hardrockbet, bovada, betonlineag, lowvig`:
one sharp anchor and nine books on the free plan, one region's cost.

| Option | Cost multiple | Books on the free plan | Sharp anchor |
|---|---|---|---|
| **Ten named books** | **1** | 10 | Pinnacle |
| `regions=us` | 1 | 9 | none |
| `regions=us,us2` (today) | 2 | 16 distinct, plus 3 Hard Rock state copies | none |
| `regions=us,eu` | 2 | 35 | Pinnacle (and exchanges) |

It is a deployment setting. `my_books` restricts the prices offered to the books the user can actually use
while the fair price still uses all ten.

---

## 10. Proposed API of `backend/edge.py`

Everything below except the last block exists and is tested in the prototype under the same names.

```python
# ---- constants
POLICY: dict                 # every threshold, each marked measured or policy (prototype, top of file)
DEVIG_BY_SPORT: dict         # {"soccer": "power", "tennis": "power", "cfb": "shin", "nba": "multiplicative", "nfl": "multiplicative"}
SHARP_BOOKS, EXCHANGES, DFS_BOOKS: set[str]
FAMILY: dict[str, str]       # book key -> the key it shares a vote with
DEFAULT_BOOKS: tuple[str, ...]

# ---- odds maths
american_to_decimal(a) -> float
decimal_to_american(d) -> int
hold_pct(prices) -> float                                    # 4.55 for -110/-110; negative = arbitrage
devig(prices, method="power") -> list[float]                 # one book, one proposition
devig_matrix(q, method) -> np.ndarray                        # (N, n) raw implied -> (N, n) fair; vectorised

# ---- one event
collect(event, markets=None, use_exchanges=False)
    -> {(market, line, subject): {book_key: {"title", "ts", "prices": {name: odds}, "points": {name: point}}}}
fair_price(quotes, *, method="power", n_outcomes=None, ref_ts=None, policy=POLICY)
    -> {"p": {name: prob}, "fair_odds", "hold_pct", "best_hold_pct", "n_books", "n_sharp",
        "books": [voters], "usable": {book: quote}, "dropped": {book: reason}, "enough": bool, "line_from"} | None
shift_line(p0, line0, line1, prob) -> float | None           # prob(mu, line) from the sport
min_edge_pct(odds, has_sharp=True, policy=POLICY) -> float | None
playable_to(p, has_sharp=True, policy=POLICY) -> float | None
kelly_fraction(p, odds) -> float

grade_event(event, *, sport, model_prob=None, label=default_label, market_weight=1.0, markets=None,
            n_outcomes=None, line_prob=None, my_books=None, method=None, now=None, policy=POLICY)
    -> (rows, skip_reason)
        # model_prob(market, line, subject, name, point) -> None | p | (p_win, p_push)
        # label(market, line, subject, name, point) -> str shown to the user
        # market_weight: float or {market: float, "*": float}
        # n_outcomes(market) -> int            (soccer: 3 for "h2h")
        # line_prob(market, subject, mu, line) -> float | None

# ---- a slate
stake_plan(rows, policy=POLICY) -> rows                      # fills stake_pct, sorts best first
grade_events(events, **same keywords) -> {"bets", "rows", "all_evaluated", "fixtures", "n_books",
                                           "n_sharp_books", "skipped", "exposure_pct"}

# ---- closing line value
clv(odds_taken, p_close) -> {"clv_pct", "clv_prob_pts", "beat_close"}
clv_at_line(odds_taken, line_taken, p_close, line_close, prob, is_ref=True) -> dict | None
espn_close(item, method="multiplicative") -> {"provider", "moneyline", "spread", "total"}

# ---- credits and the shared scan
scan_cost(n_markets, n_regions=0, n_bookmakers=0) -> int
scan_fresh(fetched_at, first_start, now, policy=POLICY) -> bool
budget_ok(remaining, cost, today, keep_back=0, policy=POLICY) -> bool
SharedScan(fetch).get(key, *, cost, remaining, today, keep_back=0)
    -> {"events", "cached", "cache_age_s", "error"}
```

To add in production (network and storage, so not in the prototype):

```python
odds_get(path, params, api_key) -> (json | None, error | None, remaining_credits | None)
    # one client for every sport. error from the body's error_code:
    #   INVALID_KEY, MISSING_KEY, DEACTIVATED_KEY -> "invalid_key"
    #   OUT_OF_USAGE_CREDITS                      -> "quota"
    #   EXCEEDED_FREQ_LIMIT (HTTP 429)            -> one retry after 2 s, then "rate_limited"
    #   any other 4xx                             -> "bad_request"; timeouts and 5xx -> "network"
edges(sport, sport_keys, markets, api_key, *, per_event, window_h=48, books=DEFAULT_BOOKS, my_books=None, top=15) -> dict
    # the body of GET /api/{sport}/edges:
    # free events check -> SharedScan -> grade_event per event -> stake_plan -> response
    # per_event(event) -> None to skip, or {"model_prob", "label", "market_weight", "n_outcomes", "line_prob",
    #                                       "extra": {"home_id": ..., "away_id": ...}}
```

How each caller uses it:

| Caller | Sport keys | Markets | What it passes |
|---|---|---|---|
| Soccer | league keys with fixtures in 48 hours | `h2h,totals` | `sport="soccer"`, `n_outcomes=lambda m: 3 if m == "h2h" else 2`, `model_prob` from the score matrix |
| Soccer, one match | the match's key, per-event call | plus `btts`, `draw_no_bet` | the same |
| NBA | `basketball_nba` | `h2h,spreads,totals` | `sport="nba"`, `model_prob` returning `(win, push)` on whole lines from `stats.cover` and `stats.over_under`, `line_prob` from `stats.margin_pmf` and `stats.total_pmf` |
| NFL | `americanfootball_nfl` | `h2h,spreads,totals` | `sport="nfl"`, as the NBA with the key-number weights |
| College football | `americanfootball_ncaaf` | `h2h,spreads,totals` | `sport="cfb"`, as the NFL |
| Tennis | the active `tennis_atp_*` and `tennis_wta_*` keys | `h2h` | `sport="tennis"`, `model_prob` from the player model; `home_team`/`away_team` are the two players |
| Player props | one event, per-event call | `player_*` keys | the sport's key, `model_prob` keyed on `subject` (the player), optionally `line_prob` for the stat |

Response of `/api/{sport}/edges` (legacy keys kept):
`{bets, fixtures, n_books, n_sharp_books, remaining_credits, errors, error?, all_evaluated, method,
generated_at, cached, cache_age_s, sport, exposure_pct, skipped}`; soccer keeps `selected`.

---

## 11. The row a client renders

One row is one outcome of one proposition at its best takeable price. Real output of the prototype on the
test fixture (synthetic prices):

```json
{
 "market": "h2h", "outcome": "Cincinnati Bengals win", "match": "Cincinnati Bengals vs Kansas City Chiefs",
 "odds": 2.45, "book": "Hard Rock Bet", "at_hardrock": true,
 "p_market": 0.4291, "p_model": 0.4518, "p_blend": 0.4348, "edge_pct": 6.53,
 "quarter_kelly_pct": 1.13, "books": 10, "value": true,

 "sport": "nfl", "event_id": "fx0001nfl", "commence": "2026-12-13T18:00:00Z",
 "line": null, "subject": null, "selection": "Cincinnati Bengals", "book_key": "hardrockbet",
 "fair_odds": 2.3, "playable_to": 2.355,
 "hold_pct": 4.02, "best_hold_pct": -1.06, "n_books": 10, "n_sharp": 1,
 "price_vs_fair_pct": 5.14, "model_edge_pct": 10.68, "min_edge_pct": 2.45, "ev_per_100": 6.53,
 "next_best": {"odds": 2.26, "book": "Pinnacle"}, "price_gap_pts": 3.93,
 "grade": "A", "flags": [],
 "reasons": ["Best price 2.45 beats the market's fair price 2.33 (10 books) by 5.1%",
             "Model makes it 45.2% against the market's 42.9%: it agrees"],
 "stake_pct": 1.13
}
```

| Field | Meaning |
|---|---|
| `outcome, match, p_market, p_model, p_blend, edge_pct, odds, book, quarter_kelly_pct, value, books`, `at_hardrock` | kept exactly as today. `p_model` is `null` when the model has no view. `books` equals `n_books` |
| `sport`, `event_id`, `commence`, `market` | which event and market; `market` is the base key (`spreads` also covers `alternate_spreads`) |
| `line`, `subject`, `selection` | the selection's own point (`-2.5`, `46.5`, `null`), the player or team a prop describes, the raw outcome name |
| `book_key` | for deep links and for `my_books` |
| `fair_odds` | `1 / p_blend`: the price at which the bet has no edge. `edge_pct = odds / fair_odds - 1` |
| `playable_to` | the shortest price that still clears the bar; `null` when none does |
| `hold_pct`, `best_hold_pct` | median single-book hold; hold at the best prices (negative: check for a stale quote) |
| `n_books`, `n_sharp` | voting books behind the fair price; how many are sharp |
| `price_vs_fair_pct`, `model_edge_pct` | the market-only top-down edge; the model's own edge (`null` without a model) |
| `min_edge_pct` | the bar this price had to clear (`null`: too long to grade) |
| `ev_per_100` | expected profit per 100 staked, after the chance of a push |
| `next_best` | the second-best price and its book, so the user sees how lonely the best price is |
| `price_gap_pts` | how far the best price sits beyond the median of the other books, in points of implied probability |
| `grade` | `A`, `B`, `C` or `null` (not value) |
| `flags` | any of `thin`, `no_sharp`, `line_shift`, `check_price`, `price_error`, `long_odds`, `push`, `same_game` |
| `reasons` | plain sentences in display order: the market, the model, then warnings. No em dashes, no promises |
| `stake_pct` | suggested stake after the per-bet, per-game and per-day caps |

Wording the client can rely on: `check_price` means "confirm the price, the line and the rules before
betting"; `thin` means "too few books to call a fair price"; `no_sharp` means "no sharp book in this market,
so the bar is higher". Nothing in a row says a bet will win.

---

## 12. The prototype and what it measured

`python docs/research/edge_prototype.py` runs about 90 assertions and prints the fixture report. With file
arguments it prints the same report for saved payloads (a list of events, one event, or a snapshot with a
`data` key; American prices are converted).

**The fixture** is synthetic and marked as a test fixture inside the file only. It has the exact shape of
The Odds API response: an NFL game from thirteen books (one stale, one total priced like a mistake, two books
on a different spread, two on a different total, an exchange with a lay market, BetOnline and LowVig as one
family), a three-way soccer match with one book missing the draw, a tennis match with a heavy favourite and a
price above 10, NBA props with no sharp book (a pick'em site, a different line, a one-sided market, a line
only two books quote) and a game already in play. A stand-in model and a stand-in score distribution exist
only to exercise the model path and `shift_line`.

What the assertions cover: odds conversions; every de-vig method returns a distribution and keeps the order
of outcomes; Shin equals additive on two outcomes; power and Shin solve their own equations; a book with no
margin is returned unchanged; the weighted median; the bar and `playable_to`; Kelly; CLV, including when the
line moved; `shift_line`; credits; `scan_fresh`; one paid scan for fifty visitors; the budget guard; two
scans a day under constant traffic; the stale book is neither a vote nor a price; lines never pool; the
price-error and check flags; thin lines with and without the distribution; grades A, B and C; `my_books`;
three-way handling; props; one stake per game and subject; the daily cap; the ESPN close reader.

**De-vig methods on the fixture** (measured by the prototype):

| Quote (synthetic) | Hold | Proportional | Shin | Power |
|---|---|---|---|---|
| Three-way 2.45 / 3.05 / 3.40 (sharp book) | 2.93% | 39.62 / 31.83 / 28.55 | 39.76 / 31.79 / 28.44 | 39.80 / 31.78 / 28.42 |
| Three-way 2.40 / 2.90 / 3.25 | 6.47% | 38.97 / 32.25 / 28.78 | 39.26 / 32.20 / 28.55 | 39.35 / 32.16 / 28.49 |
| Tennis 1.083 / 9.10 (sharp book) | 3.22% | 89.36 / 10.64 | 90.67 / 9.33 | 91.49 / 8.51 |
| Tennis 1.05 / 11.0 | 4.15% | 91.29 / 8.71 | 93.07 / 6.93 | 94.33 / 5.67 |
| Moneyline 1.699 / 2.26 | 3.01% | 57.09 / 42.91 | 57.31 / 42.69 | 57.41 / 42.59 |
| Spread 1.91 / 1.91 | 4.50% | 50.00 / 50.00 | 50.00 / 50.00 | 50.00 / 50.00 |
| Prop 2.30 / 1.62 | 4.95% | 41.33 / 58.67 | 40.87 / 59.13 | 40.64 / 59.36 |

Across the fixture's 64 two-way book quotes: power differs from proportional by 0.16 points on average where
the favourite is under 60% (54 quotes), 0.75 at 60 to 75% (2 quotes) and 3.18 above 75% (8 quotes); the
largest gap is 3.88 points (Shin: 2.28). Across the 7 three-way quotes the largest gap is 0.38. After the
consensus, switching from proportional to power moves the fair probability of the 25 graded outcomes by 0.28
points on average and 2.13 at most, and the market-only edge by 1.26% on average and **23.4% at most** (the
tennis outsider at 11.0). Two of 25 outcomes have their edge moved by more than 1%; the three market-only
value rows are the same under every method because the long price is cut off by the odds limit either way.

**The fixture, graded.** Market only: 25 outcomes of 14 propositions from 160 prices in 1.6 ms; 3 value rows,
all B (a prop flagged `check_price`, the moneyline at the lonely 2.45, a soccer away win). The stale book's
price is never offered. The total at 2.45 against a pack near 1.91 is 11.5 points out and is marked
`price_error`. The two-book prop line shows a 6.8% "edge" and is `thin`, not value. With the stand-in model
and distribution: the Bengals moneyline becomes an A (market edge 5.14%, model edge 10.68%), Bengals +3 at
even money is found through `line_shift` (fair 51.6% carried from 50.0% at +2.5) and gets no stake because
it is the same game and side as the stronger pick. Total suggested stake 2.69% of bankroll.

**Real payloads** (the provider's public samples, snapshots from 2021 and 2022):

| Payload | Events, prices | Time | Result |
|---|---|---|---|
| `historical-nfl.json` (19 US books, no sharp book) | 15, 1,636 | 7.8 ms | 170 outcomes graded, 0 value; best market-only edge +1.28%; 32 thin outcomes on minority lines, 70 on whole-number lines |
| `historical-epl.json` (UK books, no sharp book) | 20, 810 | 6.6 ms | 60 outcomes, 0 value; 11 not graded as too long. Power against proportional moves the edge by 2.98% on average, 21.3% at most, and by more than 1% on 35 of 60 outcomes |
| `historical-bundesliga.json` (EU books with Pinnacle) | 18, 672 | 5.8 ms | 54 outcomes, 4 value (all B); two draws at one book with 13.0% and 11.7% edges flagged `check_price`. The proportional method would call 5 |

A quiet board on an efficient market is the honest output; the engine does not have to find something.

**Speed.** Grading is 6 to 8 ms for a full slate of 15 to 20 events on a laptop; the paid HTTP call (not
measured, not allowed) will dominate, and it is made at most a few times a day. The free events call took
99 to 179 ms today. The engine holds one payload per sport key in memory: the 19-book NFL sample is 128 KB.

---

## 13. Limits, risks and what could not be verified

1. **Is Pinnacle's row filled on the free plan for every sport and market?** The docs list it without the
   paid-only note and use it in an NBA example, but only a paid call shows the data. One `h2h` call with
   `bookmakers=pinnacle` (1 credit) on first deploy settles it. If it is missing, the engine runs in
   `no_sharp` mode: higher bar, nothing longer than 5.0, every row flagged.
2. **The sharp share and the bar were measured on soccer 1X2 and checked on tennis.** No multi-book price
   history for NBA, NFL or college football was available for free. In spread and total markets many retail
   books default to -110 on both sides, which carries no information, so the sharp book may deserve more than
   45% there. Re-fit per sport from the engine's own stored scans and closes.
3. **In-sample selection.** Ten bar rules and several consensus rules were compared on the same 61,652
   matches. The split halves and the tennis check reduce the worry; they do not remove it.
4. **Every backtest assumes the best price was available at any size at the moment of the snapshot.** In
   practice a shared scan can be 12 hours old, books limit winning accounts, and the prices that look best are
   the first to move. `playable_to`, `cache_age_s` and `check_price` exist for this, but logged edges are an
   upper bound (`pro-strategy.md` section 2.2: 30% to 80% of a logged edge typically survives to the close).
5. **Pinnacle's lead may be shrinking.** In the 2,267 matches of 2025-26 that still carry Pinnacle, Bet365
   was level with it (-0.09, se 6.83), and Pinnacle's hold in these files has risen. Too few matches to
   conclude; worth watching.
6. **`shift_line` is unmeasured** as a betting rule and is only as good as the sport's distribution.
7. **The closing reference for US sports is one retail book** (DraftKings through ESPN). The older "consensus"
   provider seen in stored NBA lines no longer appears.
8. **No free tennis closing prices** could be verified; tennis CLV depends on the engine's own late scan.
9. **Budget.** Five sports cannot all be fresh on 500 credits under heavy traffic; the guard turns that into
   older scans. Under saturation whichever sport asks first gets the credits. If that becomes a problem, give
   each sport a monthly share. The 20,000-credit plan is 30 USD a month [V].
10. **Grouping LowVig with BetOnline** is by reputation, and the 15% hold limit, the 10-point error limit, the
    stake caps and the cache times are policies. All are in `POLICY` and marked.
11. **Correlation** is handled by a simple rule (one stake per game and subject), not by a covariance model.
    Different players' props in one game are each staked, within the 2% per-game total.
12. **Whole-number lines** are compared between books on the no-push probability, which is right, but the
    consensus at a whole line and at the neighbouring half line are still separate groups unless the sport
    passes `line_prob`.
13. The ESPN endpoints are undocumented and can change; tennis-data.co.uk refused this client (403).

---

## 14. Reproduce

```
.venv/bin/python docs/research/edge_prototype.py
.venv/bin/python docs/research/edge_prototype.py historical-nfl.json historical-epl.json historical-bundesliga.json
    (samples from https://public-odds-api-sample-data.s3.amazonaws.com/)
.venv/bin/python docs/research/market_engine_study.py devig sharp topdown disperse policy drift twoway bars exchange consensus guards nbooks
    (about 20 seconds; set TENNIS_ODDS_DIR to a folder of tennis-data.co.uk yearly csv files for the tennis parts)
```

Data used: `data/club/*.csv` (football-data.co.uk, 79,289 matches from 2012-13), `data/nba/lines.csv` and
`games.csv` (ESPN), `data/nfl/games.csv` (nflverse), `data/cfb/lines.csv` and `games.csv` (ESPN),
tennis-data.co.uk yearly files for 2021 to February 2024 (15,354 completed matches with Pinnacle prices,
obtained by the tennis research). Nothing under `backend/`, `frontend/` or `mobile/` was changed, no paid
endpoint was called, and the API key appears in no file.
