#!/usr/bin/env python3
"""College football (FBS) model in the shape production needs: one refit from
data/cfb/games.csv, then a price for any game that has not been played.

This is the model that cfb_eval.py measures (walk-forward, 2020 to 2026), written
as a single "fit now" step. `python cfb_prototype.py --check` proves it: it refits
as of the start of past weeks and compares its numbers with the walk-forward ones.

Needs numpy and pandas only. Every constant below is a measured value; the report
(docs/research/cfb.md) says where each one comes from.

    python cfb_prototype.py            fit, print the ratings and price the games still to play
    python cfb_prototype.py --check    compare with cfb_eval.py on past weeks
    python cfb_prototype.py --live     also fetch today's ESPN lines for those games (two free requests)
    python cfb_prototype.py --fpi      blend the margin half and half with ESPN's FPI of today (one free request)
"""
from __future__ import annotations

import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parents[2] / "data" / "cfb"

# ---- measured constants (cfb_eval.py; chosen on 2020-22, confirmed on 2023-26)
LAM = 3.0             # ridge strength for an FBS team: its prior counts as three games
LAM_FCS = 1.0         # an FCS opponent's prior counts as one game
RHO = 0.8             # share of a team's distance from its conference mean kept over the offseason
RHO_FCS = 0.5         # the same for an FCS opponent, toward the FCS mean
HFA_START = 2.5       # home field used until three finished seasons exist (points)
HFA_WINDOW = 3        # home field = mean of the last three finished seasons' fitted values
HFA_SKIP = {2020}     # empty stadiums: fitted home field was 0.9 points that year
FCS_START = -28.0     # FCS mean rating before the data has set it (it is re-estimated in the first season)
TOT_LAM = 13.0        # ridge strength for the offence and defence parts
TOT_RHO = 0.8
TOT_HALF_HFA = 1.25
TOT_MU_PRIOR_GAMES = 150   # last season's scoring level counts as this many FBS games
EARLY_SLOPE = 0.177   # weeks 1-4, different conferences: margin += this * (home conference prior mean - away's)
EARLY_WEEKS = 4       #   measured 0.177 +/- 0.041 on 967 games, 2020-26; refit it every offseason with cfb_eval.py
SD_MARGIN = 16.0      # standard deviation of final margin around the model's number
SD_MARGIN_OPENER = 17.1    # when either side has not played yet this season (363 such games, 2020-26)
SD_WIN = 17.0         # the normal sd that turns a margin into a win probability with the least log loss
                      #   (one value all season: a wider early-season value fitted on 2020-22 did not help on 2023-26)
SD_TOTAL = 16.3       # standard deviation of the final total around the model's number
FPI_SHARE = 0.5       # share of ESPN's FPI in the blended margin (half and half: 0.11 points of error better
                      #   than the model alone on 3,121 test games, t = 3.7; the share fitted on 2020-22 was 0.72)
SD_WIN_BLEND = 16.25  # the same as SD_WIN for the blended margin
INDEP = "18"          # ESPN's group id for FBS independents (not a real conference)

# Share of finals landing on each absolute margin, relative to a smooth normal curve (2020-26, n = 5,252).
KEY_W = {1: 0.95, 2: 0.90, 3: 2.81, 4: 1.01, 5: 0.65, 6: 0.94, 7: 2.38, 8: 0.86, 9: 0.37, 10: 1.33,
         11: 0.75, 12: 0.50, 13: 0.65, 14: 1.48, 15: 0.59, 16: 0.48, 17: 1.50, 18: 0.83, 19: 0.63, 20: 0.64,
         21: 1.58, 22: 0.59, 23: 0.60, 24: 1.42, 25: 0.85, 26: 0.56, 27: 0.94, 28: 1.84}


def phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _ridge(ih, ia, y, n, lam, prior):
    """argmin sum (y - (r_h - r_a))^2 + sum lam (r - prior)^2"""
    A = np.zeros((n, n))
    b = np.zeros(n)
    np.add.at(A, (ih, ih), 1.0)
    np.add.at(A, (ia, ia), 1.0)
    np.add.at(A, (ih, ia), -1.0)
    np.add.at(A, (ia, ih), -1.0)
    np.add.at(b, ih, y)
    np.add.at(b, ia, -y)
    A[np.diag_indices(n)] += lam
    return np.linalg.solve(A, b + lam * prior)


