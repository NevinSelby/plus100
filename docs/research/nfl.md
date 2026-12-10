# NFL model: evidence and recommended design

Research date: 2026-12-10. Data: nflverse `games.csv` fetched 2026-12-10, 7,548 rows, 7,469 played games from 1999-09-12 to 2026-12-07 (the 2026 season is partial: 193 games).
Everything below was computed by the scripts in `docs/research/nfl-study/` and by `docs/research/nfl_prototype.py`, reading `data/nfl/games.csv`. Raw outputs are in `docs/research/nfl-study/out/`. "+-" is one standard error. Unless stated, "2015 on" means seasons 2015 to 2026 (3,221 games) and every model number is walk-forward: parameters, ratings and spreads of error for a season come only from earlier seasons.

## 1. Bottom line

1. The closing line is the best predictor available and no scores-based model adds to it. Since 2015 the closing spread picked 66.2% of winners with a spread error (MAE) of 9.78 points. The best model built here (team rating + quarterback rating + rest) reached 65.5% and 10.09. Regressing the final margin on both gives the model a weight of 0.03 +-0.09 beside a weight of 1.01 +-0.08 for the line. The model's side against the closing spread covered 49.2% (1,545-1,594-82), return -5.9% at -110.
2. Totals are the same story, slightly worse: the model's total has a negative weight (-0.12 +-0.10) beside the closing total, and backing it when it disagrees by 2+ points loses 6.4% at -110.
3. So the product must not present "model disagrees with the market" as an edge in the NFL. The model is the fallback price when no line exists and a second opinion shown beside the market. The tools that have measurable support are about price and structure: key numbers (a half point through 3 is worth about 19 cents of juice, through 7 about 11), push-aware cover probabilities, line shopping across books, and teaser legs that cross both 3 and 7.
4. A discrete margin distribution with key-number weights beats a normal curve everywhere it was tested (pushes, alternate lines, teaser legs, moneyline conversion). It is a 71-number table fitted from the file.
5. Situational angles are priced. Rest, byes, short weeks, division games, domes, week 1, playoffs: none shows a residual against the closing line beyond 1.5 standard errors. The one exception is wind: outdoor games with 15+ mph wind finished 1.6 +-0.6 points under the closing total (unders 327-248-8, 56.9%, 2002 to 2026), and it held in both halves of the sample. It was measured with observed game wind, not a forecast.
6. Quarterback changes are real against a results-only model (-1.8 +-0.3 points when the usual starter does not start, -3.2 in the first game of the change) and almost fully priced by the market (-0.3 +-0.3). A quarterback rating term is the single most useful model addition (accuracy 64.1% to 65.7%).
7. Home field has shrunk: +2.98 points (1999 to 2005) to +1.61 (2019 to 2026). It must be a moving, fitted quantity.

## 2. The data file

Source: `https://github.com/nflverse/nfldata/raw/master/data/games.csv` (redirects to `https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv`). Data dictionary: `https://github.com/nflverse/nfldata/blob/master/DATASETS.md`.

Verified on 2026-12-10:
- 2,195,077 bytes raw, 517,163 bytes with gzip transfer, 0.13 s.
- The response carries an `ETag` and `cache-control: max-age=300`; a request with `If-None-Match` returned `304` with 0 bytes.
- The GitHub commits API shows "Automated data update" commits every 10 to 30 minutes on 2026-12-09 and 2026-12-10. Between two fetches about 4.5 hours apart, the 7,469 played rows were identical and 9 upcoming rows had moved lines.
- Upcoming games carry current lines and projected starting quarterbacks about two weeks ahead (31 of 79 unplayed games, weeks 14 and 15).
- On this date the file's lines for the 15 week 14 games equalled ESPN's DraftKings numbers fetched minutes later (spread, total and moneyline). The file does not document its odds source, so that is an observation, not a guarantee.

### Sign convention (verified)

`spread_line` is the number of points the HOME team is favoured by. Positive means home favourite. It lines up with `result` (home score minus away score): the home side covers when `result > spread_line`.

Evidence, all 7,469 played games: correlation of `spread_line` with `result` is +0.428; the home team won 67.5% of 4,845 games with `spread_line > 0` and 35.3% of 2,593 with `spread_line < 0`; the mean of `result - spread_line` is +0.07; where moneylines exist the home side is the moneyline favourite in 3,490 of 3,509 games with a positive spread and the underdog in 1,943 of 1,974 with a negative one. ESPN's `odds[0].spread` has the OPPOSITE sign (it is the home team's handicap: negative when the home team is favoured): 15 of 15 current games satisfied `spread_line = -ESPN spread`.

### Columns used

| Column | Meaning | Checked |
|---|---|---|
| `game_id` | `season_week_away_home`, for example `2026_14_MIN_NE` | unique key |
| `season`, `week`, `game_type` | `game_type` is REG, WC, DIV, CON or SB | 7,239 REG, 309 playoff |
| `gameday`, `weekday`, `gametime` | US Eastern date and 24 hour time | `gametime` missing for 259 old games |
| `away_team`, `home_team` | nflverse abbreviations; old rows use OAK, SD, STL | mapped to LV, LAC, LA for one rating per franchise |
| `away_score`, `home_score` | final score, empty until played | 79 unplayed |
| `location` | `Home` or `Neutral` | 103 neutral (70 since 2015) |
| `result`, `total` | home minus away, and sum | equal to the recomputed values on every played row |
| `overtime` | 1 if overtime | 456 games, 16 ties |
| `espn` | ESPN event id | matched 15 of 15 ids on the live scoreboard |
| `away_rest`, `home_rest` | days since the team's previous game (7 in week 1) | 4 = Thursday after Sunday, 13 to 15 = after a bye |
| `spread_line` | closing spread, positive = home favoured | see above; present for every played game |
| `total_line` | closing total | present for every played game |
| `away_moneyline`, `home_moneyline` | American prices | 2006 on, 5,488 played games |
| `away_spread_odds`, `home_spread_odds`, `over_odds`, `under_odds` | American prices at the line | 2006 on. Mean overround 2.45% until 2022 and 4.7% from 2023, so the odds source changed in 2023 |
| `div_game` | 1 if division opponents | 2,399 of 6,692 since 2002 |
| `roof` | `outdoors`, `open`, `closed`, `dome` | empty for 11 upcoming games in retractable stadiums |
| `temp`, `wind` | Fahrenheit and mph at the game, outdoor and open-roof games only | recorded for nearly all outdoor games through 2021, then 107 of 198 in 2022, 158 of 199 in 2023, 182 of 187 in 2024, 189 of 193 in 2025, 44 of 133 in 2026 |
| `away_qb_id`, `home_qb_id`, `away_qb_name`, `home_qb_name` | starting quarterbacks (GSIS ids) | complete for played games; projected for upcoming games with lines |

