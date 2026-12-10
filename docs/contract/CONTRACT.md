# Plus100 multi-sport contract

This is the single source of truth for the December 2026 upgrade. Every builder
(backend sport modules, the app wiring, web, mobile) codes against this file and
the samples in `docs/contract/samples/`. If something here is wrong or missing,
say so in your report; do not silently diverge.

Research that backs the decisions lives in `docs/research/` (pro-strategy.md,
market-engine.md, nfl.md, cfb.md, tennis.md, soccer-market-study.md,
nba-market-study.md, design-spec.md). Read the ones that concern your slice.

## 0. Standing rules (the owner's, non-negotiable)

1. Simple is best. The smallest design that fully does the job. Delete code that
   stops being used. No speculative abstractions.
2. Every number a user sees is computed from real data or is a documented
   measurement. Anything assumed is labelled as an assumption in the payload
   (`basis: "assumed"`) and in the copy. No mock, sample or placeholder data in
   product code. Test fixtures live only in test or research files.
3. Parameters are fitted at build time from the stored data, not pasted in.
   A constant that cannot be fitted is named, commented as an assumption, and
   surfaced in `caveats`.
4. Honest wording. No promise of profit, no "lock", no "guaranteed". Most games
   are a pass, and the product says so.
5. No em dashes and no emojis in any string a user can see. Icons are SVG
   (web) or Feather/Ionicons/react-native-svg (mobile).
6. Production dependencies stay: fastapi, uvicorn, pandas, numpy, requests.
   No scipy. The host has 512 MB of RAM and cold starts: sport models build
   lazily on first use, in about two seconds or less each, from small committed
   files (csv module or numpy; avoid loading pandas frames you do not need).
7. Changes to existing payloads are ADDITIVE. Old clients keep working: never
   rename or remove a field that today's web or app reads (see samples).
8. The GitHub repo is public. No keys, tokens or passwords in any file.
   The Odds API key is read from the environment or `data/oddsapi_key.txt`
   (git-ignored). Only free endpoints may be called during development and
   tests; anything returning odds costs credits (500 per month in total).
9. Network calls on a request path have timeouts, are cached, and never block
   a prediction for more than a few seconds. A failed fetch is reported as
   unavailable, never papered over with stale or invented values.

## 1. Sports and leagues

A sport is what the user picks; a league is what a route serves.

| sport id | label | kind | entity | leagues (route ids) | sources |
|---|---|---|---|---|---|
| `soccer` | Soccer | `soccer` | team | `soccer` | football-data.co.uk, ESPN, understat, FPL |
| `basketball` | Basketball | `margin` | team | `nba` (NBA) | ESPN |
| `football` | Football | `margin` | team | `nfl` (NFL), `cfb` (College) | nflverse games file, ESPN |
| `tennis` | Tennis | `tennis` | player | `tennis` (ATP and WTA) | see docs/research/tennis.md |

NFL and college football are ONE sport, "Football", with a league switch
inside it (NFL | College). They share one theme, one renderer and one page.
The sport that used to be called "football" is `soccer`, labelled Soccer
everywhere a user can see it.

Clients store the chosen sport under a NEW key so old values cannot collide:
web `plus100.sport.v2`, values `soccer | basketball | football | tennis`, plus
`plus100.league.football` (`nfl | cfb`). Old `plus100.sport` values migrate
once: `football` -> `soccer`, `basketball` -> `basketball`.

`kind` tells a client which renderer to use. All `margin` leagues share ONE
payload shape and ONE renderer on each client; a new margin league must need
no new client code beyond the registry entry it gets from `/api/sports`.

## 2. Endpoints

Existing soccer endpoints keep their paths and shapes (additive fields only):
`/api/teams`, `/api/predict`, `/api/lineup`, `/api/h2h`, `/api/teamstate`,
`/api/logo`, `/api/fixtures/upcoming`, `/api/parlay/suggest`, `/api/bestbets`,
`/api/fpl/*`, `/api/meta`, `/healthz`, `/api/admin/*`.

