"""Measurements on the soccer odds already in data/club (football-data.co.uk).

1. De-vig methods compared on Pinnacle closing and on market-average closing 1X2 odds.
2. Favourite-longshot bias: return by odds bucket at Pinnacle close and at the average close.
3. Closing line value vs realised return (bets at Bet365 pre-close, graded on Pinnacle no-vig close).
4. Top-down backtest: Pinnacle pre-close no-vig as truth, bet a softer price when it is off.
5. Softness by league tier (margins, efficiency, top-down return).
6. Line shopping: best price vs average price.
7. Margins by market (1X2 vs Asian handicap vs totals).
"""
import numpy as np
import pandas as pd

from common import DEVIG, brier, devig_power, load_club, logloss, odds3

pd.set_option("display.width", 200)
m = load_club(1213)
res = m.res.to_numpy()
N = len(m)
print(f"matches 2012-13 .. 2026-27 with a result: {N:,}  ({m.season.min()}..{m.season.max()}, {m['div'].nunique()} divisions)")

PSC, PS = odds3(m, "PSC"), odds3(m, "PS")
AVC, MXC = odds3(m, "AvgC"), odds3(m, "MaxC")
AV, MX = odds3(m, "Avg"), odds3(m, "Max")
B3, B3C = odds3(m, "B365"), odds3(m, "B365C")
# pre-2019 files call them BbAv / BbMx (Betbrain average / max, pre-close)
BBAV, BBMX = odds3(m, "BbAv"), odds3(m, "BbMx")
AV = np.where(np.isnan(AV), BBAV, AV)
MX = np.where(np.isnan(MX), BBMX, MX)
onehot = np.eye(3)[res]


def ok(*arrs):
    k = np.ones(N, bool)
    for a in arrs:
        k &= ~np.isnan(a).any(axis=1)
    return k


# ------------------------------------------------------------------ 1. de-vig
print("\n=== 1. DE-VIG METHODS (1X2) ===")
for name, o in (("Pinnacle closing", PSC), ("Market-average closing", AVC), ("Bet365 closing", B3C)):
    k = ok(o)
    oo, rr = o[k], res[k]
    over = (1 / oo).sum(axis=1) - 1
    print(f"\n{name}: n={k.sum():,}  mean overround={over.mean()*100:.2f}%")
    base = None
    for meth, fn in DEVIG.items():
        p = fn(oo)
        bad = (p <= 0).any(axis=1).sum()
        p = np.clip(p, 1e-6, 1)
        p = p / p.sum(axis=1, keepdims=True)
        ll = logloss(p, rr)
        if base is None:
            base = ll
        # longshot calibration: outcomes with fair prob < 10%
        flat_p, flat_y = p.ravel(), np.eye(3)[rr].ravel()
        lo = flat_p < 0.10
        hi = flat_p > 0.70
        print(f"  {meth:20s} logloss={ll:.5f} (vs mult {ll-base:+.5f})  brier={brier(p, rr):.5f}  "
              f"p<10%: pred={flat_p[lo].mean():.4f} actual={flat_y[lo].mean():.4f} n={lo.sum():,}  "
              f"p>70%: pred={flat_p[hi].mean():.4f} actual={flat_y[hi].mean():.4f} n={hi.sum():,}  neg_probs={bad}")
    # how far apart are the methods, in fair-odds terms, by price band
    pm, pp = DEVIG["multiplicative"](oo), devig_power(oo)
    for lo_o, hi_o in ((1.0, 1.5), (1.5, 2.5), (2.5, 5), (5, 10), (10, 1000)):
        sel = (oo >= lo_o) & (oo < hi_o)
        d = (pm[sel] / pp[sel] - 1) * 100
        print(f"    quoted odds {lo_o:>4}-{hi_o:<5}: multiplicative prob is {d.mean():+.2f}% vs power (relative), n={sel.sum():,}")

