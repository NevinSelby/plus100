# College football (FBS): data pipeline and model

Research report for the Plus100 upgrade. Written 2026-12-10. Every number below was computed on this machine from data fetched from ESPN's free API; nothing is quoted from memory. Where something could not be verified it says so.

Files produced

| File | What it is |
|---|---|
| `docs/research/cfb_backfill.py` | Polite, resumable backfill from ESPN (games, teams, lines, FPI, ESPN projections) |
| `docs/research/cfb_eval.py` | Walk-forward evaluation, prints every table in this report, writes `cfb_eval_results.json` |
| `docs/research/cfb_eval_results.json` | All measured numbers, machine readable |
| `docs/research/cfb_prototype.py` | The recommended model as one "fit now, price a game" module (numpy + pandas only) |
| `data/cfb/games.csv` | 6,944 games with at least one FBS side, 2019 to 2026 (6,903 finals, 41 still to play), 667 KB |
| `data/cfb/teams.json` | 246 teams (138 FBS in 2026): ids, names, abbreviations, logos, colours, conference by season, 95 KB |
| `data/cfb/lines.csv` | Archived spread, total, moneylines for 6,848 of the 6,903 finals; opening numbers from 2023, 333 KB |
| `data/cfb/fpi_weekly.csv` | ESPN FPI week by week 2019 to 2026 (138 snapshots), 752 KB. Research only, production does not need it |
| `data/cfb/fpi_final.csv` | ESPN FPI after each finished season, 31 KB. Research only |
| `data/cfb/espn_predictor.csv` | ESPN's own pre-game projection for 1,581 games of 2025 and 2026, 71 KB. Research only |

---

## 1. Bottom line

1. **The data is there and it is free.** ESPN's scoreboard serves every FBS game back to 2019 with scores, neutral flag and week. The core API serves archived betting lines for past games (99.5% of FBS v FBS finals have a spread), opening lines from late 2023, weekly FPI snapshots, and ESPN's own game projection. There is no usable injury feed for college football.
2. **Best self-contained model: a weekly-refit ridge margin rating** with a prior pulled toward each team's conference mean. Test seasons 2023 to 2026 (3,172 FBS v FBS games, never used for any choice): straight-up 72.1%, Brier 0.182, spread error (MAE) 12.41 points. Elo with margin of victory: 71.1%, 0.186, 12.85. A hybrid of the two adds nothing (12.42).
3. **The closing line is better than the model and the model adds nothing to it.** Closing spread MAE 11.90 on the same games. Regressing results on both, the model's weight beside the closing spread is 0.02 (standard error 0.05). Betting the model's side when it disagrees with the close by 3 points or more: 1,082 wins, 1,151 losses (48.5%) over 2020 to 2026. This must be said plainly in the product.
4. **Against the opening line the model has some information.** Weight 0.20 (se 0.07) beside ESPN's opening spread on 2,768 games; the line then moves toward the model in 58% of the games where it moves. Win rate at the opener with a gap of 3 or more: 51.8% (1,102 bets), which is below the 52.4% needed at -110.
5. **One free improvement is measured: blend half and half with ESPN's FPI.** Point-in-time FPI alone scores 12.26 on the test games; the half-and-half blend 12.25 against 12.36 for the model alone on the same 3,093 games (paired difference 0.11 points, t = 3.7, better in each of the 7 seasons 2020 to 2026). It still does not beat the close (weight 0.01, se 0.08).
6. **Totals are weak.** Model MAE 12.92 against 12.57 for the closing total; weight beside the closing total 0.09 (se 0.07). Offer the model total as information, shrink it hard toward the market before pricing.
7. **The whole thing is fast.** One refit from the CSV takes 33 ms; pricing a game 0.09 ms; the full 8-season walk-forward 0.04 s for margins and 0.19 s for totals. The product can recompute its own evaluation numbers at build time instead of pasting them.

---

## 2. Data sources, verified by fetching

All requests were made on 2026-12-09 and 2026-12-10 with a browser User-Agent and no key. "Core" means `https://sports.core.api.espn.com/v2/sports/football/leagues/college-football`. "Site" means `https://site.api.espn.com/apis/site/v2/sports/football/college-football`.

### 2.1 Schedule and results (Site scoreboard)

| Request | Verified result |
|---|---|
| `Site/scoreboard?groups=80&limit=300` | HTTP 200, 23 KB, 0.13 s. Current week (2026 week 15): 1 event, Navy at Army, 2026-12-12, with odds (DraftKings, NAVY -2.5, total 37.5) and weather (48 F, "Mostly sunny") |
| `Site/scoreboard?groups=80&limit=300&dates=2023&seasontype=2&week=5` | HTTP 200, 856 KB, 0.21 s. 59 events, all `STATUS_FINAL`. Past events carry no `odds` and no `weather` |
| `...&dates=2026&seasontype=3&week=1` | The whole postseason in one "week": 47 events for 2026 (40 real games, 7 playoff placeholders with negative team ids); 40 already have odds, 7 have weather |
| `...&dates=2026&seasontype=3&week=999` | The playoff bracket only (11 events). The same event ids also appear in week 1 |

`groups=80` is FBS. It returns every game with at least one FBS side, so FBS v FCS games are included. Without `groups` the same request returns only 25 events (the ranked-teams view): checked on 2026 week 1, 25 events against 99. `limit=300` is a safeguard; the largest week in the backfill has 100 games and that week came back whole with and without it.

The season calendar is in every scoreboard response at `leagues[0].calendar`: for 2026, regular season weeks 1 to 15 (2026-08-22 to 2026-12-13, each week Monday 08:00Z to Monday 07:59Z), postseason "Bowls" value 1 and "CFP" value 999 (2026-12-13 to 2027-01-28). Season type 4 is all-star games; the backfill ignores it.

Fields used, all under `events[]`:

| games.csv column | ESPN field |
|---|---|
| `date` | `competitions[0].date` (UTC) |
| `season`, `stype`, `week` | `season.year`, `season.type` (2 regular, 3 postseason), `week.number` |
| `espn_id` | `id` |
| `status` | `F` final (`STATUS_FINAL` or `STATUS_FORFEIT` and `completed`), `S` scheduled or in play; postponed and cancelled games are dropped |
| `home_id`, `home`, `away_id`, `away` | `competitors[].team.id`, `.team.location` by `homeAway` |
| `hs`, `as_` | `competitors[].score` |
| `neutral` | `competitions[0].neutralSite` |
| `conf_game` | `competitions[0].conferenceCompetition` (see the caveat below) |
| `home_fbs`, `away_fbs`, `home_conf`, `away_conf` | FBS membership of that season from the Core groups endpoints (below) |
| `home_rank`, `away_rank` | `competitors[].curatedRank.current` when 1 to 25 (the AP or CFP rank at kickoff) |
| `ot` | `status.period` minus 4 (number of overtimes) |
| `note` | `competitions[0].notes[0].headline` (bowl name, "SEC Championship Game" and so on) |

