/* Plus100 web app: four sports on one page. The server writes the numbers and the words; this file lays them out. */
"use strict";
const ICONS = {
  ball: `<svg viewBox="0 0 512 512" width="34" height="34" fill="currentColor"><path d="M256 48C141.31 48 48 141.31 48 256s93.31 208 208 208 208-93.31 208-208S370.69 48 256 48zm143 304h-45.22a8 8 0 01-6.91-4l-16.14-27.68a8 8 0 01-.86-6l14.86-59.92a8 8 0 014.65-5.45l28.1-11.9a8 8 0 018.34 1.3l41.63 35.82a8 8 0 012.69 7.26 174.75 174.75 0 01-24.28 66.68A8 8 0 01399 352zM134.52 237.13l28.1 11.9a8 8 0 014.65 5.45l14.86 59.92a8 8 0 01-.86 6L165.13 348a8 8 0 01-6.91 4H113a8 8 0 01-6.82-3.81 174.75 174.75 0 01-24.28-66.68 8 8 0 012.69-7.26l41.63-35.82a8 8 0 018.3-1.3zm256.94-87.24l-18.07 51.38A8 8 0 01369 206l-29.58 12.53a8 8 0 01-8.26-1.24L274.9 170.1a8 8 0 01-2.9-6.1v-33.58a8 8 0 013.56-6.65l42.83-28.54a8 8 0 017.66-.67A176.92 176.92 0 01390 142a8 8 0 011.46 7.89zM193.6 95.23l42.84 28.54a8 8 0 013.56 6.65V164a8 8 0 01-2.86 6.13l-56.26 47.19a8 8 0 01-8.26 1.24L143 206a8 8 0 01-4.43-4.72L120.5 149.9a8 8 0 011.5-7.9 176.92 176.92 0 0164-47.48 8 8 0 017.6.71zm17.31 327.46L191.18 373a8 8 0 01.52-7l15.17-26a8 8 0 016.91-4h84.44a8 8 0 016.91 4l15.18 26a8 8 0 01.53 7l-19.59 49.67a8 8 0 01-5.69 4.87 176.58 176.58 0 01-79 0 8 8 0 01-5.65-4.85z"/></svg>`,
  pin: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" style="vertical-align:-2px"><path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 1116 0z"/><circle cx="12" cy="10" r="3"/></svg>`,
  warn: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" style="flex-shrink:0;margin-top:2px"><path d="M10.3 3.9L1.8 18a2 2 0 001.7 3h17a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z"/><path d="M12 9v4M12 17h.01"/></svg>`,
  up: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.4" style="vertical-align:-2px"><path d="M23 6l-9.5 9.5-5-5L1 18"/><path d="M17 6h6v6"/></svg>`,
};
const FE = (paths, w=16) => `<svg viewBox="0 0 24 24" width="${w}" height="${w}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${paths}</svg>`;
Object.assign(ICONS, {
  clock: FE('<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>'),
  grid: FE('<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/>'),
  users: FE('<path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 00-3-3.87M16 3.13a4 4 0 010 7.75"/>'),
  list: FE('<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>'),
  target: FE('<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>'),
  repeat: FE('<path d="M17 1l4 4-4 4"/><path d="M3 11V9a4 4 0 014-4h14"/><path d="M7 23l-4-4 4-4"/><path d="M21 13v2a4 4 0 01-4 4H3"/>'),
  star: FE('<path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/>'),
  divide: FE('<circle cx="12" cy="12" r="10"/><path d="M8 12h8M12 8h.01M12 16h.01"/>'),
  bar: FE('<path d="M12 20V10M18 20V4M6 20v-4"/>'),
  check: FE('<path d="M22 11.08V12a10 10 0 11-5.93-9.14"/><path d="M22 4L12 14.01l-9 -9"/>'),
  dollar: FE('<path d="M12 1v22M17 5H9.5a3.5 3.5 0 000 7h5a3.5 3.5 0 010 7H6"/>'),
});
/* soccer bounces its ball; every other sport spins a ring drawn in CSS */
const LOADER = (label) => `<div class="loading"><div class="ball">${kindNow() === "soccer" ? ICONS.ball : ""}</div><div class="ballshadow"></div>${label}</div>`;
const $ = (s, r) => (r || document).querySelector(s);
const $$ = (s, r) => [...(r || document).querySelectorAll(s)];
const api = (p, q) => {
  const ctl = new AbortController();
  const to = setTimeout(() => ctl.abort(), 90000);
  return fetch(p + (q ? "?" + new URLSearchParams(q) : ""), { signal: ctl.signal })
    .then(async r => {
      if (!r.ok) {
        let d = null; try { d = await r.json(); } catch { /* not json */ }
        throw new Error((d && (d.detail || d.error)) || ("server error " + r.status));
      }
      return r.json();
    })
    .finally(() => clearTimeout(to));
};
const h = (tag, cls, html) => { const e = document.createElement(tag);
  if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const pct = (x, d=1) => (x * 100).toFixed(d) + "%";
const odds = (x) => (x && isFinite(x) && x > 1) ? Number(x).toFixed(2) : "–";
/* one labelled bar for every .pair row in the app; `val` overrides the printed value */
const bar = (label, prob, color, max, val) => `<div class="pair"><span class="tag">${esc(label)}</span>
  <div class="hbar"><div style="width:${(prob / (max || 1) * 100).toFixed(1)}%;background:${color}"></div></div>
  <span class="val">${val ?? pct(prob)}</span></div>`;
const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;
function animateIn(root) {
  if (REDUCE) return;
  // idempotent: a second pass over the same container (a late card arriving) must
  // not replay bars or restart a counter from whatever digit it had reached
  const fresh = (sel) => $$(sel, root).filter(el => !el.dataset.anim && (el.dataset.anim = "1"));
  fresh(".hero, .card").forEach((c, i) => {
    c.classList.add("a-rise"); c.style.animationDelay = (i * 70) + "ms"; });
  fresh(".pdot").forEach((d, i) => {
    d.classList.add("a-pop"); d.style.animationDelay = (200 + (i % 22) * 45) + "ms"; });
  fresh(".pitchwrap").forEach(pw => pw.classList.add("a-tilt"));
  fresh(".hbar > div, .stack > div").forEach(b => {
    const w = b.style.width; b.style.width = "0%";
    requestAnimationFrame(() => requestAnimationFrame(() => { b.style.width = w; }));
    setTimeout(() => { b.style.width = w; }, 120);   // frames do not run in a hidden tab
  });
  fresh(".count").forEach(el => {
    const final = el.textContent, m = final.match(/([\d.]+)/); if (!m) return;
    const target = parseFloat(m[1]), dec = (m[1].split(".")[1] || "").length;
    const pre = final.slice(0, m.index), post = final.slice(m.index + m[1].length);
    const t0 = performance.now();
    (function tick(t) {
      const k = Math.min((t - t0) / 900, 1), e = 1 - Math.pow(1 - k, 3);
      el.textContent = k < 1 ? pre + (target * e).toFixed(dec) + post : final;
      if (k < 1) requestAnimationFrame(tick);
    })(t0);
    setTimeout(() => { el.textContent = final; }, 1000);   // hidden tabs get no frames: land on the real number anyway
  });
}
/* broken player photos: swap in initials (data-fallback) or vanish (data-hide), no inline handlers */
document.addEventListener("error", (e) => {
  const el = e.target; if (!(el instanceof HTMLImageElement)) return;
  if (el.dataset.fallback != null) el.replaceWith(document.createTextNode(el.dataset.fallback));
  else if (el.dataset.hide != null) el.remove();
}, true);
/* tapping a player dot shows its hover text in a line under the pitch (phones have no hover) */
function dotTap(dot) {
  const wrap = dot.closest(".pitchwrap"), info = wrap?.nextElementSibling;
  if (!info || !info.classList.contains("pdot-info")) return;
  const on = dot.classList.toggle("on");
  $$(".pdot.on", wrap).forEach(d => { if (d !== dot) d.classList.remove("on"); });
  info.textContent = on ? dot.title : "";
}
document.addEventListener("click", (e) => { const d = e.target.closest(".pdot"); if (d) dotTap(d); });
document.addEventListener("keydown", (e) => {
  const d = e.target.closest?.(".pdot"); if (!d || (e.key !== "Enter" && e.key !== " ")) return;
  e.preventDefault(); dotTap(d);
});

/* ---- kit colors (ported from the app) ---- */
const hexRgb = (x) => { if (!x || x.length < 7) return null;
  const v = [1,3,5].map(i => parseInt(x.slice(i, i+2), 16));
  return v.some(isNaN) ? null : v; };
const rgbHex = (v) => "#" + v.map(c => Math.max(0, Math.min(255, Math.round(c))).toString(16).padStart(2, "0")).join("");
const lum = (v) => (0.299*v[0] + 0.587*v[1] + 0.114*v[2]) / 255;
const mix = (v, t, to) => v.map((c, i) => c + (to[i] - c) * t);
function kitColor(hx, onDark) {
  const v = hexRgb(hx); if (!v) return null;
  const L = lum(v);
  if (onDark && L < 0.42) return rgbHex(mix(v, 0.5 - L, [255,255,255]));
  if (!onDark && L > 0.68) return rgbHex(mix(v, L - 0.45, [30,40,34]));
  return rgbHex(v);
}
const cdist = (a, b) => { const x = hexRgb(a), y = hexRgb(b);
  return x && y ? Math.hypot(x[0]-y[0], x[1]-y[1], x[2]-y[2]) : 999; };
function matchColors(home, away, onDark) {
  const fbH = onDark ? "#5CE690" : "#17A54B", fbA = onDark ? "#8FC1FF" : "#2D7FF0";
  const kh = kitColor(home?.colors?.[0], onDark) || fbH;
  let ka = kitColor(away?.colors?.[0], onDark);
  if (!ka || cdist(kh, ka) < 95) ka = kitColor(away?.colors?.[1], onDark);
  if (!ka || cdist(kh, ka) < 95) ka = cdist(kh, fbA) < 95 ? "#D97E06" : fbA;
  return [kh, ka];
}
const rateColor = (v, good, ok) => v >= good ? "#0FA152" : v >= ok ? "#E8890C" : "#7C917E";
const initialsOf = (n) => n.split(" ").map(w => w[0]).filter(Boolean).slice(0, 2).join("");
const lastName = (n) => n.split(" ").slice(-1)[0];

/* ---- settings and state ---- */
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { localStorage.setItem(k, JSON.stringify(v)); },
};
/* bankroll is yours to set on the Journal page; 1,000 is only the starting figure stakes are shown against */
const SET = { bankroll: 1000, kelly: 0.25, oddsFormat: "decimal", ...store.get("plus100.settings.v1", {}) };
/* the registry the server also serves at /api/sports; this copy paints the page before the server wakes */
let SPORTS = [
  { id: "soccer", label: "Soccer", kind: "soccer", leagues: [{ id: "soccer", label: "Soccer" }] },
  { id: "basketball", label: "Basketball", kind: "margin", leagues: [{ id: "nba", label: "NBA" }] },
  { id: "football", label: "Football", kind: "margin", leagues: [{ id: "nfl", label: "NFL" }, { id: "cfb", label: "College" }] },
  { id: "tennis", label: "Tennis", kind: "tennis", leagues: [{ id: "tennis", label: "Tennis" }] },
];
/* before four sports the stored value "football" meant soccer */
const S = { home: null, away: null, prediction: null, run: 0, kickoff: null, meta: {}, metaP: {}, teams: {}, league: null,
            sport: localStorage.getItem("plus100.sport.v2") || (localStorage.getItem("plus100.sport") === "basketball" ? "basketball" : "soccer"),
            theme: localStorage.getItem("plus100.theme") || "auto", dark: false,
            tennis: { tour: "atp", surface: "hard", best_of: 3 } };
