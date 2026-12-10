"""Measurements behind docs/research/market-engine.md.

The soccer studies read only the football-data.co.uk match files already in
data/club (16 European leagues). The two-way study also reads data/nba and
data/cfb (ESPN lines and results), the nflverse games file (data/nfl/games.csv, or the path in
NFL_GAMES, or a download of
https://github.com/nflverse/nfldata/raw/master/data/games.csv into the system
temp folder) and, when TENNIS_ODDS_DIR points at tennis-data.co.uk yearly files
saved as csv, those too. Nothing is written to the repo. Needs pandas and numpy.

    .venv/bin/python docs/research/market_engine_study.py [study ...]

Studies (all on real prices and real results):
  devig      multiplicative vs additive vs power vs Shin, three-way (1X2) and
             two-way (over/under 2.5), scored against results
  sharp      which bookmaker's margin-free prices predict best, and which way
             of combining books predicts best
  topdown    bet the best retail price whenever it beats the consensus fair
             price: realised return by edge band and by price band, and CLV
  disperse   how far a single book's price sits from the pack, by price band
  policy     today's rule against the proposed rule, the growth-optimal Kelly
             multiple, and how stakes add up per day
  drift      is the sharp book still the sharp book, season by season
  twoway     the four de-vig methods on two-way markets with heavy favourites
             (NBA and NFL moneylines, tennis match winner), and the top-down
             rule on tennis with one sharp and one retail book
  bars       ways of setting the minimum edge, compared on the same bets
  exchange   how far a pre-match exchange price sits from the sharp book
  consensus  ways of building the fair price, compared on the bets the final
             rule selects (return and CLV), including the tie rule the
             prototype uses
  guards     the off-market and large-edge guards: how the flagged bets did
  nbooks     how many books a consensus needs
"""
from __future__ import annotations

import glob
import os
import sys
import tempfile
import urllib.request

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
from edge_prototype import devig_matrix  # noqa: E402

RNG = np.random.default_rng(7)
BOOKS_PRE = ["PS", "B365", "BW", "WH", "IW", "VC"]          # pre-match 1X2 prefixes
BOOKS_CLOSE = ["PSC", "B365C", "BWC", "WHC", "IWC", "VCC"]  # closing 1X2 prefixes


def season_start(tag: str) -> int:
    y = int(tag[:2])
    return (1900 if y > 50 else 2000) + y


def load(min_season: int = 2012) -> pd.DataFrame:
    frames = []
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "club", "*.csv"))):
        lg, tag = os.path.basename(f)[:-4].split("_")
        if season_start(tag) < min_season:
            continue
        try:
            d = pd.read_csv(f, encoding="utf-8-sig", on_bad_lines="skip", low_memory=False)
        except UnicodeDecodeError:
            d = pd.read_csv(f, encoding="latin-1", on_bad_lines="skip", low_memory=False)
        d = d.dropna(subset=["FTHG", "FTAG", "HomeTeam", "AwayTeam"])
        d["league"], d["season"] = lg, season_start(tag)
        frames.append(d)
    df = pd.concat(frames, ignore_index=True, sort=False)
    text = ("Div", "Date", "Time", "HomeTeam", "AwayTeam", "FTR", "HTR", "Referee", "league")
    num = df[[c for c in df.columns if c not in text]].apply(pd.to_numeric, errors="coerce")
    df = pd.concat([df[[c for c in df.columns if c in text]], num], axis=1)
    gd = (df.FTHG - df.FTAG).to_numpy()
    extra = pd.DataFrame({"y3": np.where(gd > 0, 0, np.where(gd == 0, 1, 2)),
                          "over": ((df.FTHG + df.FTAG) > 2.5).astype(int).to_numpy()}, index=df.index)
    return pd.concat([df, extra], axis=1)


def q3(df: pd.DataFrame, prefix: str) -> np.ndarray:
    """Raw implied 1X2 probabilities of one book (NaN rows where it has no price)."""
    cols = [prefix + s for s in "HDA"]
    if not all(c in df.columns for c in cols):
        return np.full((len(df), 3), np.nan)
    o = df[cols].to_numpy(dtype=float)
    o[(o <= 1.0).any(axis=1)] = np.nan
    return 1.0 / o