### 2.2 FBS membership by season (Core)

`Core/seasons/{year}/types/2/groups/80/children` lists the FBS conferences of that season; `Core/seasons/{year}/types/2/groups/{id}` gives the name and `.../groups/{id}/teams` the members. Verified counts: 130, 130, 130, 131, 133, 134, 136, 138 FBS teams for 2019 to 2026. This matters because the scoreboard's team object does not say whether a side was FBS in that season, and 8 teams moved up during the window (James Madison 2022, Jacksonville State and Sam Houston 2023, Kennesaw State 2024, Delaware and Missouri State 2025, North Dakota State and Sacramento State 2026). `teams.json` stores `conf_by_season` per team.

### 2.3 Archived betting lines (Core odds): yes, they exist

`Core/events/{id}/competitions/{id}/odds?limit=100` answers for past events. Checked on raw responses for one game of each of 2019, 2022, 2024, 2025, 2026 and the upcoming Army v Navy game.

| Seasons | What ESPN stored | Books |
|---|---|---|
| 2019 to 2023 | The last pre-game value of many books, in the item's top-level `spread`, `overUnder` and `homeTeamOdds.moneyLine` (`current` object; no `open`, no `close`) | Median 7 to 11 sportsbook rows a game (Caesars, DraftKings, Unibet, Westgate, MGM, PointsBet, SugarHouse, a "consensus" row and others). During 2023 an ESPN BET row with `open` and `close` appears beside them |
| 2024 and 2025 | One book with explicit `open`, `close` and `current` objects; top-level `spread` equals `close` | ESPN BET (provider 58); DraftKings (provider 100) for the last 103 games of 2025 |
| 2026 | The same structure | DraftKings (provider 100) |

Rows that are not a pre-game sportsbook price are dropped: provider 59 "ESPN Bet - Live Odds" and 200 "DraftKings - Live Odds" (in-play numbers left over from the end of the game, for example Northwestern at Maryland 2024 shows "NU -23.5" live against a pre-game MD -10.5), and 1001, 1002, 1003 (accuscore, teamrankings, numberfire: prediction sites that echo a line). When several books remain, `lines.csv` keeps the number most books quote (ties go to the one nearest the median) plus the lowest and highest.

Coverage (finals): a spread for 6,837 of 6,903 games; FBS v FBS 5,998 of 6,026 (the 28 missing are all in 2024); FBS v FCS 839 of 877. Opening spread: 0 before 2023, then 424, 875, 924, 901 games for 2023 to 2026.

Audit against results (FBS v FBS, all 5,998 games with a spread): closing-spread MAE 12.11, error sd 15.32, home side covered 50.4%, favourite covered 49.7%, favourite won 73.3%, pushes 1.3%. By season the MAE runs 11.62 to 12.82 and the over rate 46.7% to 52.7%. These are the values a real closing line produces, so the archive is not polluted by in-play numbers.