const sportNow = () => SPORTS.find(s => s.id === S.sport) || SPORTS[0];
const kindNow = () => sportNow().kind;
const leagueLabel = () => sportNow().leagues.find(l => l.id === S.league)?.label || sportNow().label;
const seasons = (m) => m?.fit?.seasons?.length;
const COPY = {
  soccer: { h1: "Call any match on the planet", unit: "match", rail: "Kicking off soon", ph: "Search any team…", phShort: "Team…", neutral: "neutral venue", days: 8,
    tag: (m) => `Chances for every soccer match, from ${m?.matches ? m.matches.toLocaleString() + " games of history" : "our full match history"}, live team news and each side's probable players.` },
  nba: { h1: "Call any NBA game", unit: "game", rail: "Tipping off soon", ph: "Search an NBA team…", phShort: "NBA team…", neutral: "neutral court", days: 7,
    tag: (m) => `Win chance, projected score, spread and total for every NBA game, priced from the sportsbooks' line when one is posted and from ${seasons(m) ? seasons(m) + " seasons of results" : "every stored result"} when not.` },
  nfl: { h1: "Call any NFL game", unit: "game", rail: "Kicking off soon", ph: "Search an NFL team…", phShort: "NFL team…", neutral: "neutral site", days: 8,
    tag: () => "Every NFL game from the sportsbooks' line and our team and quarterback ratings, with the key numbers 3 and 7 built in, teasers, injuries and weather." },
  cfb: { h1: "Call any college football game", unit: "game", rail: "Kicking off soon", ph: "Search a college team…", phShort: "College team…", neutral: "neutral site", days: 30,
    tag: () => "Every FBS game from opponent-adjusted ratings refitted each week, priced from the sportsbooks' line when one is posted." },
  tennis: { h1: "Call any tennis match", unit: "match", rail: "On court soon", ph: "Search a player…", phShort: "Player…", neutral: "", days: 7,
    tag: (m) => `Any ATP or WTA match: surface ratings from ${m?.matches ? m.matches.toLocaleString() : "every stored"} matches for who wins, and a point-by-point model for sets and games.` },
};
const fmtOdds = (d) => !(d > 1) ? "–" : SET.oddsFormat === "american"
  ? (d >= 2 ? "+" + Math.round((d - 1) * 100) : "-" + Math.round(100 / (d - 1))) : Number(d).toFixed(2);
const money = (x) => (x < 0 ? "-" : "") + Math.abs(x).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const whenOf = (iso) => { const t = new Date(iso); return dayOf(t) + " · " + t.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }); };

/* ---- navigation ---- */
$("#nav").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  $$("#nav button").forEach(x => x.classList.toggle("on", x === b));
  $$(".page").forEach(p => p.classList.toggle("on", p.id === "page-" + b.dataset.page));
  if (b.dataset.page === "fantasy" && !S.fplLoaded) loadFPL();
  if (b.dataset.page === "parlays") loadParlays();
  if (b.dataset.page === "journal") renderJournal();
  if (b.dataset.page === "about") renderAbout();
});

/* ---- health + meta ---- */
async function boot() {
  const dot = $("#srvdot"), txt = $("#srvtxt");
  for (;;) {
    try {
      const hz = await api("/healthz");
      if (hz.model_ready) {
        dot.classList.add("ok"); txt.textContent = "model ready";
        api("/api/sports").then(d => { SPORTS = d.sports; drawSwitches(); }).catch(() => {});
        leagueMeta().then(metaCopy).catch(() => {});
        S.fixturesSig = null; loadFixtures();   // the rail may have failed while the server was still building
        return;
      }
      txt.textContent = "model warming (~2 min)…";
    } catch { txt.textContent = "waking the server…"; }
    await new Promise(r => setTimeout(r, 7000));
  }
}
/* a league's fitted numbers and data span, fetched once and reused by the tagline, loaders and the About page */
function leagueMeta(lg = S.league) {
  return S.metaP[lg] ||= api(lg === "soccer" ? "/api/meta" : `/api/${lg}/meta`).then(m => (S.meta[lg] = m))
    .catch(e => { delete S.metaP[lg]; throw e; });
}
function metaCopy() {
  const m = S.meta[S.league];
  $("#tagline").textContent = COPY[S.league].tag(m);
  $("#datastamp").textContent = m?.data_to ? "results through " + m.data_to : "";
}

/* ---- team and player pickers ---- */
const teamOpt = (t) => ({ ...t, rich: true, sub: [t.conference, t.record, t.rating_text || (isFinite(t.elo) ? `Elo ${t.elo}` : "")].filter(Boolean).join(" · ") });
const playerOpt = (p) => ({ ...p, rich: true, sub: [p.tour?.toUpperCase(), p.country, p.rank ? `rank ${p.rank}` : "", `Elo ${p.elo}`].filter(Boolean).join(" · ") });
const leagueTeams = (lg = S.league) => S.teams[lg] ||= api(`/api/${lg}/teams`).then(ts => ts.map(teamOpt)).catch(e => { delete S.teams[lg]; throw e; });
async function searchOptions(q) {
  if (S.league === "soccer") return (await api("/api/teams", { q })).map(t => ({ ...t, sub: [t.league, isFinite(t.elo) ? `elo ${Math.round(t.elo)}` : ""].filter(Boolean).join(" · ") }));
  if (S.league === "tennis") return (await api("/api/tennis/players", { q, tour: S.tennis.tour })).map(playerOpt);
  const k = q.toLowerCase();
  return (await leagueTeams()).filter(t => t.name.toLowerCase().includes(k) || (t.abbr || "").toLowerCase() === k);
}
function wireSlot(id, key) {
  const slot = $(id), input = $("input", slot), dd = $(".dd", slot);
  let timer;
  input.addEventListener("input", () => {
    S[key] = null; S.kickoff = null; slot.classList.remove("filled");
    setSlotArt(slot, null, "", ""); updateGo();
    clearTimeout(timer);
    const q = input.value.trim();
    if (q.length < 2) { dd.hidden = true; return; }
    timer = setTimeout(async () => {
      try {
        const opts = await searchOptions(q);
        dd.innerHTML = "";
        opts.slice(0, 6).forEach(t => {
          const b = h("button", "", `<div class="l">${esc(t.name)}</div><div class="s">${esc(t.sub || "")}</div>`);
          b.onclick = () => pickTeam(key, t);
          dd.appendChild(b);
        });
        if (opts.length === 0) dd.innerHTML = `<button disabled><div class="l">Nothing matches</div><div class="s">${S.league === "soccer" ? `try the club's short name, e.g. "Sociedad" or "Milan"` : "check the spelling, or try fewer letters"}</div></button>`;
        dd.hidden = false;
      } catch {
        dd.innerHTML = `<button disabled><div class="l">The server is still waking up…</div><div class="s">search again in a few seconds</div></button>`;
        dd.hidden = false;
      }
    }, 220);
  });
  document.addEventListener("click", (e) => { if (!slot.contains(e.target)) dd.hidden = true; });
}
/* the slot's crest and caption, set in one place; undefined leaves a part untouched */
function setSlotArt(slot, badge, meta, title) {
  const img = $("img.badge", slot);
  if (badge !== undefined) { if (badge) { img.src = badge; img.hidden = false; } else img.hidden = true; }
  const m = $(".meta", slot);
  if (meta !== undefined) m.textContent = meta;
  if (title !== undefined) m.title = title;
}
const logoWaits = {};
function pickTeam(key, t, keepNeutral, hydrated) {
  S[key] = t;
  const slot = $(key === "home" ? "#slot-home" : "#slot-away");
  $("input", slot).value = t.name;
  $(".dd", slot).hidden = true;
  slot.classList.add("filled");
  setSlotArt(slot, t.logo || t.badge || null, t.sub || "", "");   // never leave the previous side's crest up
  updateGo(); sweepLabel(); updateSwap();
  if (S.home && S.away && !keepNeutral)   // real home fixture unless country vs country
    $("#neutral").checked = !t.rich && S.home.scope === "intl" && S.away.scope === "intl";
  // every sport but soccer hands over a fully described side; a swap has nothing new to fetch
  if (t.rich || hydrated) { logoWaits[key] = Promise.resolve(); return; }
  logoWaits[key] = api("/api/logo", { team_id: t.id }).then(info => {
    Object.assign(t, info);
    if (S[key] === t && info.badge) setSlotArt(slot, info.badge);   // unless the user re-picked meanwhile
  }).catch(() => {});
  // live team condition: dynamic rating + who is missing today
  api("/api/teamstate", { team_id: t.id }).then(st => {
    Object.assign(t, st);
    if (S[key] !== t) return;
    const bits = [t.league || ""];
    if (st.elo_delta) bits.push(`elo ${st.elo} → now ${st.elo_effective}`, `${st.outs.length} out`);
    else if (isFinite(st.elo)) bits.push(`elo ${st.elo}`);
    setSlotArt(slot, undefined, bits.filter(Boolean).join(" · "),
      (st.outs || []).length ? "Missing per live availability and news: " + st.outs.join(", ") : "");
  }).catch(() => {});
}
const updateGo = () => { $("#go").disabled = !(S.home && S.away); };
const updateSwap = () => { const b = $("#swap"); if (b) b.disabled = !(S.home && S.away); };
wireSlot("#slot-home", "home"); wireSlot("#slot-away", "away");
$("#go").onclick = () => predictNow();
$("#swap").onclick = () => {
  if (!S.home || !S.away) return;
  const keepNeutral = $("#neutral").checked;
  const a = S.home, b = S.away;
  pickTeam("home", b, true, true); pickTeam("away", a, true, true);
  $("#neutral").checked = keepNeutral;   // switching venue roles, not the venue type
  if (S.prediction) predictNow();
};

/* ---- fixtures rail: one loader for every league ---- */
function fxCard(inner, onPick) {
  const card = h("div", "fx", inner);
  card.tabIndex = 0; card.setAttribute("role", "button");
  card.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); card.click(); } };
  card.onclick = () => { onPick(); predictNow(); window.scrollTo({ top: 0, behavior: "smooth" }); };
  return card;
}
async function fillRail(load, msgs, cards) {
  const box = $("#fixtures"), lg = S.league;
  try {
    const d = await load();
    if (lg !== S.league) return;                // the user switched leagues while this was in flight
    const sig = JSON.stringify(d.fixtures);
    if (sig === S.fixturesSig) return;          // identical payload: leave the rail alone
    S.fixturesSig = sig; box.innerHTML = "";
    const note = $("#fxnote"); note.textContent = msgs.count(d); note.title = d.note || "";   // source disclosure
    if (!d.fixtures.length) { box.append(h("div", "mini", esc(typeof msgs.empty === "function" ? msgs.empty(d) : msgs.empty))); return; }
    cards(d).forEach(c => box.appendChild(c));
    if (!REDUCE) $$(".fx", box).forEach((c, i) => { c.classList.add("a-rise"); c.style.animationDelay = (i * 40) + "ms"; });
  } catch {
    if (lg !== S.league) return;
    box.innerHTML = ""; box.append(h("div", "mini", msgs.error));
  }
}
const dayOf = (ko) => ko.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
function loadFixtures() {
  const lg = S.league, kind = kindNow();
  if (kind === "soccer") return loadSoccerFixtures();
  if (kind === "tennis") return fillRail(() => api("/api/tennis/fixtures", { days: COPY.tennis.days }), {
    count: (d) => d.fixtures.length + " matches",
    empty: (d) => [d.note, d.next_event ? `Next on the calendar: ${d.next_event.name}, from ${d.next_event.start}.` : ""].filter(Boolean).join(" "),
    error: "Couldn't load the tennis schedule. It retries automatically.",
  }, (d) => d.fixtures.map(f => fxCard(`<div class="lg">${f.live ? '<span class="live">Live</span> · ' : ""}${esc(whenOf(f.kickoff))}</div>
       <div class="teams"><span class="tm">${esc(f.p1.name)}<small>${esc(f.p1.rank ? "#" + f.p1.rank : "")}</small></span><span class="ln">${esc(f.tour.toUpperCase())}</span>
       <span class="tm">${esc(f.p2.name)}<small>${esc(f.p2.rank ? "#" + f.p2.rank : "")}</small></span><span class="ln">${esc(f.surface || "")}</span></div>
       <div class="when">${esc([f.tournament, f.round, "best of " + f.best_of].filter(Boolean).join(" · "))}</div>`,
    () => {
      Object.assign(S.tennis, { tour: f.tour, surface: f.surface || S.tennis.surface, best_of: f.best_of }); drawTennisOpts();
      pickTeam("home", playerOpt(f.p1), true); pickTeam("away", playerOpt(f.p2), true);
      S.kickoff = f.kickoff;
    })));
  return fillRail(() => api(`/api/${lg}/fixtures`, { days: COPY[lg].days }), {
    count: (d) => d.fixtures.length + " games",
    empty: `No ${leagueLabel()} games scheduled in this window.`,
    error: "Couldn't load the schedule. It retries automatically.",
  }, (d) => d.fixtures.map(f => {
    const ht = f.home_team, at = f.away_team, rk = (t) => t.rank ? `#${t.rank} ` : "";
    return fxCard(`<div class="lg">${f.live ? '<span class="live">Live</span> · ' : ""}${esc(whenOf(f.kickoff))}${f.neutral ? " · " + esc(COPY[lg].neutral) : ""}</div>
       <div class="teams"><span class="tm">${esc(rk(at) + at.name)}<small>AWAY</small></span><span class="ln">${esc(f.book_line || "")}</span>
       <span class="tm">${esc(rk(ht) + ht.name)}<small>HOME</small></span><span class="ln">${f.book_total ? "O/U " + f.book_total : ""}</span></div>
       ${f.round ? `<div class="when">${esc(f.round)}</div>` : ""}`,
      () => {
        pickTeam("home", teamOpt(ht), true); pickTeam("away", teamOpt(at), true);
        $("#neutral").checked = !!f.neutral;
        S.kickoff = f.kickoff;
      });
  }));
}
function loadSoccerFixtures() {
  return fillRail(() => api("/api/fixtures/upcoming", { days: 8, limit: 26, _: Date.now() }), {
    count: (d) => d.fixtures.length + (d.count > d.fixtures.length ? ` of ${d.count}` : "") + " matches",
    empty: "No confirmed fixtures in the feed right now. Between rounds this list can be empty.",
    error: "Couldn't load the live schedule. It retries automatically.",
  }, (d) => d.fixtures.map(f => {
    const ko = new Date(f.kickoff);
    // offset-carrying kickoffs render in the VIEWER's local time; a bare
    // string (older payloads) falls back to the raw UK clock time
    const hasOffset = /[+-]\d\d:\d\d$|Z$/.test(f.kickoff);
    const clock = f.time_tbc ? "time TBC"
      : hasOffset ? ko.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : f.kickoff.slice(11, 16) + " UK";
    const when = (f.kicked_off ? "in play · " : "") + dayOf(ko) + " · " + clock;
    return fxCard(`<div class="lg">${esc(f.league)}</div>
       <div class="teams">${esc(f.home)} <span style="color:var(--muted)">v</span> ${esc(f.away)}</div>
       <div class="when">${esc(when)}</div>` +
      (f.odds ? `<div class="odds">books: H ${odds(f.odds.home)} · D ${odds(f.odds.draw)} · A ${odds(f.odds.away)}</div>` : ""),
      () => {
        pickTeam("home", { id: f.home_id, name: f.home, elo: f.home_elo, scope: "club", league: f.league });
        pickTeam("away", { id: f.away_id, name: f.away, elo: f.away_elo, scope: "club", league: f.league });
        $("#neutral").checked = false;   // a listed fixture is a real home game
        S.kickoff = f.kickoff;
      });
  }));
}
setInterval(loadFixtures, 15 * 60 * 1000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) loadFixtures(); });

