"""Build the match-level research frame for the soccer market study.

Reads the football-data.co.uk files already in data/club and data/extra with
ALL odds columns (the product loader keeps only a few), then attaches the
product's own walk-forward model inputs by calling the product's functions
unchanged (backend.data_store.compute_elo / compute_strengths / fit_elo_goals,
backend.model.score_matrix). Nothing under backend/ is modified and the
store cache is neither read nor written.

Usage:  .venv/bin/python docs/research/soccer-market-study/build_dataset.py OUT.pkl
"""
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from backend.data_store import (ELO_HOME_ADV_CLUB, compute_elo, compute_strengths,  # noqa: E402
                                fit_elo_goals, load_club_matches, slug)
from backend.model import MAX_GOALS, score_matrix  # noqa: E402

DATA = ROOT / "data"
warnings.filterwarnings("ignore", category=DeprecationWarning)
TOP5 = ["E0", "SP1", "D1", "I1", "F1"]
SECOND = ["E1", "SP2", "D2", "I2", "F2"]
REST = ["N1", "P1", "B1", "T1", "G1", "SC0"]
EXTRA = ["ARG", "AUT", "BRA", "CHN", "DNK", "FIN", "IRL", "JPN", "MEX", "NOR",
         "POL", "ROU", "RUS", "SWE", "SWZ", "USA"]
TIER = {**{k: "top5" for k in TOP5}, **{k: "second" for k in SECOND},
        **{k: "rest_eu" for k in REST}, **{k: "extra" for k in EXTRA}}

# raw column -> tidy name. Pre-2019 BetBrain max/avg are kept under their own names.
ODDS = {}
for b, t in (("PS", "ps"), ("B365", "b365"), ("Max", "max"), ("Avg", "avg"),
             ("BFE", "bfe"), ("BbMx", "bbmx"), ("BbAv", "bbav")):
    for o in "HDA":
        ODDS[f"{b}{o}"] = f"{t}_{o.lower()}"
        ODDS[f"{b}C{o}"] = f"{t}c_{o.lower()}"
for b, t in (("P", "ps"), ("B365", "b365"), ("Max", "max"), ("Avg", "avg"), ("BFE", "bfe"),
             ("BbMx", "bbmx"), ("BbAv", "bbav")):
    ODDS[f"{b}>2.5"] = f"{t}_o"
    ODDS[f"{b}<2.5"] = f"{t}_u"
    ODDS[f"{b}C>2.5"] = f"{t}c_o"
    ODDS[f"{b}C<2.5"] = f"{t}c_u"
    ODDS[f"{b}AHH"] = f"{t}_ahh"
    ODDS[f"{b}AHA"] = f"{t}_aha"
    ODDS[f"{b}CAHH"] = f"{t}c_ahh"
    ODDS[f"{b}CAHA"] = f"{t}c_aha"
ODDS.update({"AHh": "ah_line", "AHCh": "ahc_line", "BbAHh": "bb_ah_line",
             "HxG": "hxg", "AxG": "axg"})


def _read(path):
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(path, encoding=enc, on_bad_lines="skip", engine="python")
        except UnicodeDecodeError:
            continue
    raise RuntimeError(path)


def load_wide():
    frames = []
    for f in sorted((DATA / "club").glob("*.csv")):
        lg, season = f.stem.split("_")
        if int(season[:2]) > 50 or int(season[:2]) < 5:      # 2005/06 onwards is enough
            continue
        df = _read(f)
        df.columns = [c.strip() for c in df.columns]
        sub = pd.DataFrame({
            "date": pd.to_datetime(df["Date"], format="mixed", dayfirst=True, errors="coerce"),
            "home": df["HomeTeam"].astype(str).str.strip(),
            "away": df["AwayTeam"].astype(str).str.strip(),
        })
        for raw, tidy in ODDS.items():
            if raw in df.columns:
                sub[tidy] = pd.to_numeric(df[raw], errors="coerce")
        sub["league"], sub["season"] = lg, season
        frames.append(sub)
    for f in sorted((DATA / "extra").glob("*.csv")):
        df = _read(f)
        df.columns = [c.strip() for c in df.columns]
        sub = pd.DataFrame({
            "date": pd.to_datetime(df["Date"], format="mixed", dayfirst=True, errors="coerce"),
            "home": df["Home"].astype(str).str.strip(),
            "away": df["Away"].astype(str).str.strip(),
        })
        for raw, tidy in ODDS.items():
            if raw in df.columns:
                sub[tidy] = pd.to_numeric(df[raw], errors="coerce")
        sub["league"], sub["season"] = f.stem, df.get("Season", "").astype(str)
        frames.append(sub)
    w = pd.concat(frames, ignore_index=True).dropna(subset=["date"])
    return w