Generic league endpoints (`{sport}` in the paths below is a LEAGUE route id: `nba`, `nfl`, `cfb`, `tennis`, and `soccer` where noted; unknown id -> 404):

| Method and path | Purpose | Notes |
|---|---|---|
| `GET /api/sports` | the registry: `{sports: [{id, label, kind, entity, leagues: [{id, label, tools}]}]}` | static |
| `GET /api/{sport}/meta` | data window, fitted parameters, evaluation | margin and tennis; soccer aliases `/api/meta` |
| `GET /api/{sport}/teams` | every team | margin sports |
| `GET /api/tennis/players?q=&tour=` | player search | at most 12 results |
| `GET /api/{sport}/fixtures?days=` | upcoming schedule | soccer aliases `/api/fixtures/upcoming` |
| `GET /api/{sport}/predict` | the prediction | margin: `home, away, neutral, date`; tennis: `p1, p2, surface, best_of, tour, date` |
| `GET /api/{sport}/edges` | the Edge board scan for that sport | costs odds credits; cached server-side; `bestbets` stays as an alias |
| `GET /api/{sport}/report` | the report card | all five sports |
| `GET /api/{sport}/props` and `/props/market` | player props | `nba` today |

Errors: 400 for bad input (same team twice), 404 for an unknown team or sport,
503 with `{"detail": "..."}` while a model is still building. Odds problems are
never HTTP errors: they come back inside the body as `error` / `errors`.

## 3. Shared payload pieces

### 3.1 Team card
`{id, name, abbr, logo, color, alt, elo}` plus optional `conference`, `record`
("9-4"), `rank` (college poll rank). `elo` is the sport's rating on the usual
Elo scale; `color`/`alt` are hex strings from the data source or null.

### 3.2 `explain` (the maths walkthrough, written by the server)
`[{ "title": "Rating gap", "text": "..." }, ...]` Four to six steps in plain
words with THIS game's real numbers. Clients render it as "Step n · title" and
never hard-code maths copy or constants.

### 3.3 `analysis` (the read: quantitative and qualitative, same shape for every sport)
```json
{
  "verdict": {"action": "pass", "pick": null, "grade": null,
              "headline": "No edge visible", "why": "Our number and the books' are within a point."},
  "factors": [
    {"key": "rest", "label": "Rest", "detail": "Boston play the second night of a back-to-back",
     "favours": "away", "size": "medium", "basis": "fitted", "value": -1.6, "unit": "pts"}
  ],
  "risks": ["Ratings carry over from last season for a side with a new quarterback."],
  "confidence": {"level": "medium", "reasons": ["4 games this season", "injury report fetched"]},
  "market_view": {"available": true, "ours": "BOS -13.3", "books": "BOS -12.5",
                  "gap": 0.8, "gap_unit": "pts", "stance": "agree"}
}
```
- `verdict.action`: `pass`, `lean` or `play`. On a predict page there is no
  price, so only `pass` or `lean` can appear. `play` is reserved for Edge board
  rows where a real price is attached. Pass is the normal state.
- `verdict.grade`: `A`, `B`, `C` or null. A means model and market-derived fair
  price agree on the side and the edge clears the bar; see section 5.
- `factors[].favours`: `home`, `away`, `over`, `under`, `p1`, `p2` or `neutral`.
- `factors[].size`: `big`, `medium`, `small`. `basis`: `fitted` (estimated from
  stored data at build), `measured` (a direct statistic), `market` (from a
  sportsbook line), `reported` (injury report, weather feed), `assumed`.
- Qualitative inputs (injuries, weather, rest, schedule spot, form versus
  underlying numbers, surface, fatigue) enter as factors with their basis.
  Narrative angles with no measured support (revenge, lookahead, trends) are
  not factors.

Use `backend/analysis.py` (section 6.3) to build this object so every sport
phrases verdicts and grades the same way.

### 3.4 `market` on a prediction
`{"line": 12.5, "total": 222.5, "text": "BOS -12.5", "provider": "ESPN consensus line"}`
or null. `line` is the home margin the books imply (positive = home favoured).
Free sources only on a predict path.

