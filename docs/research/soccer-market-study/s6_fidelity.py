"""Section 6: two checks that sit beside the main study.

  A. The consensus anchor. Where no sharp book is quoted, the scanner anchors
     on the average of the books. How does the de-vig method change the bets
     that "best price beats the consensus fair price" selects?
  B. Fidelity of the reproduced model. The live product reads a team's rating
     from a ClubElo snapshot (elo_global) but its Elo-to-goals map is fitted on
     its own internal Elo. Two measured sensitivities on the internal Elo:
       1. rating gaps shrunk to 0.81 of their size (the within-league slope of
          ClubElo on internal Elo in the cached store),
       2. ratings frozen N days before the match (a stale snapshot).
Usage: python s6_fidelity.py DATA.pkl SOFT.pkl"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from backend.data_store import ELO_HOME_ADV_CLUB  # noqa: E402
from backend.model import score_matrix  # noqa: E402
from lib import (DEVIG, RECENT_FROM, attach_soft, bet_row, brier_vec, gamma_fit, load, logloss_vec,  # noqa: E402
                 mean_ci, suspect_3way, valid_odds)

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 60)
df, _ = load(sys.argv[1])
fits = pd.read_pickle(sys.argv[1])["fits"]
df = attach_soft(df, sys.argv[2])
PSC = ["psc_h", "psc_d", "psc_a"]
AVG = ["avg_h", "avg_d", "avg_a"]

# ============================================================ A. consensus anchor
print("=" * 20, "A. best price against the CONSENSUS fair price (average of the books), main 16, 2019 onwards", "=" * 20)
main = df[(df.tier != "extra") & (df.syear >= 2019)]
for price_name, price, clean in (("best named sportsbook", ["soft_h", "soft_d", "soft_a"], False), ("market maximum (cleaned)", ["max_h", "max_d", "max_a"], True)):
    O = main[price].to_numpy(dtype=float)
    ok = valid_odds(main, AVG, 1.0, 1.15) & np.isfinite(O).all(1) & (O > 1).all(1)
    x = main[ok]
    O = O[ok]
    W = np.eye(3)[x.y.to_numpy()]
    keep = ~suspect_3way(O, x[AVG].to_numpy(dtype=float)) if clean else np.ones(O.shape, bool)
    okc = valid_odds(x, PSC, 1.0, 1.12)
    Pc = DEVIG["power"](np.where(okc[:, None], x[PSC].to_numpy(dtype=float), 3.0))
    k = keep.ravel()
    prof, won, odds = (W * O - 1).ravel()[k], W.ravel()[k], O.ravel()[k]
    clv = np.where(okc[:, None], O * Pc - 1, np.nan).ravel()[k]
    cl = np.repeat(x.index.to_numpy(), 3)[k]
    rec = np.repeat(x.syear.to_numpy(), 3)[k] >= RECENT_FROM
    rows = []
    for dv in ("multiplicative", "shin", "power"):
        P = DEVIG[dv](x[AVG].to_numpy(dtype=float)).ravel()[k]
        edge = P * odds - 1
        for t in (0.0, 0.02, 0.05):
            r = bet_row(f"{dv}: edge >= {t*100:g}%", edge >= t, prof, won, odds, cl, {"claimed_%": edge * 100, "CLV_%": clv * 100})
            r2 = bet_row("", (edge >= t) & rec, prof, won, odds, cl)
            r["RECENT_bets"], r["RECENT_ROI_%"] = r2.get("bets", 0), r2.get("ROI_%", np.nan)
            rows.append(r)
        r = bet_row(f"{dv}: the scanner's bar (1%, 2.5% under 25%)", edge > np.where(P < 0.25, 0.025, 0.01), prof, won, odds, cl,
                    {"claimed_%": edge * 100, "CLV_%": clv * 100})
        rows.append(r)
    print(f"\n-- price: {price_name}; {len(x):,} matches --")
    print(pd.DataFrame(rows).round(3).to_string(index=False))

# ============================================================ B. fidelity
print("\n" + "=" * 20, "B. sensitivity of the model to the rating source", "=" * 20)
# --- re-run the product's Elo pass (same constants) keeping every team's rating history
import warnings  # noqa: E402
warnings.filterwarnings("ignore", category=DeprecationWarning)
from backend.data_store import load_club_matches, slug  # noqa: E402
m = load_club_matches()
hid = m.home.map(slug).to_numpy()
aid = m.away.map(slug).to_numpy()
dates = m.date.to_numpy()
hg, ag = m.hg.to_numpy(), m.ag.to_numpy()
ratings, hist_d, hist_r = {}, {}, {}
pre = np.zeros(len(m))
for i in range(len(m)):
    h, a = hid[i], aid[i]
    rh, ra = ratings.get(h, 1500.0), ratings.get(a, 1500.0)
    d = rh + ELO_HOME_ADV_CLUB - ra
    pre[i] = d
    exp_h = 1.0 / (1.0 + 10 ** (-d / 400.0))
    gd = hg[i] - ag[i]
    sc = 1.0 if gd > 0 else (0.0 if gd < 0 else 0.5)
    delta = 20.0 * math.sqrt(max(abs(gd), 1)) * (sc - exp_h)
    ratings[h], ratings[a] = rh + delta, ra - delta
    for t in (h, a):
        hist_d.setdefault(t, []).append(dates[i])
        hist_r.setdefault(t, []).append(ratings[t])
m["pre_chk"] = pre
key = ["league", "date", "home", "away"]
mm = m[key + ["pre_chk"]].copy()
for c in ("league", "home", "away"):
    mm[c] = mm[c].astype(str)
j = df.merge(mm, on=key, how="left")
print(f"re-run of the Elo pass matches the stored pre-match gap on {np.mean(np.abs(j.pre_chk - j.pre_elo_diff) < 1e-6)*100:.2f}% of {len(j):,} matches")
hist_d = {t: np.array(v, dtype="datetime64[ns]") for t, v in hist_d.items()}
hist_r = {t: np.array(v) for t, v in hist_r.items()}


def rating_asof(team, when):
    """Rating after the team's last match strictly before `when` (1500 if none)."""
    k = np.searchsorted(hist_d[team], when, side="left")
    return hist_r[team][k - 1] if k > 0 else 1500.0