def _points(H, A, hs, as_, home, n, mu, prior):
    """Ridge on points: home = mu + o_h - d_a + half hfa, away = mu + o_a - d_h - half hfa. Returns [o..., d...]."""
    k = len(H)
    X = np.zeros((2 * k, 2 * n))
    r = np.arange(k)
    X[r, H] = 1
    X[r, n + A] = -1
    X[k + r, A] = 1
    X[k + r, n + H] = -1
    y = np.concatenate([hs - mu - TOT_HALF_HFA * home, as_ - mu + TOT_HALF_HFA * home])
    return np.linalg.solve(X.T @ X + TOT_LAM * np.eye(2 * n), X.T @ y + TOT_LAM * prior)


def load(path: Path = DATA / "games.csv") -> pd.DataFrame:
    g = pd.read_csv(path, dtype={"espn_id": str, "home_id": str, "away_id": str, "home_conf": str, "away_conf": str})
    g["t"] = pd.to_datetime(g.date, utc=True)
    return g.sort_values(["t", "espn_id"]).reset_index(drop=True)


def fit(g: pd.DataFrame, upto=None) -> dict:
    """The model as of now, or as of `upto` (a UTC timestamp: only finals that kicked off before it count).

    Past seasons are fitted whole and only hand on three things: each team's final rating (the next
    preseason prior), the fitted home field, and the FCS level. The current season is one ridge solve.
    """
    final = (g.status == "F") & ((g.t < upto) if upto is not None else True)
    teams = sorted(set(g.home_id) | set(g.away_id))
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    H, A = g.home_id.map(ix).to_numpy(), g.away_id.map(ix).to_numpy()
    home = 1.0 - g.neutral.to_numpy(float)
    hf, af = g.home_fbs.to_numpy() == 1, g.away_fbs.to_numpy() == 1
    hc, ac = g.home_conf.to_numpy(), g.away_conf.to_numpy()
    hs, as_ = g.hs.to_numpy(float), g.as_.to_numpy(float)
    season = g.season.to_numpy()
    final = final.to_numpy()
    seasons = sorted(set(season))
    current = int(g.season[g.t >= upto].min()) if upto is not None and (g.t >= upto).any() else int(season.max())

    last, last_fcs, hfas = {}, {}, []            # team -> (season, rating); FCS team -> rating; [(season, home field)]
    last_od, fcs_od, prev_mu = {}, (-8.0, -20.0), None
    fcs_mean = FCS_START
    out = {}
    for s in [x for x in seasons if x <= current]:
        rows_s = np.where(season == s)[0]                      # every listed game: membership is known in August
        conf, fbs_now = {}, np.zeros(n, bool)
        for i in rows_s:
            if hf[i]:
                conf[H[i]], fbs_now[H[i]] = hc[i], True
            if af[i]:
                conf[A[i]], fbs_now[A[i]] = ac[i], True
        gs = rows_s[final[rows_s]]
        have = bool(hfas)

        # ---- preseason priors
        cm, cm_od = {}, {}
        for t, c in conf.items():
            if c != INDEP:
                if t in last:
                    cm.setdefault(c, []).append(last[t][1])
                if t in last_od:
                    cm_od.setdefault(c, []).append(last_od[t][1:])
        cm = {c: float(np.mean(v)) for c, v in cm.items()}
        cm_od = {c: np.mean(np.array(v), axis=0) for c, v in cm_od.items()}

        def make_prior(fm):
            p = np.zeros(n)
            for t in range(n):
                if fbs_now[t]:
                    target = cm.get(conf[t], 0.0)
                    if t in last:
                        p[t] = target + RHO ** (s - last[t][0]) * (last[t][1] - target)
                    else:
                        p[t] = target if have else 0.0          # new to FBS: its conference's mean
                else:
                    p[t] = fm + RHO_FCS * (last_fcs.get(t, fm) - fm)
            return p

        prior = make_prior(fcs_mean)
        lamv = np.where(fbs_now, LAM, LAM_FCS)
        past_h = [v for ss, v in hfas if ss not in HFA_SKIP][-HFA_WINDOW:]
        h = float(np.mean(past_h)) if past_h else HFA_START
        m = hs[gs] - as_[gs]
        both = hf[gs] & af[gs]

        prior_od = np.zeros(2 * n)
        for t in range(n):
            if fbs_now[t]:
                tgt = cm_od.get(conf[t], np.zeros(2))
                if t in last_od:
                    k = TOT_RHO ** (s - last_od[t][0])
                    prior_od[t], prior_od[n + t] = tgt[0] + k * (last_od[t][1] - tgt[0]), tgt[1] + k * (last_od[t][2] - tgt[1])
                else:
                    prior_od[t], prior_od[n + t] = tgt
            else:
                prior_od[t], prior_od[n + t] = fcs_od
        k_fbs = int(both.sum())
        mu_now = float((hs[gs][both].sum() + as_[gs][both].sum()) / (2 * k_fbs)) if k_fbs else None

        if s == current:
            r = _ridge(H[gs], A[gs], m - h * home[gs], n, lamv, prior) if len(gs) else prior
            if prev_mu is None:
                mu, od = mu_now, None
            else:
                mu = (k_fbs * (mu_now or 0.0) + TOT_MU_PRIOR_GAMES * prev_mu) / (k_fbs + TOT_MU_PRIOR_GAMES)
                od = _points(H[gs], A[gs], hs[gs], as_[gs], home[gs], n, mu, prior_od) if len(gs) else prior_od
            played = np.bincount(np.concatenate([H[gs], A[gs]]), minlength=n)
            centre = float(r[fbs_now].mean())
            out = {"season": int(s), "as_of": str(upto) if upto is not None else str(g.t[final].max()),
                   "hfa": h, "mu": mu, "games": int(len(gs)), "fcs_mean": fcs_mean,
                   "rating": {teams[t]: float(r[t]) for t in range(n)},     # a side yet to play sits at its prior
                   "rating_centre": centre,
                   "off": {teams[t]: float(od[t]) for t in range(n)} if od is not None else {},
                   "def": {teams[t]: float(od[n + t]) for t in range(n)} if od is not None else {},
                   "played": {teams[t]: int(played[t]) for t in range(n) if played[t]},
                   "fbs": {teams[t] for t in range(n) if fbs_now[t]},
                   "conf": {teams[t]: c for t, c in conf.items()},
                   "prior": {teams[t]: float(prior[t]) for t in range(n) if fbs_now[t]},
                   # where a side's conference stood last season (an independent: its own last rating)
                   "level": {teams[t]: (last[t][1] if t in last else 0.0) if conf[t] == INDEP else cm.get(conf[t], 0.0)
                             for t in range(n) if fbs_now[t]},
                   "new_team_prior": fcs_mean}
            break

        # ---- a finished season: fit it whole, keep what the next season needs
        sel = both & (hc[gs] == ac[gs]) & (hc[gs] != INDEP) & (home[gs] == 1)     # conference games at a home site
        seen = np.zeros(n, bool)
        seen[H[gs]] = seen[A[gs]] = True
        h_est = h
        for _ in range(4):
            r = _ridge(H[gs], A[gs], m - h_est * home[gs], n, lamv, prior)
            h_est = float((m - (r[H[gs]] - r[A[gs]]))[sel].mean())
            if not have:                                        # first season: learn the FCS level from the data
                r0 = r - r[fbs_now].mean()
                fcs_mean = float(r0[seen & ~fbs_now].mean())
                prior = make_prior(fcs_mean)
        r = r - r[fbs_now].mean()                               # FBS average = 0
        for t in range(n):
            if fbs_now[t]:
                last[t] = (s, float(r[t]))
            elif seen[t]:
                last_fcs[t] = float(r[t])
        if (seen & ~fbs_now).any():
            fcs_mean = float(r[seen & ~fbs_now].mean())
        hfas.append((s, h_est))
        od = _points(H[gs], A[gs], hs[gs], as_[gs], home[gs], n, mu_now, prior_od)
        o_off, d_off = od[:n][fbs_now].mean(), od[n:][fbs_now].mean()
        for t in range(n):
            if fbs_now[t]:
                last_od[t] = (s, float(od[t] - o_off), float(od[n + t] - d_off))
        if (seen & ~fbs_now).any():
            fcs_od = (float(od[:n][seen & ~fbs_now].mean() - o_off), float(od[n:][seen & ~fbs_now].mean() - d_off))
        prev_mu = mu_now
    return out