def logloss(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    return -np.log(np.clip(p[np.arange(len(y)), y], 1e-12, 1))


def brier(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    return ((p - np.eye(p.shape[1])[y]) ** 2).sum(axis=1)


def se(x: np.ndarray) -> float:
    return float(np.std(x, ddof=1) / np.sqrt(len(x)))


# --------------------------------------------------------------------------- study: devig
def study_devig(df: pd.DataFrame) -> None:
    print("\n=== DEVIG: three-way 1X2, scored against results ===")
    for label, prefix in (("Pinnacle closing", "PSC"), ("Bet365 closing", "B365C"),
                          ("William Hill pre-match", "WH"), ("Bet365 pre-match", "B365"),
                          ("market average closing", "AvgC")):
        q = q3(df, prefix)
        ok = ~np.isnan(q).any(axis=1)
        q, y = q[ok], df.y3.to_numpy()[ok]
        hold = (1 - 1 / q.sum(axis=1)) * 100
        print(f"\n{label}: {len(q):,} matches, seasons {int(df.season[ok].min())}-{int(df.season[ok].max())}, "
              f"median hold {np.median(hold):.2f}%")
        base = logloss(devig_matrix(q, "multiplicative"), y)
        for m in ("multiplicative", "additive", "power", "shin"):
            p = devig_matrix(q, m)
            ll = logloss(p, y)
            print(f"  {m:<15} log loss {ll.mean():.5f}  Brier {brier(p, y).mean():.5f}  "
                  f"vs multiplicative {1e4 * (ll - base).mean():+.2f} (se {1e4 * se(ll - base):.2f}) x1e-4")
        # calibration by price band: every outcome is one observation
        pm = devig_matrix(q, "multiplicative")
        hit = np.eye(3)[y]
        bands = [(0, .05), (.05, .10), (.10, .20), (.20, .35), (.35, .50), (.50, .70), (.70, 1.01)]
        print("  calibration (mean probability minus how often it happened, percentage points):")
        print("    band of mult. prob      n      actual   mult    addit   power   shin")
        for lo, hi in bands:
            sel = (pm >= lo) & (pm < hi)
            if sel.sum() < 200:
                continue
            act = hit[sel].mean()
            row = [100 * (devig_matrix(q, m)[sel].mean() - act) for m in ("multiplicative", "additive", "power", "shin")]
            sd = 100 * np.sqrt(act * (1 - act) / sel.sum())
            print(f"    {lo:.2f}-{min(hi, 1):.2f}  {sel.sum():>9,}  {100 * act:6.2f}%  "
                  + "  ".join(f"{r:+6.2f}" for r in row) + f"   (se {sd:.2f})")
        # how far apart the methods are, by price
        d_pow = 100 * (devig_matrix(q, "power") - pm)
        d_shin = 100 * (devig_matrix(q, "shin") - pm)
        print("  size of the disagreement with multiplicative (percentage points of probability):")
        for lo, hi in bands:
            sel = (pm >= lo) & (pm < hi)
            if sel.sum() < 200:
                continue
            print(f"    {lo:.2f}-{min(hi, 1):.2f}  power mean {d_pow[sel].mean():+.2f} (p95 |d| {np.percentile(np.abs(d_pow[sel]), 95):.2f})"
                  f"   shin mean {d_shin[sel].mean():+.2f} (p95 |d| {np.percentile(np.abs(d_shin[sel]), 95):.2f})")

    print("\n=== DEVIG: two-way over/under 2.5 goals, scored against results ===")
    for label, a, b in (("Pinnacle closing", "PC>2.5", "PC<2.5"), ("Bet365 closing", "B365C>2.5", "B365C<2.5"),
                        ("Bet365 pre-match", "B365>2.5", "B365<2.5")):
        if a not in df.columns:
            continue
        o = df[[a, b]].to_numpy(dtype=float)
        ok = ~np.isnan(o).any(axis=1) & (o > 1).all(axis=1)
        q, y = 1 / o[ok], 1 - df.over.to_numpy()[ok]       # column 0 = over
        hold = (1 - 1 / q.sum(axis=1)) * 100
        print(f"\n{label}: {len(q):,} matches, median hold {np.median(hold):.2f}%")
        base = logloss(devig_matrix(q, "multiplicative"), y)
        for m in ("multiplicative", "additive", "power", "shin"):
            p = devig_matrix(q, m)
            ll = logloss(p, y)
            print(f"  {m:<15} log loss {ll.mean():.5f}  vs multiplicative {1e4 * (ll - base).mean():+.2f} "
                  f"(se {1e4 * se(ll - base):.2f}) x1e-4")
        pm = devig_matrix(q, "multiplicative")
        print(f"  shin vs additive, largest absolute gap: {np.abs(devig_matrix(q, 'shin') - devig_matrix(q, 'additive')).max():.2e}")
        print(f"  power vs multiplicative: mean |gap| {100 * np.abs(devig_matrix(q, 'power') - pm).mean():.3f} pp, "
              f"max {100 * np.abs(devig_matrix(q, 'power') - pm).max():.2f} pp; "
              f"shin vs multiplicative: mean |gap| {100 * np.abs(devig_matrix(q, 'shin') - pm).mean():.3f} pp, "
              f"max {100 * np.abs(devig_matrix(q, 'shin') - pm).max():.2f} pp")
        print(f"  price range in this sample: shortest side implied {100 * q.max():.0f}%, "
              f"share of markets with a side above 70%: {100 * (pm.max(axis=1) > .7).mean():.1f}%")


# --------------------------------------------------------------------------- study: sharp
def renorm(p: np.ndarray) -> np.ndarray:
    return p / p.sum(axis=1, keepdims=True)


def wmedian(stack: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted median along axis 0 of a (books, N, n) stack; w has one weight
    per book. The lower weighted median: the smallest value whose cumulative
    weight reaches half the total."""
    order = np.argsort(stack, axis=0)
    srt = np.take_along_axis(stack, order, axis=0)
    cw = np.cumsum(w[order], axis=0)
    idx = (cw >= w.sum() / 2 - 1e-12).argmax(axis=0)
    return np.take_along_axis(srt, idx[None], axis=0)[0]


def study_sharp(df: pd.DataFrame) -> None:
    y_all = df.y3.to_numpy()
    for title, books in (("PRE-MATCH prices", BOOKS_PRE), ("CLOSING prices", BOOKS_CLOSE)):
        P = {b: devig_matrix(q3(df, b), "power") for b in books}
        ok = np.all([~np.isnan(P[b]).any(axis=1) for b in books], axis=0)
        y = y_all[ok]
        P = {b: P[b][ok] for b in books}
        holds = {b: np.median((1 - 1 / q3(df, b)[ok].sum(axis=1)) * 100) for b in books}
        print(f"\n=== SHARP: {title}, 1X2, power de-vig, {ok.sum():,} matches quoted by all of {books}, "
              f"seasons {int(df.season[ok].min())}-{int(df.season[ok].max())} ===")
        ref = logloss(P[books[0]], y)
        for b in books:
            ll = logloss(P[b], y)
            print(f"  {b:<6} median hold {holds[b]:5.2f}%  log loss {ll.mean():.5f}  "
                  f"vs {books[0]} {1e4 * (ll - ref).mean():+6.2f} (se {1e4 * se(ll - ref):.2f}) x1e-4")
        stack = np.stack([P[b] for b in books])
        retail = stack[1:]
        est = {
            "sharp book alone": P[books[0]],
            "plain mean, all books": stack.mean(axis=0),
            "plain median, all books": renorm(np.median(stack, axis=0)),
            "retail mean (no sharp book)": retail.mean(axis=0),
            "retail median (no sharp book)": renorm(np.median(retail, axis=0)),
        }
        for w in (2, 3, 5):
            ww = np.array([w] + [1] * (len(books) - 1), dtype=float)
            est[f"weighted mean, sharp x{w}"] = (stack * ww[:, None, None]).sum(axis=0) / ww.sum()
            est[f"weighted median, sharp x{w}"] = renorm(wmedian(stack, ww))
        w4 = np.array([4] + [1] * (len(books) - 1), dtype=float)
        est["weighted median, sharp x4 (44% of the vote)"] = renorm(wmedian(stack, w4))
        hv = np.array([holds[b] for b in books])
        est["weighted median, weight 1/hold^2"] = renorm(wmedian(stack, 1 / hv ** 2))
        est["retail weighted median, weight 1/hold^2"] = renorm(wmedian(retail, 1 / hv[1:] ** 2))
        print("  ways of combining the books (scored against results; lower is better):")
        for k, p in est.items():
            ll = logloss(p, y)
            print(f"    {k:<44} log loss {ll.mean():.5f}  vs sharp alone {1e4 * (ll - ref).mean():+6.2f} "
                  f"(se {1e4 * se(ll - ref):.2f}) x1e-4")
        if title.startswith("PRE"):
            # how close does each pre-match estimate get to the sharp closing price?
            pc = devig_matrix(q3(df, "PSC"), "power")[ok]
            good = ~np.isnan(pc).any(axis=1)
            print(f"  distance to the Pinnacle CLOSING probability (RMSE, percentage points; {good.sum():,} matches):")
            for k, p in est.items():
                print(f"    {k:<44} {100 * np.sqrt(((p[good] - pc[good]) ** 2).mean()):.3f}")
            # the weight on the sharp book that scores best, fitted early and tested late
            seas = df.season.to_numpy()[ok]
            fit, test = seas <= 2017, seas >= 2018
            grid = np.round(np.arange(0, 1.0001, 0.05), 2)
            rm = retail.mean(axis=0)
            fit_ll = [logloss(w * P[books[0]][fit] + (1 - w) * rm[fit], y[fit]).mean() for w in grid]
            w_best = float(grid[int(np.argmin(fit_ll))])
            print(f"  linear pool w * sharp + (1 - w) * retail mean: best w on seasons <=2017 ({fit.sum():,} matches) = {w_best:.2f}")
            for w in (0.0, 0.5, w_best, 1.0):
                ll = logloss(w * P[books[0]][test] + (1 - w) * rm[test], y[test])
                base = logloss(P[books[0]][test], y[test])
                print(f"    tested on seasons >=2018 ({test.sum():,} matches): w={w:.2f} log loss {ll.mean():.5f} "
                      f"vs sharp alone {1e4 * (ll - base).mean():+.2f} (se {1e4 * se(ll - base):.2f}) x1e-4")

    # exchange vs Pinnacle, the two sharpest references the files carry
    for title, a, b in (("pre-match", "PS", "BFE"), ("closing", "PSC", "BFEC")):
        pa, pb = devig_matrix(q3(df, a), "power"), devig_matrix(q3(df, b), "power")
        ok = ~np.isnan(pa).any(axis=1) & ~np.isnan(pb).any(axis=1)
        if ok.sum() < 1000:
            continue
        y = y_all[ok]
        la, lb = logloss(pa[ok], y), logloss(pb[ok], y)
        hb = np.median((1 - 1 / q3(df, b)[ok].sum(axis=1)) * 100)
        ha = np.median((1 - 1 / q3(df, a)[ok].sum(axis=1)) * 100)
        avg = (pa[ok] + pb[ok]) / 2
        print(f"\n=== SHARP: Betfair Exchange vs Pinnacle, {title}, {ok.sum():,} matches, seasons "
              f"{int(df.season[ok].min())}-{int(df.season[ok].max())} ===")
        print(f"  Pinnacle  median hold {ha:.2f}%  log loss {la.mean():.5f}")
        print(f"  Betfair Exchange median hold {hb:.2f}% (before commission)  log loss {lb.mean():.5f}  "
              f"vs Pinnacle {1e4 * (lb - la).mean():+.2f} (se {1e4 * se(lb - la):.2f}) x1e-4")
        l2 = logloss(avg, y)
        print(f"  mean of the two  log loss {l2.mean():.5f}  vs Pinnacle {1e4 * (l2 - la).mean():+.2f} (se {1e4 * se(l2 - la):.2f}) x1e-4")
        print(f"  RMSE between the two: {100 * np.sqrt(((pa[ok] - pb[ok]) ** 2).mean()):.3f} pp")
    # this season's files carry no Pinnacle: how good are the closing references that remain?
    for label, b in (("market average closing (AvgC)", "AvgC"), ("Bet365 closing", "B365C"), ("Betfair Exchange closing", "BFEC")):
        pa, pb = devig_matrix(q3(df, "PSC"), "power"), devig_matrix(q3(df, b), "power")
        ok = ~np.isnan(pa).any(axis=1) & ~np.isnan(pb).any(axis=1)
        y = y_all[ok]
        la, lb = logloss(pa[ok], y), logloss(pb[ok], y)
        print(f"  closing reference check, {label}: {ok.sum():,} matches, log loss {lb.mean():.5f} vs Pinnacle closing "
              f"{1e4 * (lb - la).mean():+.2f} (se {1e4 * se(lb - la):.2f}) x1e-4, RMSE to Pinnacle closing "
              f"{100 * np.sqrt(((pa[ok] - pb[ok]) ** 2).mean()):.3f} pp")


# --------------------------------------------------------------------------- study: topdown
RETAIL = ["B365", "BW", "WH", "IW", "VC"]
EDGE_BANDS = [(-1, -.02), (-.02, 0), (0, .01), (.01, .02), (.02, .03), (.03, .05), (.05, .08), (.08, 9)]
ODDS_BANDS = [(1, 1.5), (1.5, 2), (2, 3), (3, 5), (5, 10), (10, 1000)]


def _table(edge, odds, ret, clv, bands, by, fmt):
    for lo, hi in bands:
        sel = (by >= lo) & (by < hi)
        n = int(sel.sum())
        if n < 100:
            print(f"    {fmt(lo, hi):<14} n={n:>7,} (too few)")
            continue
        r = ret[sel]
        print(f"    {fmt(lo, hi):<14} n={n:>7,}  mean odds {odds[sel].mean():6.2f}  claimed edge {100 * edge[sel].mean():+6.2f}%  "
              f"realised return {100 * r.mean():+6.2f}% (se {100 * se(r):.2f})  CLV {100 * np.nanmean(clv[sel]):+6.2f}%")


def study_topdown(df: pd.DataFrame) -> None:
    y_all = df.y3.to_numpy()
    books = ["PS"] + RETAIL
    Q = {b: q3(df, b) for b in books}
    ok = np.all([~np.isnan(Q[b]).any(axis=1) for b in books], axis=0)
    y = y_all[ok]
    Q = {b: Q[b][ok] for b in books}
    hit = np.eye(3)[y]
    retail_odds = np.stack([1 / Q[b] for b in RETAIL])               # (5, N, 3)
    best = retail_odds.max(axis=0)
    p_close = devig_matrix(q3(df, "PSC"), "power")[ok]               # NaN rows where no closing price
    ret = (best * hit - 1).ravel()
    odds = best.ravel()
    clv_all = (best * p_close - 1).ravel()
    print(f"\n=== TOPDOWN: bet the best of five retail books ({', '.join(RETAIL)}) on every 1X2 outcome, pre-match prices ===")
    print(f"  {ok.sum():,} matches, {ret.size:,} outcomes, seasons {int(df.season[ok].min())}-{int(df.season[ok].max())}; "
          f"CLV = best price x Pinnacle closing fair probability - 1")
    print(f"  betting every outcome at the best retail price: return {100 * ret.mean():+.2f}% (se {100 * se(ret):.2f})")
    stack = np.stack([devig_matrix(Q[b], "power") for b in books])
    fairs = {
        "Pinnacle alone, power de-vig": stack[0],
        "Pinnacle alone, multiplicative de-vig": devig_matrix(Q["PS"], "multiplicative"),
        "weighted median, sharp x4, power": renorm(wmedian(stack, np.array([4, 1, 1, 1, 1, 1.0]))),
        "retail median only (no sharp book), power": renorm(np.median(stack[1:], axis=0)),
        "retail median only, multiplicative": renorm(np.median(np.stack([devig_matrix(Q[b], "multiplicative") for b in RETAIL]), axis=0)),
    }
    for name, pf in fairs.items():
        edge = (pf * best - 1).ravel()
        print(f"\n  fair price = {name}")
        print("   by claimed edge:")
        _table(edge, odds, ret, clv_all, EDGE_BANDS, edge, lambda lo, hi: f"{100 * lo:+.0f}..{100 * hi:+.0f}%" if hi < 9 and lo > -1 else (f">= {100 * lo:+.0f}%" if hi >= 9 else f"< {100 * hi:+.0f}%"))
        for thr in (0.01, 0.02):
            sel = edge >= thr
            print(f"   by price, claimed edge >= {100 * thr:.0f}% ({int(sel.sum()):,} bets, return {100 * ret[sel].mean():+.2f}% "
                  f"(se {100 * se(ret[sel]):.2f}), claimed {100 * edge[sel].mean():+.2f}%, CLV {100 * np.nanmean(clv_all[sel]):+.2f}%):")
            _table(edge[sel], odds[sel], ret[sel], clv_all[sel], ODDS_BANDS, odds[sel], lambda lo, hi: f"{lo:g}-{hi:g}" if hi < 1000 else f"{lo:g}+")
    # how wrong is the fair price itself? (what fractional Kelly has to absorb)
    pf = fairs["weighted median, sharp x4, power"]
    good = ~np.isnan(p_close).any(axis=1)
    d = (pf[good] - p_close[good]).ravel()
    print(f"\n  pre-match fair probability minus Pinnacle closing fair probability ({good.sum():,} matches): "
          f"sd {100 * d.std():.2f} pp, 95th pct |d| {100 * np.percentile(np.abs(d), 95):.2f} pp")
    e = (pf * best - 1).ravel()
    for lo, hi in ((0.01, 0.03), (0.03, 0.06), (0.06, 9)):
        sel = (e >= lo) & (e < hi) & ~np.isnan(clv_all)
        print(f"    claimed edge {100 * lo:.0f}%+ (n={int(sel.sum()):,}): mean claimed {100 * e[sel].mean():.2f}%, mean CLV {100 * clv_all[sel].mean():.2f}%, "
              f"sd of CLV {100 * clv_all[sel].std():.2f}%, share with positive CLV {100 * (clv_all[sel] > 0).mean():.0f}%, "
              f"realised {100 * ret[sel].mean():+.2f}% (se {100 * se(ret[sel]):.2f})")


# --------------------------------------------------------------------------- study: disperse
def study_disperse(df: pd.DataFrame) -> None:
    books = ["PS"] + RETAIL
    Q = {b: q3(df, b) for b in books}
    ok = np.all([~np.isnan(Q[b]).any(axis=1) for b in books], axis=0)
    y = df.y3.to_numpy()[ok]
    hit = np.eye(3)[y]
    raw = np.stack([Q[b][ok] for b in books])                        # raw implied, with margin
    lg = np.log(raw / (1 - raw))
    med = np.median(lg, axis=0)
    dev = lg - med                                                   # (6, N, 3), logit units
    qmed = np.median(raw, axis=0)
    print(f"\n=== DISPERSE: one book's price against the median of six, pre-match 1X2, {ok.sum():,} matches ===")
    print("  logit(raw implied) minus the six-book median, pooled over books (negative = longer price than the pack):")
    bands = [(0, .10), (.10, .25), (.25, .50), (.50, .75), (.75, 1.01)]
    for lo, hi in bands:
        sel = np.broadcast_to((qmed >= lo) & (qmed < hi), dev.shape)
        x = dev[sel]
        print(f"    median implied {lo:.2f}-{min(hi, 1):.2f}: n={x.size:>9,}  sd {x.std():.3f}  1st pct {np.percentile(x, 1):+.3f}  "
              f"0.5th pct {np.percentile(x, .5):+.3f}  0.1th pct {np.percentile(x, .1):+.3f}")
    # the best retail price against the retail pack
    r_odds = 1 / raw[1:]
    best = r_odds.max(axis=0)
    second = np.sort(r_odds, axis=0)[-2]
    medo = np.median(r_odds, axis=0)
    gap_med = np.log(best - 1) - np.log(medo - 1)                    # logit gap, best vs median
    print("  best retail price against the retail median, logit gap (ln((best-1)/(median-1))):")
    for lo, hi in bands:
        sel = (qmed >= lo) & (qmed < hi)
        x = gap_med[sel]
        print(f"    median implied {lo:.2f}-{min(hi, 1):.2f}: median {np.median(x):.3f}  95th {np.percentile(x, 95):.3f}  "
              f"99th {np.percentile(x, 99):.3f}  99.5th {np.percentile(x, 99.5):.3f}")
    allgap = gap_med.ravel()
    print(f"    all prices: 95th {np.percentile(allgap, 95):.3f}  99th {np.percentile(allgap, 99):.3f}  99.5th {np.percentile(allgap, 99.5):.3f}")
    # do far-out best prices pay?
    pf = devig_matrix(Q["PS"][ok], "power")
    p_close = devig_matrix(q3(df, "PSC"), "power")[ok]
    ret = (best * hit - 1).ravel()
    edge = (pf * best - 1).ravel()
    clv_all = (best * p_close - 1).ravel()
    print("  return of the best retail price by how far it sits from the retail median (all outcomes; then claimed edge >= 2% only):")
    for lo, hi in ((0, .05), (.05, .10), (.10, .15), (.15, .25), (.25, 9)):
        sel = (allgap >= lo) & (allgap < hi)
        s2 = sel & (edge >= .02)
        line = (f"    gap {lo:.2f}-{hi if hi < 9 else 'up'}: n={int(sel.sum()):>7,} return {100 * ret[sel].mean():+6.2f}% (se {100 * se(ret[sel]):.2f}) "
                f"CLV {100 * np.nanmean(clv_all[sel]):+5.2f}%")
        if s2.sum() >= 100:
            line += (f" | edge>=2%: n={int(s2.sum()):>6,} claimed {100 * edge[s2].mean():+5.2f}% return {100 * ret[s2].mean():+6.2f}% "
                     f"(se {100 * se(ret[s2]):.2f}) CLV {100 * np.nanmean(clv_all[s2]):+5.2f}%")
        print(line)
    # the same question in the units the engine uses: raw implied probability points beyond the median of the OTHER books
    q_r = raw[1:]                                                    # (5, N, 3) retail implied
    arg = q_r.argmin(axis=0)                                         # which retail book has the best price
    srt = np.sort(q_r, axis=0)                                       # ascending implied = best price first
    gap_pts = 100 * (np.median(srt[1:], axis=0) - srt[0]).ravel()    # median of the other four minus the best
    fair_w = renorm(wmedian(np.stack([devig_matrix(Q[b][ok], "power") for b in books]), np.array([4.0, 1, 1, 1, 1, 1])))
    e_w = (fair_w * best - 1).ravel()
    val = (e_w >= .02) & ((fair_w.ravel() - 1 / best.ravel()) >= .01) & (best.ravel() <= 10)
    print(f"  best retail price, implied probability points beyond the median of the other four books: 95th {np.percentile(gap_pts, 95):.2f}, "
          f"99th {np.percentile(gap_pts, 99):.2f}, 99.5th {np.percentile(gap_pts, 99.5):.2f}, 99.9th {np.percentile(gap_pts, 99.9):.2f}")
    print(f"  the {int(val.sum()):,} bets the proposed rule selects, by that gap:")
    for lo, hi in ((0, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 8), (8, 99)):
        sel = val & (gap_pts >= lo) & (gap_pts < hi)
        if sel.sum() < 30:
            print(f"    {lo}-{hi if hi < 99 else 'up'} points: n={int(sel.sum())} (too few)")
            continue
        print(f"    {lo}-{hi if hi < 99 else 'up'} points: n={int(sel.sum()):>5,}  mean odds {best.ravel()[sel].mean():.2f}  claimed {100 * e_w[sel].mean():+6.2f}%  "
              f"realised {100 * ret[sel].mean():+6.2f}% (se {100 * se(ret[sel]):.2f})  CLV {100 * np.nanmean(clv_all[sel]):+6.2f}%")
    for thr in (4.5, 6.0, 8.0):
        sel = val & (gap_pts > thr)
        print(f"    beyond {thr:g} points: {int(sel.sum()):,} of the selected bets ({100 * sel.sum() / val.sum():.1f}%), "
              f"{100 * (gap_pts > thr).mean():.2f}% of all best prices")
    # sharp book against the retail median: the sanity check on the anchor
    pr = renorm(np.median(np.stack([devig_matrix(Q[b][ok], "power") for b in RETAIL]), axis=0))
    d = np.abs(pf - pr).ravel()
    print(f"  |Pinnacle fair - retail median fair|: median {100 * np.median(d):.2f} pp, 95th {100 * np.percentile(d, 95):.2f}, "
          f"99th {100 * np.percentile(d, 99):.2f}, 99.9th {100 * np.percentile(d, 99.9):.2f} pp")
    # hold of the market at best prices
    bb = (1 / np.stack([1 / raw[i] for i in range(len(books))]).max(axis=0)).sum(axis=1)
    print(f"  hold at the best price of all six books: median {100 * (1 - 1 / np.median(bb)):.2f}%, "
          f"share of matches where the best prices form an arbitrage: {100 * (bb < 1).mean():.2f}%")


# --------------------------------------------------------------------------- study: policy
def _report(name, sel, edge, odds, ret, clv):
    n = int(sel.sum())
    if n < 50:
        print(f"  {name}: n={n} (too few)")
        return
    print(f"  {name}: n={n:,} bets, mean odds {odds[sel].mean():.2f}, claimed {100 * edge[sel].mean():+.2f}%, "
          f"realised {100 * ret[sel].mean():+.2f}% (se {100 * se(ret[sel]):.2f}), CLV {100 * np.nanmean(clv[sel]):+.2f}%")


def min_edge(odds: np.ndarray) -> np.ndarray:
    """A stepped bar tried on the way (2% below odds 3, 3% from 3 to 5, 5% from 5
    to 10, no bet above 10). The bars study compares it with the rule adopted."""
    return np.where(odds < 3, .02, np.where(odds < 5, .03, np.where(odds <= 10, .05, np.inf)))


def study_policy(df: pd.DataFrame) -> None:
    y_all = df.y3.to_numpy()
    for title, sharp, retail, close in (("PRE-MATCH prices 2012-2023", "PS", RETAIL, "PSC"),
                                        ("CLOSING prices 2019-2023", "PSC", [b + "C" for b in RETAIL], "PSC")):
        books = [sharp] + retail
        Q = {b: q3(df, b) for b in books}
        ok = np.all([~np.isnan(Q[b]).any(axis=1) for b in books], axis=0)
        y = y_all[ok]
        Q = {b: Q[b][ok] for b in books}
        hit = np.eye(3)[y]
        r_odds = np.stack([1 / Q[b] for b in retail])
        best = r_odds.max(axis=0)
        p_close = devig_matrix(q3(df, close), "power")[ok]
        ret, odds, clv = (best * hit - 1).ravel(), best.ravel(), (best * p_close - 1).ravel()
        print(f"\n=== POLICY: {title}, {ok.sum():,} matches, best of five retail books ===")
        # the rule in production today, market part only
        cur = renorm(np.median(np.stack([devig_matrix(Q[b], "multiplicative") for b in retail]), axis=0))
        e = (cur * best - 1).ravel()
        _report("today's rule, market part only (proportional de-vig, plain median, bar 1% / 2.5% under p=0.25)",
                e > np.where(cur.ravel() < .25, .025, .01), e, odds, ret, clv)
        stack = np.stack([devig_matrix(Q[b], "power") for b in books])
        anchored = renorm(wmedian(stack, np.array([4.0] + [1.0] * len(retail))))
        e2 = (anchored * best - 1).ravel()
        sel2 = (e2 >= .02) & (anchored.ravel() - 1 / odds >= .010) & (odds <= 10)
        _report("proposed rule (power de-vig, sharp-weighted median, edge >= 2% and >= 1.0 point, nothing above odds 10)", sel2, e2, odds, ret, clv)
        noshp = renorm(np.median(stack[1:], axis=0))
        e3 = (noshp * best - 1).ravel()
        _report("the same bar with NO sharp book in the payload (retail median as the fair price)",
                (e3 >= .02) & (noshp.ravel() - 1 / odds >= .010) & (odds <= 10), e3, odds, ret, clv)
        _report("proposed rule with NO sharp book (edge >= 2% and >= 1.5 points, nothing above odds 5)",
                (e3 >= .02) & (noshp.ravel() - 1 / odds >= .015) & (odds <= 5), e3, odds, ret, clv)
        if title.startswith("PRE"):
            # growth-optimal multiple of full Kelly on the bets the proposed rule selects
            f_full = np.clip(e2 / (odds - 1), 0, None)
            idx = np.flatnonzero(sel2)
            mults = np.array([.1, .2, .25, .3, .4, .5, .75, 1.0, 1.5])
            print(f"  mean log growth per bet (x1e-4) at multiples of full Kelly, on the {idx.size:,} bets of the proposed rule:")

            def growth(ix):
                return np.array([np.log1p(m * f_full[ix] * ret[ix]).mean() for m in mults])
            g = growth(idx)
            boots = np.array([growth(RNG.choice(idx, idx.size)) for _ in range(400)])
            for m, gv, lo, hi in zip(mults, g, np.percentile(boots, 5, axis=0), np.percentile(boots, 95, axis=0)):
                print(f"    {m:4.2f} x Kelly: {1e4 * gv:+7.2f}  (90% interval {1e4 * lo:+7.2f} .. {1e4 * hi:+7.2f})  "
                      f"mean stake {100 * (m * f_full[idx]).mean():.2f}% of bankroll, largest {100 * (m * f_full[idx]).max():.1f}%")
            best_m = mults[boots.argmax(axis=1)]
            print(f"    best multiple across 400 resamples: median {np.median(best_m):.2f}, share of resamples where the best is <= 0.5: "
                  f"{100 * (best_m <= .5).mean():.0f}%, where full Kelly loses money: {100 * (boots[:, 7] < 0).mean():.0f}%")
            # raw implied probability gap of the best retail price to the retail median, in points
            gap = (np.median(1 / r_odds, axis=0) - 1 / best).ravel() * 100
            print(f"  best retail price vs retail median, raw implied probability gap (points): median {np.median(gap):.2f}, "
                  f"95th {np.percentile(gap, 95):.2f}, 99th {np.percentile(gap, 99):.2f}, 99.5th {np.percentile(gap, 99.5):.2f}, "
                  f"99.9th {np.percentile(gap, 99.9):.2f}")
            qm = np.median(1 / r_odds, axis=0).ravel()
            for lo, hi in ((0, .10), (.10, .25), (.25, .50), (.50, .75), (.75, 1.01)):
                b = (qm >= lo) & (qm < hi)
                print(f"    median implied {lo:.2f}-{min(hi, 1):.2f}: 99th {np.percentile(gap[b], 99):.2f}, 99.5th {np.percentile(gap[b], 99.5):.2f} points")
            # how many value rows share a match (the correlation rule)
            per_match = sel2.reshape(-1, 3).sum(axis=1)
            print(f"  matches with at least one bet under the proposed rule: {int((per_match > 0).sum()):,}; "
                  f"with two or more outcomes of the SAME match flagged: {int((per_match > 1).sum()):,}")
            raw_d = df.Date[ok].astype(str)
            dates = pd.to_datetime(raw_d, format="%d/%m/%Y", errors="coerce")
            dates = dates.fillna(pd.to_datetime(raw_d, format="%d/%m/%y", errors="coerce")).to_numpy()
            d3 = np.repeat(dates, 3)[sel2]
            stake = (0.25 * f_full)[sel2] * 100
            day = pd.Series(stake).groupby(pd.Series(d3).values).agg(["sum", "count"])
            print(f"  quarter-Kelly stakes summed per calendar day: {len(day):,} betting days, median {day['sum'].median():.2f}% of bankroll, "
                  f"95th pct {day['sum'].quantile(.95):.2f}%, max {day['sum'].max():.2f}% (bets per day: median {day['count'].median():.0f}, "
                  f"95th pct {day['count'].quantile(.95):.0f}); single stake: median {np.median(stake):.2f}%, 95th {np.percentile(stake, 95):.2f}%, "
                  f"99th {np.percentile(stake, 99):.2f}%, max {stake.max():.2f}%")
            print(f"  share of quarter-Kelly stakes above 2%: {100 * (stake > 2).mean():.1f}%, above 3%: {100 * (stake > 3).mean():.1f}%; "
                  f"share of betting days above 10% in total: {100 * (day['sum'] > 10).mean():.1f}%")
            # out of sample: the bar and the odds limit were chosen looking at all seasons, so show both halves
            seas3 = np.repeat(df.season.to_numpy()[ok], 3)
            _report("proposed rule, seasons 2012-2017 only", sel2 & (seas3 <= 2017), e2, odds, ret, clv)
            _report("proposed rule, seasons 2018-2023 only", sel2 & (seas3 >= 2018), e2, odds, ret, clv)
            # bankroll walked day by day through the real results
            match_id = np.repeat(np.arange(ok.sum()), 3)
            bets = pd.DataFrame({"day": np.repeat(dates, 3)[sel2], "match": match_id[sel2], "f": f_full[sel2], "ret": ret[sel2]})
            bets = bets.sort_values(["day", "match", "f"], ascending=[True, True, False]).drop_duplicates(["day", "match"])
            print(f"  bankroll walked day by day through the {len(bets):,} bets (one stake per match), stakes sized on the bankroll at the start of each day:")
            for mult, cap, daycap in ((1.0, None, None), (0.5, None, None), (0.25, None, None), (0.25, .03, .10), (0.25, .02, .10), (0.25, .02, .06)):
                bank, peak, mdd, worst = 1.0, 1.0, 0.0, 0.0
                for _, g in bets.groupby("day", sort=True):
                    st = mult * g.f.to_numpy()
                    if cap:
                        st = np.minimum(st, cap)
                    if daycap and st.sum() > daycap:
                        st = st * daycap / st.sum()
                    chg = float((st * g.ret.to_numpy()).sum())
                    worst = min(worst, chg)
                    bank *= 1 + chg
                    peak = max(peak, bank)
                    mdd = max(mdd, 1 - bank / peak)
                tag = f"{mult:g} x Kelly" + (f", cap {100 * cap:g}% a bet, {100 * daycap:g}% a day" if cap else ", no caps")
                print(f"    {tag:<44} bankroll x{bank:8.2f} over 12 seasons, deepest drawdown {100 * mdd:5.1f}%, worst single day {100 * worst:+.1f}%")


# --------------------------------------------------------------------------- study: drift
def study_drift(df: pd.DataFrame) -> None:
    """Is the sharp book still the sharp book? Season by season."""
    y_all = df.y3.to_numpy()
    print("\n=== DRIFT: Pinnacle against Bet365 and the market average, season by season (1X2, power de-vig) ===")
    for title, ps, b365, avg in (("pre-match", "PS", "B365", "Avg"), ("closing", "PSC", "B365C", "AvgC")):
        print(f"  {title}: log loss difference x1e-4 (positive = worse than Pinnacle), paired on the same matches")
        P = {b: devig_matrix(q3(df, b), "power") for b in (ps, b365, avg)}
        for lo, hi in ((2012, 2015), (2016, 2018), (2019, 2021), (2022, 2023), (2024, 2024), (2025, 2025)):
            ok = (df.season.to_numpy() >= lo) & (df.season.to_numpy() <= hi)
            ok &= np.all([~np.isnan(P[b]).any(axis=1) for b in (ps, b365)], axis=0)
            if ok.sum() < 500:
                print(f"    {lo}-{hi}: fewer than 500 matches with both books")
                continue
            y = y_all[ok]
            lp, lb = logloss(P[ps][ok], y), logloss(P[b365][ok], y)
            hold = np.median((1 - 1 / q3(df, ps)[ok].sum(axis=1)) * 100)
            line = (f"    {lo}-{hi}: n={ok.sum():>6,}  Pinnacle hold {hold:.2f}%  Bet365 {1e4 * (lb - lp).mean():+6.2f} (se {1e4 * se(lb - lp):.2f})")
            ok2 = ok & ~np.isnan(P[avg]).any(axis=1)
            if ok2.sum() >= 500:
                la, lp2 = logloss(P[avg][ok2], y_all[ok2]), logloss(P[ps][ok2], y_all[ok2])
                line += f"  market average {1e4 * (la - lp2).mean():+6.2f} (se {1e4 * se(la - lp2):.2f})"
            print(line)


# --------------------------------------------------------------------------- study: twoway
def american(a: np.ndarray) -> np.ndarray:
    a = np.asarray(a, dtype=float)
    return np.where(a > 0, 1 + a / 100, 1 + 100 / -a)


def _score_twoway(label: str, odds: np.ndarray, y: np.ndarray) -> None:
    """odds is (N, 2) decimal, y is the index of the side that won."""
    ok = ~np.isnan(odds).any(axis=1) & (odds > 1).all(axis=1)
    odds, y = odds[ok], y[ok]
    q = 1 / odds
    live = q.sum(axis=1) > 1 + 1e-9                           # a margin to remove
    q, y = q[live], y[live]
    hold = (1 - 1 / q.sum(axis=1)) * 100
    pm = devig_matrix(q, "multiplicative")
    print(f"\n{label}: {len(q):,} markets, median hold {np.median(hold):.2f}%, "
          f"share with a side above 70%: {100 * (pm.max(axis=1) > .7).mean():.1f}%")
    base = logloss(pm, y)
    for m in ("multiplicative", "additive", "power", "shin"):
        ll = logloss(devig_matrix(q, m), y)
        print(f"  {m:<15} log loss {ll.mean():.5f}  vs multiplicative {1e4 * (ll - base).mean():+.2f} (se {1e4 * se(ll - base):.2f}) x1e-4")
    pa = logloss(devig_matrix(q, "power"), y) - logloss(devig_matrix(q, "additive"), y)
    print(f"  power against additive (= Shin), paired: {1e4 * pa.mean():+.2f} (se {1e4 * se(pa):.2f}) x1e-4")
    hit = np.eye(2)[y]
    bands = [(0, .10), (.10, .20), (.20, .35), (.35, .50), (.50, .65), (.65, .80), (.80, .90), (.90, 1.01)]
    print("  calibration by price band (mean probability minus how often it happened, points):")
    print("    band of mult. prob      n     actual    mult   addit/shin  power")
    for lo, hi in bands:
        sel = (pm >= lo) & (pm < hi)
        if sel.sum() < 150:
            continue
        act = hit[sel].mean()
        row = [100 * (devig_matrix(q, m)[sel].mean() - act) for m in ("multiplicative", "additive", "power")]
        print(f"    {lo:.2f}-{min(hi, 1):.2f}  {sel.sum():>8,}  {100 * act:6.2f}%  " + "   ".join(f"{r:+6.2f}" for r in row)
              + f"   (se {100 * np.sqrt(act * (1 - act) / sel.sum()):.2f})")
    d_pow = 100 * np.abs(devig_matrix(q, "power") - pm).max(axis=1)
    d_add = 100 * np.abs(devig_matrix(q, "additive") - pm).max(axis=1)
    fav = pm.max(axis=1)
    print("  gap to multiplicative by favourite's price (points of probability, mean and 95th pct):")
    for lo, hi in ((.5, .6), (.6, .7), (.7, .8), (.8, .9), (.9, 1.01)):
        sel = (fav >= lo) & (fav < hi)
        if sel.sum() < 100:
            continue
        print(f"    favourite {lo:.1f}-{min(hi, 1):.1f}: n={sel.sum():>6,}  power {d_pow[sel].mean():.2f} / {np.percentile(d_pow[sel], 95):.2f}"
              f"   additive (= Shin) {d_add[sel].mean():.2f} / {np.percentile(d_add[sel], 95):.2f}")


def _nfl_games() -> pd.DataFrame | None:
    for p in (os.environ.get("NFL_GAMES"), os.path.join(ROOT, "data", "nfl", "games.csv"),
              os.path.join(tempfile.gettempdir(), "nflverse_games.csv")):
        if p and os.path.exists(p):
            return pd.read_csv(p, low_memory=False)
    dest = os.path.join(tempfile.gettempdir(), "nflverse_games.csv")
    try:
        urllib.request.urlretrieve("https://github.com/nflverse/nfldata/raw/master/data/games.csv", dest)
        return pd.read_csv(dest, low_memory=False)
    except Exception as e:                                    # no network: say so, skip
        print(f"\nNFL: games file not found and the download failed ({e})")
        return None


def _tennis() -> pd.DataFrame | None:
    d = os.environ.get("TENNIS_ODDS_DIR") or os.path.join(ROOT, "data", "tennis", "odds")
    files = sorted(glob.glob(os.path.join(d, "*.csv")))
    if not files:
        print("\nTennis: no tennis-data.co.uk csv files (set TENNIS_ODDS_DIR); skipped")
        return None
    t = pd.concat([pd.read_csv(f, encoding="latin-1") for f in files], ignore_index=True)
    return t[t.Comment == "Completed"]                        # retirements and walkovers settle differently by book


def study_twoway(_df: pd.DataFrame) -> None:
    print("\n=== TWOWAY: de-vig methods on two-way markets with heavy favourites, scored against results ===")
    lines = pd.read_csv(os.path.join(ROOT, "data", "nba", "lines.csv"))
    games = pd.read_csv(os.path.join(ROOT, "data", "nba", "games.csv"))
    x = lines.merge(games[["espn_id", "hs", "as_"]], on="espn_id").dropna(subset=["ml_home", "ml_away", "hs", "as_"])
    tips = sorted(str(v)[:10] for v in x.tip_utc.dropna())
    nba_o, nba_y = np.c_[american(x.ml_home), american(x.ml_away)], (x.hs < x.as_).astype(int).to_numpy()
    _score_twoway(f"NBA moneyline, ESPN closing line ({', '.join(sorted(set(x.provider.astype(str))))}), tip-offs {tips[0]} to {tips[-1]}",
                  nba_o, nba_y)
    g = _nfl_games()
    if g is not None:
        m = g.dropna(subset=["home_moneyline", "away_moneyline", "result"])
        m = m[m.result != 0]                                  # a tie voids the moneyline
        nfl_o, nfl_y = np.c_[american(m.home_moneyline), american(m.away_moneyline)], (m.result < 0).astype(int).to_numpy()
        _score_twoway(f"NFL moneyline, nflverse games file, seasons {int(m.season.min())}-{int(m.season.max())}", nfl_o, nfl_y)
        _score_twoway("NBA and NFL moneylines pooled", np.r_[nba_o, nfl_o], np.r_[nba_y, nfl_y])
    cfb_l, cfb_g = os.path.join(ROOT, "data", "cfb", "lines.csv"), os.path.join(ROOT, "data", "cfb", "games.csv")
    if os.path.exists(cfb_l) and os.path.exists(cfb_g):
        c = pd.read_csv(cfb_l).merge(pd.read_csv(cfb_g)[["espn_id", "season", "hs", "as_"]], on="espn_id")
        c = c.dropna(subset=["home_ml", "away_ml", "hs", "as_"])
        c = c[(c.home_ml != 0) & (c.away_ml != 0) & (c.hs != c.as_)]
        _score_twoway(f"College football moneyline, ESPN-listed line in data/cfb/lines.csv, seasons {int(c.season.min())}-{int(c.season.max())}",
                      np.c_[american(c.home_ml), american(c.away_ml)], (c.hs < c.as_).astype(int).to_numpy())
    t = _tennis()
    if t is None:
        return
    for label, a, b in (("Pinnacle", "PSW", "PSL"), ("Bet365", "B365W", "B365L"), ("market average", "AvgW", "AvgL")):
        o = t[[a, b]].apply(pd.to_numeric, errors="coerce").to_numpy()
        # the file lists the winner first: shuffle the sides so the answer is not in the column order
        flip = RNG.random(len(o)) < .5
        o2 = np.where(flip[:, None], o[:, ::-1], o)
        _score_twoway(f"Tennis match winner, {label}, completed ATP and WTA matches {t.Date.iloc[0]} to {t.Date.iloc[-1]}", o2, flip.astype(int))
    # which tennis price predicts best? paired on the matches all three sources priced, power de-vig
    o = t[["PSW", "PSL", "B365W", "B365L", "AvgW", "AvgL"]].apply(pd.to_numeric, errors="coerce").dropna()
    o = o[(o > 1).all(axis=1)]
    flip = RNG.random(len(o)) < .5
    yy = flip.astype(int)

    def fair(a, b, method="power"):
        oo = o[[a, b]].to_numpy()
        return devig_matrix(1 / np.where(flip[:, None], oo[:, ::-1], oo), method)
    ps_p, b_p, avg_p = fair("PSW", "PSL"), fair("B365W", "B365L"), fair("AvgW", "AvgL")
    ref = logloss(ps_p, yy)
    print(f"\n  SHARP on tennis: {len(o):,} completed matches priced by Pinnacle, Bet365 and the market average, power de-vig")
    for name, pp in (("Pinnacle", ps_p), ("Bet365", b_p), ("market average", avg_p), ("mean of Pinnacle and Bet365", (ps_p + b_p) / 2),
                     ("mean of Pinnacle and market average", (ps_p + avg_p) / 2)):
        ll = logloss(pp, yy)
        print(f"    {name:<36} log loss {ll.mean():.5f}  vs Pinnacle {1e4 * (ll - ref).mean():+.2f} (se {1e4 * se(ll - ref):.2f}) x1e-4")
    print(f"    |Pinnacle fair - Bet365 fair|: median {100 * np.median(np.abs(ps_p - b_p)[:, 0]):.2f} points, "
          f"95th {100 * np.percentile(np.abs(ps_p - b_p)[:, 0], 95):.2f}, 99th {100 * np.percentile(np.abs(ps_p - b_p)[:, 0], 99):.2f}")
    # top-down on tennis: one sharp book (Pinnacle) prices the match, one retail book (Bet365) is the price you take
    o = t[["PSW", "PSL", "B365W", "B365L"]].apply(pd.to_numeric, errors="coerce").dropna()
    o = o[(o > 1).all(axis=1)]
    ps, b365 = o[["PSW", "PSL"]].to_numpy(), o[["B365W", "B365L"]].to_numpy()
    won = np.zeros((len(o), 2)); won[:, 0] = 1
    print(f"\n  TOP-DOWN on tennis: take the Bet365 price when it beats the Pinnacle fair price ({len(o):,} completed matches, {2 * len(o):,} sides)")
    ret_all = (b365 * won - 1).ravel()
    print(f"    every side at Bet365: return {100 * ret_all.mean():+.2f}% (se {100 * se(ret_all):.2f})")
    for m in ("multiplicative", "power", "additive"):
        pf = devig_matrix(1 / ps, m)
        edge, odds = (pf * b365 - 1).ravel(), b365.ravel()
        for name, sel in (("edge >= 2%, any price", edge >= .02),
                          ("bar 2/3/5% by price, nothing above 10", edge >= min_edge(odds)),
                          ("edge >= 2% and one point of probability, nothing above 10",
                           (edge >= .02) & (pf.ravel() - 1 / odds >= .01) & (odds <= 10))):
            n = int(sel.sum())
            if n < 50:
                print(f"    {m:<14} {name}: n={n} (too few)")
                continue
            r = ret_all[sel]
            print(f"    {m:<14} {name}: n={n:,} mean odds {odds[sel].mean():.2f} claimed {100 * edge[sel].mean():+.2f}% "
                  f"realised {100 * r.mean():+.2f}% (se {100 * se(r):.2f})")
    pf = devig_matrix(1 / ps, "power")
    edge, odds = (pf * b365 - 1).ravel(), b365.ravel()
    print("    by price, Pinnacle fair by power, edge >= 2%:")
    for lo, hi in ODDS_BANDS:
        sel = (edge >= .02) & (odds >= lo) & (odds < hi)
        if sel.sum() < 50:
            print(f"      {lo:g}-{hi if hi < 1000 else 'up'}: n={int(sel.sum())} (too few)")
            continue
        print(f"      {lo:g}-{hi if hi < 1000 else 'up'}: n={int(sel.sum()):>5,} claimed {100 * edge[sel].mean():+.2f}% "
              f"realised {100 * ret_all[sel].mean():+.2f}% (se {100 * se(ret_all[sel]):.2f})")


# --------------------------------------------------------------------------- study: bars
def study_bars(df: pd.DataFrame) -> None:
    """Ways of setting the minimum edge, on the same pre-match soccer bets as the policy study."""
    y_all = df.y3.to_numpy()
    books = ["PS"] + RETAIL
    Q = {b: q3(df, b) for b in books}
    ok = np.all([~np.isnan(Q[b]).any(axis=1) for b in books], axis=0)
    y = y_all[ok]
    Q = {b: Q[b][ok] for b in books}
    hit = np.eye(3)[y]
    best = np.stack([1 / Q[b] for b in RETAIL]).max(axis=0)
    p_close = devig_matrix(q3(df, "PSC"), "power")[ok]
    ret, odds, clv = (best * hit - 1).ravel(), best.ravel(), (best * p_close - 1).ravel()
    stack = np.stack([devig_matrix(Q[b], "power") for b in books])
    seas3 = np.repeat(df.season.to_numpy()[ok], 3)
    print(f"\n=== BARS: minimum-edge rules on the same bets ({ok.sum():,} matches, best of five retail books, pre-match, seasons "
          f"{int(df.season[ok].min())}-{int(df.season[ok].max())}) ===")
    for anchor, pf in (("sharp-weighted median (sharp book present)", renorm(wmedian(stack, np.array([4.0, 1, 1, 1, 1, 1])))),
                       ("retail median (no sharp book)", renorm(np.median(stack[1:], axis=0)))):
        e, p = (pf * best - 1).ravel(), pf.ravel()
        gap = p - 1 / odds                                    # points of probability past break-even
        print(f"  fair price = {anchor}")
        rules = {
            "flat 1%": e >= .01,
            "flat 2%": e >= .02,
            "flat 3%": e >= .03,
            "steps 2/3/5% by price, nothing above 10": e >= min_edge(odds),
            "2% and 1.0 point of probability, nothing above 10": (e >= .02) & (gap >= .010) & (odds <= 10),
            "2% and 1.5 points of probability, nothing above 10": (e >= .02) & (gap >= .015) & (odds <= 10),
            "2% and 1.0 point, nothing above 5": (e >= .02) & (gap >= .010) & (odds <= 5),
            "2% and 1.5 points, nothing above 5": (e >= .02) & (gap >= .015) & (odds <= 5),
            "2% and 2.0 points, nothing above 10": (e >= .02) & (gap >= .020) & (odds <= 10),
            "2% and 1.0 point, nothing above 3": (e >= .02) & (gap >= .010) & (odds <= 3),
        }
        for name, sel in rules.items():
            a, b = sel & (seas3 <= 2017), sel & (seas3 >= 2018)
            print(f"    {name:<52} n={int(sel.sum()):>6,} odds {odds[sel].mean():5.2f} claimed {100 * e[sel].mean():+5.2f}% "
                  f"realised {100 * ret[sel].mean():+6.2f}% (se {100 * se(ret[sel]):.2f}) CLV {100 * np.nanmean(clv[sel]):+5.2f}% | "
                  f"2012-17 {100 * ret[a].mean():+6.2f}% (n={int(a.sum()):,})  2018-23 {100 * ret[b].mean():+6.2f}% (n={int(b.sum()):,})")


# --------------------------------------------------------------------------- study: exchange
def study_exchange(df: pd.DataFrame) -> None:
    """How far the Betfair Exchange price sits from Pinnacle, pre-match and at the close."""
    y_all = df.y3.to_numpy()
    print("\n=== EXCHANGE: Betfair Exchange against Pinnacle, 1X2, power de-vig ===")
    for title, a, b in (("pre-match", "PS", "BFE"), ("closing", "PSC", "BFEC")):
        qa, qb = q3(df, a), q3(df, b)
        ok = ~np.isnan(qa).any(axis=1) & ~np.isnan(qb).any(axis=1)
        pa, pb = devig_matrix(qa[ok], "power"), devig_matrix(qb[ok], "multiplicative")
        y = y_all[ok]
        gap = 100 * np.abs(pa - pb).max(axis=1)
        bs = qb[ok].sum(axis=1)
        print(f"  {title}: {ok.sum():,} matches, seasons {int(df.season[ok].min())}-{int(df.season[ok].max())}")
        print(f"    exchange booksum: median {np.median(bs):.4f}, 1st pct {np.percentile(bs, 1):.4f}, share below 1: {100 * (bs < 1).mean():.1f}%, "
              f"share above 1.05: {100 * (bs > 1.05).mean():.1f}%")
        print(f"    largest gap to Pinnacle on any outcome (points): median {np.median(gap):.2f}, 95th {np.percentile(gap, 95):.2f}, "
              f"99th {np.percentile(gap, 99):.2f}, share above 5 points: {100 * (gap > 5).mean():.1f}%")
        la, lb = logloss(pa, y), logloss(pb, y)
        near = gap <= 5
        print(f"    log loss: Pinnacle {la.mean():.5f}, exchange {lb.mean():.5f} ({1e4 * (lb - la).mean():+.1f} x1e-4, se {1e4 * se(lb - la):.1f}); "
              f"on the {near.sum():,} matches within 5 points: exchange {1e4 * (lb[near] - la[near]).mean():+.1f} (se {1e4 * se(lb[near] - la[near]):.1f})")


# --------------------------------------------------------------------------- study: consensus / guards / nbooks
def wmedian_mid(stack: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted median along axis 0 as edge_prototype.weighted_median does it:
    the value at which the cumulative weight reaches half the total, and the
    mean of the two neighbours when it lands exactly on a boundary."""
    order = np.argsort(stack, axis=0)
    srt = np.take_along_axis(stack, order, axis=0)
    cw = np.cumsum(w[order], axis=0)
    half = w.sum() / 2
    idx = (cw >= half - 1e-12).argmax(axis=0)
    at = np.take_along_axis(srt, idx[None], axis=0)[0]
    nxt = np.take_along_axis(srt, np.minimum(idx + 1, len(w) - 1)[None], axis=0)[0]
    tie = np.abs(np.take_along_axis(cw, idx[None], axis=0)[0] - half) < 1e-9
    return np.where(tie, (at + nxt) / 2, at)


def sharp_weights(n_retail: int, share: float) -> np.ndarray:
    """One sharp book carrying `share` of the vote, then n_retail books with one vote each."""
    return np.array([share / (1 - share) * n_retail] + [1.0] * n_retail)


def _soccer_pre(df: pd.DataFrame):
    books = ["PS"] + RETAIL
    Q = {b: q3(df, b) for b in books}
    ok = np.all([~np.isnan(Q[b]).any(axis=1) for b in books], axis=0)
    y = df.y3.to_numpy()[ok]
    Q = {b: Q[b][ok] for b in books}
    hit = np.eye(3)[y]
    r_odds = np.stack([1 / Q[b] for b in RETAIL])                    # (5, N, 3)
    best = r_odds.max(axis=0)
    p_close = devig_matrix(q3(df, "PSC"), "power")[ok]
    stack = np.stack([devig_matrix(Q[b], "power") for b in books])   # (6, N, 3)
    seas3 = np.repeat(df.season.to_numpy()[ok], 3)
    return dict(ok=ok, y=y, Q=Q, hit=hit, r_odds=r_odds, best=best, p_close=p_close, stack=stack, seas3=seas3,
                ret=(best * hit - 1).ravel(), odds=best.ravel(), clv=(best * p_close - 1).ravel())


def _line(name, sel, e, d, width=58):
    n = int(sel.sum())
    if n < 50:
        return f"    {name:<{width}} n={n} (too few)"
    a, b = sel & (d["seas3"] <= 2017), sel & (d["seas3"] >= 2018)
    c = d["clv"][sel]
    return (f"    {name:<{width}} n={n:>6,} odds {d['odds'][sel].mean():5.2f} claimed {100 * e[sel].mean():+5.2f}% "
            f"realised {100 * d['ret'][sel].mean():+6.2f}% (se {100 * se(d['ret'][sel]):.2f}) CLV {100 * np.nanmean(c):+5.2f}% "
            f"(se {100 * np.nanstd(c) / np.sqrt(np.isfinite(c).sum()):.2f}) beat the close {100 * np.nanmean(c[np.isfinite(c)] > 0):.0f}% | "
            f"2012-17 {100 * d['ret'][a].mean():+6.2f}%  2018-23 {100 * d['ret'][b].mean():+6.2f}%")


def study_consensus(df: pd.DataFrame) -> None:
    d = _soccer_pre(df)
    stack, best = d["stack"], d["best"]
    print(f"\n=== CONSENSUS: ways of building the fair price ({d['ok'].sum():,} matches, pre-match 1X2, power de-vig, "
          f"best of five retail books, seasons {int(df.season[d['ok']].min())}-{int(df.season[d['ok']].max())}) ===")
    anchors = {
        "sharp book alone": stack[0],
        "weighted median, sharp share 0.45 (lower median)": renorm(wmedian(stack, sharp_weights(5, .45))),
        "weighted median, sharp share 0.45 (prototype tie rule)": renorm(wmedian_mid(stack, sharp_weights(5, .45))),
        "weighted median, sharp share 0.50 (midpoint on a tie)": renorm(wmedian_mid(stack, sharp_weights(5, .50))),
        "weighted median, sharp share 0.60": renorm(wmedian_mid(stack, sharp_weights(5, .60))),
        "weighted mean, sharp share 0.50": (stack * sharp_weights(5, .5)[:, None, None]).sum(axis=0) / sharp_weights(5, .5).sum(),
        "plain median of all six": renorm(np.median(stack, axis=0)),
        "retail median (no sharp book)": renorm(np.median(stack[1:], axis=0)),
    }
    ref = logloss(stack[0], d["y"])
    good = ~np.isnan(d["p_close"]).any(axis=1)
    print("  accuracy of the fair price itself (log loss against results, x1e-4 worse than the sharp book alone; RMSE to the sharp close, points):")
    for k, p in anchors.items():
        ll = logloss(p, d["y"])
        print(f"    {k:<58} {1e4 * (ll - ref).mean():+6.2f} (se {1e4 * se(ll - ref):.2f})   RMSE {100 * np.sqrt(((p[good] - d['p_close'][good]) ** 2).mean()):.3f}")
    allside = ((stack[1:] < stack[:1]).all(axis=0) | (stack[1:] > stack[:1]).all(axis=0))
    print(f"  outcomes where all five retail books sit on the same side of the sharp book: {100 * allside.mean():.1f}% "
          f"(the only cases where the weighted medians differ from the sharp book alone)")
    print("  the bets each fair price selects under the final bar (edge >= 2% and >= 1.0 point of probability, nothing above 10):")
    for k, p in anchors.items():
        e, pp = (p * best - 1).ravel(), p.ravel()
        gap = 1.0 if "no sharp" not in k else 1.5
        cap = 10 if "no sharp" not in k else 5
        sel = (e >= .02) & (pp - 1 / d["odds"] >= gap / 100) & (d["odds"] <= cap)
        print(_line(k + ("" if "no sharp" not in k else " [1.5 points, nothing above 5]"), sel, e, d, 86))


def study_guards(df: pd.DataFrame) -> None:
    d = _soccer_pre(df)
    stack, best, odds = d["stack"], d["best"], d["odds"]
    q_r = 1 / d["r_odds"]
    srt = np.sort(q_r, axis=0)
    gap_pts = 100 * (np.median(srt[1:], axis=0) - srt[0]).ravel()    # best price beyond the median of the other four
    print(f"\n=== GUARDS: the off-market and large-edge guards ({d['ok'].sum():,} matches, {gap_pts.size:,} best prices, pre-match 1X2) ===")
    print(f"  best retail price, implied-probability points beyond the median of the other four books: "
          + ", ".join(f"{q}th {np.percentile(gap_pts, q):.2f}" for q in (50, 95, 99, 99.5, 99.9, 99.99)) + f", largest {gap_pts.max():.2f}")
    for name, fair, gap, cap in (("sharp-weighted median (share 0.45)", renorm(wmedian_mid(stack, sharp_weights(5, .45))), 1.0, 10),
                                 ("retail median, no sharp book", renorm(np.median(stack[1:], axis=0)), 1.5, 5)):
        e, pp = (fair * best - 1).ravel(), fair.ravel()
        val = (e >= .02) & (pp - 1 / odds >= gap / 100) & (odds <= cap)
        print(f"  fair price = {name}: {int(val.sum()):,} bets clear the bar")
        print("   by distance of the price from the other books (points):")
        for lo, hi in ((0, 2), (2, 3), (3, 4.5), (4.5, 6), (6, 8), (8, 99)):
            print(_line(f"{lo:g} to {hi:g}" if hi < 99 else f"{lo:g} and more", val & (gap_pts >= lo) & (gap_pts < hi), e, d, 22))
        print("   by size of the edge against the fair price:")
        for lo, hi in ((.02, .03), (.03, .05), (.05, .08), (.08, .10), (.10, .15), (.15, 9)):
            print(_line(f"{100 * lo:.0f}% to {100 * hi:.0f}%" if hi < 9 else f"{100 * lo:.0f}% and more", val & (e >= lo) & (e < hi), e, d, 22))
        both = val & (gap_pts > 4.5)
        big = val & (e > .10)
        print(f"   flagged off-market (beyond 4.5 points): {int(both.sum()):,} of {int(val.sum()):,} ({100 * both.sum() / val.sum():.1f}%); "
              f"flagged large edge (above 10%): {int(big.sum()):,} ({100 * big.sum() / val.sum():.1f}%); either: {int((both | big).sum()):,} "
              f"({100 * (both | big).sum() / val.sum():.1f}%)")
        print(_line("neither flag", val & ~both & ~big, e, d, 22))
        print(_line("either flag", val & (both | big), e, d, 22))


def study_nbooks(df: pd.DataFrame) -> None:
    from itertools import combinations
    d = _soccer_pre(df)
    stack, y = d["stack"], d["y"]
    ref = logloss(stack[0], y)
    print(f"\n=== NBOOKS: how many books a consensus needs ({d['ok'].sum():,} matches, pre-match 1X2, power de-vig) ===")
    print("  median of k retail books, no sharp book (every subset of the five; log loss x1e-4 worse than the sharp book alone):")
    for k in range(1, 6):
        vals = []
        for sub in combinations(range(1, 6), k):
            p = renorm(np.median(stack[list(sub)], axis=0))
            vals.append(1e4 * (logloss(p, y) - ref).mean())
        print(f"    k={k}: mean {np.mean(vals):+6.2f}, worst subset {np.max(vals):+6.2f}, best subset {np.min(vals):+6.2f}  ({len(vals)} subsets)")
    print("  the no-sharp rule (edge >= 2%, >= 1.5 points, nothing above 5) when only k retail books are in the payload:")
    print("  the fair price is their median and the price taken is the best of the same k (pooled over every subset; bets repeat across subsets)")
    for k in range(2, 6):
        n = 0; rs = []; cs = []; es = []
        for sub in combinations(range(5), k):
            idx = [i + 1 for i in sub]
            fair = renorm(np.median(stack[idx], axis=0))
            bestk = d["r_odds"][list(sub)].max(axis=0)
            e, o = (fair * bestk - 1).ravel(), bestk.ravel()
            sel = (e >= .02) & (fair.ravel() - 1 / o >= .015) & (o <= 5)
            r = (bestk * d["hit"] - 1).ravel()[sel]
            c = (bestk * d["p_close"] - 1).ravel()[sel]
            n += int(sel.sum()); rs.append(r); cs.append(c); es.append(e[sel])
        r, c, e = np.concatenate(rs), np.concatenate(cs), np.concatenate(es)
        per = n / len(list(combinations(range(5), k)))
        print(f"    k={k}: {per:,.0f} bets per subset, claimed {100 * e.mean():+.2f}%, realised {100 * r.mean():+.2f}% "
              f"(se of one subset about {100 * np.std(r) / np.sqrt(per):.2f}), CLV {100 * np.nanmean(c):+.2f}%, beat the close {100 * np.nanmean(c[np.isfinite(c)] > 0):.0f}%")
    print("  with the sharp book: sharp-weighted median (share 0.45) of the sharp book and k retail books, best price among those k retail books")
    print("  (bar: edge >= 2%, >= 1.0 point, nothing above 10):")
    for k in range(1, 6):
        n = 0; rs = []; cs = []; es = []
        for sub in combinations(range(5), k):
            idx = [0] + [i + 1 for i in sub]
            fair = renorm(wmedian_mid(stack[idx], sharp_weights(k, .45)))
            bestk = d["r_odds"][list(sub)].max(axis=0)
            e, o = (fair * bestk - 1).ravel(), bestk.ravel()
            sel = (e >= .02) & (fair.ravel() - 1 / o >= .010) & (o <= 10)
            r = (bestk * d["hit"] - 1).ravel()[sel]
            c = (bestk * d["p_close"] - 1).ravel()[sel]
            n += int(sel.sum()); rs.append(r); cs.append(c); es.append(e[sel])
        r, c, e = np.concatenate(rs), np.concatenate(cs), np.concatenate(es)
        per = n / len(list(combinations(range(5), k)))
        if per < 1:
            print(f"    sharp + {k} retail: no bets (with one other book the weighted median is that book's own price)")
            continue
        print(f"    sharp + {k} retail: {per:,.0f} bets per subset, claimed {100 * e.mean():+.2f}%, realised {100 * r.mean():+.2f}% "
              f"(se of one subset about {100 * np.std(r) / np.sqrt(per):.2f}), CLV {100 * np.nanmean(c):+.2f}%, beat the close {100 * np.nanmean(c[np.isfinite(c)] > 0):.0f}%")


if __name__ == "__main__":
    want = sys.argv[1:] or ["devig", "sharp", "topdown", "disperse", "policy"]
    data = load()
    print(f"loaded {len(data):,} matches, {data.league.nunique()} leagues, seasons "
          f"{int(data.season.min())}-{int(data.season.max())}")
    for name in want:
        globals()["study_" + name](data)