/* ---- prediction flow: one request id, one loader, one error path for every sport ---- */
async function runPrediction(label, fetcher, render) {
  const out = $("#results"), rid = ++S.run;   // only the latest request may render
  out.innerHTML = LOADER(label);
  try {
    const r = await fetcher();
    if (rid !== S.run) return;
    render(out, r, rid);
  } catch (e) {
    if (rid !== S.run) return;
    out.innerHTML = `<div class="err">${esc(e.message)}. If the server was asleep, give it a minute and try again.</div>`;
  }
}
function predictNow() {
  const lg = S.league, kind = kindNow();
  if (kind === "soccer") return predictSoccer();
  if (kind === "tennis")
    return runPrediction("playing the match out point by point…",
      () => api("/api/tennis/predict", { p1: S.home.id, p2: S.away.id, ...S.tennis }),
      (out, p) => { S.prediction = p; renderTennis(out, p); });
  const q = { home: S.home.id, away: S.away.id, neutral: $("#neutral").checked };
  if (S.kickoff) q.date = S.kickoff;    // the fixture's start, so rest days are counted to the right day
  const pq = { home: q.home, away: q.away, ...(q.date ? { date: q.date } : {}) };
  // player props load alongside the prediction and never hold up the scoreboard
  const props = lg === "nba" ? api("/api/nba/props", pq).then(d => ({ ok: true, d }), e => ({ ok: false, e })) : null;
  const n = S.meta[lg]?.games;
  return runPrediction(n ? `replaying ${n.toLocaleString()} games…` : "running the numbers…",
    () => api(`/api/${lg}/predict`, q),
    (out, p, rid) => {
      S.prediction = p;
      renderMargin(out, p);
      props?.then(r => { if (rid === S.run) renderProps($("#propsbody", out), r, pq); });
    });
}

/* ---- the read: verdict, our number beside the books', what moves it, how far to trust it ---- */
function analysisCard(p, names) {
  const a = p.analysis; if (!a) return "";
  const v = a.verdict, views = (a.market_views || [a.market_view]).filter(x => x?.available);
  const who = (f) => f.favours === "neutral" ? `<span class="who neutral">context</span>`
    : `<span class="who">${esc(names[f.favours] || f.favours)}<i>${esc(f.size)}</i></span>`;
  return `<div class="card"><h3 class="sec">${ICONS.target} The read${p.basis ? `<span class="basis${p.basis === "market" ? "" : " model"}">${p.basis === "market" ? "priced from the market" : "priced from our model"}</span>` : ""}</h3>
    <div class="verdict ${esc(v.action)}"><span class="tag">${v.action === "lean" ? "Lean" : "Pass"}${v.pick ? " · " + esc(v.pick) : ""}</span>
      <b>${esc(v.headline)}</b><p>${esc(v.why)}</p>${v.call ? `<div class="call">Our model's own call: ${esc(v.call)}</div>` : ""}</div>
    ${views.length ? `<div class="views">${views.map(x => `<div class="view"><div class="k">${esc(x.market)} · ours and the books'</div>
      <div class="nums"><span>${esc(x.ours)}</span><span>${esc(x.books)}</span></div><div class="st">${x.stance === "agree" ? "inside the usual noise" : x.stance === "lean" ? "a modest gap" : "a wide gap"}</div></div>`).join("")}</div>` : ""}
    ${a.factors.map(f => `<div class="factor"><span class="l">${esc(f.label)}</span>${who(f)}<span class="d">${esc(f.detail)} <span class="mini">(${esc(f.basis)})</span></span></div>`).join("")}
    <div class="conf">Confidence in the inputs: <b>${esc(a.confidence.level)}</b><ul>${a.confidence.reasons.map(r => `<li>${esc(r)}</li>`).join("")}</ul></div>
    ${a.risks.length ? `<div class="risks">What this cannot see<ul>${a.risks.map(r => `<li>${esc(r)}</li>`).join("")}</ul></div>` : ""}</div>`;
}
/* the worked explanation is written by the server with this game's numbers; the page only lays it out */
function openExplain(p, title) {
  openModal("How these numbers were made", `${esc(title)}, step by step with the real values.`,
    `<div class="steps">${(p.explain || []).map((s, i) => `<h4><i>STEP ${i + 1}</i>${esc(s.title)}</h4><p>${esc(s.text)}</p>`).join("")}</div>`);
}
function predictSoccer() {
  const params = { home: S.home.id, away: S.away.id, neutral: $("#neutral").checked };
  return runPrediction(`replaying ${S.meta.soccer ? S.meta.soccer.matches.toLocaleString() : "every stored"} match${S.meta.soccer ? "es" : ""} of history…`,
    () => Promise.all([
      api("/api/predict", params),
      api("/api/h2h", { home: params.home, away: params.away }).catch(() => ({ error: true })),
      api("/api/lineup", { home: params.home, away: params.away, neutral: params.neutral }).catch(() => ({ error: true })),
    ]),
    (out, [p, hh, lu], rid) => {
      S.prediction = p;
      renderPrediction(out, p, hh, lu);
      // crests and kit colours were not waited for: patch them in when they land
      Promise.allSettled([logoWaits.home, logoWaits.away]).then(() => {
        if (rid !== S.run) return;
        if (JSON.stringify(matchColors(S.home, S.away, true)) !== S.renderedColors) renderPrediction(out, p, hh, lu, true);
        else patchHeroArt($(".hero", out), p);
      });
    });
}

/* ---- soccer result page ---- */
const heroArt = (p) => { const m = p.markets.one_x_two, likelier = m.home >= m.away ? S.home : S.away;
  return likelier?.fanart || S.home?.fanart || S.away?.fanart; };
function heroHTML(p) {
  const m = p.markets.one_x_two;
  const [kh, ka] = matchColors(S.home, S.away, true);
  const art = heroArt(p);
  const lightKit = hexRgb(kh) && hexRgb(ka) && (lum(hexRgb(kh)) > .75 || lum(hexRgb(ka)) > .75);
  const neutral = $("#neutral").checked;
  const sideTag = (label) => `<div class="sidetag">${neutral ? "neutral venue" : label}</div>`;
  const eff = p.home.elo_effective != null && p.away.elo_effective != null;
  const d = eff ? p.home.elo_effective - p.away.elo_effective : p.model_detail.elo_diff;
  return `<div class="hero">
    ${art ? `<img class="bgimg" src="${esc(art)}"><div class="shade"></div>` : ""}
    <div class="inner">
      <div class="cols">
        <div>${S.home?.badge ? `<img class="badge" src="${esc(S.home.badge)}">` : ""}
          <div class="team">${esc(p.home.name)}</div>${sideTag("home")}
          <div class="pct count" style="color:${kh}">${pct(m.home)}</div>
          <div class="fair">fair ${odds(m.fair_odds.home)}</div></div>
        <div><div class="drawlbl">DRAW</div><div class="draw count">${pct(m.draw)}</div>
          <div class="fair">fair ${odds(m.fair_odds.draw)}</div></div>
        <div>${S.away?.badge ? `<img class="badge" src="${esc(S.away.badge)}">` : ""}
          <div class="team">${esc(p.away.name)}</div>${sideTag("away")}
          <div class="pct count" style="color:${ka}">${pct(m.away)}</div>
          <div class="fair">fair ${odds(m.fair_odds.away)}</div></div>
      </div>
      <div class="stack">
        <div style="width:${m.home*100}%;background:${kh}"></div>
        <div style="width:${m.draw*100}%;background:${lightKit ? "rgba(30,42,34,.55)" : "rgba(255,255,255,.35)"}"></div>
        <div style="width:${m.away*100}%;background:${ka}"></div>
      </div>
      ${S.home?.stadium && !neutral ? `<div class="venue">${ICONS.pin} ${esc(S.home.stadium)}${S.home.capacity ? ` · ${Number(S.home.capacity).toLocaleString()} seats` : ""}</div>` : ""}
      <div class="tiles">
        <div class="tile"><b>${Number(p.expected_goals.home).toFixed(1)}–${Number(p.expected_goals.away).toFixed(1)}</b><span>expected goals</span></div>
        <div class="tile" title="${esc(p.elo_note || "")}"><b style="color:#5CE690">${(d > 0 ? "+" : "") + Math.round(d)}</b><span>${eff ? "elo edge, today's squads" : "elo edge"}</span></div>
        <div class="tile"><b style="color:#FFD27A">${(100 - Math.max(m.home, m.draw, m.away) * 100).toFixed(0)}%</b><span>misses anyway</span></div>
      </div>
      <button class="mathbtn" id="mathbtn">${ICONS.divide} How these numbers were made</button>
    </div></div>`;
}
/* crests and the backdrop usually land after the numbers; slot them into the rendered hero */
function patchHeroArt(hero, p) {
  if (!hero) return;
  const cols = $$(".cols > div", hero);
  [[S.home, cols[0]], [S.away, cols[2]]].forEach(([t, col]) => {
    if (!t?.badge || !col || $("img.badge", col)) return;
    const img = h("img", "badge"); img.src = t.badge; col.prepend(img);
  });
  const art = heroArt(p);
  if (art && !$(".bgimg", hero)) {
    hero.prepend(h("div", "shade"));
    const img = h("img", "bgimg"); img.src = art; hero.prepend(img);
  }
}

function goalRiver(p, kh, ka) {
  const W = 900, H = 150, mid = H / 2, px = 6;
  const weight = (t) => 0.72 + 0.0072*t + 0.55*Math.exp(-((t-45)**2)/12) + 0.95*Math.exp(-((t-90)**2)/16);
  const river = (lam, dir) => {
    const amp = mid - 12, k = Math.min(lam / 2.2, 1);
    let d = `M ${px} ${mid}`;
    for (let t = 0; t <= 90; t += 3)
      d += ` L ${(px + t/90*(W-2*px)).toFixed(1)} ${(mid - dir*(weight(t)/2.62)*amp*k).toFixed(1)}`;
    return d + ` L ${W-px} ${mid} Z`;
  };
  return `<svg viewBox="0 0 ${W} ${H}" style="width:100%">
    <path d="${river(p.expected_goals.home, 1)}" fill="${kh}" opacity=".8"/>
    <path d="${river(p.expected_goals.away, -1)}" fill="${ka}" opacity=".8"/>
    <line x1="${W/2}" y1="10" x2="${W/2}" y2="${H-10}" stroke="#7C917E" stroke-dasharray="3 4" opacity=".7"/>
    <line x1="${px}" y1="${mid}" x2="${W-px}" y2="${mid}" stroke="#fff" stroke-width="1.4"/>
  </svg>
  <div style="display:flex;justify-content:space-between" class="mini"><span>kick-off</span><span>half-time</span><span>90'+</span></div>`;
}