def margin_pmf(mu: float, sd: float) -> dict:
    """P(home margin = k) for k in -90..90: a normal curve reweighted so 3, 7, 10, 14... carry their real share."""
    ks = range(-90, 91)
    p = [0.0 if k == 0 else (phi((k + 0.5 - mu) / sd) - phi((k - 0.5 - mu) / sd)) * KEY_W.get(abs(k), 1.0) for k in ks]
    z = sum(p)
    return {k: v / z for k, v in zip(ks, p)}


def price(model: dict, home_id: str, away_id: str, neutral: bool, spread: float | None = None, total: float | None = None,
          week: int | None = None, stype: int = 2, fpi: dict | None = None) -> dict:
    """Model numbers for one game. `spread` is the home side's line (negative = home favoured).
    Pass the ESPN week and season type so the early-season term can apply (regular season, weeks 1 to 4).
    `fpi` ({team id: ESPN FPI today}, from fpi_now()) turns the margin into the half-and-half blend."""
    R = model["rating"]
    rh = R.get(home_id, model["new_team_prior"])               # an FCS side never seen: the FCS mean
    ra = R.get(away_id, model["new_team_prior"])
    mu = rh - ra + (0.0 if neutral else model["hfa"])
    L, C = model["level"], model["conf"]
    if week is not None and stype == 2 and week <= EARLY_WEEKS and home_id in L and away_id in L \
            and (C[home_id] != C[away_id] or C[home_id] == INDEP):
        mu += EARLY_SLOPE * (L[home_id] - L[away_id])
    sd_win = SD_WIN
    blended = bool(fpi) and home_id in fpi and away_id in fpi
    if blended:
        mu = (1 - FPI_SHARE) * mu + FPI_SHARE * (fpi[home_id] - fpi[away_id] + (0.0 if neutral else model["hfa"]))
        sd_win = SD_WIN_BLEND
    opener = model["played"].get(home_id, 0) == 0 or model["played"].get(away_id, 0) == 0
    sd = SD_MARGIN_OPENER if opener else SD_MARGIN
    out = {"margin": round(mu, 1), "sd": sd, "p_home": round(phi(mu / sd_win), 4), "blended": blended}
    if model["off"]:
        O, D = model["off"], model["def"]
        tot = 2 * model["mu"] + O.get(home_id, 0.0) + O.get(away_id, 0.0) - D.get(home_id, 0.0) - D.get(away_id, 0.0)
        out.update(total=round(tot, 1), home_pts=round((tot + mu) / 2, 1), away_pts=round((tot - mu) / 2, 1))
        if total is not None:
            out["p_over"] = round(1.0 - phi((total - tot) / SD_TOTAL), 4)
    if spread is not None:
        pmf = margin_pmf(mu, sd)
        cover = sum(v for k, v in pmf.items() if k + spread > 0)
        push = sum(v for k, v in pmf.items() if k + spread == 0)
        out.update(p_home_cover=round(cover, 4), p_push=round(push, 4), p_away_cover=round(1 - cover - push, 4))
    return out