### 3.5 Report card (`/api/{sport}/report`)
```json
{
  "sport": "nfl", "window": "2025 season, walk-forward", "n": 285,
  "headline": [{"label": "Winners picked", "value": "64.2%"}, {"label": "Spread error", "value": "10.4 pts"}],
  "calibration": [{"bucket": "50-55%", "n": 61, "predicted": 0.524, "actual": 0.508}],
  "vs_market": {"available": true, "note": "...", "rows": [{"label": "Closing line spread error", "value": "9.9 pts"}]},
  "method": "Parameters fitted on the seasons before the evaluated one.",
  "notes": ["..."]
}
```
Everything in it is measured at build time. `vs_market.available` is false with
a plain note where no historical lines exist.

## 4. Margin sports (`nba`, `nfl`, `cfb`)

### 4.1 Module interface (each of `backend/nba.py`, `backend/nfl.py`, `backend/cfb.py`)
```python
def teams() -> list[dict]                      # team cards
def upcoming(days: int = 7) -> list[dict]      # fixture rows
def predict(home: str, away: str, neutral: bool = False, date=None) -> dict   # KeyError on unknown team
def meta() -> dict
def report() -> dict
def grade_odds(key: str) -> dict               # the Edge board scan, built on backend/edge.py
def refresh() -> bool                          # append new results; True if anything changed (rebuilds the model)
def model(force: bool = False) -> dict         # lazy, cached, thread-safe build
```
`nba.py` keeps its existing extra functions (`player_props`, `grade_props`,
`refresh_games` as an alias of `refresh`, `h2h`).

### 4.2 Fixture row
`{home, away, home_team, away_team, kickoff, date, live, neutral, book_line,
book_total, league}` as in `samples/nba_fixtures.json`, plus optional `week`,
`venue`, `round` (bowl or playoff name).

### 4.3 Prediction payload
Everything in `samples/nba_predict.json` stays for all margin sports (`sport`,
`market`, `home`, `away`, `neutral_venue`, `date`, `win_prob`, `projected`,
`spreads`, `totals`, `half_time`, `margin_note`, `inputs`, `elo_history`,
`caveats`, `h2h`). `sport` is the sport id (`nba`, `nfl`, `cfb`).
`nba` also keeps its legacy `margins` dict. Added for ALL margin sports:

| Field | Shape | Meaning |
|---|---|---|
| `league` | string | "NBA", "NFL", "College Football" |
| `home.abbr`, `home.logo`, `home.color`, `home.alt`, `home.record` | as the team card | so a client needs no second lookup |
| `margin_bands` | `[{key, label, side, prob}]` | winning-margin bands chosen for the sport (NBA 1-5, 6-10, 11+; football by key numbers), home bands first; probabilities sum to 1 with `push` folded in |
| `adjustments` | `[{key, label, value, unit, basis, applies_to}]` | the situational cells: home edge, rest, injuries, quarterback, weather. `applies_to` is `margin` or `total` |
| `explain` | section 3.2 | |
| `analysis` | section 3.3 | |
| `spreads[].push`, `totals[].push` | number | probability of a push on whole-number lines (0 when the line has a half point) |
| `key_numbers` | `[{margin, prob}]` | football only: probability the game lands exactly on each key margin, either side |
| `teaser` | object | NFL only: see docs/research/nfl.md; absent when it does not apply |
| `venue`, `weather` | objects | football only, when the source provides them |
| `home.starter`, `away.starter` | `{name, pos, status, is_backup}` | football only: the expected starting quarterback when a free source names him |

`half_time` may be null for a sport where it is not modelled.
`inputs` keeps the numeric inputs; every number a client shows in a sentence
comes from `explain`, `adjustments` or `inputs`.

## 5. The market engine (`backend/edge.py`) and Edge board rows

One engine prices every market for every sport. See
docs/research/market-engine.md for the evidence behind the method.

Row shape (legacy fields first, kept exactly):
`outcome, match, p_market, p_model, p_blend, edge_pct, odds, book,
quarter_kelly_pct, value, books` plus
`sport, market, line, selection, commence, fair_odds, hold_pct, n_books,
price_vs_fair_pct, model_edge_pct, grade, stake_pct, ev_per_100, reasons, flags`.