/* the turf, drawn once for both the line-up pitch and the fantasy pitch; H is the viewBox height */
function pitchSVG(H) {
  const box = +(H * 0.112).toFixed(1), six = +(H * 0.042).toFixed(1), r = +(H * 0.079).toFixed(1), band = H / 8;
  return `<svg viewBox="0 0 100 ${H}" preserveAspectRatio="none" style="position:absolute;inset:0;width:100%;height:100%">
    <defs><linearGradient id="turf${H}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#0F7A3C"/><stop offset=".5" stop-color="#0B5E2F"/><stop offset="1" stop-color="#0F7A3C"/></linearGradient></defs>
    <rect width="100" height="${H}" fill="url(#turf${H})"/>
    ${[0,2,4,6].map(i => `<rect y="${i*band}" width="100" height="${band}" fill="#fff" opacity=".045"/>`).join("")}
    <g stroke="#fff" stroke-opacity=".35" stroke-width=".7" fill="none">
      <rect x="2" y="2" width="96" height="${H-4}" rx="1"/><line x1="2" y1="${H/2}" x2="98" y2="${H/2}"/><circle cx="50" cy="${H/2}" r="${r}"/>
      <rect x="20" y="2" width="60" height="${box}"/><rect x="20" y="${H-2-box}" width="60" height="${box}"/>
      <rect x="36" y="2" width="28" height="${six}"/><rect x="36" y="${H-2-six}" width="28" height="${six}"/></g></svg>`;
}
const PDOT_INFO = `<div class="pdot-info" aria-live="polite"></div>`;

function pitchHTML(lu, kh, ka) {
  if (!lu || lu.error) return `<div class="mini">Couldn't load the probable line-ups right now. The prediction itself is unaffected: it comes from results, ratings and team news, not this graphic.</div>`;
  if (!lu.home?.players?.length && !lu.away?.players?.length) return `<div class="mini">No public squad data exists for this pairing, so no line-up is shown. The prediction itself is unaffected.</div>`;
  const ROW_Y = [0.92, 0.80, 0.685, 0.565];
  let dots = "";
  const place = (team, side, color) => {
    team.players.forEach((pl) => {
      const fx = (pl.slot + 1) / (pl.n + 1);
      const x = (side === "home" ? fx : 1 - fx) * 100;
      const y = (side === "home" ? ROW_Y[pl.row] : 1 - ROW_Y[pl.row]) * 100;
      if (pl.placeholder) {
        dots += `<div class="pdot" tabindex="0" role="button" style="left:${x}%;top:${y}%;opacity:.55" title="The public feed doesn't name this starter">
          <div class="face" style="border-color:${color};border-style:dashed">?</div>
          <div class="nm">unknown</div></div>`;
        return;
      }
      const pill = pl.p_score != null
        ? `<span class="pill" style="background:${rateColor(pl.p_score, .25, .12)}">${Math.round(pl.p_score * 100)}%</span>` : "";
      const ini = esc(initialsOf(pl.name));
      dots += `<div class="pdot" tabindex="0" role="button" style="left:${x}%;top:${y}%" title="${esc(pl.name)}, ${esc(pl.pos)}${pl.p_score != null ? " · scores " + Math.round(pl.p_score*100) + "% of the time" : ""}">
        <div class="face" style="border-color:${color}">${pl.img ? `<img loading="lazy" decoding="async" src="${esc(pl.img)}" data-fallback="${ini}">` : ini}</div>
        ${pill}<div class="nm">${esc(lastName(pl.name))}</div></div>`;
    });
  };
  place(lu.away, "away", ka); place(lu.home, "home", kh);
  const leg = (t, color) => `<div class="item"><span class="sw" style="background:${color}"></span><div><b>${esc(t.name)}</b><br><span>${t.complete ? t.formation : `probable core · ${t.known} of 11 known`}</span></div></div>`;
  return `<div class="legend">${leg(lu.home, kh)}${leg(lu.away, ka)}</div>
  <div class="pitchwrap" style="aspect-ratio:100/152">${pitchSVG(152)}${dots}</div>${PDOT_INFO}
  ${(lu.home.outs || []).length || (lu.away.outs || []).length
    ? `<div class="caveat">${ICONS.warn} Likely missing per team news: ${esc([...(lu.home.outs||[]).map(n=>`${n} (${lu.home.name})`), ...(lu.away.outs||[]).map(n=>`${n} (${lu.away.name})`)].join(", "))}. The prediction already accounts for them.</div>` : ""}
  <div class="mini">${esc(lu.note)} Tap or hover any player for his role and scoring chance.</div>`;
}

/* scorer / assister lists: the payload is either one list or one list per team */
const groupsOf = (x) => Array.isArray(x) ? [["", x]] : Object.entries(x || {});
function propList(title, groups, key, good, ok) {
  return groups.map(([team, list]) => list?.length ? `
    <div class="propgroup"><h3 class="sec">${ICONS.target} ${title}${team ? ` · ${esc(team)}` : ""}</h3>
    ${list.slice(0, 5).map(x => { const c = rateColor(x[key], good, ok);
      return bar(x.player, x[key], c, 1, `<span style="color:${c}">${Math.round(x[key] * 100)}%</span>`); }).join("")}</div>` : "").join("");
}

function renderPrediction(out, p, hh, lu, quiet) {
  const m = p.markets.one_x_two, md = p.model_detail;
  S.renderedColors = JSON.stringify(matchColors(S.home, S.away, true));
  const [kh, ka] = matchColors(S.home, S.away, true);
  const [khl, kal] = matchColors(S.home, S.away, false);
  const realColors = S.home?.colors?.length && S.away?.colors?.length;
  const mkRows = [
    ["Over 2.5 goals", p.markets.totals["2.5"].over], ["Under 2.5 goals", p.markets.totals["2.5"].under],
    ["Both teams score", p.markets.btts.yes], [`${p.home.name} or draw`, p.markets.double_chance["1X"]],
    [`${p.home.name} clean sheet`, p.markets.clean_sheet.home], [`${p.away.name} clean sheet`, p.markets.clean_sheet.away],
  ];
  const N = 6; let maxP = 0;
  p.score_matrix.slice(0, N).forEach(r => r.slice(0, N).forEach(v => maxP = Math.max(maxP, v)));
  const heat = p.score_matrix.slice(0, N).map((row, i) =>
    `<tr><td class="mini">${i}</td>` + row.slice(0, N).map(v => {
      const t = Math.pow(v / maxP, 0.7);
      return `<td><div class="cell" style="background:rgba(23,165,75,${(t*.82).toFixed(2)});color:${t > .55 ? "#fff" : "var(--dim)"}">${(v*100).toFixed(1)}</div></td>`;
    }).join("") + "</tr>").join("");
  const scorers = propList("Chance to score", groupsOf(p.likely_scorers), "prob_to_score", .25, .12);
  const assisters = propList("Likely to assist", groupsOf(p.likely_assisters), "prob_to_assist", .18, .09);

  const openingHTML = (() => {
    const fg = p.markets.first_goal, ht = p.markets.half_time;
    if (!fg || !ht) return "";
    const share = md.first_half_share;
    return `<div class="duo">
      <div class="card"><h3 class="sec">${ICONS.target} First team to score</h3>
        ${bar(p.home.name, fg.home, "var(--accent)")}${bar(p.away.name, fg.away, "#4D9FDB")}${bar("Neither (0-0)", fg.none, "#9AA69C")}
        <div class="mini">Who breaks the deadlock, from each side's share of the expected goals.</div></div>
      <div class="card"><h3 class="sec">${ICONS.clock} At half-time</h3>
        ${bar(`${p.home.name} ahead`, ht.home, "var(--accent)")}${bar("Level", ht.draw, "#9AA69C")}${bar(`${p.away.name} ahead`, ht.away, "#4D9FDB")}
        <div class="mini">Likeliest half-time score ${esc(ht.score)} (${pct(ht.score_prob)}) · ${pct(ht.over_05, 0)} chance of a goal before the break. ${share ? `Only about ${Math.round(share * 100)}% of goals come before the break (measured on the stored matches)` : "Goals cluster late"}, so half-time leads are smaller than full-time ones.</div></div>
    </div>`;
  })();

  const mg = p.markets.margins;
  const mrows = [
    [`${p.home.name} by 2+`, mg.home_by_2_plus, "var(--accent)"], [`${p.home.name} by 1`, mg.home_by_1, "var(--accent)"],
    ["Level", mg.draw, "#9AA69C"], [`${p.away.name} by 1`, mg.away_by_1, "#4D9FDB"], [`${p.away.name} by 2+`, mg.away_by_2_plus, "#4D9FDB"],
  ];
  const mmax = Math.max(...mrows.map(r => r[1]), 0.01);
  const h2hHTML = hh?.error ? `<div class="card"><h3 class="sec">${ICONS.repeat} Head to head</h3><div class="mini" style="margin:0">Couldn't load the head-to-head history right now.</div></div>`
    : hh?.summary?.played ? `<div class="card"><h3 class="sec">${ICONS.repeat} Head to head <span class="note">${hh.summary.played} meetings since ${esc(hh.summary.first_meeting || "")}</span></h3>
      <div class="scores"><div class="sc"><b style="color:${khl}">${hh.summary.wins_home}</b><span>${esc(hh.teams.home.name)} wins</span></div>
        <div class="sc"><b>${hh.summary.draws}</b><span>draws</span></div>
        <div class="sc"><b style="color:${kal}">${hh.summary.wins_away}</b><span>${esc(hh.teams.away.name)} wins</span></div></div>
      <table><tr><th>Date</th><th>Match</th><th class="num">Score</th></tr>
      ${hh.meetings.slice(0, 6).map(mt => `<tr><td class="mini">${esc(mt.date.slice(0, 7))}</td><td>${esc(mt.home)} v ${esc(mt.away)}</td><td class="num"><b>${esc(mt.score)}</b></td></tr>`).join("")}</table></div>` : "";

  out.innerHTML = heroHTML(p) + analysisCard(p, { home: p.home.name, away: p.away.name, over: "over", under: "under" }) + openingHTML + `
    <div class="duo">
      <div class="card"><h3 class="sec">${ICONS.clock} When the goals should come <span class="note">stoppage-time spikes are real</span></h3>${goalRiver(p, khl, kal)}
        <div class="mini">Each side's scoring threat minute by minute${realColors ? ", in their real colors" : ""}. The wider the river, the likelier they strike.</div></div>
      <div class="card"><h3 class="sec">${ICONS.grid} Winning margin <span class="note">how far apart they finish</span></h3>
        ${mrows.map(([l, v, c]) => bar(l, v, c, mmax)).join("")}
        <div class="mini" style="margin-top:8px">${esc(p.margin_note || "")}</div>
        <table class="heat" style="margin-top:12px"><tr><td></td>${[...Array(N)].map((_, j) => `<td class="mini">${j}</td>`).join("")}</tr>${heat}</table>
        <div class="mini">rows: ${esc(p.home.name)} goals · columns: ${esc(p.away.name)} goals · each cell is the % chance of that exact score · likeliest is ${esc(p.markets.correct_scores[0].score)} (${pct(p.markets.correct_scores[0].prob)})</div></div>
    </div>
    <div class="card"><h3 class="sec">${ICONS.users} Probable line-ups</h3><div id="pitchbox">${pitchHTML(lu, kh, ka)}</div></div>
    <div class="duo">
      <div class="card"><h3 class="sec">${ICONS.list} Every market, our fair price</h3>
        ${mkRows.map(([label, prob]) => bar(label, prob, "var(--market)", 1, `${pct(prob)} <span style="color:var(--market)">${odds(1/prob)}</span>`)).join("")}
        <div class="mini">bet any of these only when a sportsbook pays more than the fair price</div></div>
      <div class="card" id="playerprops">${scorers || `<div class="mini">No player scoring data for these teams.</div>`}${assisters}</div>
    </div>
    ${h2hHTML}
    ${(p.caveats || []).map(c => `<div class="caveat">${ICONS.warn} ${esc(c)}</div>`).join("")}`;
  if (!quiet) animateIn(out);
  $("#mathbtn", out).onclick = () => openExplain(p, `${p.home.name} v ${p.away.name}`);
}

/* ---- the one modal shell ---- */
function openModal(title, sub, body) {
  const ov = h("div", "overlay", `<div class="modal" role="dialog" aria-modal="true" aria-label="${esc(title)}">
    <button class="x" aria-label="Close">×</button>
    <h2>${esc(title)}</h2>
    ${sub ? `<div class="mini" style="margin-top:0">${sub}</div>` : ""}${body}</div>`);
  const onKey = (e) => { if (e.key === "Escape") close(); };
  const close = () => { ov.remove(); document.body.style.overflow = ""; document.removeEventListener("keydown", onKey); };
  ov.onclick = (e) => { if (e.target === ov) close(); };
  $(".x", ov).onclick = close;
  document.addEventListener("keydown", onKey);
  document.body.style.overflow = "hidden";
  document.body.appendChild(ov);
  $(".x", ov).focus();
}