# two-way example (Asian handicap, Pinnacle close): methods are identical when prices are balanced
# ------------------------------------------------------------------ 2. FLB
print("\n=== 2. FAVOURITE-LONGSHOT BIAS: return per unit staked by quoted odds band ===")
bands = [(1.0, 1.25), (1.25, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 5.0), (5.0, 10.0), (10.0, 1000)]
for name, o in (("Pinnacle closing", PSC), ("Market-average closing", AVC), ("Best price closing (Max)", MXC)):
    k = ok(o)
    oo = o[k]
    win = onehot[k]
    ret = win * oo - 1
    print(f"\n{name}: n matches={k.sum():,}; all outcomes return={ret.mean()*100:+.2f}%")
    for lo_o, hi_o in bands:
        sel = (oo >= lo_o) & (oo < hi_o)
        r = ret[sel]
        se = r.std(ddof=1) / np.sqrt(len(r))
        print(f"  odds {lo_o:>5}-{hi_o:<6} n={sel.sum():>7,}  win%={win[sel].mean()*100:5.1f}  return={r.mean()*100:+6.2f}%  (se {se*100:.2f})")
    for j, lab in enumerate(("home", "draw", "away")):
        r = ret[:, j]
        print(f"  {lab:5s} all prices: return={r.mean()*100:+.2f}%  (se {r.std(ddof=1)/np.sqrt(len(r))*100:.2f})")

# ------------------------------------------------------------------ 3. CLV vs ROI
print("\n=== 3. CLOSING LINE VALUE vs REALISED RETURN ===")
print("Bet = every 1X2 outcome at the Bet365 PRE-CLOSE price; fair close = Pinnacle closing odds de-vigged (power).")
k = ok(B3, PSC)
pfair = devig_power(PSC[k])
taken = B3[k]
clv = taken * pfair - 1                     # expected return if the no-vig close is the truth
ret = onehot[k] * taken - 1
clv_f, ret_f = clv.ravel(), ret.ravel()
print(f"n bets={len(clv_f):,}; mean CLV={clv_f.mean()*100:+.2f}%  mean return={ret_f.mean()*100:+.2f}%")
edges = [-1, -0.10, -0.06, -0.04, -0.02, 0.0, 0.02, 0.04, 0.06, 0.10, 5]
print("  CLV bucket          n      mean CLV   realised return   (se)")
for a, b in zip(edges[:-1], edges[1:]):
    s = (clv_f >= a) & (clv_f < b)
    if s.sum() < 50:
        continue
    r = ret_f[s]
    print(f"  [{a*100:+5.0f}%,{b*100:+5.0f}%)  {s.sum():>8,}   {clv_f[s].mean()*100:+6.2f}%   {r.mean()*100:+7.2f}%   ({r.std(ddof=1)/np.sqrt(s.sum())*100:.2f})")
# weighted least squares of bucket return on bucket CLV using fine buckets
q = np.quantile(clv_f, np.linspace(0, 1, 41))
xs, ys, ws = [], [], []
for a, b in zip(q[:-1], q[1:]):
    s = (clv_f >= a) & (clv_f <= b)
    xs.append(clv_f[s].mean()); ys.append(ret_f[s].mean()); ws.append(s.sum())
slope, icpt = np.polyfit(xs, ys, 1, w=np.sqrt(ws))
print(f"  slope of realised return on CLV across 40 quantile buckets = {slope:.2f} (1.00 means 1% CLV = 1% return), intercept {icpt*100:+.2f}%")
# restricted to shorter prices where the close is most reliable
short = (taken.ravel() < 4.0)
q = np.quantile(clv_f[short], np.linspace(0, 1, 41))
xs, ys, ws = [], [], []
for a, b in zip(q[:-1], q[1:]):
    s = short & (clv_f >= a) & (clv_f <= b)
    xs.append(clv_f[s].mean()); ys.append(ret_f[s].mean()); ws.append(s.sum())
slope2, icpt2 = np.polyfit(xs, ys, 1, w=np.sqrt(ws))
print(f"  same, prices under 4.0 only: slope={slope2:.2f}, intercept {icpt2*100:+.2f}%")
pos = clv_f > 0
print(f"  bets with positive CLV: n={pos.sum():,} mean CLV={clv_f[pos].mean()*100:+.2f}% realised={ret_f[pos].mean()*100:+.2f}%")
print(f"  bets with negative CLV: n={(~pos).sum():,} mean CLV={clv_f[~pos].mean()*100:+.2f}% realised={ret_f[~pos].mean()*100:+.2f}%")
print(f"  per-bet standard deviation: CLV={clv_f.std():.3f}  result={ret_f.std():.3f}")
evenish = (taken.ravel() > 1.8) & (taken.ravel() < 2.2)
print(f"  near even money (1.8-2.2): sd CLV={clv_f[evenish].std():.3f}  sd result={ret_f[evenish].std():.3f}  n={evenish.sum():,}")

# ------------------------------------------------------------------ 4. top-down
print("\n=== 4. TOP-DOWN BACKTEST (sharp no-vig price as truth, bet the softer price) ===")


