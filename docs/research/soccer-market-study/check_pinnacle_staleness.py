import sys, numpy as np, pandas as pd
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from lib import *
df, _ = load(sys.argv[1], keep_stale_pinnacle=True)
PSC=["psc_h","psc_d","psc_a"]; AVC=["avgc_h","avgc_d","avgc_a"]; PSP=["ps_h","ps_d","ps_a"]; AVP=["avg_h","avg_d","avg_a"]
cut = pd.Timestamp("2025-07-23")
print("Pinnacle rows on/after 2025-07-23: main close", int((df.psc_h.notna() & (df.date>=cut) & (df.tier!='extra')).sum()), " extra close", int((df.psc_h.notna() & (df.date>=cut) & (df.tier=='extra')).sum()), " main pre", int((df.ps_h.notna() & (df.date>=cut)).sum()))
for lab, a, b in (("closing", PSC, AVC), ("pre-match", PSP, AVP)):
    ok = valid_odds(df, a, 1.0, 1.12) & valid_odds(df, b, 1.0, 1.15)
    x = df[ok]; y = x.y.to_numpy()
    lp = logloss_vec(DEVIG["power"](x[a].to_numpy(float)), y); la = logloss_vec(DEVIG["power"](x[b].to_numpy(float)), y)
    for wl, m in (("2019-07 to 2025-07-22", (x.date>="2019-07-01")&(x.date<cut)), ("2022-07 to 2025-07-22", (x.date>="2022-07-01")&(x.date<cut)), ("2024-07 to 2025-07-22", (x.date>="2024-07-01")&(x.date<cut)), ("from 2025-07-23", x.date>=cut)):
        for g, gm in (("main", x.tier!="extra"), ("extra", x.tier=="extra")):
            mm = (m & gm).to_numpy()
            if mm.sum() < 300: continue
            d = mean_ci(lp[mm]-la[mm])
            print(f"{lab:9s} {wl:24s} {g:5s} n={mm.sum():6d}  LL Pinnacle {lp[mm].mean():.4f}  LL average {la[mm].mean():.4f}  Pinnacle minus average {d[0]*1e4:+.1f}e-4 [{d[1]*1e4:+.1f}, {d[2]*1e4:+.1f}]")
# move size pre->close at Pinnacle vs average, before/after
ok = valid_odds(df, PSC,1.0,1.12)&valid_odds(df,PSP,1.0,1.12)&valid_odds(df,AVC,1.0,1.15)&valid_odds(df,AVP,1.0,1.15)
x = df[ok]
mp = np.abs(DEVIG["power"](x[PSC].to_numpy(float))-DEVIG["power"](x[PSP].to_numpy(float))).mean(1)
ma = np.abs(DEVIG["power"](x[AVC].to_numpy(float))-DEVIG["power"](x[AVP].to_numpy(float))).mean(1)
dc = np.abs(DEVIG["power"](x[PSC].to_numpy(float))-DEVIG["power"](x[AVC].to_numpy(float))).mean(1)
for wl, m in (("2022-07 to 2025-07-22", (x.date>="2022-07-01")&(x.date<cut)), ("from 2025-07-23", x.date>=cut)):
    mm = m.to_numpy()
    print(f"{wl}: n={mm.sum()} mean abs move pre->close: Pinnacle {mp[mm].mean()*100:.2f} pts, average {ma[mm].mean()*100:.2f} pts; mean abs gap Pinnacle close vs average close {dc[mm].mean()*100:.2f} pts")