/* ---- Edge board: best available price against the sharp-weighted fair price ---- */
const EDGE_SUB = "Every posted price has the sportsbook's margin removed, then the fair price is a weighted median across books with the sharpest book carrying the most weight. A bet is listed only when the best price you can take beats that fair price by enough to matter. Most days most prices do not, and passing is the right move.";
const stakeOf = (b) => { const p = Math.min(2, (b.stake_pct || 0) * SET.kelly / 0.25); return { pct: p, amount: SET.bankroll * p / 100 }; };
function edgeRow(b) {
  const st = stakeOf(b), fair = b.p_market > 0 ? 1 / b.p_market : null;
  const card = h("div", "card betcard" + (b.value ? " good" : ""), `<div class="edgerow">
    <div class="grade${b.grade ? "" : " none"}" title="${b.grade ? "A: the market and our model both see it. B: the market sees it. C: the two disagree." : "close, but not a bet"}">${esc(b.grade || "WATCH")}</div>
    <div><div class="o">${esc(b.outcome)}</div><div class="m">${esc(b.match || "")}${b.commence ? " · " + esc(whenOf(b.commence)) : ""}</div></div>
    <div class="px"><b>${fmtOdds(b.odds)}</b><span>${esc(b.book || "")}</span>
      ${b.price_vs_fair_pct != null ? `<div class="e${b.price_vs_fair_pct < 0 ? " negv" : ""}">${b.price_vs_fair_pct >= 0 ? "+" : ""}${b.price_vs_fair_pct}% against fair ${fmtOdds(fair)}</div>` : ""}</div>
    <ul class="why">${(b.reasons || []).map(r => `<li>${esc(r)}</li>`).join("")}</ul>
    <div class="act">${(b.flags || []).map(f => `<span class="flag">${esc(String(f).replace(/_/g, " "))}</span>`).join("")}
      ${b.value ? `<span>Stake ${st.pct.toFixed(2)}% of bankroll (${money(st.amount)})</span>` : ""}
      ${b.playable_to ? `<span>Still a bet down to ${fmtOdds(b.playable_to)}</span>` : ""}
      <button class="btn sm ghost">Add to journal</button></div></div>`);
  $("button", card).onclick = (e) => { addJournal(b, st.amount); e.target.textContent = "In your journal"; e.target.disabled = true; };
  return card;
}
function sweepLabel() {
  $("#sweep").textContent = S.league === "soccer" && S.home && S.away ? `Price ${S.home.name} v ${S.away.name}` : `Scan ${leagueLabel()} prices`;
}
/* shared by the Edge board and the player-prop comparison */
function renderEdge(out, d, pair) {
  out.innerHTML = "";
  const rows = d.selected?.bets || d.bets || [], watch = d.selected ? [] : d.watch || [];
  if (d.error && !rows.length) { out.append(h("div", "err", esc(d.detail || d.error))); return; }
  out.append(h("div", "tiles", [[d.fixtures ?? 0, "games priced"], [d.all_evaluated ?? 0, "prices checked"], [(d.bets || []).length, "clear the bar"],
    [d.n_books ?? 0, d.n_sharp_books ? "books, one of them sharp" : "books"]].map(([v, l]) => `<div class="tile2"><b>${v}</b><span>${l}</span></div>`).join("")));
  if (!rows.length) out.append(h("div", "card", `<h3 class="sec">${ICONS.bar} Nothing to bet right now</h3><div class="sub" style="margin:0">${esc(d.note
    || (d.fixtures ? "No price beats the fair price by enough to bet. That is the normal state, and passing costs nothing."
      : pair ? "No sportsbook lists this one yet. Prices usually appear a day or two before the start."
      : "No sportsbook is listing games in this window yet. Lines usually appear a day or two before the start."))}</div>`));
  rows.forEach(b => out.append(edgeRow(b)));
  if (watch.length) {
    out.append(h("h3", "sec", `Close, but not a bet <span class="note">best prices just short of the bar</span>`));
    watch.forEach(b => out.append(edgeRow(b)));
  }
  if (d.errors?.length) out.append(h("div", "mini", "Some prices could not be fetched: " + esc(d.errors.map(e => e.detail || e.code || e).join("; "))));
  out.append(h("div", "mini", esc([d.cached ? `prices from ${Math.round((d.cache_age_s || 0) / 60)} minutes ago, shared by every visitor` : "fresh prices",
    d.remaining_credits != null ? `odds credits left this month: ${d.remaining_credits}` : "",
    d.skipped?.length ? `${d.skipped.length} games skipped` : "", "an edge is a long-run advantage, never a sure thing"].filter(Boolean).join(" · "))));
  if (d.method) out.append(h("div", "mini", esc(d.method)));
  animateIn(out);
}
$("#sweep").onclick = async () => {
  const btn = $("#sweep"), out = $("#marketout"), lg = S.league;
  btn.disabled = true;   // a scan can spend odds credits; no double-fires
  out.innerHTML = LOADER("shopping the sportsbooks for prices…");
  try {
    const pair = lg === "soccer" && S.home && S.away ? { home: S.home.id, away: S.away.id } : undefined;
    const d = await api(lg === "soccer" ? "/api/soccer/edges" : `/api/${lg}/edges`, pair);
    if (lg === S.league) renderEdge(out, d, pair);
  } catch (e) { out.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  finally { btn.disabled = false; }
};

/* ---- bet journal: kept on this device only; closing line value is the yardstick ---- */
const J = { list: store.get("plus100.journal.v1", []), save() { store.set("plus100.journal.v1", this.list); } };
function addJournal(b, stake) {
  const ts = Math.floor(Date.now() / 1000);
  J.list.unshift({ id: `j_${ts}_${Math.random().toString(36).slice(2, 6)}`, ts, sport: b.sport || S.league, event: b.match || "", commence: b.commence || null,
    market: b.market, selection: b.outcome, line: b.line ?? null, odds: b.odds, book: b.book || "", stake: Math.round(stake * 100) / 100,
    fair_prob: b.p_market ?? null, model_prob: b.p_model ?? null, edge_pct: b.edge_pct ?? null, grade: b.grade || null,
    status: "open", closing_odds: null, clv_pct: null, settled_ts: null, note: "" });
  J.save();
}
function renderJournal() {
  const out = $("#journalout"), L = J.list;
  const settled = L.filter(x => ["won", "lost", "push"].includes(x.status));
  const staked = settled.reduce((s, x) => s + x.stake, 0);
  const profit = settled.reduce((s, x) => s + (x.status === "won" ? x.stake * (x.odds - 1) : x.status === "lost" ? -x.stake : 0), 0);
  const won = settled.filter(x => x.status === "won").length, lost = settled.filter(x => x.status === "lost").length;
  const clv = L.filter(x => x.clv_pct != null);
  const tile = (v, l, cls = "") => `<div class="tile2"><b class="${cls}">${v}</b><span>${l}</span></div>`;
  const seg = (name, opts, cur) => `<div class="seg" data-set="${name}">${opts.map(([v, l]) => `<button data-v="${v}" class="${String(cur) === String(v) ? "on" : ""}">${l}</button>`).join("")}</div>`;
  out.innerHTML = `<div class="tiles">
      ${tile(L.length, "bets logged")}${tile(`${won}-${lost}`, "won and lost")}
      ${tile(staked ? money(profit) : "–", "profit on settled bets", profit > 0 ? "pos" : profit < 0 ? "negv" : "")}
      ${tile(staked ? (profit / staked * 100).toFixed(1) + "%" : "–", "return on stakes")}
      ${tile(clv.length ? (clv.reduce((s, x) => s + x.clv_pct, 0) / clv.length).toFixed(1) + "%" : "–", "average closing line value")}
      ${tile(clv.length ? `${clv.filter(x => x.clv_pct > 0).length} of ${clv.length}` : "–", "beat the closing price")}</div>
    <div class="card"><h3 class="sec">${ICONS.dollar} Bankroll and display</h3>
      <div class="setgrid"><label class="fld">Bankroll<input class="field" id="set-bankroll" type="number" min="0" step="50" inputmode="decimal" value="${SET.bankroll}"></label>
        <div><div class="mini" style="margin:0 0 4px">Share of full Kelly</div>${seg("kelly", [[0.125, "Eighth"], [0.25, "Quarter"], [0.5, "Half"]], SET.kelly)}</div>
        <div><div class="mini" style="margin:0 0 4px">Odds shown as</div>${seg("oddsFormat", [["decimal", "Decimal"], ["american", "American"]], SET.oddsFormat)}</div></div>
      <div class="mini">Stakes on the Edge board are a share of Kelly on the fair price, never more than 2% of bankroll on one bet. Quarter Kelly keeps most of the growth with far smaller swings, and survives an edge that is overstated.</div></div>
    <div class="card"><h3 class="sec">${ICONS.list} Your bets <span class="note">stored on this device only</span></h3>
      ${L.length ? `<div class="tblwrap"><table class="tbl"><tr><th>Bet</th><th class="n">Price</th><th class="n">Stake</th><th>Closing price</th><th class="n">CLV</th><th>Result</th><th></th></tr>
        ${L.map(x => `<tr data-id="${esc(x.id)}"><td><b>${esc(x.selection)}</b>${x.grade ? ` <span class="flag">${esc(x.grade)}</span>` : ""}<div class="mini" style="margin:0">${esc(x.event)} · ${esc(x.book)} · ${new Date(x.ts * 1000).toLocaleDateString()}</div></td>
          <td class="n">${fmtOdds(x.odds)}</td><td class="n">${money(x.stake)}</td>
          <td><input data-f="closing_odds" type="number" step="0.01" min="1.01" inputmode="decimal" placeholder="decimal" aria-label="Closing price, decimal" value="${x.closing_odds ?? ""}"></td>
          <td class="n ${x.clv_pct > 0 ? "pos" : x.clv_pct < 0 ? "negv" : ""}">${x.clv_pct != null ? (x.clv_pct > 0 ? "+" : "") + x.clv_pct.toFixed(1) + "%" : "–"}</td>
          <td><select data-f="status" aria-label="Result">${["open", "won", "lost", "push", "void"].map(s => `<option${s === x.status ? " selected" : ""}>${s}</option>`).join("")}</select></td>
          <td><button class="btn sm ghost" data-del aria-label="Remove this bet">Remove</button></td></tr>`).join("")}</table></div>`
      : `<div class="mini" style="margin:0">Nothing logged yet. Use "Add to journal" on an Edge board price to track it here.</div>`}
      <div class="mini">Closing line value is your price against the last price before the start: (your odds / closing odds - 1). Bettors who beat the close win over time; results alone need thousands of bets to say anything.</div></div>`;
  $("#set-bankroll", out).onchange = (e) => { SET.bankroll = Math.max(0, Number(e.target.value) || 0); store.set("plus100.settings.v1", SET); };
  $$(".seg[data-set]", out).forEach(sg => sg.onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    SET[sg.dataset.set] = sg.dataset.set === "kelly" ? Number(b.dataset.v) : b.dataset.v;
    store.set("plus100.settings.v1", SET); renderJournal();
  });
  $$("tr[data-id]", out).forEach(tr => {
    const x = L.find(y => y.id === tr.dataset.id);
    $("[data-f=closing_odds]", tr).onchange = (e) => {
      const c = Number(e.target.value);
      x.closing_odds = c > 1 ? c : null; x.clv_pct = c > 1 ? (x.odds / c - 1) * 100 : null; J.save(); renderJournal();
    };
    $("[data-f=status]", tr).onchange = (e) => { x.status = e.target.value; x.settled_ts = x.status === "open" ? null : Math.floor(Date.now() / 1000); J.save(); renderJournal(); };
    $("[data-del]", tr).onclick = () => { J.list = L.filter(y => y !== x); J.save(); renderJournal(); };
  });
}