def topdown(sharp, soft, close, label, mask=None, thresholds=(0.0, 0.01, 0.02, 0.03, 0.05, 0.08), max_odds=None, devig=devig_power):
    k = ok(sharp, soft, close)
    if mask is not None:
        k &= mask
    pf = devig(sharp[k])
    ev = soft[k] * pf - 1
    r = onehot[k] * soft[k] - 1
    c = soft[k] * devig_power(close[k]) - 1
    sel0 = np.ones_like(ev, bool) if max_odds is None else soft[k] <= max_odds
    print(f"\n{label}: matches={k.sum():,}" + (f", prices <= {max_odds}" if max_odds else ""))
    out = {}
    for t in thresholds:
        s = sel0 & (ev >= t)
        n = int(s.sum())
        if n < 30:
            continue
        rr = r[s]
        print(f"  edge >= {t*100:4.1f}%: bets={n:>7,} ({n/k.sum():.2f}/match)  avg odds={soft[k][s].mean():.2f}  "
              f"expected={ev[s].mean()*100:+5.2f}%  realised={rr.mean()*100:+6.2f}% (se {rr.std(ddof=1)/np.sqrt(n)*100:.2f})  "
              f"CLV vs Pinnacle close={c[s].mean()*100:+5.2f}%  beat close {100*(c[s]>0).mean():.0f}%  win%={100*(rr>0).mean():.1f}")
        out[t] = (n, ev[s].mean(), rr.mean(), c[s].mean())
    return out


topdown(PS, B3, PSC, "A. truth = Pinnacle pre-close, bet = Bet365 pre-close (one soft book)")
topdown(PS, B3, PSC, "A2. same, prices <= 5.0", max_odds=5.0)
topdown(PS, MX, PSC, "B. truth = Pinnacle pre-close, bet = best pre-close price across books (optimistic: includes Pinnacle/exchange, stale prices)")
topdown(PS, MX, PSC, "B2. same, prices <= 5.0", max_odds=5.0)
topdown(PSC, B3C, PSC, "C. truth = Pinnacle close, bet = Bet365 close")
topdown(PSC, MXC, PSC, "D. truth = Pinnacle close, bet = best closing price across books", max_odds=5.0)
print("\nDe-vig sensitivity for backtest A (edge >= 2%):")
for meth, fn in DEVIG.items():
    k = ok(PS, B3, PSC)
    pf = np.clip(fn(PS[k]), 1e-6, 1)
    ev = B3[k] * pf - 1
    r = onehot[k] * B3[k] - 1
    s = ev >= 0.02
    lg = s & (B3[k] >= 5)
    print(f"  {meth:20s} bets={s.sum():>6,} expected={ev[s].mean()*100:+5.2f}% realised={r[s].mean()*100:+6.2f}%  | of which odds>=5: n={lg.sum():,} realised={r[lg].mean()*100:+6.2f}%")

# consensus alternative when no sharp book is available: median of soft books is not in this file,
# but the market average is. Truth = de-vigged average, bet = best price.
topdown(AV, MX, PSC, "E. truth = market-average pre-close (no sharp book), bet = best pre-close price", max_odds=5.0)
topdown(AV, B3, PSC, "F. truth = market-average pre-close, bet = Bet365 pre-close", max_odds=5.0)

# ------------------------------------------------------------------ 5. softness by tier
print("\n=== 5. SOFTNESS BY LEAGUE TIER ===")
for t in ("big5 top", "small top flight", "second tier"):
    mk = (m.tier == t).to_numpy()
    k = ok(PSC, AVC, MXC, B3C) & mk
    ps_over = (1 / PSC[k]).sum(axis=1).mean() - 1
    av_over = (1 / AVC[k]).sum(axis=1).mean() - 1
    b3_over = (1 / B3C[k]).sum(axis=1).mean() - 1
    mx_over = (1 / MXC[k]).sum(axis=1).mean() - 1
    pf = devig_power(PSC[k])
    ll_ps = logloss(pf, res[k])
    ll_av = logloss(devig_power(AVC[k]), res[k])
    off = (B3C[k] * pf - 1 >= 0.02).mean()
    print(f"\n{t}: n={k.sum():,}  overround Pinnacle={ps_over*100:.2f}%  average={av_over*100:.2f}%  Bet365={b3_over*100:.2f}%  best-price={mx_over*100:.2f}%")
    print(f"  logloss Pinnacle close={ll_ps:.4f}  average close={ll_av:.4f}  share of Bet365 closing prices >=2% above Pinnacle no-vig: {off*100:.1f}%")
    topdown(PS, B3, PSC, f"  top-down A on {t}", mask=mk, thresholds=(0.02, 0.05), max_odds=5.0)