Spot check against closing numbers I know: the last seven title games read LSU -4.5/66.5, Alabama -9.5/75, Georgia -3/53, Georgia -13.5/61.5, Michigan -5.5/56, Ohio State -8.5/44.5, Indiana -7.5/47.5. All are within a point of the published closes (the 2019 game closed nearer LSU -5.5; ESPN's books ranged -5.5 to -4.5).

Limits: these are "the last number ESPN stored before kickoff", not a timestamped close; 2024 to 2026 come from a single book; opening lines carry no timestamp; moneylines on very large spreads are sometimes missing or wrong (for example Rutgers v Ohio State 2019, spread 52, moneylines -115 and -111).

### 2.4 Supporting data

| Data | Endpoint | Verdict |
|---|---|---|
| Injuries | `Site/injuries` | **Not usable.** Returns 3 teams and 3 items, one dated 2020-11-21. The NFL equivalent returns 32 teams and 800 items. `Core/teams/{id}/injuries` returns count 0. Roster athletes carry an empty `injuries` list |
| Depth charts | `Core/seasons/2026/teams/{id}/depthcharts` | HTTP 400, "Depth charts not supported for football, college-football" |
| Rankings | `Site/rankings` | Current CFP committee ranking, CFP seedings, AP Top 25, Coaches Poll, with previous rank, points and record. History: `Core/seasons/{y}/types/2/weeks/{w}/rankings/1` (AP) verified for 2023 week 5. The Site endpoint with `seasons=` and `weeks=` returned an empty list for a past week, so use Core for history. The rank at kickoff is also on every scoreboard event (`curatedRank`) and is stored in `games.csv` |
| FPI, current | `Core/seasons/{y}/powerindex?limit=300` | 138 teams, 1.4 MB. `predictives`: `fpi`, `epaoffense`, `epadefense`, `epaspecialteams` (the three sum to `fpi`), projected wins, strength of schedule ranks, playoff and title probabilities, plus offence, defence and special teams efficiencies |
| FPI, history | `Core/seasons/{y}/types/{t}/weeks/{w}/powerindex?limit=300` | **Exists for every season from 2019.** t=1, w=1 is the preseason run; t=2, w=N the run after week N; t=3, w=1 the final one. Two traps, see below |
| ESPN's game projection | `Core/events/{id}/competitions/{id}/predictor` | `gameProjection` (win %) and `teamPredPtDiff` (margin) for each side, with `lastModified`. Present for past games of 2025 and 2026 |
| Weather | scoreboard `events[].weather` and `Site/summary?event={id}` at `gameInfo.weather` | Forecast for upcoming games only (temperature, gust, precipitation, condition). Only 7 of the 47 postseason events have it today, so it appears a few days before kickoff. Past games return no weather, so no weather effect can be measured from ESPN |
| Venue | scoreboard `competitions[0].venue` | Name, city, state, `indoor` flag |
| Team list, logos, colours | scoreboard team objects and `Site/teams?groups=80&limit=400` | Logo (light and dark), `color`, `alternateColor`, abbreviation for all 138 FBS teams (no gaps); 21 FCS teams lack an alternate colour |
| CollegeFootballData | `https://api.collegefootballdata.com/games?year=2025&week=1` | HTTP 401 without a key. A free key exists but needs registration. Not used |
| The Odds API (free endpoints only) | `/v4/sports?all=true`, `/v4/sports/americanfootball_ncaaf/events` | `americanfootball_ncaaf` is active (also `americanfootball_ncaaf_fcs` and the outright `americanfootball_ncaaf_championship_winner`). 49 upcoming events, cost 0 credits. In 48 of the 49 events both team names equal ESPN's `displayName` after lower-casing and stripping accents and punctuation; the one miss is "Appalachian State Mountaineers" (ESPN: "App State Mountaineers"). 40 of the 41 scheduled ESPN games were found |

**The two FPI history traps (both measured).**

1. The week-1 snapshot of 2019, 2022, 2023, 2024 and 2025 was overwritten after the season: its `runDateTimeKey` is in December or January. Using it for that season would leak the future. The eval refuses any snapshot whose run stamp is later than the kickoff and falls back to the preseason one.
2. In 2026 the run stamp is stale: weeks 4 to 12 all carry the stamp 2026-09-26 04:00 with different values, and there is no preseason snapshot under type 1. So for 2026 only the week label says when a snapshot belongs.

The label rule ("a game of week w uses the snapshot labelled week w-1") was checked against ESPN's own pre-game projection, whose `lastModified` for 2026 is before kickoff in every game: for every week from 2 to 14 of 2026 the projection matches the week w-1 snapshot (residual sd 0.8 to 1.3 points) and no other (2.0 to 5.5). The same holds for 2025 (1.3 to 1.7 against 1.8 to 7). That also shows the 2025 projections are pre-game values even though their `lastModified` reads 2026-01-20.

---

## 3. The backfill

`cfb_backfill.py` uses one global rate limit (default 4 requests a second), retries with backoff, and a cache folder. A week is never fetched twice once every game in it is final and the week closed more than three days ago. A game whose odds are cached is never fetched twice. `--seasons 2026` refreshes one season and keeps the rest of the files as they are.

Measured cost: one season of games from an empty cache is 40 requests in 10 seconds; all eight seasons about 320 requests; a refresh of the current season with a warm cache 28 requests in under 10 seconds (23 of them re-read conference membership, which production can cache for the season); lines one request a game (6,903 in total, about half an hour at 4 a second); weekly FPI 19 requests a season. A rerun of 2022 into an empty folder reproduced the stored rows exactly (896 rows, 0 cells different).

| Season | Finals | FBS v FBS | FBS v FCS | Neutral site | Overtime games | Postponed or cancelled, dropped |
|---|---|---|---|---|---|---|
| 2019 | 888 | 774 | 114 | 58 | 30 | 1 |
| 2020 | 568 | 534 | 34 | 38 | 21 | 121 |
| 2021 | 887 | 770 | 117 | 61 | 32 | 4 |
| 2022 | 896 | 776 | 120 | 61 | 42 | 4 |
| 2023 | 910 | 792 | 118 | 62 | 36 | 0 |
| 2024 | 919 | 798 | 121 | 61 | 39 | 1 |
| 2025 | 934 | 808 | 126 | 55 | 45 | 0 |
| 2026 | 901 | 774 | 127 | 15 | 36 | 0 |

2026 is complete through the conference championships (last final 2026-12-06). Still to play: Army v Navy on 2026-12-12 and 40 bowl and playoff games through 2027-01-03, all in the file with status `S`.

Integrity checks passed: event ids unique, no team twice on one day, no ties, no 0-0 finals, every row has an FBS side, the seven title games match the known scores (LSU 42-25, Alabama 52-24, Georgia 33-18, Georgia 65-7, Michigan 34-13, Ohio State 34-23, Indiana 27-21).

Quirks a production reader must know:

- `conferenceCompetition` is false for all conference championship games (122 same-conference games carry 0) and true for Army v Navy 2026, which is officially a non-conference game. Derive "conference game" from `home_conf == away_conf` instead, as the eval does.
- `neutralSite` is ESPN's call. The 2025 title game (Indiana v Miami, played in Miami's own stadium) is flagged not neutral with Indiana as home. Playoff first-round games on campus are correctly not neutral.
- Playoff slots not yet decided appear as events with negative team ids ("TBD"). The backfill skips them; they become real games as rounds finish, so the postseason week must be rescanned.
- One row has an FCS side listed as home (Jacksonville State v UAB, 2021, neutral site).
- The scoreboard's odds can lag the Core odds endpoint by a move (Army v Navy total: scoreboard 37.5, Core current 36.5 at the same minute).
- 2020 was half a season with empty stadiums. The fitted home field that year was 0.9 points and it is left out of the home-field average.

---

## 4. How the models were tested

Walk-forward, no peeking. A game is predicted from games that finished before its own ESPN week began. The whole postseason is one batch, so no bowl sees another bowl. 2019 is burn-in. Every hyper-parameter was chosen on the DEV seasons 2020 to 2022 (2,080 FBS v FBS games); the headline numbers are from the TEST seasons 2023 to 2026 (3,172 games), which took no part in any choice.

Proof that the walk-forward does not leak: `cfb_prototype.py --check` refits the model from scratch "as of" the start of seven past weeks using only finals that kicked off earlier, and compares with the walk-forward numbers on 415 games. Largest difference in margin: 0.000000 points; in total: 0.05 (rounding).

Models:

- **Elo**: margin-of-victory multiplier `ln(|margin|+1) * 2.2 / (0.001 * winner's rating edge + 2.2)`, home field in Elo points, regression between seasons toward the team's conference mean, one pooled FCS rating. Best on DEV: K 30, home 40 Elo, regression 0.5, 0.0725 points per Elo point (home field 2.9 points).
- **Ridge**: an opponent-adjusted margin rating in points, refit every week. Minimise `sum (margin - hfa*home - (r_home - r_away))^2 + lam * sum (r_team - prior_team)^2`, with `prior_team = conference mean + rho * (last season's final rating - conference mean)`. Best on DEV: lam 3 (the prior counts as three games), rho 0.8. Each FCS opponent has its own rating with lam 1 and a prior at the FCS mean.
- **Early-season term** (the MODEL = ridge + this): in weeks 1 to 4, for games between different conferences, add `slope * (home conference prior mean - away conference prior mean)`. The slope used in season s is refit on the errors of earlier seasons only.
- **Hybrid**: linear blend of Elo and ridge margins.
- **Totals**: the same ridge on points scored and allowed (offence and defence parts per team, lam 13, rho 0.8, league scoring level carried from last season as 150 games).