Response shape of `/api/{sport}/edges` (legacy keys kept):
`{bets: [...], fixtures, n_books, remaining_credits, errors, error?,
all_evaluated, method, generated_at, cached, cache_age_s, sport}`.
Soccer also keeps `selected` for a targeted grade.

Grades: `A` the price beats the market-derived fair price by the bar AND the
model agrees on the side; `B` the market-only edge clears the bar and the model
is neutral or unavailable; `C` only the model sees it. `value` stays true for
rows that clear the bar. Rows are sorted value first, then by edge.

## 6. Shared Python modules

### 6.1 `backend/sports.py` and `backend/stats.py` (written, tested: read them)
`sports.py` is the registry: `SPORTS`, `module(sport_id)` (the lazily imported
module, KeyError for an unknown id or for soccer) and `listing()` for
`/api/sports`.

`stats.py` is the maths every sport shares. Margins and totals are integers,
so they are discrete distributions; every cover, push, band and total
probability a sport shows must be a sum over one of them so the numbers can
never contradict each other:
- `margin_pmf(mu, sigma, key_weights=None, allow_zero=False)`: the normal curve
  integrated over each integer margin, reweighted by fitted key-number
  multipliers; a level score is resolved as an overtime coin flip.
- `fit_key_weights(margins, mus, sigma)`: the multipliers, measured from
  history as observed over expected landings on each margin size.
- `total_pmf(mu, sigma)`, `win_probability(pmf)`, `cover(pmf, line)`,
  `over_under(pmf, line)`, `bands(pmf, edges, home, away)`,
  `half_lines(center, step, each_side)`.
- Evaluation: `brier`, `log_loss`, `wilson` (95% interval), `calibration`
  (reliability table with intervals), `ols_two` (the weight a model deserves
  beside the market line), `season_label`.
Add to `stats.py` only maths that two or more sports need.

### 6.2 `backend/edge.py`
De-vig, sharpness-weighted consensus, hold, guards, edge, staking, grading, the
shared server-side scan cache and the Odds API client with one error map.

### 6.3 `backend/analysis.py` (written, tested: read it)
`factor(key, label, detail, favours, size, basis, value, unit)`,
`sized(value, medium, big)`, `market_view(market, ours, books, gap, unit, noise, pick)`
and `build(call, factors, risks, good, bad, views, record)`. `build` decides
pass or lean and writes the headline, so the tone and the bar are the same in
every sport. `noise` is the gap the sport's own history says is
indistinguishable from agreement (measured at build time, in points or
percentage points); `record` is a measured sentence on how gaps of that size
have fared against the closing line. The object also carries `market_views`
(one per market compared) beside the primary `market_view`.

## 7. Tennis

Players are the entity. `tour` is `atp` or `wta`. Surfaces: `hard`, `clay`,
`grass` (plus `indoor: true/false` when known). `best_of` is 3 or 5.

- `GET /api/tennis/players?q=sin&tour=atp` ->
  `[{id, name, tour, country, rank, elo, elo_hard, elo_clay, elo_grass, matches, last_played, active}]`
- `GET /api/tennis/fixtures?days=7` ->
  `{fixtures: [{tour, tournament, level, surface, indoor, round, best_of, kickoff, date, live, p1: {player card}, p2: {...}, book: {p1, p2}|null}], note, next_event: {name, start}|null}`