# ------------------------------------------------------------------ 6. line shopping
print("\n=== 6. LINE SHOPPING: best price vs average price (closing, 2019-20 on) ===")
k = ok(AVC, MXC)
up = MXC[k] / AVC[k] - 1
print(f"n={k.sum():,}  best price is on average {up.mean()*100:.2f}% higher than the average price (median {np.median(up)*100:.2f}%)")
for j, lab in enumerate(("home", "draw", "away")):
    print(f"  {lab}: +{up[:, j].mean()*100:.2f}%")
ra = (onehot[k] * AVC[k] - 1).mean()
rm = (onehot[k] * MXC[k] - 1).mean()
print(f"  blind betting every outcome: at average price {ra*100:+.2f}%, at best price {rm*100:+.2f}%  (difference {100*(rm-ra):.2f} points)")
fav = AVC[k] < 2.2
print(f"  outcomes priced under 2.2: best vs average uplift {up[fav].mean()*100:.2f}%")

# ------------------------------------------------------------------ 7. margins by market
print("\n=== 7. MARGIN BY MARKET (closing) ===")


def two_way(c1, c2):
    if c1 not in m.columns or c2 not in m.columns:
        return None
    a = pd.to_numeric(m[c1], errors="coerce").to_numpy(float)
    b = pd.to_numeric(m[c2], errors="coerce").to_numpy(float)
    kk = (a > 1) & (b > 1)
    return (1 / a[kk] + 1 / b[kk] - 1).mean() * 100, int(kk.sum())


for lab, c1, c2 in (("Pinnacle Asian handicap", "PCAHH", "PCAHA"), ("Average Asian handicap", "AvgCAHH", "AvgCAHA"),
                    ("Best-price Asian handicap", "MaxCAHH", "MaxCAHA"), ("Bet365 Asian handicap", "B365CAHH", "B365CAHA"),
                    ("Pinnacle over/under 2.5", "PC>2.5", "PC<2.5"), ("Average over/under 2.5", "AvgC>2.5", "AvgC<2.5"),
                    ("Bet365 over/under 2.5", "B365C>2.5", "B365C<2.5"), ("Best-price over/under 2.5", "MaxC>2.5", "MaxC<2.5")):
    r = two_way(c1, c2)
    if r:
        print(f"  {lab:28s} overround {r[0]:5.2f}%  n={r[1]:,}")
for lab, o in (("Pinnacle 1X2", PSC), ("Average 1X2", AVC), ("Bet365 1X2", B3C), ("Best-price 1X2", MXC)):
    k = ok(o)
    print(f"  {lab:28s} overround {((1/o[k]).sum(axis=1)-1).mean()*100:5.2f}%  n={k.sum():,}")

# ------------------------------------------------------------------ 8. open to close movement
print("\n=== 8. PRE-CLOSE vs CLOSE at Pinnacle: which is the better forecast? ===")
k = ok(PS, PSC)
print(f"n={k.sum():,}  logloss pre-close={logloss(devig_power(PS[k]), res[k]):.5f}  close={logloss(devig_power(PSC[k]), res[k]):.5f}")
mv = devig_power(PSC[k]) / devig_power(PS[k]) - 1
print(f"  mean absolute move in fair probability between the two snapshots: {np.abs(mv).mean()*100:.2f}% (relative); 90th pct {np.quantile(np.abs(mv),0.9)*100:.2f}%")
# 'follow the move': bet at Bet365 CLOSE on outcomes whose Pinnacle price shortened by >=5% since pre-close
kk = ok(PS, PSC, B3C)
short = (PS[kk] / PSC[kk] - 1)
r = onehot[kk] * B3C[kk] - 1
for th in (0.03, 0.05, 0.10):
    s = short >= th
    print(f"  chase steam (Pinnacle shortened >= {th*100:.0f}%), bet late at Bet365 close: n={s.sum():,} return={r[s].mean()*100:+.2f}% (se {r[s].std(ddof=1)/np.sqrt(s.sum())*100:.2f})")
    s2 = short <= -th
    print(f"  fade the move (Pinnacle drifted >= {th*100:.0f}%), bet late at Bet365 close:  n={s2.sum():,} return={r[s2].mean()*100:+.2f}% (se {r[s2].std(ddof=1)/np.sqrt(s2.sum())*100:.2f})")
print(f"  baseline: every outcome at Bet365 close: {r.mean()*100:+.2f}%")