`data/nfl/games.csv` is a trimmed copy: these 34 columns, integer columns written without ".0", 1,402,228 bytes (336 KB gzipped). `docs/research/nfl-study/build_baseline.py` rebuilds it from the URL. The scripts reproduce identical numbers from the trimmed file and from the full file.

## 3. Live endpoints (all fetched 2026-12-10, no key, HTTP 200)

### ESPN

| Purpose | URL | Fields that matter |
|---|---|---|
| Week slate | `https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard` (current week). Also `?dates=YYYYMMDD` (one day) and `?dates=2026&seasontype=2&week=15` (seasontype 3 = playoffs). | `week.number`, `week.teamsOnBye[]`, `events[].id` (= nflverse `espn`), `.date` (UTC), `.shortName`, `.competitions[0].status.type.name` (`STATUS_SCHEDULED`, `STATUS_FINAL`), `.neutralSite`, `.venue.fullName`, `.venue.indoor`, `.venue.address.city/state`, `.competitors[]` with `homeAway`, `score`, `team.id/abbreviation/displayName/color/alternateColor/logo`, `records[]` |
| Odds on the slate | same call: `events[].competitions[0].odds[0]` | `provider.name` (DraftKings), `details` ("MIN -4.5"), `spread` (home handicap, negative = home favoured), `overUnder`, `homeTeamOdds.favorite`, `moneyline.home.close.odds`, `pointSpread.home.close.line/odds`, `total.over.close.line/odds`, and the same under `.open`. Present for scheduled games, absent once final. |
| Weather on the slate | same call: `events[].weather` | `displayValue`, `temperature`, `highTemperature`, `conditionId`. No wind. Present for games within about 9 days (3 of 16 for the following week). Indoor venues still show an outside temperature, so use `venue.indoor`. |
| Game detail | `https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={id}` | `gameInfo.weather` = `temperature`, `gust`, `precipitation` (gust, not sustained wind); `injuries[].injuries[]` with `athlete.displayName`, `athlete.position.abbreviation`, `status` (Out, Questionable, Doubtful, Injured Reserve), `details.type`, `details.returnDate`; `pickcenter[0]` (odds with `homeTeamOdds.moneyLine`, `spreadOdds`, `overOdds`); `predictor.homeTeam.gameProjection` (ESPN's own win percentage); `leaders`; after the game `boxscore.players[].statistics[]` (passing, rushing, receiving rows with labels) |
| Injuries, league | `https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries` | `injuries[]` per team: `displayName`, `injuries[]` with `status`, `date`, `shortComment`, `type.abbreviation`, `details.type`, `athlete.displayName`, `athlete.position.abbreviation`. 8.8 MB of JSON (367 KB gzipped), 800 entries of which 564 are status `Active` news items; parsing peaked at 48 MB. The fields needed come to 157 KB. `?team={id}` narrows it to one team (290 KB). |
| Teams | `https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams` | `sports[0].leagues[0].teams[].team` with `id`, `abbreviation`, `displayName`, `color`, `alternateColor`, `logos[].href` (default `https://a.espncdn.com/i/teamlogos/nfl/500/{abbr}.png`, dark variant under `500-dark`) |
| Depth chart, expected starter | `https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{id}/depthcharts` | `depthchart[]` formations; the offence formation has `positions.qb.athletes[]` in depth order with `id`, `displayName` and `injuries[].status`. 225 KB per team raw, 14 KB gzipped. |
| Roster | `https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{id}/roster` | `athletes[]` groups (`offense`, `defense`, `specialTeam`, `injuredReserveOrOut`, `practiceSquad`) with `id`, `displayName`, `position.abbreviation`, `status`, `injuries[]` |
| Player game log (props) | `https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/{id}/gamelog` (`?season=2025` for an earlier year) | `names[]` gives the stat order; `seasonTypes[].categories[].events[]` = `{eventId, stats[]}`; `events{}` keyed by event id gives `week`, `atVs`, `gameDate`, `opponent.abbreviation`, `gameResult`. Quarterback names: `completions, passingAttempts, passingYards, completionPct, yardsPerPassAttempt, passingTouchdowns, interceptions, longPassing, sacks, QBRating, adjQBR, rushingAttempts, rushingYards, ...`. Receiver: `receptions, receivingTargets, receivingYards, yardsPerReception, receivingTouchdowns, longReception, rushingAttempts, rushingYards, ...`. Running back: `rushingAttempts, rushingYards, yardsPerRushAttempt, rushingTouchdowns, longRushing, receptions, receivingTargets, receivingYards, ...`. |

Findings that affect the design:
- Team abbreviations differ from nflverse in two cases only: ESPN `WSH` = nflverse `WAS`, ESPN `LAR` = nflverse `LA`. Join games on the ESPN event id, not on names.
- Expected starting quarterback: ESPN has no "probable starter" field (`probables` is null in the summary). The depth chart's first quarterback after skipping anyone listed Out, Injured Reserve or Doubtful matched the nflverse projected starter for 31 of 32 teams; the one mismatch was spelling ("Anthony Richardson Sr." against "Anthony Richardson"). Raw first-on-chart matched 29 of 32, so the injury filter is needed. One snapshot only.
- Date ranges on the scoreboard (`?dates=20261210-20261221`) returned HTTP 400 three times. Use `week=` or single dates.
- ESPN `open` lines are stale look-ahead numbers (for example an open of home +5.5 against a current -3) and should not be shown as "the opener".

### The Odds API (free endpoints only)

`GET https://api.the-odds-api.com/v4/sports` lists `americanfootball_nfl` (active). `GET /v4/sports/americanfootball_nfl/events` returned 31 events with `id`, `commence_time` (UTC), `home_team`, `away_team` as full names identical to ESPN `displayName` ("New England Patriots"). Both calls reported `x-requests-last: 0`, so they cost nothing. No odds endpoint was called.

### Wind forecast

ESPN gives no sustained wind speed and its venue objects have no coordinates. Open-Meteo answered without a key: `https://api.open-meteo.com/v1/forecast?latitude=..&longitude=..&hourly=temperature_2m,wind_speed_10m,wind_gusts_10m,precipitation&wind_speed_unit=mph&temperature_unit=fahrenheit&timezone=UTC` (hourly, up to 16 days ahead), and `https://geocoding-api.open-meteo.com/v1/search?name=Foxborough&countryCode=US` returned the stadium town's coordinates from the city in ESPN's venue address. For the Thursday game it gave 4.6 mph wind where ESPN showed a 6 mph gust. How well a forecast matches the game-time wind recorded in the file was not measured.

## 4. Measurements

### 4.1 Team-strength models (script s1, s2, s7, s9; prototype)

Protocol: ratings start in 1999, seasons before 2002 are warm-up, each season from 2015 uses the configuration with the lowest squared error on 2002 to the previous season. Win probability uses a spread of error fitted on earlier seasons only. Sample: 3,221 games (3,210 excluding ties).

| Model | Straight-up | Brier | MAE | RMSE |
|---|---|---|---|---|
| Home team by 2, always | 54.8% | 0.2476 | 10.97 | 14.13 |
| Elo with margin-of-victory multiplier | 64.1% | 0.2218 | 10.15 | 13.08 |
| Points rating (rating difference = margin) | 63.8% | 0.2224 | 10.14 | 13.05 |
| Ridge margin rating, time-decayed | 63.6% | 0.2222 | 10.12 | 13.06 |
| Mean of those three | 64.2% | 0.2214 | 10.10 | 13.02 |
| Offence and defence ratings | 64.0% | 0.2219 | 10.13 | 13.03 |
| Ratings fitted to past closing spreads | 63.6% | 0.2221 | 10.11 | 13.07 |
| Points rating + quarterback rating (s7) | 65.7% | 0.2199 | 10.08 | 12.95 |
| Same, updated on a scores and EPA blend (s9) | 65.6% | 0.2199 | 10.08 | 12.95 |
| Prototype: + rest, coordinate-descent fit | 65.5% | 0.2199 | 10.09 | 12.96 |
| Closing spread | 66.2% | 0.2118 to 0.2125 | 9.78 | 12.67 |
| Closing moneyline, vig removed (n=3,209) | | 0.2122 | | |

Notes on the table. The Brier of the first five rows and of the prototype uses a spread of error from earlier seasons only. The offence and defence, past-closing-spread and s7 and s9 rows use one spread of error computed on the evaluation games; for the first five rows that choice moved the Brier by at most 0.0003. The closing spread scores 0.2125 through a normal curve with an all-history spread of error and 0.2118 through the key-number distribution with a 10 season window.

Fitted values (chosen by fit each season, quoted here for the 2026 season): Elo K 16, between-season regression 50% toward the mean, home field 40 Elo points = 2.1 points at 18.7 Elo per point (earlier seasons chose K 20, regression 40%, home field 50 to 60). Ridge: penalty 2, half-life 120 days, margins capped at 21. Points rating: gain 0.08, regression 40%, cap 28.

Paired against the closing line on the same games: Elo is 2.1 +-0.7 percentage points less accurate and 0.38 +-0.05 points worse in MAE. The quarterback-aware prototype is 0.7 +-0.6 points less accurate (not a significant gap) and 0.31 +-0.05 worse in MAE (significant). It was worse than the line in MAE in all 12 seasons.

Play efficiency (EPA from nflverse team-week stats, `https://github.com/nflverse/nflverse-data/releases/download/stats_team/stats_team_week_{season}.csv`) did not help: MAE 10.079 with the blend against 10.082 without. Not worth a second data file.

By part of season (points rating, 2015 on): the gap to the line is +0.04 in week 1, about +0.3 in weeks 2 to 14 and +0.70 in weeks 15 to 18 (n=607), where the quarterback term recovers 0.28 of it.

### 4.2 Against the market (s3, s7, s8; prototype)

Final margin regressed on the model margin and the closing spread together, 2015 on, n=3,221:

| Model | Weight on model | Weight on spread |
|---|---|---|
| Elo | 0.06 +-0.07 | 1.00 +-0.07 |
| Ridge | 0.02 +-0.08 | 1.03 +-0.07 |
| Mean of three | 0.04 +-0.08 | 1.01 +-0.07 |
| Quarterback-aware + rest (s8) | 0.07 +-0.09 | 0.98 +-0.08 |
| Prototype | 0.03 +-0.09 | 1.01 +-0.08 |
| Ratings from past closing spreads | 0.12 +-0.08 | 0.96 +-0.07 |

By era for the mean of three: 0.13 +-0.11 (2015 to 2020), -0.05 +-0.12 (2021 to 2026). The spread alone has slope 1.05 +-0.04 and intercept -0.08 +-0.23: no measurable bias.

Betting the model's side at the closing spread at -110 (break-even 52.4%):

| Disagreement | Elo | Ridge | Mean of three | Prototype |
|---|---|---|---|---|
| 1 to 2 points | 331-363, 47.7% | 378-374, 50.3% | 378-428, 46.9% | 401-434, 48.0% |
| 2 to 3 points | 310-287, 51.9% | 293-291, 50.2% | 282-270, 51.1% | 291-317, 47.9% |
| 3+ points | 526-500, 51.3% | 461-465, 49.8% | 440-419, 51.2% | 383-360, 51.5% |
| All | 1,572-1,567, 50.1% | 1,568-1,571, 50.0% | 1,575-1,564, 50.2% | 1,545-1,594, 49.2% |
| Return, all | -4.3% | -4.5% | -4.1% | -5.9% |

No bucket of any model reaches 52.4%. By season the mean-of-three at 2+ points ranged from 45.3% to 56.4%: six seasons above 50%, five below, one level.

Totals (team total-tendency rating; s3, s8): total regressed on model total and closing total gives the model -0.37 +-0.11 (base rating) and -0.12 +-0.10 (with roof and wind). Betting the model's side: 2+ points 735-765-15 (49.0%, -6.4%); 3+ points 436-466-11 (48.3%, -7.6%).

Blanket bets at the close, 2015 on: home 48.8%, home underdogs 50.3%, all underdogs 51.3% (-2.0%), overs 49.1%. Moneylines 2006 to 2026 (n=5,488 games, ties refunded): favourites -3.5% +-1.0, underdogs -3.0% +-2.0, underdogs at +500 or longer -29% +-12 (n=340, won 9.4% against 12.7% implied).

The juice at the closing spread carried little information: cover rate regressed on the vig-free price gives a slope of 0.34 +-0.40 (1.0 would mean the price difference is fully informative; n=5,348).

### 4.3 Margin distribution, key numbers, cover probability (s4, s5, s10)

Probability of each final margin (absolute value):

| Margin | 2015 to 2026 (n=3,221) | 1999 to 2014 (n=4,248) |
|---|---|---|
| 3 | 14.9% | 15.3% |
| 7 | 8.6% | 9.3% |
| 6 | 6.9% | 5.3% |
| 14 | 5.1% | 4.7% |
| 10 | 4.8% | 6.1% |
| 4 | 4.7% | 5.1% |
| 2 | 4.6% | 3.7% |
| 5 | 4.4% | 3.0% |
| 8 | 4.4% | 3.3% |
| 1 | 4.4% | 3.9% |
| 17 | 3.7% | 3.7% |
| 0 (tie) | 0.3% | 0.1% |

The distribution changed after the 2015 extra-point rule (chi-square 68.8 on 25 degrees of freedom): 6 and 8 are more common (z = 2.9 and 2.4), 10 and 13 less. Fit the weights on recent seasons.

Pushes on whole-number closing spreads, 1999 to 2026: spread 3: 9.1% (n=1,186); 7: 7.0% (n=502); 10: 6.4% (n=218); 14: 4.4% (n=90); 6: 3.6% (n=361); 4: 2.3% (n=342); 2: 2.4% (n=169); 1: 1.5% (n=546). All whole numbers: 5.0% (n=4,072); 5.3% since 2015 (n=1,546). 48% of games since 2015 closed on a whole number. Whole-number totals pushed 2.9% of the time (1.9% since 2015, n=1,456).

Chance the favourite wins by exactly k when the closing spread is within a point of k (1999 to 2026): 3: 9.2% (n=2,956); 7: 6.1% (n=1,617); 10: 4.8%; 14: 4.9%; 6: 3.4% (4.6% since 2015); 4: 3.0%; 2: 2.9%; 5: 2.0%; 8: 1.8%; 1: 1.8%; 9: 0.9%. A normal curve says 3.15% for every one of them.

How to compute cover probability. Method: take a normal curve centred on the line, round it to integers, multiply each integer by a fitted weight (observed count of that absolute margin divided by the count the rounded normal expects, margins of 22+ pooled), renormalise, then slide the centre until the chance of beating the market line (pushes excluded) equals the market's vig-free probability. Fitted weights (2017 to 2026): 3: 2.75, 7: 1.66, 14: 1.47, 17: 1.43, 6: 1.29, 10: 1.11, 8: 0.94, 4: 0.87, 2: 0.84, 5: 0.83, 1: 0.77, 13: 0.53, 11: 0.47, 9: 0.35, 0: 0.12.

Out-of-sample tests, weights from earlier seasons only, 2015 to 2026:

| Test | Normal | Key-number distribution |
|---|---|---|
| Log-likelihood of the exact margin per game (n=3,221) | -3.961 | -3.835 |
| Push rate on whole-number closing spreads, actual 5.30% (n=1,546) | 2.98% | 4.85% |
| Push at 3, actual 10.3% (n=466) | 3.0% | 8.6% |
| Push at 7, actual 7.7% (n=183) | 3.0% | 5.8% |
| Mean log-loss of "home beats closing spread + x" over 18 alternate lines from -10 to +10 | 0.6410 | 0.6388 |
| Home win probability from the spread, Brier (n=3,210) | 0.2125 | 0.2119 (vig-free moneyline: 0.2122) |
| Predicted win rate of the 803 teaser legs in section 4.4, actual 76.1% | 67.3% | 73.6% |

The normal curve also misprices moneylines from spreads: favourites of 1 to 2.5 won 49.8% to 54.1% (normal 53.7% to 57.5%) and favourites of 6 to 7 won 74.5% to 75.7% (normal 68.9% to 71.0%). The key-number distribution is closer on both (51.6% to 54.3% and 70.8%).

Which history to fit on (seasons 2019 to 2026 as the test, n=2,153): weights from the last 10 seasons scored -3.8285 per game, from 2015 on -3.8290, from all seasons -3.8321, normal -3.9584. Shrinking the weights toward 1 did not help.

Value of a half point from the fitted table (favourite's market line on the number, fair two-way price):

| Number | Push chance | Fair price to lay half a point less |
|---|---|---|
| 3 | 8.6% | -119 |
| 7 | 5.2% | -111 |
| 14 | 4.6% | -110 |
| 17 | 4.5% | -109 |
| 6 | 4.0% | -108 |
| 10 | 3.5% | -107 |
| 4, 2, 5, 8, 1 | 2.4% to 2.9% | -105 to -106 |
| 9, 11, 12, 13, 15 | 1.1% to 1.7% | -102 to -103 |

The fitted push chances at 7 and 10 sit below the raw counts at those exact spreads (7.0% and 6.4%), within two standard errors.

### 4.4 Six-point teasers (s4)

Break-even win rate per leg for a two-leg teaser: 72.4% at -110, 73.9% at -120, 75.2% at -130, 76.4% at -140. A leg wins if the side covers after moving the closing line 6 points; pushes are excluded from the rates.

| Legs | 1999 to 2014 | 2015 to 2026 | 1999 to 2026 |
|---|---|---|---|
| Favourites -7.5 to -8.5 | 171-64, 72.8% +-2.9 | 199-74, 72.9% +-2.7 | 370-138, 72.8% +-2.0 |
| Underdogs +1.5 to +2.5 | 299-110, 73.1% +-2.2 | 412-118, 77.7% +-1.8 | 711-228, 75.7% +-1.4 |
| Both groups | 470-174, 73.0% +-1.7 | 611-192, 76.1% +-1.5 | 1,081-366, 74.7% +-1.1 |
| Both, closing total 44 or lower | 315-110, 74.1% +-2.1 | 260-81, 76.2% +-2.3 | 575-191, 75.1% +-1.6 |
| Both, closing total under 49 | 430-151, 74.0% +-1.8 | 499-148, 77.1% +-1.7 | 929-299, 75.7% +-1.2 |
| Both, closing total 49 or higher | 40-23, 63.5% +-6.1 | 112-44, 71.8% +-3.6 | 152-67, 69.4% +-3.1 |
| Every other leg | 5,195-2,427, 68.2% +-0.5 | 3,842-1,707, 69.2% +-0.6 | 9,037-4,134, 68.6% +-0.4 |

Reading:
- Legs that cross both 3 and 7 win about 75% over 28 seasons. That is 0.8 standard errors above the -120 break-even and below the -130 break-even. The last 12 seasons are better (76.1%) but not distinguishable from the earlier 73.0% (difference 3.1 +-2.3).
- Every other kind of leg wins 68.6% and loses money at any offered price. This is the solid result: about 6 points of win rate separate the two groups, more than 5 standard errors.
- The low-total filter (44 or lower) adds nothing measurable (75.1% against 74.7%). High totals look worse (69.4% at 49+, 1.9 standard errors below the rest), which is a reason to avoid them, weakly supported.
- The fitted margin distribution gives the same picture without the buckets: 73.9% to 75.4% for the qualifying legs and 68.0% to 72.0% for others. The product can price any leg from the distribution and show the bucket record as evidence.
- Any two qualifying legs from the same week both won in 57.8% of 2,219 pairs (55.8% expected if legs were independent at the pooled rate; needed: 54.5% at -120, 56.5% at -130). Pairs overlap, so no clean error bar.
- 6.5 and 7 point versions of the qualifying legs won 77.3% and 77.7% since 2015; they cost more and were not studied further.

### 4.5 Situational effects (s6, s8, s10)

Residual of the home margin, 2002 to 2026 (n=6,692), positive = home did better than expected. "Model" is the points rating without quarterback or rest terms.

| Situation | n | Against closing line | Against model |
|---|---|---|---|
| Home off a bye, away not | 344 | +0.30 +-0.67 | +1.04 +-0.66 |
| Away off a bye, home not | 336 | -0.86 +-0.69 | -1.92 +-0.71 |
| Both off a bye | 56 | +0.10 +-1.84 | -0.08 +-1.86 |
| Home has 9 to 11 days, away 8 or fewer | 262 | +0.38 +-0.71 | +0.47 +-0.74 |
| Away has 9 to 11 days, home 8 or fewer | 359 | -0.53 +-0.68 | -0.92 +-0.69 |
| Both on a short week (Thursday) | 293 | -0.46 +-0.75 | -0.48 +-0.78 |
| Per day of rest advantage (capped at 7) | 6,416 | +0.10 +-0.07 | +0.23 +-0.07 |
| Division game | 2,399 | -0.38 +-0.26 | -0.60 +-0.27 |
| Non-division game | 4,293 | +0.27 +-0.20 | +0.27 +-0.21 |
| Dome or closed roof | 1,712 | -0.23 +-0.32 | -0.21 +-0.32 |
| Outdoors or open roof | 4,980 | +0.13 +-0.19 | +0.01 +-0.19 |
| Week 1 | 399 | -0.58 +-0.66 | -0.80 +-0.67 |
| Playoffs, not neutral | 251 | +0.35 +-0.81 | +1.40 +-0.82 |
| Monday | 444 | -0.38 +-0.65 | -0.54 +-0.67 |

Nothing in the "against closing line" column exceeds 1.5 standard errors. Rest is real against the model (t = 3.3 per day; away teams off a bye beat the model by 1.9) and the market already has it. Adding a fitted rest term improved the model's MAE from 10.083 to 10.071; adding a division term on top moved it to 10.066, not worth a parameter.

Home field by era (non-neutral games):

| Seasons | n | Mean home margin | Home win rate | Mean closing spread |
|---|---|---|---|---|
| 1999 to 2005 | 1,836 | +2.98 +-0.34 | 58.2% | +2.51 |
| 2006 to 2012 | 1,854 | +2.41 +-0.35 | 56.6% | +2.63 |
| 2013 to 2018 | 1,574 | +2.57 +-0.36 | 57.9% | +2.40 |
| 2019 to 2026 | 2,102 | +1.61 +-0.31 | 53.5% | +1.68 |
| 2020 alone (empty stadiums) | 265 | +0.17 +-0.87 | 50.2% | +1.17 |

Linear trend -0.049 +-0.021 points per season. Single seasons are too noisy to estimate alone (standard error about 0.9; 2019 was +0.09, 2023 +2.95). The market's own home field, read from the mean closing spread, was 1.5 to 1.6 in 2025 and 2026. The fitted slow-moving home-field term in the prototype stands at 1.79.

Totals, residual against the closing total, 2002 to 2026:

| Situation | n | Against closing total | Against model total |
|---|---|---|---|
| Dome or closed roof | 1,712 | +1.33 +-0.32 | +1.64 +-0.33 |
| Outdoors or open | 4,980 | +0.52 +-0.19 | -0.23 +-0.19 |
| Wind 0 to 4 mph | 988 | +1.40 +-0.45 | +1.03 +-0.45 |
| Wind 5 to 9 | 1,998 | +1.00 +-0.29 | +0.35 +-0.30 |
| Wind 10 to 14 | 1,068 | +0.06 +-0.40 | -0.80 +-0.41 |
| Wind 15 to 19 | 430 | -1.78 +-0.65 | -3.21 +-0.67 |
| Wind 20+ | 151 | -0.95 +-1.10 | -3.47 +-1.16 |
| Wind 15+ | 583 | -1.59 +-0.56 | -3.30 +-0.58 |
| Temperature 24F or lower | 127 | +0.81 +-1.26 | -1.92 +-1.28 |
| Temperature 25F to 32F | 220 | +1.22 +-0.92 | -0.50 +-0.94 |
| Division game | 2,399 | +0.14 +-0.27 | -0.61 +-0.28 |
| Thursday | 330 | +0.36 +-0.74 | +0.11 +-0.75 |

- Wind: -0.27 +-0.06 points per mph above 10 against the closing total, -0.38 +-0.06 against the model. Unders with 15+ mph: 327-248-8 (56.9%, z = 3.3, +8.5% at -110) over 2002 to 2026; 200-150 (57.1%) in 2002 to 2014 and 127-98 (56.4%) in 2015 to 2026. The 10 to 14 mph band is not stable (unders 50.3% before 2015, 59.2% after).
- Temperature: no consistent effect once wind is in (cold games went 3.9 over in 2002 to 2014 and 2.9 under in 2015 to 2026). Drop.
- Roof: indoor games beat the closing total by 1.3 points on average, yet overs won only 51.8% (877-815-20), short of break-even. Useful inside the model's own total (+1.44 fitted), not a bet.
- The mean of (total minus closing total) is +0.44 since 2015 while the median is -0.5 and overs won 49.1%: the error is right-skewed (skew 0.32). Averages overstate overs.

### 4.6 Quarterback changes (s7)

Two definitions, because the obvious one is biased.

Ex-post primary starter (most starts for the team that season). When someone else starts and the opponent has its primary (2002 to 2026, n=1,743 team-games): -3.97 +-0.31 against the model and -2.39 +-0.31 against the closing line. The second number is not a market inefficiency. The label uses the future: quarterbacks who play badly lose the job and get labelled "not primary" because of those same games.

Walk-forward usual starter (most starts in the team's previous 10 games, known before kickoff). 22% of team-games are started by someone else.

| Case, 2002 to 2026 | n | Against model | Against closing line |
|---|---|---|---|
| Not the usual starter, opponent has its usual | 2,248 | -1.78 +-0.28 | -0.31 +-0.27 |
| First game of the change | 873 | -3.16 +-0.46 | -0.99 +-0.45 |
| Second or third straight start | 926 | -1.37 +-0.43 | -0.10 +-0.42 |
| Fourth or later straight start | 449 | +0.07 +-0.62 | +0.55 +-0.60 |
| Usual starter returns | 297 | -0.27 +-0.82 | -0.44 +-0.80 |
| New starter in week 1 | 246 | +0.16 +-0.87 | +0.46 +-0.86 |

Since 2015 the same rows read -2.12 +-0.39 against the model and -0.26 +-0.38 against the line (n=1,090). Teams starting a non-usual quarterback covered 50.3% (1,102-1,090). Since 2015 the market has rated such a team 1.86 +-0.10 points lower than the results-only model does, 2.61 lower in the first game. The first-game residual against the line (-0.99, t = -2.2 over 24 seasons; -0.86 +-0.61 since 2015) is the only hint of under-reaction and is too weak to act on.

Quarterback-aware rating: team rating plus a per-quarterback rating in points, both updated on the same error, a new quarterback entering at a fitted replacement level. Fitted on the current file: team gain 0.05, quarterback gain 0.03, 40% of team rating and 10% of quarterback rating regressed each season, new quarterback at -2.0. Result: accuracy 64.1% to 65.7%, MAE 10.13 to 10.08, mean distance from the closing spread 2.32 to 2.11 points. Its weight beside the line is still 0.05 +-0.09.

### 4.7 Totals model (s2, s6, s8)

| Predictor, 2015 to 2026, n=3,221 | MAE | RMSE |
|---|---|---|
| Last season's league average | 11.06 | 13.98 |
| Team total-tendency rating | 10.79 | 13.63 |
| Offence and defence ratings | 10.79 | 13.63 |
| Rating + roof | 10.78 | 13.60 |
| Rating + roof + wind over 10 mph | 10.77 | 13.57 |
| Ratings fitted to past closing totals | 10.69 | 13.57 |
| Closing total | 10.45 | 13.23 |

On the 2,039 outdoor games with wind recorded, the wind term moved the model's MAE from 10.755 to 10.730 (closing total: 10.368). Weather helps the model a little and leaves it well behind the market. Fitted coefficients on the current file: indoor +1.44 points, -0.39 points per mph of wind above 10.

### 4.8 Spread of outcomes around the closing numbers (s3, s10)

| Seasons | n | SD of margin around closing spread | MAE | SD of total around closing total | MAE |
|---|---|---|---|---|---|
| 1999 to 2014 | 4,248 | 13.54 | 10.60 | 13.55 | 10.75 |
| 2015 to 2026 | 3,221 | 12.67 | 9.78 | 13.22 | 10.45 |
| 2021 to 2026 | 1,617 | 12.56 | 9.71 | 13.10 | 10.34 |
| 1999 to 2026 | 7,469 | 13.17 | 10.25 | 13.41 | 10.62 |

- The margin spread has narrowed, so fit it on recent seasons: over 2015 to 2026 a 10 season window gave lower log-loss on alternate spreads than all history (0.58151 against 0.58174); 3 to 6 seasons were marginally better again and noisier.
- One number is enough: the squared margin error does not depend on the size of the spread (slope -0.02 +-0.85) or on the total (0.00 +-0.61), and the squared total error does not depend on the total (0.77 +-0.69).
- Margin error and total error are uncorrelated (0.02). Favourite covering and the over are independent in practice: the over won 49.7% when the favourite covered and 49.5% when the underdog did (n=7,133).
- Team points around the market-implied team total ((total +- spread) / 2): SD 9.16, MAE 7.27 since 2015 (n=6,442 team-games); the two teams' errors correlate at +0.04.
- Shape: margin error has excess kurtosis 0.36; total error has skew 0.32. For alternate totals a normal curve and the empirical error distribution score the same log-loss (0.6218 against 0.6220, n=25,410), the normal overstating overs by about 1 point of probability near the line.
- Model errors are wider: 12.94 for the margin model and 13.57 for the total model since 2015.

## 5. Recommended production design

One module, numpy and pandas only. `docs/research/nfl_prototype.py` is a working version of everything in this section (no extra dependency is justified).

### Inputs
- `data/nfl/games.csv`, committed as the baseline. At start and then on a timer, request the nflverse URL with `If-None-Match`; on `200` keep the 34 columns and replace the file, on `304` or any error keep what is there. Upstream changes several times an hour, so a 30 to 60 minute timer is plenty.
- Live: ESPN scoreboard for the slate, status, venue (`indoor`, `neutralSite`), logos and colours, joined on the `espn` id. Sportsbook prices from the existing Odds API scanner, matched by full team name.
- Starting quarterback: the file's projected starter, cross-checked against the ESPN depth chart (first quarterback not Out, Injured Reserve or Doubtful, names compared after stripping Jr, Sr, II, III). When they differ, show a quarterback alert and price the ESPN name. Fetch depth charts and injuries only for the teams on screen: use `summary?event=` or the team depth chart, never the 8.8 MB league injuries call.

### Fitted at build time, nothing stored
Measured on this machine: load 0.02 s, full fit 3.0 s (91 rating passes at 4 ms each), peak traced memory 44 MB. Run it in the build step or in a background thread at start, and again only when the number of played games changes. A change in lines alone needs no refit.

| Quantity | How it is fitted | Value on the 2026-12-10 file |
|---|---|---|
| Team rating gain, season regression, margin cap | coordinate descent on squared error, played games since 2002 | 0.05, 40%, 28 |
| Quarterback gain, season regression, new-starter level | same search | 0.03, 10%, -2.0 points |
| Home field | running estimate inside the rating, its gain from the same search | gain 0.0005, now 1.79 points |
| Rest | least squares on the rating's errors | 0.218 points per day of rest advantage, capped at 7 days |
| Total rating gain, regression, league-level gain | coordinate descent | 0.04, 40%, 0.002 |
| Roof and wind for the model total | least squares on the total rating's errors | indoor +1.44; -0.39 per mph above 10 |
| Spread of error | root mean square over the last 10 seasons | margin 12.73 around the market, 13.04 around the model; total 13.32 and 13.65 |
| Key-number weights | observed over expected, last 10 seasons, margins 0 to 21 and one pooled weight above | 3: 2.75, 7: 1.66, 6: 1.29, 10: 1.11, 14: 1.47 |

The values in the right column are outputs to display with their sample, not constants to paste. Structural choices that are assumptions and should be labelled so in code comments: ratings warm up on 1999 to 2001; the fit uses 2002 on; a 10 season window for spread of error and key weights; rest capped at 7 days; the wind term starts at 10 mph; margins of 22+ share one weight; one rating per franchise across relocations.

### Probabilities
1. Fair margin. With a market: the consensus spread, with the vig-free two-way price at that spread as the target probability. Model weight beside it is zero by measurement (0.03 +-0.09). Without a market (early look-ahead): the model margin.
2. Margin distribution: the key-number distribution of section 4.3, centred by `match_location` on the market, or on the model margin with the wider model spread of error.
3. Spread cover at any line a book offers: sum the distribution above the line; the mass on the line is the push. Expected value of a book's price uses win, push and loss.
4. Moneyline: chance the margin is above zero, ties excluded.
5. Total: normal around the consensus total with the fitted spread of error; rounded-normal push on whole numbers. Team totals: (total +- spread) / 2 with the measured SD of 9.2.
6. Teaser leg: chance the side covers the line moved by 6 (or 6.5, 7), from the same distribution.

### What ships, what is labelled, what is dropped

| Item | Decision | Evidence |
|---|---|---|
| Quarterback rating in the model | Ship | -1.8 +-0.3 against the model when the usual starter is out; accuracy +1.6 points |
| Rest in the model | Ship | +0.23 +-0.07 per day against the model |
| Moving home field | Ship | 2.98 to 1.61 across eras |
| Roof and wind in the model's own total | Ship | +1.64 +-0.33 indoors, -0.38 +-0.06 per mph against the model |
| Key-number distribution | Ship | every test in 4.3 |
| Wind flag on totals | Label as measured context, with the sample and "measured with game-time wind" | unders 56.9% of 575 at 15+ mph; needs a forecast feed |
| Teaser evaluator | Ship with the bucket record and break-evens | 74.7% +-1.1 against 68.6% +-0.4 |
| Model against market on spreads or totals as a "value" signal | Drop | 49.2% and 49.0% |
| Division, Thursday, bye, dome, week 1, playoff, temperature adjustments | Drop | all inside 1.5 standard errors against the line; a division term improves the model's MAE by only 0.005 |
| EPA blend | Drop | no gain |
| Fading new quarterbacks | Drop | -0.99 +-0.45, weaker since 2015 |

### Markets and tools
- Game card: model margin and total beside the market numbers, win probability from both, quarterback named with an alert on a change, rest days, roof, forecast wind when available.
- Scanner: for every book price on spread, moneyline, total and alternate lines, expected value against the consensus-anchored distribution. In the NFL this is where a half point matters: the same -110 is worth about 8 points of return more at -2.5 than at -3.
- Key-number table: push chance and fair price of each half point, regenerated from the file (`key_number_table()`).
- Teaser evaluator: leg probabilities from the distribution, combined price against the offered odds (legs in different games multiplied, labelled as an independence assumption), break-even per leg, and the historical record of the bucket each leg falls in with its sample size.
- Player props from ESPN game logs (passing yards, rushing yards, receptions, receiving yards): the endpoint and fields are verified; no NFL prop model was evaluated here.
- Not supported by this data: first half, quarters, live betting.

## 6. Honest numbers the product can state

All 2015 to 2026, walk-forward, 3,221 games.
- "The model picked the winner in 65.5% of games. The closing line picked 66.2%."
- "Average miss on the margin: model 10.1 points, closing line 9.8."
- "When the model and the closing spread disagreed, the model's side covered 49.2% (1,545-1,594-82). Break-even at -110 is 52.4%."
- "Model totals missed by 10.8 points on average, closing totals by 10.4."
- "Teaser legs crossing 3 and 7 won 74.7% of 1,447 since 1999. A two-leg teaser at -120 needs 73.9% per leg, at -130 it needs 75.2%."
- "Outdoor games with 15+ mph wind went under the closing total in 327 of 575 decided games since 2002."

## 7. Risks and what was not verified

- No opening or mid-week lines in the file. Everything is against the close, so closing line value and whether a model has value earlier in the week could not be measured.
- The file's odds source is undocumented and changed in 2023 (overround 2.45% to 4.7%). The "closing" line is whatever the file last held.
- Wind and temperature are observations, missing for 46% of outdoor games in 2022, 21% in 2023 and 67% so far in 2026. Forecast accuracy against these values is unmeasured, and no stadium coordinate source was validated beyond one geocoding call.
- Around 45 situational comparisons were run per era. One result at z = 3.3 (wind) survives that many looks; results at t = 2 do not.
- How the nflverse file projects starters for upcoming games is unknown; agreement with ESPN was checked on one day.
- ESPN endpoints are unofficial and can change. Date ranges already fail on the scoreboard.
- Teaser rules differ by book (push handling, prices from -110 to -140, some books restrict them). Leg independence across games is assumed.
- The margin distribution slightly under-predicts pushes at 7 and 10 when the spread sits exactly there.
- The model knows scores, quarterbacks, rest and roof only. Other injuries, weather beyond wind, and motivation in the last weeks are not in it; the gap to the line is widest in weeks 15 to 18.
- The 2026 season is partial and regular-season rules or scheduling changes after 2026 are outside the data.
- The licence of the nflverse file was not checked.

## 8. Reproduce

```
python docs/research/nfl-study/build_baseline.py          # refresh data/nfl/games.csv from nflverse
cd docs/research/nfl-study
for s in s1_models s2_models s3_market s4_keys s5_cover s6_situ s7_qb s8_adj s10_extra; do python $s.py; done
NFL_TEAMSTATS=/path/to/stats_team_week_csvs python s9_epa.py   # optional, needs the nflverse team-week files saved as tw_YYYY.csv
python docs/research/nfl_prototype.py --eval               # fitted model, key-number table, teaser legs, next games, walk-forward check
```

| Script | Covers |
|---|---|
| `s1_models.py`, `s2_models.py` | candidate ratings, walk-forward selection, accuracy tables |
| `s3_market.py` | regression beside the line, ATS and totals records, spreads of error |
| `s4_keys.py`, `s5_cover.py` | margin distribution, pushes, key-number weights, cover methods, teasers |
| `s6_situ.py`, `s8_adj.py` | rest, division, roof, wind, temperature, adjustments inside the model |
| `s7_qb.py` | quarterback changes and the quarterback-aware rating |
| `s9_epa.py` | play-efficiency blend |
| `s10_extra.py` | home field by season, moneyline returns, juice, team totals, fitting windows, alternate totals |

Run time for all of them is about one minute. Intermediate files go to a temp folder (`NFL_WORK`).