Win probability is `Phi(margin / sd)` with the sd that minimises log loss on DEV.

---

## 5. Results

### 5.1 Headline (FBS v FBS)

| Model | DEV 2020-22: SU | Brier | MAE | TEST 2023-26: SU | Brier | MAE |
|---|---|---|---|---|---|---|
| Home side by 2.5 every game | 57.6% | 0.2451 | 15.94 | 58.6% | 0.2439 | 15.73 |
| Elo with margin of victory | 70.5% | 0.1927 | 13.28 | 71.1% | 0.1860 | 12.85 |
| Ridge | 70.5% | 0.1884 | 12.95 | 71.8% | 0.1821 | 12.43 |
| **Ridge + early-season term (MODEL)** | 70.8% | 0.1880 | 12.91 | **72.1%** | **0.1818** | **12.41** |
| Hybrid 50/50 Elo and ridge | 70.7% | 0.1883 | 13.00 | 71.7% | 0.1816 | 12.49 |
| Hybrid, weights fitted on DEV (0.14 Elo, 0.85 ridge) | 70.7% | 0.1880 | 12.95 | 72.0% | 0.1814 | 12.42 |
| Closing spread (games with a line) | 72.9% | 0.1800 | 12.43 | 73.1% | 0.1763 | 11.90 |
| MODEL on those same games | 70.8% | 0.1880 | 12.91 | 72.0% | 0.1825 | 12.39 |

n = 2,080 DEV and 3,172 TEST (3,144 with a line). The ridge beats Elo by 0.42 points of error on the test seasons; the hybrid is no better than the ridge; the closing line beats the model by 0.49.

By season the model's MAE runs 13.23 (2020), 13.14, 12.47, 12.71, 12.58, 12.14, 12.22 (2026) against 12.83, 12.56, 12.02, 12.09, 12.03, 11.84, 11.62 for the close. The gap is about half a point every year.

### 5.2 What each design choice is worth (ridge, MAE)

| Variant | DEV | TEST | FBS v FCS games |
|---|---|---|---|
| A: prior toward 0, all FCS sides pooled as one team | 13.12 | 12.59 | 14.66 |
| B: A + prior toward the conference mean | 13.03 | 12.50 | 14.63 |
| C: B + each FCS side its own rating | 12.98 | 12.41 | 13.78 |
| D: C + home field fitted on conference games (the design kept) | 12.96 | 12.42 | 13.77 |
| D with the margin capped at 28 | 13.18 | 12.68 | 16.48 |
| D with the margin capped at 35 | 13.05 | 12.54 | 14.96 |
| D with the margin capped at 42 | 12.98 | 12.47 | 14.24 |
| D with recency weights (10-week decay) | 12.97 | 12.39 | 13.75 |
| D with home field fixed at 2.0 / 3.0 | 12.96 / 12.97 | 12.44 / 12.41 | 13.83 / 13.76 |
| D with no prior at all | 13.86 | 13.48 | 14.71 |
| D with prior = conference mean only | 13.50 | 12.78 | 14.15 |
| D with prior = last rating, not shrunk | 13.03 | 12.54 | 14.06 |

Reading: the prior is worth about a point (0.9 on DEV, 1.07 on TEST); pulling it toward the conference mean is worth 0.09; giving FCS teams their own rating is worth 0.9 points on FCS games and 0.05 to 0.09 on the rest; capping blowouts hurts at every cap tried; recency weights do nothing consistent (worse on DEV, better on TEST); home field anywhere from 2 to 3 points gives the same error.

Elo variants: without the margin multiplier DEV MAE 13.60 against 13.28; regressing toward the FBS mean instead of the conference mean 13.43.

### 5.3 FCS opponents, blowouts, neutral sites, bowls

- **FCS opponents.** 877 games; the FBS side won 95.0% by 31.1 points on average and hosted 99.9% of them. The FCS mean sits 27 to 33 points below the average FBS team (it drifted from -27.4 in 2019 to -32.8 in 2026) with a spread of 9.8 points between FCS teams. Individual FCS ratings with a weak prior are the right handling. Even so the market is far better on these games: model MAE 13.97, closing spread 12.22 (729 games, mean spread 30.4 points), model weight beside the close -0.03 (se 0.07), model's side at a gap of 3 or more: 250 wins, 260 losses. Show a projection for these games, never a pick.
- **Blowouts.** Do not cap the margin (table above). The Elo multiplier is needed for Elo; the ridge needs nothing.
- **Neutral sites.** 122 regular-season neutral games: the designated home side did 0.49 points worse than the model with no home field (se 1.38). No evidence of a hidden home edge, so home field is 0 at a neutral site. Straight-up accuracy there was 63.1% against 68.7% expected (small sample).
- **Bowls and playoff.** 240 games: MAE 13.10, sd 16.56, no home bias (0.04), straight-up 60.8% against 63.4% expected, and the actual margin moves 0.85 points for each predicted point (se 0.14, so not clearly below 1). The closing line's MAE on those games is 12.04, a full point better, and the model's weight beside it is -0.30 (se 0.19). The market knows about opt-outs, transfers and coaching changes; the model cannot. Bowls should carry a wider uncertainty and a plain warning.
- **Conference championship games.** 67 games, MAE 13.21, bias -0.71 (se 1.99): nothing special.

### 5.4 Home field

| | Value | Sample |
|---|---|---|
| Raw home margin at a true home site (not opponent adjusted) | 4.4 points, home win 59.0% | 5,618 FBS v FBS finals at a home site, 2019-26 |
| Fitted on same-conference home games, by season | 2.71, 0.93 (2020), 1.66, 1.92, 2.55, 3.06, 2.71, 2.79 | 437 to 577 games a season, se about 0.7 each |
| Mean of the fitted values | 2.29 all seasons, 2.49 without 2020 | 8 seasons |
| Used by the model in 2026 (mean of the last three seasons) | 2.77 | |
| Implied beside ESPN FPI (mean of margin minus FPI gap at a home site) | 2.49 | 4,855 games |

Conference games are used for the fit because non-conference home games are scheduled, not random (strong hosts buy weak visitors), which inflates a naive estimate.

### 5.5 Preseason priors and the first weeks