ev = df[(df.tier != "extra") & (df.syear >= RECENT_FROM) & df.lam_dc_h.notna() & valid_odds(df, PSC, 1.0, 1.12)].copy()
ev_h, ev_a = ev.home.map(slug).to_numpy(), ev.away.map(slug).to_numpy()
ev_dates = ev.date.to_numpy()
y = ev.y.to_numpy()
fy = np.where(ev.date.dt.month >= 7, ev.date.dt.year, ev.date.dt.year - 1)
Pm = DEVIG["power"](ev[PSC].to_numpy(dtype=float))


def probs(diff, blend=True):
    out = np.zeros((len(ev), 3))
    ldh, lda = ev.lam_dc_h.to_numpy(), ev.lam_dc_a.to_numpy()
    for i in range(len(ev)):
        ft = fits[int(fy[i])]
        dd = diff[i] / 400.0
        lh, la = math.exp(ft["a"] + ft["b"] * dd), math.exp(ft["c"] - ft["e"] * dd)
        if blend:
            lh, la = ldh[i] ** 0.25 * lh ** 0.75, lda[i] ** 0.25 * la ** 0.75
        mat = score_matrix(float(np.clip(lh, 0.15, 4.5)), float(np.clip(la, 0.15, 4.5)))
        out[i] = [np.tril(mat, -1).sum(), np.trace(mat), np.triu(mat, 1).sum()]
    return out


base_diff = ev.pre_elo_diff.to_numpy()
P0 = probs(base_diff)
chk = np.abs(P0 - ev[["m_h", "m_d", "m_a"]].to_numpy()).max()
print(f"evaluation set: main 16, seasons 2022/23 to 2024/25 with a Pinnacle close: {len(ev):,} matches; "
      f"recomputed blend differs from the stored one by at most {chk:.1e}")
ll_mkt = logloss_vec(Pm, y)
rows = []


def add(label, P):
    ll = logloss_vec(P, y)
    d = mean_ci(ll - logloss_vec(P0, y))
    g, gse = gamma_fit(P, y)
    rows.append({"variant": label, "logloss": ll.mean(), "brier": brier_vec(P, y).mean(), "vs_reproduced_x1e4": d[0] * 1e4,
                 "lo": d[1] * 1e4, "hi": d[2] * 1e4, "gap_to_Pinnacle_close_x1e4": (ll - ll_mkt).mean() * 1e4, "gamma": g})


add("reproduced model (internal Elo, as-of ratings)", P0)
for s in (0.9, 0.81, 0.7):
    add(f"rating gap x {s:g} (home advantage kept at 60)", probs((base_diff - ELO_HOME_ADV_CLUB) * s + ELO_HOME_ADV_CLUB))
for s in (1.1, 1.2, 1.3):
    add(f"rating gap x {s:g}", probs((base_diff - ELO_HOME_ADV_CLUB) * s + ELO_HOME_ADV_CLUB))
for lag in (30, 60, 100):
    stale = np.array([rating_asof(ev_h[i], ev_dates[i] - np.timedelta64(lag, "D")) - rating_asof(ev_a[i], ev_dates[i] - np.timedelta64(lag, "D"))
                      for i in range(len(ev))]) + ELO_HOME_ADV_CLUB
    add(f"ratings frozen {lag} days before the match", probs(stale))
rows.append({"variant": "Pinnacle close (power)", "logloss": ll_mkt.mean(), "brier": brier_vec(Pm, y).mean()})
print(pd.DataFrame(rows).round(4).to_string(index=False))