- `GET /api/tennis/predict?p1=&p2=&surface=hard&best_of=3&tour=atp&date=` ->
```json
{
  "sport": "tennis", "tour": "atp", "surface": "hard", "indoor": null, "best_of": 3,
  "tournament": null, "round": null, "date": "2026-12-12",
  "p1": {"id": "...", "name": "...", "country": "ITA", "rank": 1, "elo": 2190, "elo_surface": 2150,
         "matches": 412, "matches_surface": 251, "last_played": "2026-11-15", "form": [{"date": "...", "opp": "...", "won": true, "score": "6-4 6-3", "surface": "hard"}]},
  "p2": {"...": "..."},
  "win_prob": {"p1": 0.71, "p2": 0.29, "fair_odds": {"p1": 1.41, "p2": 3.45}},
  "sets": [{"score": "2-0", "winner": "p1", "prob": 0.44}, {"score": "2-1", "winner": "p1", "prob": 0.27}, {"score": "1-2", "winner": "p2", "prob": 0.16}, {"score": "0-2", "winner": "p2", "prob": 0.13}],
  "first_set": {"p1": 0.66, "p2": 0.34},
  "games": {"expected_total": 21.8, "totals": [{"line": 21.5, "over": 0.52, "under": 0.48}],
            "handicaps": [{"line": -3.5, "p1_cover": 0.55, "p2_cover": 0.45}], "tiebreak_any": 0.31},
  "inputs": {"...": "..."}, "explain": [], "analysis": {}, "market": null,
  "h2h": [], "elo_history": {"p1": [], "p2": []}, "caveats": []
}
```
Module interface (`backend/tennis.py`): `players(q, tour)`, `upcoming(days)`,
`predict(p1, p2, surface, best_of, tour, date)`, `meta()`, `report()`,
`grade_odds(key)`, `refresh()`, `model(force)`.

## 8. Soccer additions (additive)

`/api/predict` gains `explain` (section 3.2), `analysis` (section 3.3, with
`favours` in `home/away/over/under/neutral`), `league` and a `market` object
when the fixture's prices are known. `/api/meta` keeps its fields and
`/api/soccer/meta` and `/api/soccer/report` are added. The sport is labelled
Soccer in every user-visible string.

## 9. Clients

### 9.1 Storage
Web `localStorage`: `plus100.sport.v2` (`soccer` | `basketball` | `football` |
`tennis`; an older `plus100.sport` value of `football` meant soccer),
`plus100.league.<sport>` for a sport with more than one league, `plus100.theme`
(`auto` | `light` | `dark`, for every sport), `plus100.settings.v1`
(`{bankroll, kelly, oddsFormat}`), `plus100.journal.v1`.
Mobile `AsyncStorage`: `plus100.settings.v1` (`v: 2` marks the four-sport
values; adds `footballLeague` and `kelly`; `appearance` is global),
`plus100.journal.v1`.

### 9.2 Bet journal entry (stored on the device, never on the server)
```json
{"id": "j_1733790000_ab12", "ts": 1733790000, "sport": "nfl", "event": "KC @ CIN", "commence": "2026-12-13T18:00Z",
 "market": "spread", "selection": "KC -2.5", "line": -2.5, "odds": 1.95, "book": "DraftKings",
 "stake": 25, "fair_prob": 0.531, "model_prob": 0.548, "edge_pct": 3.5, "grade": "A",
 "status": "open", "closing_odds": null, "clv_pct": null, "settled_ts": null, "note": ""}
```
`status`: `open`, `won`, `lost`, `push`, `void`. Journal statistics (bets, win
rate, units, ROI, average CLV, by sport and market) are computed on the device.
CLV in percent is `(odds / closing_odds - 1) * 100`.

### 9.3 Design
One palette per sport, each in a day and a night version: the token block at
the top of `frontend/style.css` and `THEMES` in `mobile/App.js` (both derived
from `docs/research/design_tokens.py`, where contrast is checked). Soccer keeps
its matchday layout; every other sport uses the scoreboard layout. The brand
mark is fixed: a plus inside a ring with one segment per sport.

### 9.4 Fields added while building
Margin-league and tennis predictions also carry `basis` (`market` when priced
from a sportsbook line, `model` when not), and margin leagues `model_view`
(`{margin, total, home_win, spread}`: the model's own numbers) and
`inputs.model_weight` (the weight the model earned beside the line). Team cards
may carry `rating_text` (a rating that is not on the Elo scale, for example
"+2.1 pts"); show it in place of `elo` when present.

## 10. Verification
`docs/contract/verify_contract.py <base-url>` exercises every endpoint of every
sport against this contract (shapes, invariants such as probabilities summing
to one, no credits spent). A slice is not done until it passes for that slice.