/* ---- parlays ---- */
async function loadParlays() {
  const out = $("#parlayout");
  if (!S.home || !S.away) { out.innerHTML = `<div class="card mini">Pick a match on the Predict page first, then come back here.</div>`; return; }
  out.innerHTML = LOADER("simulating this match over and over…");
  try {
    const d = await api("/api/parlay/suggest", { home: S.home.id, away: S.away.id, neutral: $("#neutral").checked });
    const list = d.parlays || (Array.isArray(d) ? d : []);
    $("#parlay-sub").textContent = `True combined chances from ${d.n_sims ? d.n_sims.toLocaleString() + " simulations" : "repeated simulations"} of your selected match. Build the combo in your book and take it only if their payout beats the "take if" number.`;
    if (!list.length) {
      out.innerHTML = "";
      out.append(h("div", "card", `<h3 class="sec">${ICONS.divide} No parlay clears the bar</h3>
        <div class="sub" style="margin:0">Every combination for this match either ${d.min_prob != null ? `has less than a ${pct(d.min_prob)} real chance` : "is too unlikely to be worth quoting"} or has no fair price worth quoting. Skipping is the right call here.</div>`));
      return;
    }
    const grid = h("div", "duo"); out.innerHTML = ""; out.append(grid);
    list.forEach(pl => grid.append(h("div", "card", `
      <div style="color:var(--accent-ink);font-weight:800;font-size:12.5px;margin-bottom:6px">${esc(pl.name)}${pl.n_legs >= 4 ? " · Boost eligible" : ""}</div>
      <b>${esc(pl.labels.join("  +  "))}</b>
      <div class="hbar" style="margin-top:10px"><div style="width:${pl.joint_prob*100}%;background:var(--accent)"></div></div>
      <div class="scores">
        <div class="sc"><b style="color:var(--accent-ink)">${pct(pl.joint_prob)}</b><span>hits</span></div>
        <div class="sc"><b>${odds(pl.fair_odds)}</b><span>fair odds</span></div>
        <div class="sc"><b style="color:var(--warn)">${odds(pl.min_quote)}</b><span>take if ≥</span></div>
      </div>
      ${pl.correlation_boost > 1.15 ? `<div class="mini">legs reinforce each other ×${pl.correlation_boost} vs independent; books often underpay these</div>` : ""}`)));
    animateIn(out);
  } catch (e) { out.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
}

/* ---- fantasy ---- */
async function loadFPL() {
  const out = $("#fplout");
  out.innerHTML = LOADER("loading the gameweek…");
  try {
    const [gw, team] = await Promise.all([api("/api/fpl/gw"), api("/api/fpl/squad")]);
    if (gw.error) { out.innerHTML = `<div class="card mini">${esc(gw.detail || gw.error)}</div>`; return; }
    $("#fpl-title").textContent = "Fantasy · " + gw.name;
    S.gw = gw; S.team = team.error ? null : team; S.teamSaved = team.last_saved || null;
    S.fplLoaded = !!S.team;
    renderFPL(out);
  } catch (e) { out.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
}

function renderFPL(out) {
  const gw = S.gw, t = S.team;
  if (!t) {
    out.innerHTML = `<div class="grid2"><div class="card mini">The model team's record store cannot be reached, so the team is not being advanced. ${S.teamSaved ? `Last saved record: ${S.teamSaved.points} points from gameweek ${S.teamSaved.created_gw} through ${S.teamSaved.through_gw}. Squad then: ${esc(S.teamSaved.squad.map(x => x.name).join(", "))}.` : "It retries when you come back to this tab."}</div>
      <div class="card" style="max-height:900px;overflow:auto"><h3 class="sec">Top projected players</h3>
      ${gw.players.slice(0, 40).map(p => `<div class="mini" style="padding:6px 0;border-bottom:1px solid var(--panel2)"><b>${esc(p.name)}</b> ${esc(p.pos)} · ${esc(p.team)} ${p.home ? "vs" : "at"} ${esc(p.opp)} · £${p.price.toFixed(1)}m · ${p.xpts.toFixed(1)} xPts</div>`).join("")}</div></div>`;
    return;
  }
  const byId = Object.fromEntries(t.squad.map(p => [p.id, p]));
  const xi = t.xi.map(id => byId[id]).filter(Boolean);
  const bench = t.squad.filter(p => !t.xi.includes(p.id));
  const capName = byId[t.captain] ? byId[t.captain].name : "";
  const XI_ROW = { GK: 0.9, DEF: 0.7, MID: 0.47, FWD: 0.22 };
  const rows = { GK: [], DEF: [], MID: [], FWD: [] };
  xi.forEach(p => rows[p.pos].push(p));
  let dots = "";
  Object.entries(rows).forEach(([pos, list]) => list.forEach((p, i) => {
    const ini = esc(initialsOf(p.name));
    dots += `<div class="pdot" tabindex="0" role="button" style="left:${(i+1)/(list.length+1)*100}%;top:${XI_ROW[pos]*100}%" title="${esc(p.name)}, ${esc(p.pos)} · ${esc(p.team)} ${p.home ? "vs" : "at"} ${esc(p.opp)} · ${p.xpts.toFixed(1)} xPts · £${p.price.toFixed(1)}m${p.id === t.captain ? " · captain" : ""}">
      <div class="face" style="border-color:${p.id === t.captain ? "#FFD24A" : "#fff"}">
        ${p.photo ? `<img src="${esc(p.photo)}" data-fallback="${ini}">` : ini}</div>
      <span class="pill" style="background:${rateColor(p.xpts, 5, 3)}">${p.xpts.toFixed(1)}</span>
      <div class="nm">${esc(p.name)}${p.id === t.captain ? " (C)" : ""}</div></div>`;
  }));
  const move = t.this_week.length
    ? t.this_week.map(x => `<b>${esc(x.out)}</b> out, <b>${esc(x.in)}</b> in (+${x.gain} projected)`).join("; ")
    : "held. No swap cleared the bar, so the free transfer banks for next week";
  const table = (list, title) => `<h3 class="sec">${title}</h3><table>
    <tr><th></th><th>Player</th><th>Fixture</th><th class="num">Price</th><th class="num">xPts</th></tr>
    ${list.map(p => `<tr><td>${p.photo ? `<img class="face-s" loading="lazy" decoding="async" src="${esc(p.photo)}" data-hide>` : ""}</td>
      <td><b>${esc(p.name)}</b> <span class="mini">${esc(p.pos)}</span></td>
      <td class="mini">${esc(p.team)} ${p.home ? "vs" : "at"} ${esc(p.opp)}</td>
      <td class="num">£${p.price.toFixed(1)}m</td>
      <td class="num"><span class="pill" style="background:${rateColor(p.xpts, 5, 3)}">${p.xpts.toFixed(1)}</span></td></tr>`).join("")}</table>`;

  out.innerHTML = `<div class="grid2">
    <div class="card">
      <h3 class="sec">${ICONS.star} The Plus100 team, playing by the rules</h3>
      <div class="tiles" style="margin-top:12px">
        <div class="tile"><b class="count">${t.season_points}</b><span>actual points so far</span></div>
        <div class="tile"><b class="count">${t.live_gw_points}</b><span>live, this round</span></div>
        <div class="tile"><b class="count">${t.projected_points}</b><span>projected next</span></div>
        <div class="tile"><b>£${t.bank.toFixed(1)}m</b><span>in the bank · ${t.banked_transfers} free transfer${t.banked_transfers === 1 ? "" : "s"}</span></div>
      </div>
      <div class="mini" style="margin:10px 0 12px"><b>This week:</b> ${move}. Captain: <b style="color:var(--accent-ink)">${esc(capName)}</b>.</div>
      <div class="pitchwrap" style="aspect-ratio:100/118">${pitchSVG(118)}${dots}</div>${PDOT_INFO}
      <div class="bench"><span class="mini" style="margin-top:0">bench</span>
        ${bench.map(p => `<div class="bp">${p.photo ? `<img loading="lazy" decoding="async" src="${esc(p.photo)}" data-hide>` : ""}<div>${esc(p.name)}</div><div>£${p.price.toFixed(1)}m</div></div>`).join("")}</div>
      ${t.scores.length ? `<div class="mini" style="margin-top:8px">Finished rounds: ${t.scores.map(s => `GW${s.gw}: <b>${s.points}</b>`).join(" · ")}</div>` : ""}
      <div class="mini" style="margin-top:8px">${esc(t.note)}${t.durable ? "" : " (Warning: durable storage is not connected on this server, so history resets on restart.)"}</div>
    </div>
    <div class="card" style="max-height:900px;overflow:auto">${table(gw.players.slice(0, 40), "Top projected players")}</div>
  </div>`;
  animateIn(out);
}

/* ---- About: what this is, and the current league's report card ---- */
function reportHTML(r) {
  const vm = r.vs_market || {};
  return `<h3 class="sec">${ICONS.check} Report card: ${esc(leagueLabel())} <span class="note">${esc(r.window)} · ${Number(r.n).toLocaleString()} games</span></h3>
    <div class="tiles">${r.headline.map(t => `<div class="tile2"><b>${esc(t.value)}</b><span>${esc(t.label)}</span></div>`).join("")}</div>
    <div class="tblwrap"><table class="tbl"><tr><th>When we said</th><th class="n">Games</th><th class="n">We said</th><th class="n">It happened</th></tr>
      ${r.calibration.map(b => `<tr><td>${esc(b.bucket || "")}</td><td class="n">${Number(b.n).toLocaleString()}</td><td class="n">${pct(b.predicted)}</td><td class="n">${pct(b.actual)}</td></tr>`).join("")}</table></div>
    <div class="mini">A calibrated model's two right-hand columns match in every row.</div>
    ${vm.rows?.length ? `<h3 class="sec" style="margin-top:18px">Against the sportsbooks</h3><div class="tblwrap"><table class="tbl">${vm.rows.map(x => `<tr><td>${esc(x.label)}</td><td class="n">${esc(x.value)}</td></tr>`).join("")}</table></div>` : ""}
    ${vm.note ? `<p class="sub" style="margin:10px 0 0">${esc(vm.note)}</p>` : ""}
    <p class="mini">${esc(r.method || "")}</p>${(r.notes || []).map(n => `<p class="mini">${esc(n)}</p>`).join("")}`;
}
async function renderAbout() {
  const lg = S.league, fe = S.meta.soccer?.fantasy_eval;
  $("#aboutout").innerHTML = `
    <p class="sub">Plus100 is a statistics tool. It estimates the chance of soccer, basketball, football and tennis outcomes from historical results and compares them with sportsbook prices. It is not a sportsbook, takes no bets, and has no tie to any operator.</p>
    <h3 class="sec">Where an edge really comes from</h3>
    <p class="sub">In every sport we measured, the closing price was a better forecast than our model, and betting the model against it lost money. So the model here is a second opinion, and it prices games and markets that have no line yet. A bet is only ever flagged when a sportsbook's price is better than the fair price worked out from all the books together. That, shopping for the best price, and passing most of the time is how consistent bettors operate.</p>
    <h3 class="sec">Chances are not certainty</h3>
    <p class="sub">A 60% chance fails 4 times in 10. Even the strongest flagged bet loses regularly; an edge only shows across many bets. There is no 100% win rate, here or anywhere.</p>
    <div id="reportbox">${LOADER("grading the model…")}</div>
    ${lg === "soccer" && fe ? `<h3 class="sec" style="margin-top:18px">How good the fantasy projections are</h3><p class="sub">${fe.measured ?? fe.pairs > 0 ? "" : "Not yet measured against real results on this server, so treat the projections as estimates. "}${esc(fe.note || "")}</p>` : ""}
    <h3 class="sec" style="margin-top:18px">Play it safe</h3>
    <p class="sub">Only bet money you can afford to lose. If it stops being fun, call 1-800-GAMBLER: free, confidential, always open. Nothing here is financial advice; you alone decide whether and how much to bet.</p>`;
  try {
    const r = await api(lg === "soccer" ? "/api/soccer/report" : `/api/${lg}/report`);
    if (lg === S.league && $("#reportbox")) $("#reportbox").innerHTML = reportHTML(r);
  } catch (e) { if ($("#reportbox")) $("#reportbox").innerHTML = `<div class="mini">The report card could not be loaded right now (${esc(e.message)}).</div>`; }
}

/* ---- sport, league and appearance switching ---- */
function clearSlots() {
  for (const key of ["home", "away"]) {
    const slot = $(key === "home" ? "#slot-home" : "#slot-away");
    S[key] = null; $("input", slot).value = ""; slot.classList.remove("filled");
    setSlotArt(slot, null, "", ""); $(".dd", slot).hidden = true;
  }
  S.prediction = null; S.kickoff = null; $("#results").innerHTML = "";
  updateGo(); updateSwap(); sweepLabel();
}
const segHTML = (opts, cur) => opts.map(([v, l]) => `<button data-v="${v}" class="${String(v) === String(cur) ? "on" : ""}">${esc(l)}</button>`).join("");
function drawSwitches() {
  $("#sportsw").innerHTML = SPORTS.map(s => `<button data-s="${s.id}" class="${s.id === S.sport ? "on" : ""}">${esc(s.label)}</button>`).join("");
  const lgs = sportNow().leagues;
  $("#leaguesw").hidden = lgs.length < 2;
  $("#leaguesw .seg").innerHTML = segHTML(lgs.map(l => [l.id, l.label]), S.league);
}
function drawTennisOpts() {
  $("#opt-tour").innerHTML = segHTML([["atp", "ATP"], ["wta", "WTA"]], S.tennis.tour);
  $("#opt-surface").innerHTML = segHTML([["hard", "Hard"], ["clay", "Clay"], ["grass", "Grass"]], S.tennis.surface);
  $("#opt-bestof").innerHTML = segHTML([[3, "Best of 3"], [5, "Best of 5"]], S.tennis.best_of);
}
function applySport() {
  const sp = sportNow(), kind = sp.kind;
  const saved = localStorage.getItem("plus100.league." + sp.id);
  S.league = sp.leagues.some(l => l.id === S.league) ? S.league : sp.leagues.some(l => l.id === saved) ? saved : sp.leagues[0].id;
  const c = COPY[S.league];
  document.documentElement.dataset.sport = sp.id;
  document.body.classList.toggle("board", kind !== "soccer");
  drawSwitches(); drawTennisOpts(); applyTheme();
  $("#predict-h1").textContent = c.h1;
  document.title = `Plus100 · ${leagueLabel()}`;
  $("#railtitle").textContent = c.rail;
  $("#fixtures").classList.toggle("card", kind !== "soccer");
  $("#edge-sub").textContent = EDGE_SUB;
  const narrow = matchMedia("(max-width: 780px)").matches;   // phones: a placeholder that fits the slot
  [["#slot-home", kind === "tennis" ? "PLAYER 1" : "HOME"], ["#slot-away", kind === "tennis" ? "PLAYER 2" : "AWAY"]].forEach(([id, label]) => {
    $("label", $(id)).textContent = label; $("input", $(id)).placeholder = narrow ? c.phShort : c.ph;
  });
  $("#go span").textContent = `Predict this ${c.unit}`;
  $("label.switch").hidden = kind === "tennis";
  $("label.switch .lbl").textContent = c.neutral;
  $("#tennis-opts").hidden = kind !== "tennis";
  $("#marketout").innerHTML = "";
  const onPage = $$(".page").find(p => p.classList.contains("on"));
  if (kind !== "soccer" && onPage && (onPage.id === "page-parlays" || onPage.id === "page-fantasy")) $$("#nav button")[0].click();
  clearSlots();
  metaCopy();
  leagueMeta().then(metaCopy).catch(() => {});
  S.fixturesSig = null;
  $("#fixtures").innerHTML = LOADER("fetching the schedule…");
  loadFixtures();
  if (onPage?.id === "page-about") renderAbout();
}
/* appearance: every sport has a day and a night palette; Auto follows the system */
const MQ_DARK = matchMedia("(prefers-color-scheme: dark)");
function applyTheme() {
  S.dark = S.theme === "dark" || (S.theme === "auto" && MQ_DARK.matches);
  document.documentElement.classList.toggle("dark", S.dark);
  $$("#themesw button").forEach(b => b.classList.toggle("on", b.dataset.theme === S.theme));
  $('meta[name="theme-color"]').content = getComputedStyle(document.documentElement).getPropertyValue("--bg").trim();
}
/* team colours are tuned for the surface they sit on, so a result is redrawn when the surface changes */
const rethemeResult = () => { if (S.prediction && kindNow() !== "soccer" && S.home && S.away) predictNow(); };
MQ_DARK.addEventListener("change", () => { if (S.theme === "auto") { applyTheme(); rethemeResult(); } });
$("#themesw").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b || b.dataset.theme === S.theme) return;
  S.theme = b.dataset.theme; localStorage.setItem("plus100.theme", S.theme); applyTheme(); rethemeResult();
});
$("#sportsw").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b || b.dataset.s === S.sport) return;
  S.sport = b.dataset.s; localStorage.setItem("plus100.sport.v2", S.sport); applySport();
});
$("#leaguesw").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b || b.dataset.v === S.league) return;
  S.league = b.dataset.v; localStorage.setItem("plus100.league." + S.sport, S.league); applySport();
});
$("#tennis-opts").addEventListener("click", (e) => {
  const b = e.target.closest("button"), box = b?.closest(".seg"); if (!b) return;
  const key = { "opt-tour": "tour", "opt-surface": "surface", "opt-bestof": "best_of" }[box.id];
  S.tennis[key] = key === "best_of" ? Number(b.dataset.v) : b.dataset.v;
  drawTennisOpts();
  if (key === "tour") clearSlots();           // players belong to one tour
  else if (S.prediction) predictNow();
});

