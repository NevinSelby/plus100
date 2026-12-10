# Plus100

Fair prices for soccer, basketball (NBA), football (NFL and college) and tennis,
set beside the sportsbooks' prices. One FastAPI process serves the API and the
website; the phone app in `mobile/` talks to the same API.

## What it does

- **Player props**: NBA (points, rebounds, assists, threes) and NFL (passing, rushing and receiving yards, receptions), priced at the
  sportsbook's own line when one is listed. Soccer shows scorer and assist chances; tennis its set and game markets.
- **Predict**: any match or game priced from real results. When a sportsbook
  line exists the page prices from it and shows our model as a second opinion;
  when none exists the model is the price. Every page carries the read (what
  moves the number, how far to trust it) and a worked explanation written with
  that game's own numbers.
- **Edge board**: every posted price against the fair price worked out from all
  the books (margin removed, sharp book weighted most). A bet is listed only
  when the best available price beats it by enough to matter. Stakes are a
  share of Kelly, capped per bet and per day.
- **Journal**: your logged bets and their closing line value, kept on the device.
- **Report card**: each league's model replayed on games it had not seen, beside
  the closing line.

The research behind those choices is in `docs/research/` (start with
`pro-strategy.md` and `market-engine.md`). The short version: in every sport
measured, the closing line beat the model, so value is only ever called from
price against fair price.

## Layout

| Path | What lives there |
|---|---|
| `backend/sports.py` | the registry: sports, their leagues and the module behind each |
| `backend/app.py` | routes; soccer's own, then one generic set for every other league |
| `backend/edge.py` | the market engine: de-vig, fair price, value rule, stakes, shared scans |
| `backend/stats.py`, `margin.py`, `analysis.py` | shared distributions, margin-league tables, the read |
| `backend/nba.py`, `nfl.py`, `cfb.py`, `tennis.py` | one module per league |
| `backend/fit.py` | the offline fit: slow searches and walk-forward replays, stored as `data/<league>/fit.json` so the server only replays ratings |
| `backend/model.py`, `data_store.py`, `bestbets.py`, `pl_feed.py`, `xg.py` | soccer |
| `frontend/` | the website (plain HTML, CSS and JavaScript) |
| `mobile/App.js` | the Expo app |
| `docs/contract/` | the API contract and `verify_contract.py`, which checks a running server against it |
| `data/` | results, schedules and lines; refreshed by the server while it runs |

## Run it

```
python -m venv .venv && .venv/bin/pip install -r requirements.txt
PLUS100_MIN_YEAR=2014 .venv/bin/uvicorn backend.app:app --port 8111
.venv/bin/python docs/contract/verify_contract.py http://localhost:8111
.venv/bin/python docs/contract/verify_leakage.py
.venv/bin/python -m backend.fit        # refit every league offline; run before a deploy
```

Live prices need The Odds API key in `ODDS_API_KEY` or `data/oddsapi_key.txt`
(never committed). `deploy/README.md` covers hosting and the other variables.

## Honest limits

Chances are not certainty and an edge is a long-run advantage, never a sure
thing. Nothing here is financial advice. If betting stops being fun, call
1-800-GAMBLER.