# ---------------------------------------------------------------- command line

def _check():
    """Refit as of the start of past weeks and compare with the walk-forward numbers of cfb_eval.py."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import cfb_eval as E
    ge = E.load()
    ridge, state = E.run_ridge(ge, lam=LAM, rho=RHO, lam_fcs=LAM_FCS, return_state=True)
    gap = E.conference_gap(ge, state)
    tots = E.run_offdef(ge, lam=TOT_LAM, rho=TOT_RHO, half_hfa=TOT_HALF_HFA)
    g = load()
    worst_m = worst_t = worst_e = 0.0
    n = 0
    for (s, stype, wk) in ((2021, 2, 1), (2022, 2, 7), (2023, 3, 1), (2024, 2, 3), (2025, 2, 12), (2026, 2, 1), (2026, 2, 14)):
        rows = ge[(ge.season == s) & (ge.stype == stype) & (ge.week == wk)]
        model = fit(g, upto=rows.t.min())
        for i, r in rows.iterrows():
            p = price(model, r.home_id, r.away_id, bool(r.neutral))
            exact = model["rating"].get(r.home_id, model["new_team_prior"]) - model["rating"].get(r.away_id, model["new_team_prior"]) \
                + (0 if r.neutral else model["hfa"])
            worst_m = max(worst_m, abs(exact - ridge[i]))
            worst_t = max(worst_t, abs(p["total"] - tots[i]))
            early = stype == 2 and wk <= EARLY_WEEKS and r.both and not r.same_conf
            want = ridge[i] + (EARLY_SLOPE * gap[i] if early else 0.0)
            got = price(model, r.home_id, r.away_id, bool(r.neutral), week=wk, stype=stype)["margin"]
            worst_e = max(worst_e, abs(got - want))
            n += 1
        if "-v" in sys.argv:
            print(s, stype, wk, len(rows), round(worst_m, 6), round(worst_t, 3))
    print(f"{n} games in 7 past weeks: largest gap to the walk-forward ridge margin {worst_m:.6f} points, "
          f"to the walk-forward total {worst_t:.3f} points, to the margin with the early-season term "
          f"{worst_e:.3f} points (price() rounds to 0.1)")


def _live_lines():
    """{espn_id: (home spread, total)} from ESPN's scoreboard for the games still to play. Two free requests."""
    import requests
    out = {}
    base = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?groups=80&limit=300"
    for url in (base, base + "&seasontype=3&week=1"):
        d = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"}).json()
        for ev in d.get("events", []):
            o = (ev["competitions"][0].get("odds") or [{}])[0]
            if o.get("spread") is not None:
                out[str(ev["id"])] = (float(o["spread"]), o.get("overUnder"))
    return out