/* ---- two sides' colours for bars and numbers, tuned for the current surface ---- */
function sideColors(a, b) {
  const cs = getComputedStyle(document.documentElement);
  const fa = cs.getPropertyValue("--side-a").trim(), fb = cs.getPropertyValue("--side-b").trim();
  const ka = kitColor(a?.color, S.dark) || fa;
  let kb = kitColor(b?.color, S.dark) || fb;
  if (cdist(ka, kb) < 95) kb = kitColor(b?.alt, S.dark) || fb;
  return [ka, kb];
}
const lineRows = (rows, a, b, ca, cb) => rows.map(r => `<div class="linerow"><b>${r.line > 0 && a === "home_cover" ? "+" : ""}${r.line}</b>
  <div class="hbar"><div style="width:${r[a] * 100}%;background:${ca}"></div></div><span>${pct(r[a], 0)}</span>
  <div class="hbar"><div style="width:${r[b] * 100}%;background:${cb}"></div></div><span>${pct(r[b], 0)}</span></div>`).join("");

/* =====================================================================
   Margin leagues (NBA, NFL, college football): one payload shape, one page.
   A game is a point margin and a point total.
   ===================================================================== */
function renderMargin(out, p) {
  const [kh, ka] = sideColors(p.home, p.away);
  const w = p.win_prob, pr = p.projected, neutral = p.neutral_venue, c = COPY[S.league];
  const fav = w.home >= w.away ? "home" : "away";
  const ab = (key) => p[key].abbr || p[key].name;
  const logo = (t) => t.logo ? `<img src="${esc(t.logo)}" alt="" loading="lazy">` : `<div class="ph"></div>`;
  const caption = (key, tag) => [neutral ? c.neutral : tag, p[key].rank ? `ranked ${p[key].rank}` : "", p[key].record].filter(Boolean).join(" · ")
    + ` <i>· ${esc(p[key].rating_text || "Elo " + p[key].elo)}</i>`;
  const row = (key, col, tag) => `<div class="sb-row${fav === key ? " fav" : ""}">${logo(p[key])}
      <div><div class="nm">${esc(p[key].name)}</div><span class="side">${caption(key, tag)}</span></div>
      <div class="win"><div class="pct count" style="color:${col}">${pct(w[key])}</div><div class="fair">fair ${fmtOdds(w.fair_odds[key])}</div></div>
      <div class="pts count">${pr[key].toFixed(0)}</div></div>`;
  const cells = p.adjustments.filter(a => a.applies_to === "margin").slice(0, 3);
  const sgn = (v) => (v > 0 ? "+" : "") + v;
  const spreadTxt = Math.abs(pr.margin) < 0.05 ? "pick 'em" : `${ab(pr.margin >= 0 ? "home" : "away")} -${Math.abs(pr.margin).toFixed(1)}`;
  const mv = p.model_view, mk = p.market;
  const bands = p.margin_bands, bmax = Math.max(...bands.map(b => b.prob), 0.01);
  const restTxt = (t) => t.rest_days == null ? "" : t.rest_days <= 1 && S.league === "nba" ? "second night of a back-to-back"
    : `${t.rest_days} days since their last game`;
  const injList = (t) => t.injuries_note ? `<div class="mini" style="margin:4px 0 2px">${esc(t.injuries_note)}</div>`
    : t.injuries_unavailable ? `<div class="mini" style="margin:4px 0 2px">The injury report is unavailable right now, so nobody is priced as missing.</div>`
    : (t.injuries || []).length
    ? t.injuries.slice(0, 12).map(i => `<div class="inj"><span><b>${esc(i.player)}</b>${i.pos ? ` <span class="mini">${esc(i.pos)}</span>` : ""}${i.ppg ? ` <span class="mini">${i.ppg} ppg</span>` : ""}</span><span class="st ${/^out/i.test(i.status || "") ? "out" : ""}">${esc(i.status || "")}${i.detail ? ` · ${esc(i.detail)}` : ""}</span></div>`).join("")
    : `<div class="mini" style="margin:4px 0 2px">No one listed on the injury report.</div>`;
  const starter = (t) => t.starter ? `<div class="inj"><span><b>${esc(t.starter.name)}</b> <span class="mini">${esc(t.starter.pos)}</span></span><span class="st${t.starter.is_backup ? " out" : ""}">${t.starter.is_backup ? "not the regular starter" : esc(t.starter.status)}</span></div>` : "";
  const wx = p.weather ? [p.weather.temperature != null ? `${p.weather.temperature}°F` : "", p.weather.gust != null ? `gusts ${p.weather.gust} mph` : "",
    p.weather.precipitation != null ? `${p.weather.precipitation}% chance of rain or snow` : ""].filter(Boolean).join(", ") : "";
  const h2h = p.h2h || [], ts = p.teaser;
  const second = p.half_time ? `<div class="card"><h3 class="sec">${ICONS.clock} At half-time <span class="note">projected ${p.half_time.proj_home}–${p.half_time.proj_away}</span></h3>
        ${bar(`${p.home.name} ahead`, p.half_time.home, kh)}${bar(`${p.away.name} ahead`, p.half_time.away, ka)}
        <div class="mini" style="margin-top:10px">Half-time leads carry only part of the full-game margin, so the underdog is closer here than at the final buzzer.</div></div>`
    : p.key_numbers ? `<div class="card"><h3 class="sec">${ICONS.star} Key numbers <span class="note">chance the game ends exactly this far apart</span></h3>
        ${p.key_numbers.map(k => bar(`by exactly ${k.margin}`, k.prob, "var(--accent)", Math.max(...p.key_numbers.map(x => x.prob)))).join("")}
        <div class="mini" style="margin-top:10px">Scoring comes in threes and sevens, so half a point through 3 or 7 is worth far more than half a point anywhere else. Every spread on this page already counts that.</div></div>` : "";
  out.innerHTML = `<div class="hero">
    <div class="sb-top"><span><b>Projected final</b>${neutral ? " · " + esc(c.neutral) : ""}${p.league ? " · " + esc(p.league) : ""}</span>
      <span class="ln">${esc(spreadTxt)} · O/U ${pr.total.toFixed(1)}${mk ? ` <i class="mk">books ${esc(mk.text || "")}${mk.total != null ? ` · O/U ${mk.total}` : ""}</i>` : ""}</span></div>
    ${row("home", kh, "home")}
    ${row("away", ka, "away")}
    <div class="sb-bar"><div class="stack"><div style="width:${w.home * 100}%;background:${kh}"></div><div style="width:${w.away * 100}%;background:${ka}"></div></div>
      <div class="cap"><span style="color:${kh}">${esc(ab("home"))} ${pct(w.home, 0)}</span><span>win probability</span><span style="color:${ka}">${pct(w.away, 0)} ${esc(ab("away"))}</span></div></div>
    <div class="sb-cells" style="grid-template-columns:repeat(${cells.length},1fr)">${cells.map(a => `<div class="${a.value ? "on" : ""}"><b>${sgn(a.value)}</b><span>${esc(a.label.toLowerCase())}, in points</span></div>`).join("")}</div>
    <div class="sb-foot"><span class="note">${esc(p.margin_note)}${mv && p.basis === "market" ? ` Our ratings alone: ${esc(mv.spread)}, total ${mv.total}.` : ""}</span>
      <button class="mathbtn" id="mathbtn">${ICONS.divide} How these numbers were made</button></div>
  </div>
    ${analysisCard(p, { home: ab("home"), away: ab("away"), over: "over", under: "under" })}
    <div class="duo">
      <div class="card"><h3 class="sec">${ICONS.grid} Winning margin <span class="note">how far apart they finish</span></h3>
        ${bands.map(b => bar(b.label, b.prob, b.side === "home" ? kh : b.side === "away" ? ka : "var(--line-strong)", bmax)).join("")}
        <div class="mini" style="margin-top:10px">Each band is the chance the final margin lands there. Bars are scaled to the most likely band.</div></div>
      ${second}
    </div>
    <div class="duo">
      <div class="card"><h3 class="sec">${ICONS.bar} Spread lines <span class="note">chance each side covers</span></h3>
        <div class="linerow hd"><span>line</span><span><span class="full">${esc(p.home.name)}</span><span class="abbr">${esc(ab("home"))}</span></span><span></span><span><span class="full">${esc(p.away.name)}</span><span class="abbr">${esc(ab("away"))}</span></span><span></span></div>
        ${lineRows(p.spreads, "home_cover", "away_cover", kh, ka)}
        <div class="mini" style="margin-top:10px">Lines are from ${esc(p.home.name)}'s side: a negative number means they are giving points. On a whole-number line the rest is a push.</div></div>
      <div class="card"><h3 class="sec">${ICONS.list} Total points <span class="note">over / under</span></h3>
        <div class="linerow hd"><span>line</span><span>over</span><span></span><span>under</span><span></span></div>
        ${lineRows(p.totals, "over", "under", "var(--accent)", "var(--line-strong)")}
        <div class="mini" style="margin-top:10px">Centred on ${pr.total.toFixed(1)}; totals scatter by about ${p.inputs.sd_total} points from game to game.</div></div>
    </div>
    ${ts ? `<div class="card"><h3 class="sec">${ICONS.divide} Six-point teaser legs <span class="note">each leg alone</span></h3>
      ${ts.legs.map(l => `<div class="inj"><span><b>${esc(l.team)}</b> ${sgn(l.from)} moved to ${sgn(l.to)}${l.crosses_3_and_7 ? ` <span class="flag">crosses 3 and 7</span>` : ""}</span><span class="st score">${pct(l.win)} wins</span></div>`).join("")}
      <div class="mini">A two-leg teaser needs each leg to win ${Object.entries(ts.break_even).map(([px, v]) => `${pct(v)} at ${px}`).join(", ")}. Since 2002, legs crossing both 3 and 7 won ${pct(ts.record.crossing_3_and_7.wins / ts.record.crossing_3_and_7.n)} of ${ts.record.crossing_3_and_7.n.toLocaleString()}; all other legs ${pct(ts.record.other_legs.wins / ts.record.other_legs.n)}. ${esc(ts.note)}</div></div>` : ""}
    <div class="duo">
      <div class="card"><h3 class="sec">${ICONS.users} ${S.league === "cfb" ? "Availability" : "Injuries and rest"}</h3>
        ${["home", "away"].map(k => `<div class="sb-team"><b>${esc(p[k].name)}</b><span>${esc(restTxt(p[k]))}</span></div>${starter(p[k])}${injList(p[k])}`).join("")}
        ${wx ? `<div class="mini" style="margin-top:10px">Forecast at kick-off: ${esc(wx)}.</div>` : ""}</div>
      <div class="card"><h3 class="sec">${ICONS.repeat} Head to head <span class="note">most recent first</span></h3>
        ${h2h.length ? h2h.map(g => `<div class="inj"><span>${esc(g.date)} · ${esc(g.away)} @ <b>${esc(g.home)}</b></span><span class="st score">${esc(g.score)}</span></div>`).join("") : `<div class="mini">No meetings in the stored seasons.</div>`}</div>
    </div>
    ${S.league === "nba" ? `<div class="card" id="props"><h3 class="sec">${ICONS.users} Player props <span class="note">points, rebounds, assists, threes</span></h3>
      <div id="propsbody">${LOADER("pulling player game logs…")}</div></div>` : ""}
    ${(p.caveats || []).map(x => `<div class="caveat">${ICONS.warn} ${esc(x)}</div>`).join("")}`;
  $("#mathbtn", out).onclick = () => openExplain(p, `${p.away.name} at ${p.home.name}`);
  animateIn(out);
}