def main(out):
    t0 = time.time()
    # ---- the product's own match frame and Elo pass (club pool only: clubs and
    # national teams never meet in compute_elo, so dropping internationals changes nothing)
    m = load_club_matches()
    m["home_id"] = m.home.map(slug)
    m["away_id"] = m.away.map(slug)
    _, pre_diff, _ = compute_elo(m)
    m["pre_elo_diff"] = pre_diff
    print(f"product frame: {len(m):,} club matches, elo done in {time.time()-t0:.0f}s")

    w = load_wide()
    key = ["league", "date", "home", "away"]
    m["home"] = m.home.astype(str)
    m["away"] = m.away.astype(str)
    m["league"] = m.league.astype(str)
    dup = m.duplicated(key, keep=False).sum()
    w = w.drop_duplicates(key)
    df = m.drop(columns=["season"]).merge(w, on=key, how="left", validate="m:1")
    print(f"duplicated keys in product frame: {dup}; merged rows {len(df):,}")
    df["tier"] = df.league.map(TIER)
    df["syear"] = np.where(df.league.isin(EXTRA), df.date.dt.year,
                           np.where(df.date.dt.month >= 7, df.date.dt.year, df.date.dt.year - 1))

    # ---- walk-forward model reproduction, from 2012-07-01
    df["lam_elo_h"] = np.nan; df["lam_elo_a"] = np.nan
    df["lam_dc_h"] = np.nan; df["lam_dc_a"] = np.nan
    start = pd.Timestamp("2012-07-01")
    # (1) Elo -> goals map: refit every 1 July on club matches from 2008 up to the cutoff
    fits = {}
    for y in range(2012, df.date.max().year + 1):
        cut = pd.Timestamp(f"{y}-07-01")
        tr = df[(df.date >= "2008-01-01") & (df.date < cut)]
        fits[y] = fit_elo_goals(tr.pre_elo_diff.to_numpy(), tr.hg.to_numpy(), tr.ag.to_numpy())
    fit_year = np.where(df.date.dt.month >= 7, df.date.dt.year, df.date.dt.year - 1)
    d = df.pre_elo_diff.to_numpy() / 400.0
    for y, ft in fits.items():
        msk = (fit_year == y) & (df.date >= start).to_numpy()
        df.loc[msk, "lam_elo_h"] = np.exp(ft["a"] + ft["b"] * d[msk])
        df.loc[msk, "lam_elo_a"] = np.exp(ft["c"] - ft["e"] * d[msk])
    print("elo->goals fits:", {y: {k: round(v, 3) for k, v in f.items()} for y, f in list(fits.items())[-3:]})

    # (2) attack/defence strengths as of every match date (matches strictly before it)
    cm = m[["date", "home_id", "away_id", "hg", "ag", "league"]].copy()
    dates = np.sort(df.loc[df.date >= start, "date"].unique())
    idx_by_date = df[df.date >= start].groupby("date").indices
    pos = df.index[df.date >= start].to_numpy()
    lam_h = np.full(len(df), np.nan); lam_a = np.full(len(df), np.nan)
    hid = df.home_id.to_numpy(); aid = df.away_id.to_numpy(); lgs = df.league.to_numpy()
    for k, dte in enumerate(dates):
        dte = pd.Timestamp(dte)
        # the 420-day half-life drops weights below 0.01 after ~7.6 years; pre-trim for speed
        window = cm[(cm.date < dte) & (cm.date >= dte - pd.Timedelta(days=2800))]
        att, deff, lg_stats = compute_strengths(window, ref_date=dte)
        for j in idx_by_date[dte]:
            i = pos[j]
            ls = lg_stats.get(lgs[i])
            if ls is None:
                continue
            lam_h[i] = ls["avg_hg"] * att.get(hid[i], 1.0) * deff.get(aid[i], 1.0)
            lam_a[i] = ls["avg_ag"] * att.get(aid[i], 1.0) * deff.get(hid[i], 1.0)
        if k % 400 == 0:
            print(f"  strengths {k}/{len(dates)} {dte.date()} {time.time()-t0:.0f}s", flush=True)
    df["lam_dc_h"], df["lam_dc_a"] = lam_h, lam_a

    # (3) the product blend for same-league club matches: 75% Elo, 25% strengths (geometric)
    W = 0.75
    df["lam_h"] = np.clip(df.lam_dc_h ** (1 - W) * df.lam_elo_h ** W, 0.15, 4.5)
    df["lam_a"] = np.clip(df.lam_dc_a ** (1 - W) * df.lam_elo_a ** W, 0.15, 4.5)

    # (4) score matrix -> probabilities (model blend, and Elo-only as the product's report card uses)
    g = np.arange(MAX_GOALS + 1)
    Hm, Am = np.meshgrid(g, g, indexing="ij")
    diffm, totm = Hm - Am, Hm + Am
    out_cols = {p + s: np.full(len(df), np.nan) for p in ("m_", "e_") for s in
                ("h", "d", "a", "o25")}
    margin = np.full((len(df), 2 * MAX_GOALS + 1), np.nan, dtype=np.float32)   # model P(goal diff = k)
    ok = df.lam_h.notna().to_numpy() & df.lam_a.notna().to_numpy()
    lh, la = df.lam_h.to_numpy(), df.lam_a.to_numpy()
    leh, lea = np.clip(df.lam_elo_h.to_numpy(), 0.15, 4.5), np.clip(df.lam_elo_a.to_numpy(), 0.15, 4.5)
    for i in np.flatnonzero(ok):
        mat = score_matrix(float(lh[i]), float(la[i]))
        out_cols["m_h"][i] = mat[diffm > 0].sum(); out_cols["m_d"][i] = np.trace(mat)
        out_cols["m_a"][i] = mat[diffm < 0].sum(); out_cols["m_o25"][i] = mat[totm > 2.5].sum()
        margin[i] = np.bincount((diffm + MAX_GOALS).ravel(), weights=mat.ravel(),
                                minlength=2 * MAX_GOALS + 1)
        mat = score_matrix(float(leh[i]), float(lea[i]))
        out_cols["e_h"][i] = mat[diffm > 0].sum(); out_cols["e_d"][i] = np.trace(mat)
        out_cols["e_a"][i] = mat[diffm < 0].sum(); out_cols["e_o25"][i] = mat[totm > 2.5].sum()
    for k, v in out_cols.items():
        df[k] = v
    keep = (df.date >= "2005-07-01").to_numpy()
    df, margin = df[keep].reset_index(drop=True), margin[keep]
    pd.to_pickle({"df": df, "margin": margin, "fits": fits}, out)
    print(f"saved {len(df):,} rows to {out} in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main(sys.argv[1])