Season to season (918 team-season pairs): correlation of final ratings 0.83; next season's rating keeps 0.70 of the team's distance from its conference mean and 1.07 of the conference mean itself; the unexplained change has an sd of 6.4 points against 12.1 for ratings as a whole. First-year FBS teams (8 of them) finished on average 0.4 points above their new conference peers, ranging from 11 below to 10.5 above, so "start at the conference mean" is unbiased.

The ridge's one measured weakness: early in the season, in games between conferences, it underrates the stronger conference. Power-conference hosts against other FBS teams in weeks 1 and 2 beat the plain ridge by 5.1 points (se 1.0, 232 games). The model error regressed on the conference gap gives a slope of 0.225 (se 0.054) in weeks 1 and 2, 0.112 (0.063) in weeks 3 and 4, and zero after that (-0.009, 0.005, -0.002). The early-season term uses the pooled weeks 1 to 4 slope, 0.177 (se 0.041, 967 games). Out of sample it cut that bias from 5.1 to 2.1 points and the MAE of the games it touches from 12.66 to 12.55 on the test seasons (13.79 to 13.56 on DEV).

Rejected: widening conference gaps in the prior by a constant (helps DEV, flat or worse on TEST), and blending the prior with ESPN's final FPI of the season before (no gain: the two end-of-season ratings correlate 0.97 to 0.998).