def fpi_now(season: int) -> dict:
    """{team id: ESPN FPI as it stands now}. One free request (about 1.4 MB). Empty if ESPN does not answer."""
    import re
    import requests
    url = f"https://sports.core.api.espn.com/v2/sports/football/leagues/college-football/seasons/{season}/powerindex?limit=300"
    try:
        d = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"}).json()
    except (requests.RequestException, ValueError):
        return {}
    out = {}
    for it in d.get("items", []):
        v = next((p.get("value") for p in it.get("predictives", []) if p.get("name") == "fpi"), None)
        if v is not None:
            out[re.search(r"/teams/(\d+)", it["team"]["$ref"]).group(1)] = float(v)
    return out


def main():
    if "--check" in sys.argv:
        return _check()
    g = load()
    t0 = time.perf_counter()
    model = fit(g)
    ms = (time.perf_counter() - t0) * 1000
    names = dict(zip(g.home_id, g.home)) | dict(zip(g.away_id, g.away))
    print(f"fitted {model['season']} from {model['games']} finals in {ms:.0f} ms; home field {model['hfa']:.2f} points; "
          f"scoring level {model['mu']:.1f} points a team; FCS mean {model['fcs_mean']:.1f}")
    top = sorted(((r - model["rating_centre"], t) for t, r in model["rating"].items() if t in model["fbs"]), reverse=True)
    print("top 10 (points better than the average FBS team on a neutral field):")
    print("   " + ", ".join(f"{names[t]} {r:+.1f}" for r, t in top[:10]))
    lines = _live_lines() if "--live" in sys.argv else {}
    fpi = fpi_now(model["season"]) if "--fpi" in sys.argv else {}
    if "--fpi" in sys.argv:
        print(f"ESPN FPI fetched for {len(fpi)} teams; margins below are the half-and-half blend where both sides have one")
    todo = g[g.status == "S"]
    print(f"\n{len(todo)} games still to play (home side second; spread is the home side's):")
    for r in todo.itertuples():
        sp, tot = lines.get(r.espn_id, (None, None))
        p = price(model, r.home_id, r.away_id, bool(r.neutral), spread=sp, total=tot, week=int(r.week), stype=int(r.stype), fpi=fpi)
        txt = f"  {r.date[:10]}  {r.away:>20s} at {r.home:<20s}{' (n)' if r.neutral else '    '} model {-p['margin']:+5.1f}  total {p['total']:5.1f}  home win {p['p_home']:.0%}"
        if sp is not None:
            txt += f"  | market {sp:+5.1f} / {tot}  home covers {p['p_home_cover']:.0%}" + (f"  over {p['p_over']:.0%}" if 'p_over' in p else "")
        print(txt)


if __name__ == "__main__":
    sys.exit(main())