/* ---- player props: projected lines per player, then an explicit (paid) check against the books ---- */
function renderProps(box, r, q) {
  if (!box) return;
  if (!r.ok) { box.innerHTML = `<div class="mini" style="margin:0">Couldn't load player averages right now${r.e?.message ? ` (${esc(r.e.message)})` : ""}.</div>`; return; }
  const d = r.d, [kh, ka] = sideColors(S.home, S.away);
  const cell = (lbl, s, color) => s && s.line != null
    ? `<div class="pcell"><span class="lb">${lbl}</span><b${s.line_source === "book" ? ' class="bk" title="the sportsbook line"' : ""}>${s.line}</b><span class="ov" style="color:${s.over >= .5 ? color : "var(--muted)"}">O ${pct(s.over, 0)}</span></div>`
    : `<div class="pcell"><span class="lb">${lbl}</span><b>–</b></div>`;
  const prow = (pl, color) => {
    const tag = pl.status && /questionable|doubtful|out|probable|gtd/i.test(pl.status)
      ? `<span class="ptag${/out/i.test(pl.status) ? " out" : ""}">${esc(pl.status)}</span>` : "";
    const sub = [pl.pos, pl.minutes != null ? `${Number(pl.minutes).toFixed(0)} min` : "",
      pl.games_this_season != null ? `${pl.games_this_season} gp this season` : (pl.games ? `${pl.games} gp` : "")].filter(Boolean).join(" · ");
    return `<div class="prow">
      <div class="pname">${pl.headshot ? `<img src="${esc(pl.headshot)}" alt="" loading="lazy" data-hide>` : ""}<div><div class="nm"><b>${esc(pl.name)}</b>${tag}</div><span>${esc(sub)}</span></div></div>
      <div class="pcells">${cell("PTS", pl.stats?.points, color)}${cell("REB", pl.stats?.rebounds, color)}${cell("AST", pl.stats?.assists, color)}${cell("3PM", pl.stats?.threes, color)}</div></div>`;
  };
  const side = (t, color) => { const players = t?.players || [];
    return `<div class="props-team"><div class="sb-team"><b>${esc(t?.name || "")}</b><span>${players.length} players</span></div>
      ${players.length ? players.map(pl => prow(pl, color)).join("") : `<div class="mini" style="margin:4px 0">No player data.</div>`}</div>`; };
  const sources = Array.isArray(d.sources) ? d.sources : typeof d.sources === "string" ? [d.sources] : [];
  box.innerHTML = `<div class="props-cols">${side(d.home, kh)}${side(d.away, ka)}</div>
    <div class="mini">"O" is our chance he finishes over the line.${d.note ? " " + esc(d.note) : ""}</div>
    ${(d.caveats || []).map(c => `<div class="caveat">${ICONS.warn} ${esc(c)}</div>`).join("")}
    ${sources.length ? `<div class="mini">Sources: ${esc(sources.join(", "))}</div>` : ""}
    <div class="props-mkt"><button class="btn" id="propsmkt">Compare with the sportsbooks</button><div id="propsmktout"></div></div>`;
  $("#propsmkt", box).onclick = async () => {
    const btn = $("#propsmkt", box), out = $("#propsmktout", box);
    btn.disabled = true;   // real odds credits are spent on every click
    out.innerHTML = LOADER("shopping the sportsbooks for player prices…");
    try {
      renderEdge(out, await api("/api/nba/props/market", { home: q.home, away: q.away }), true);
    } catch (e) { out.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
    finally { btn.disabled = false; }
  };
}

/* =====================================================================
   Tennis: who wins from surface ratings, sets and games from the point model.
   ===================================================================== */
function renderTennis(out, p) {
  const k1 = "var(--accent)", k2 = "var(--side-b)";
  const w = p.win_prob, fav = w.p1 >= w.p2 ? "p1" : "p2", g = p.games;
  const short = (pl) => pl.name.split(" ").slice(-1)[0];
  const row = (key, col) => { const pl = p[key];
    return `<div class="sb-row${fav === key ? " fav" : ""}"><div class="ph" style="display:grid;place-items:center;font-family:var(--num);font-weight:700;color:var(--dim)">${pl.rank ?? "–"}</div>
      <div><div class="nm">${esc(pl.name)}</div><span class="side">${esc([pl.country, `${pl.matches} matches`, pl.days_since != null ? `last played ${pl.days_since} days ago` : ""].filter(Boolean).join(" · "))}</span></div>
      <div class="win"><div class="pct count">${pl.elo_surface}</div><div class="fair">${esc(p.surface)} rating · ${pl.elo} overall</div></div>
      <div class="pts count" style="color:${col}">${pct(w[key], 0)}</div></div>`; };
  const smax = Math.max(...p.sets.map(s => s.prob));
  const formList = (pl) => (pl.form || []).length ? pl.form.map(f => `<div class="inj"><span>${esc(f.date)} · <b>${f.won ? "beat" : "lost to"}</b> ${esc(f.opp)}${f.surface ? ` <span class="mini">${esc(f.surface)}</span>` : ""}</span><span class="st score">${esc(f.score)}</span></div>`).join("")
    : `<div class="mini" style="margin:4px 0">No recent matches on record.</div>`;
  out.innerHTML = `<div class="hero">
    <div class="sb-top"><span><b>Match winner</b> · ${esc(p.tour.toUpperCase())} · ${esc(p.surface)} · best of ${p.best_of}</span>
      <span class="ln">fair ${fmtOdds(w.fair_odds.p1)} / ${fmtOdds(w.fair_odds.p2)}</span></div>
    ${row("p1", k1)}${row("p2", k2)}
    <div class="sb-bar"><div class="stack"><div style="width:${w.p1 * 100}%;background:${k1}"></div><div style="width:${w.p2 * 100}%;background:${k2}"></div></div>
      <div class="cap"><span>${esc(short(p.p1))} ${pct(w.p1, 0)}</span><span>win probability</span><span>${pct(w.p2, 0)} ${esc(short(p.p2))}</span></div></div>
    <div class="sb-cells">
      <div class="on"><b>${g.expected_total}</b><span>games expected in the match</span></div>
      <div><b>${pct(p.first_set[fav], 0)}</b><span>${esc(short(p[fav]))} takes the first set</span></div>
      <div><b>${pct(g.tiebreak_any, 0)}</b><span>at least one tiebreak</span></div>
    </div>
    <div class="sb-foot"><span class="note">${esc(short(p[fav]))} wins in straight sets ${pct(p.straight_sets[fav], 0)} of the time.</span>
      <button class="mathbtn" id="mathbtn">${ICONS.divide} How these numbers were made</button></div>
  </div>
    ${analysisCard(p, { p1: short(p.p1), p2: short(p.p2) })}
    <div class="duo">
      <div class="card"><h3 class="sec">${ICONS.grid} Set score <span class="note">${esc(short(p.p1))} first</span></h3>
        ${p.sets.map(s => bar(s.score, s.prob, s.winner === "p1" ? k1 : k2, smax)).join("")}
        <div class="mini" style="margin-top:10px">Sets are not independent in real results: a player on form tends to stay on form, so straight-set scores are likelier than a coin-flip model says. That is built in.</div></div>
      <div class="card"><h3 class="sec">${ICONS.list} Total games <span class="note">over / under</span></h3>
        <div class="linerow hd"><span>line</span><span>over</span><span></span><span>under</span><span></span></div>
        ${lineRows(g.totals, "over", "under", "var(--accent)", "var(--line-strong)")}
        <div class="mini" style="margin-top:10px">Expected ${g.expected_total} games. Retirements are not priced.</div></div>
    </div>
    <div class="duo">
      <div class="card"><h3 class="sec">${ICONS.bar} Games handicap <span class="note">${esc(short(p.p1))}'s line</span></h3>
        <div class="linerow hd"><span>line</span><span>${esc(short(p.p1))}</span><span></span><span>${esc(short(p.p2))}</span><span></span></div>
        ${lineRows(g.handicaps.map(x => ({ ...x, home_cover: x.p1_cover })), "home_cover", "p2_cover", k1, k2)}
        <div class="mini" style="margin-top:10px">${esc(short(p.p1))} is expected to win ${g.expected_margin > 0 ? "+" : ""}${g.expected_margin} games more than ${esc(short(p.p2))} over the match.</div></div>
      <div class="card"><h3 class="sec">${ICONS.repeat} Past meetings <span class="note">most recent first</span></h3>
        ${(p.h2h || []).length ? p.h2h.map(m => `<div class="inj"><span>${esc(m.date)} · <b>${esc(short(p[m.winner]))}</b> · ${esc([m.tournament, m.round, m.surface].filter(Boolean).join(", "))}</span><span class="st score">${esc(m.score)}</span></div>`).join("")
          : `<div class="mini">These two have not met in the stored matches.</div>`}</div>
    </div>
    <div class="duo">
      <div class="card"><h3 class="sec">${ICONS.clock} ${esc(p.p1.name)}, last matches</h3>${formList(p.p1)}</div>
      <div class="card"><h3 class="sec">${ICONS.clock} ${esc(p.p2.name)}, last matches</h3>${formList(p.p2)}</div>
    </div>
    ${(p.caveats || []).map(x => `<div class="caveat">${ICONS.warn} ${esc(x)}</div>`).join("")}`;
  $("#mathbtn", out).onclick = () => openExplain(p, `${p.p1.name} against ${p.p2.name}`);
  animateIn(out);
}

/* ---- start: theme and copy for the chosen sport first, then wait for the server ---- */
applySport();
boot();