Error by how much has been played (the lesser of the two sides' games this season):

| Games played | n | Error sd | MAE | Best win-probability sd |
|---|---|---|---|---|
| 0 | 363 | 17.14 | 13.64 | 17.25 |
| 1 | 359 | 15.58 | 12.34 | 18.75 |
| 2 | 427 | 16.49 | 12.93 | 18.00 |
| 3 | 444 | 15.57 | 12.43 | 16.50 |
| 4-5 | 926 | 15.75 | 12.52 | 16.75 |
| 6-8 | 1,278 | 15.45 | 12.44 | 16.00 |
| 9+ | 1,455 | 16.03 | 12.59 | 15.25 |

### 5.6 Spread of the margin, calibration, key numbers

- Raw sd of the final margin, FBS v FBS: 20.45. Median absolute margin 14.
- Sd of the margin around the model: 15.89 (5,252 games); around the closing spread: 15.32 (5,998 games), flat across spread sizes (15.0 to 15.5 in every band).
- Absolute model error: half of games within 10.5 points, 68% within 15.6, 90% within 26.0, 95% within 31.5. Excess kurtosis 0.14, 69% within one sd: a normal curve is a fair shape.
- Win-probability sd that minimises log loss: 17.0 on DEV (16.5 over all seasons). It is larger than the error sd because predicted margins are slightly too wide (actual moves 0.89 to 0.98 per predicted point).
- The sd that maps the closing spread onto the closing no-vig moneyline: 15.0 (5,139 games, median overround 4.3%).

Calibration of the favourite's win probability on the test seasons (sd 17.0, n = 3,172):

| Predicted band | n | Mean predicted | Won |
|---|---|---|---|
| 50-60% | 853 | 55.0% | 55.9% |
| 60-70% | 778 | 65.0% | 66.8% |
| 70-80% | 653 | 74.8% | 73.8% |
| 80-90% | 501 | 84.8% | 87.6% |
| 90%+ | 387 | 94.8% | 95.3% |

Key numbers, share of the 6,026 FBS v FBS finals by absolute margin: 3 points 10.55%, 7 points 8.50%, 10 points 4.61%, 14 points 4.43%, 17 points 3.90%, 21 points 3.73%, 4 points 3.70%, 1 point 3.45%, 6 points 3.39%, 2 points 3.22%, 28 points 2.97%, 24 points 2.85%. Cumulative: within 3 points 17.2%, within 7 35.2%, within 14 54.2%, within 21 70.3%, within 28 82.9%.

A smooth normal curve puts 3.7% of games on a margin of exactly 3; the real share on the test seasons is 10.5%. Reweighting the normal curve by measured key-number weights (3: 2.81, 7: 2.38, 10: 1.33, 14: 1.48, 17: 1.50, 21: 1.58, 24: 1.42, 28: 1.84; in-between margins 0.37 to 1.01) with weights learned on DEV reproduces the test shares (3: 10.2% against 10.5% observed, 7: 8.1% against 8.6%) and improves the exact-margin log loss from 4.159 to 4.024. This is what makes push and half-point probabilities honest. Measured push rates when the closing spread sat on the number: 8.5% on 3 (293 games), 5.1% on 7 (196), 8.6% on 10 (105), 2.7% on 14 (112); 30.8% of closing spreads are whole numbers and 4.2% of those push.

### 5.7 Totals

| | DEV (2,080) | TEST (3,172) |
|---|---|---|
| League average of last season for every game | 14.02 | 13.44 |
| Scoring rates, no opponent adjustment (points for and against per game, last season counted as 2 games) | 13.08 | 12.90 |
| Opponent-adjusted offence and defence ridge (the totals model) | 13.03 | 12.92 |
| Closing total (games with a line) | 12.65 | 12.57 |

Error sd of the totals model 16.2 to 16.5; of the closing total 15.7 to 16.0. Raw sd of totals 17.2. The league scoring level fell from 55.8 points a game in 2019 to 52.0 in 2026 (57.5 in 2020). 4.5% of FBS v FBS games go to overtime and those total 9.9 points more.

The opponent adjustment buys nothing over plain scoring rates on the test seasons. Beside the closing total the model's weight is 0.09 (se 0.07) on test and 0.11 (se 0.05) over all seasons; taking the model's side at a gap of 4 points or more won 864 and lost 802 (51.9%), below break-even. ESPN FPI's offence and defence parts improve the total a little (TEST MAE 12.94 to 12.86), still short of the market.

Service academies: when two of Army, Navy and Air Force meet (20 games) the mean total is 31.9; the model is 14.4 points too high and even the closing total (mean 39.0) was 7.1 too high. With one academy (189 games) there is no bias. Today the model says 50.5 for Army v Navy against a market of 36.5 to 37.5. Do not show a model total for those three games a year.

### 5.8 The model beside the market

**Closing spread.** Results regressed on the closing spread and the model together:

| Sample | n | Weight on close | Weight on model (se) | Model weight if the two sum to 1 (se) | MAE close | MAE model | Correlation |
|---|---|---|---|---|---|---|---|
| DEV 2020-22 | 2,080 | 0.968 | 0.004 (0.078) | 0.025 (0.074) | 12.43 | 12.91 | 0.943 |
| TEST 2023-26 | 3,144 | 0.995 | 0.017 (0.064) | 0.020 (0.064) | 11.90 | 12.39 | 0.951 |
| ALL 2020-26 | 5,224 | 0.976 | 0.020 (0.049) | 0.022 (0.049) | 12.11 | 12.60 | 0.947 |

By part of the season the model's weight is 0.07 (se 0.07) in weeks 1 to 4, -0.06 (0.09) in weeks 5 to 9, 0.15 (0.11) from week 10, -0.30 (0.19) in bowls. None differs from zero.

Against the closing spread, taking the model's side (pushes left out, ROI at -110):

| Disagreement | TEST 2023-26: bets | Win rate (95% interval) | ROI | ALL 2020-26: bets | Win rate (95% interval) | ROI |
|---|---|---|---|---|---|---|
| 1 point or more | 2,481 | 50.1% (48.1 to 52.0) | -4.4% | 4,106 | 49.4% (47.8 to 50.9) | -5.8% |
| 2 or more | 1,850 | 49.5% (47.2 to 51.7) | -5.6% | 3,062 | 48.7% (46.9 to 50.4) | -7.1% |
| 3 or more | 1,352 | 48.7% (46.0 to 51.3) | -7.1% | 2,233 | 48.5% (46.4 to 50.5) | -7.5% |
| 5 or more | 637 | 46.0% (42.1 to 49.9) | -12.2% | 1,094 | 46.3% (43.3 to 49.2) | -11.7% |
| 7 or more | 285 | 48.8% (43.0 to 54.6) | -6.9% | 505 | 47.1% (42.8 to 51.5) | -10.0% |
| 10 or more | 80 | 45.0% (34.0 to 56.0) | -14.1% | 159 | 45.3% (37.5 to 53.1) | -13.6% |

The bigger the disagreement, the worse the model's side does. A large gap to the closing line is a sign the model is missing something (a quarterback change, an opt-out), not a sign of value. By season at a gap of 3 or more: 51.8%, 44.2%, 48.5%, 45.8%, 50.1%, 51.0%, 47.7%.

**Opening spread** (ESPN's `open`, 2,768 FBS v FBS games, 2023 to 2026). Opening MAE 12.12 against 11.96 for the close on the same games. The model's weight beside the opener is 0.20 (se 0.07). The line moved in 2,293 of those games (mean absolute move over all 2,768: 1.79 points) and toward the model in 57.7% of them (0.20 points of move per point of gap).

| Gap to the opener | Bets | Win rate at the opener | Mean move toward the model | Beat the close | Lost to the close |
|---|---|---|---|---|---|
| 1 or more | 2,137 | 51.0% | 0.60 | 49.6% | 33.5% |
| 2 or more | 1,565 | 51.4% | 0.75 | 51.3% | 31.6% |
| 3 or more | 1,102 | 51.8% | 0.91 | 52.8% | 31.2% |
| 5 or more | 509 | 52.3% | 1.46 | 58.4% | 27.3% |
| 7 or more | 214 | 53.3% | 1.93 | 59.7% | 27.8% |

So the model anticipates line movement, but the win rates sit at or below the 52.4% break-even and none of the intervals excludes it (at 3 or more: 51.8% plus or minus 3.0). When ESPN's "open" was posted and whether it could be bet for real money at size is not known.

**Moneyline.** Brier of the closing no-vig moneyline 0.1809, of the model on the same 5,139 games 0.1877.

### 5.9 ESPN FPI as benchmark and blend partner

Point-in-time FPI margin = home FPI minus away FPI plus the model's home field. A snapshot from the week before exists for 5,008 of the 5,252 walk-forward games; 193 more use an older or the preseason snapshot; 51 (week 1 of 2026) have none. FPI is already in points: actual margin regressed on it gives 0.99 on DEV and 1.04 on TEST.

| FBS v FBS games with a snapshot and a line | DEV 2020-22 (2,080): SU | Brier | MAE | TEST 2023-26 (3,093): SU | Brier | MAE |
|---|---|---|---|---|---|---|
| Model alone | 70.8% | 0.1880 | 12.91 | 71.7% | 0.1837 | 12.36 |
| ESPN FPI alone | 70.8% | 0.1858 | 12.81 | 72.1% | 0.1842 | 12.26 |
| Blend, FPI share 0.72 (fitted on DEV) | 70.8% | 0.1854 | 12.78 | 72.1% | 0.1833 | 12.23 |
| **Blend, half and half** | 70.9% | 0.1857 | 12.79 | **72.1%** | **0.1831** | **12.25** |
| Closing spread | 72.9% | 0.1800 | 12.43 | 72.8% | 0.1773 | 11.87 |

Paired on the 3,121 test games with a snapshot, the half-and-half blend's absolute error is 0.109 points lower than the model's (se 0.029, t = 3.7; DEV 0.120, t = 3.1) and it is lower in each of the seven seasons. The model and FPI correlate 0.966 and differ by 2.45 points on average. The close is still 0.38 points better than the blend (t = 6.1).

By part of the season (2020-26, MAE model / FPI / blend / close): week 1 with preseason FPI 13.82 / 13.14 / 13.19 / 12.59 (241 games); weeks 2 to 4 12.27 / 12.37 / 12.21 / 11.79 (978); weeks 5 to 8 12.53 / 12.28 / 12.31 / 11.96 (1,429); weeks 9 on 12.56 / 12.51 / 12.50 / 12.26 (2,285); bowls 13.10 / 13.24 / 13.18 / 12.04 (240). FPI helps most in week 1, where its preseason run knows about returning players and recruiting and the model only knows last year.

The blend beside the market (these rows use the 0.72 share fitted on DEV): weight beside the closing spread 0.006 (se 0.075) on test, 0.045 (0.056) over all seasons; at a gap of 3 or more to the close it won 949 and lost 974 (49.3%). Beside the opening spread its weight is 0.23 (se 0.08) on 2,717 games and its side won 52.4% at a gap of 3 or more (952 bets, 56.4% beat the close) and 54.4% at 5 or more (355 bets). Better than the model alone, still not distinguishable from break-even.

Preseason FPI as the ridge prior (weight 0.5): TEST MAE 12.39 against 12.43, weeks 1 to 4 12.44 against 12.51. A smaller gain than the weekly blend, and ESPN archived no preseason snapshot for 2026, so it is not recommended as a dependency.

ESPN's own game projection (1,581 games of 2025 and 2026): MAE 12.17, the model 12.17, the close 11.73; Brier 0.1809, 0.1803, 0.1749. The model alone is level with ESPN's published projection.

---

## 6. Recommended production design

### 6.1 Shape

One module, `backend/cfb.py`, modelled on `cfb_prototype.py` (371 lines, numpy and pandas only, no new dependency).

- **Build time**: run the backfill for the current season (`cfb_backfill.py --seasons <current> --lines`), commit `data/cfb/games.csv`, `teams.json`, `lines.csv`. Run the walk-forward once and write the evaluation numbers the product shows (section 6.8) to a small JSON so nothing is pasted by hand.
- **Start-up**: load `games.csv` (16 ms), fit (33 ms). Peak memory of the whole Python process in the test was 123 MB, almost all of it pandas and numpy, which the backend already loads. The fitted state is 33 KB of JSON.
- **Refit**: after every results refresh. It is one 246 by 246 linear solve for margins and one 492 by 492 for totals.

### 6.2 Rating method

Ridge margin rating, exactly as in the prototype:

- `rating = argmin sum (margin - hfa*home - (r_home - r_away))^2 + lam * sum (r - prior)^2` on the current season's finals. No margin cap, no recency weights.
- FBS teams `lam = 3`; FCS opponents rated individually with `lam = 1`.
- Home field = mean of the fitted value of the last three finished seasons, skipping 2020 (2.77 points for 2026). 0 at a neutral site.
- Predicted margin = `r_home - r_away + hfa`, plus the early-season term in weeks 1 to 4 for games between conferences: `0.177 * (home conference prior mean - away conference prior mean)`.
- Do not ship Elo for this sport. It is 0.4 points worse and the hybrid adds nothing.

Constants (`lam`, `rho`, the early slope, the key-number weights, the sds) are re-measured each offseason by rerunning `cfb_eval.py`. They are documented measurements, not guesses.

### 6.3 Preseason priors

- Returning FBS team: `conference mean + 0.8 * (last final rating - conference mean)`, where the conference mean is taken over this season's members using last season's ratings (so realignment is handled). A team that skipped a season shrinks twice.
- Independents: shrink toward 0.
- New FBS team: its new conference's mean.
- FCS opponent: `FCS mean + 0.5 * (its last rating - FCS mean)`; never seen before: the FCS mean (-32.8 after 2026).
- Totals: the same idea on offence and defence parts (`lam = 13`, `rho = 0.8`), league scoring level from last season counted as 150 games.

### 6.4 Optional second input: ESPN FPI

Fetch `Core/seasons/{year}/powerindex?limit=300` once a day (one request, 1.4 MB), keep `{team id: fpi}` on disk, and use `margin = 0.5 * model + 0.5 * (fpi_home - fpi_away + hfa)` when both sides have a value. Measured gain 0.11 points of error (t = 3.7), every season. If the request fails, use the last saved values; if there are none, use the model alone. Label it in the UI as a blend with ESPN's Football Power Index. This is the only add-on that earned its place; it is a judgement call for the designer whether a 1% gain justifies showing a number that is half someone else's rating. If simplicity wins, ship the model alone: nothing else in this report depends on FPI.

### 6.5 Uncertainty

- Margin sd for cover and push probabilities: 16.0 (measured 15.9), or 17.1 when either side has not played this season. The opener figure holds in both halves of the data: 17.2 on DEV (176 games) and 17.1 on TEST (187 games), against 16.1 and 15.6 for all other games.
- Win probability: `Phi(margin / 17.0)` all season (16.25 for the blend). A wider early value was tried (18.5 until both sides have played three games, 16.5 after, fitted on DEV) and did not help on the test seasons (log loss 0.5373 against 0.5377 overall, 0.4641 against 0.4639 on the early games), so one value is kept. On the 637 early test games the single value is calibrated: 60.0% predicted, 62.3% won; 80.4%, 79.8%; 95.6%, 95.2%.
- What "honest early in the season" means in practice: show the wider margin band for openers, show the measured early error beside the pick (MAE 13.6 for openers against 12.5 later), and say that the number rests on last season until about week 5.
- Spread and alternate-line probabilities from the key-number distribution (`margin_pmf` in the prototype), not from a smooth normal curve. This is worth showing: "a 3-point favourite pushes 8.5% of the time".
- Bowls and playoff: show a warning that the model cannot see opt-outs and transfers. The model misses by 13.1 points there against 12.0 for the market.
- Totals: sd 16.3.

### 6.6 Adjustments

| Adjustment | Verdict | Evidence |
|---|---|---|
| Prior toward the conference mean | Use | 0.09 MAE |
| Individual FCS ratings | Use | 0.9 MAE on FCS games |
| Home field from conference games, 3-season mean | Use | Error is the same anywhere from 2 to 3 points. The fitted value rose from 1.7 (2021) to 2.8 (2026), so a 3-season mean trails slightly: home sides beat the model by 0.35 points on the test seasons (0.6 before the early-season term) |
| Early-season conference term | Use | Slope 0.177, se 0.041; removes 3 of 5.1 points of bias |
| Key-number weights | Use | Exact-margin log loss 4.159 to 4.024 out of sample |
| Half-and-half blend with ESPN FPI | Optional | 0.11 MAE, t = 3.7 |
| Margin cap, recency weights, wider conference gaps, last season's FPI in the prior, Elo hybrid | Reject | No gain out of sample |
| Injuries, quarterback changes, opt-outs | Not possible | No free feed (section 2.4) |
| Weather | Show the forecast, do not adjust | ESPN has no weather for past games, so nothing can be measured |
| Rest days, travel, altitude | Not measured here | Would need a venue table; the closing line already contains them |

### 6.7 How to combine with the market (for the scanner)

This is the most important design consequence. In college football the model must not be used to pick sides against a sharp or closing price.

- Fair spread = `market consensus + w * (model - consensus)`. Measured `w`: 0.02 (se 0.05) beside the closing spread, 0.20 (se 0.07) beside ESPN's opening spread. The product sees prices somewhere between the two. A defensible rule: `w = 0` for bet selection, so that "best bets" come only from a book's price being off the no-vig consensus of the other books; the model is shown next to it as a second opinion. Any `w` between 0 and 0.2 chosen by time to kickoff would be an assumption and must be labelled as one.
- Fair total = `market + 0.1 * (model - market)`.
- A model-to-market gap of 5 points or more should be shown as a caution ("the market probably knows something the model does not"), not as an edge: those games went 46.3% for the model's side.
- FBS v FCS games and games between two service academies: projection only, never in best bets.

### 6.8 Refresh path

Kickoffs: 85.7% of regular-season games are on Saturday (US Eastern), 6.9% Friday, 3.9% Thursday, 3.1% Tuesday or Wednesday. 6.3% kick off at 22:00 Eastern or later and the latest kickoff in eight seasons was 04:59 UTC (Hawaii), so a Saturday slate is final by about 09:00 UTC on Sunday. A week has a median of 56 games (up to 100) on about 4 different days. Bowls are spread over every day of the week.

| When | Fetch | Requests |
|---|---|---|
| Every normal refresh cycle while a game is in play or within 24 hours | `Site/scoreboard?groups=80&limit=300` (the current week: scores, status, lines, weather) | 1 (23 KB to 1.3 MB) |
| Once a day in season | The previous week by number (late finals, corrections, games moved) and the next week (new schedule, opening lines) | 2 |
| Once a day from the first week of December to the end of January | `seasontype=3&week=1` (all bowls and playoff games; placeholders fill in as rounds finish) | 1 |
| Once a day in season, if the blend is used | `Core/seasons/{year}/powerindex?limit=300` | 1 |
| Once a week in season | The full current season through the backfill's cache logic (catches anything rescheduled further back) | about 20 |
| Once in August, at build | FBS membership of the new season (`Core/.../groups/80/children`, about 23 requests), then the priors are rebuilt from last season's final fit | about 25 |
| February to July | Nothing. The calendar in any scoreboard response tells when the next season starts |  |

Use the calendar in the scoreboard response (`leagues[0].calendar`) to know the current week; do not compute weeks from dates (week 1 lasts 10 to 17 days, the postseason is one "week"). Match ESPN events to The Odds API events by normalised full team name plus kickoff time, with a small alias table ("App State" for "Appalachian State" is the one found; expect a few more over a season) and a fallback of "one side matched and kickoff within an hour".

Lines for the product's own record keeping: the scoreboard carries one book's line for upcoming games only. To keep building `lines.csv` (for next year's evaluation) fetch `Core/events/{id}/competitions/{id}/odds` once for each game after it finishes.

### 6.9 Markets to offer

| Market | Offer | Notes |
|---|---|---|
| Point spread, FBS v FBS | Yes | Model margin, cover and push probability with key numbers, shown beside the consensus line |
| Moneyline, FBS v FBS | Yes | Win probability from the margin; calibrated (table in 5.6) |
| Total, FBS v FBS | Yes, as information | Model total shrunk to the market before any probability; hide for academy v academy |
| Alternate spreads, teasers through 3 and 7 | Can be priced from the same margin distribution | The distribution is measured; no separate test was run on alternate-line prices |
| FBS v FCS games | Projection only | The market is 1.75 points better |
| Team totals, halves, quarters | No | Not validated; no first-half history was backfilled |
| Player props | No | No injury or depth-chart feed for this sport |
| Futures (title, conference) | No | Not studied |

### 6.10 Evaluation numbers the product can show

All recomputed at build by the walk-forward, with the sample stated:

- "Straight-up winners: 72.1% of 3,172 games, seasons 2023 to 2026, each predicted before its week began."
- "Average miss on the margin: 12.4 points. The closing betting line missed by 11.9 on the same games."
- "Brier score 0.182 (closing moneyline 0.176 to 0.181)."
- The calibration table of section 5.6.
- "When the model disagreed with the closing spread by 3 points or more it was right 48.5% of the time (2,233 games, 2020 to 2026). The model does not beat the closing line."
- "Half of games finish within 10.5 points of the model's number and one in ten misses by 26 or more."
- Early-season and bowl warnings with their measured error (13.6 MAE when a team has not played yet; 13.1 in bowls).

No wording should suggest an edge on college football sides or totals from the model alone. The measured value of this model is: an honest fair number for every game, calibrated win probabilities, correct key-number and push pricing, and a second opinion beside the market.

---

## 7. Risks and what is not verified

1. **ESPN's API is unofficial.** Any endpoint can change without notice. The FPI history showed two kinds of silent corruption (overwritten week-1 snapshots; stale run stamps in 2026). The scoreboard has been stable in shape across all eight seasons fetched.
2. **Archived lines are not a timestamped close.** For 2019 to 2023 they are the last stored value of several books; for 2024 to 2026 one book's `close`. The audit numbers look like a real close, and seven known games match, but individual games can be off by half a point or a point.
3. **Opening lines** exist only from late 2023, come from one book, and have no timestamp. The "beat the close" numbers against the opener assume the opener could have been bet.
4. **The 2025 ESPN projections** have a `lastModified` after the season. The cross-check against weekly FPI snapshots says they are pre-game values, but that is an inference.
5. **FPI in 2026**: the week-to-snapshot mapping rests on labels, verified against pre-game projections (residual about 1 point). Week 1 of 2026 has no snapshot, so the blend is untested there.
6. **No information on players.** A quarterback injury or a bowl opt-out is invisible. This is the likely reason the model's side does worst when it disagrees most with the market.
7. **Neutral-site and conference flags** are ESPN's and have known errors (section 3).
8. **Small samples**: neutral regular-season games (122), bowls (240), academy v academy (20), first-year FBS teams (8). Their numbers are indications.
9. **The early-season term** was applied out of sample only from 2022 (it needs earlier seasons to fit its slope), so its test evidence is five seasons.
10. **Team-name matching to The Odds API** was verified on today's 49 events only, not on all 138 teams.
11. **Weather, rest and travel** effects were not measured.
12. **Totals**: the model is close to a plain scoring-rate average. Pace and play-count data (not fetched) would be the next thing to try, with no promise it beats the market.

---

## 8. Reproduce

```
cd /Users/nevinselby/Documents/FootballAnalytics
.venv/bin/python docs/research/cfb_backfill.py --lines --fpi --fpi-weekly --predictor 2025-2026   # full rebuild, about 40 minutes cold
.venv/bin/python docs/research/cfb_backfill.py --seasons 2026 --lines                             # weekly refresh, seconds
.venv/bin/python docs/research/cfb_eval.py                                                        # every table here, about 10 seconds
.venv/bin/python docs/research/cfb_prototype.py --check                                           # refit-as-of equals walk-forward
.venv/bin/python docs/research/cfb_prototype.py --live --fpi                                      # price the games still to play
```

The backfill's cache defaults to the system temp folder; pass `--cache <folder>` to keep it between runs.
