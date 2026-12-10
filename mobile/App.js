/* Plus100 mobile: quantitative decision engine (Expo Go, latest SDK).
   Data-dense dashboard: probability visuals, real formulas with this match's
   numbers, H2H / form / Elo-history analytics. Backend: FastAPI on Mac or
   cloud (server address editable in Settings). */
import AsyncStorage from "@react-native-async-storage/async-storage";
import { Feather, Ionicons } from "@expo/vector-icons";
import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AccessibilityInfo, ActivityIndicator, Animated, Easing, Image, KeyboardAvoidingView,
  LayoutAnimation, Modal, Platform, Pressable, ScrollView, StatusBar, StyleSheet, Switch,
  Text, TextInput, View, useColorScheme,
} from "react-native";
import { SafeAreaProvider, useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Circle, Defs, G, Line, LinearGradient as SvgGrad, Path, Polyline, Rect,
  Stop, Text as SvgText } from "react-native-svg";

const DEFAULT_SERVER = "https://plus100.onrender.com";

/* One palette per sport, each with a day and a night version (contrast-checked
   in docs/research/design-tokens-tables.md). Slots are semantic: accent = our
   model, actions and active states; market = the sportsbooks; pos / neg = value
   and loss; warn = caution. Screens never name a sport colour. */
const THEMES = {
  soccer: {
    light: {  // Matchday
      bg: "#F2F7F0", panel: "#FFFFFF", panel2: "#EAF2E6", sideBg: "#FFFFFF", heroBg: "#0E713A", heroInk: "#FFFFFF",
      heroDim: "rgba(255,255,255,0.85)", heroLine: "#D9E5D4", track: "#EAF2E6", line: "#D9E5D4",
      lineStrong: "#7D8D7D", ink: "#16251A", dim: "#49604C", muted: "#5B715E", accent: "#0C9D45",
      accentInk: "#007632", accentFill: "#007632", onAccent: "#FFFFFF", accentSoft: "rgba(12,157,69,0.12)",
      fav: "#007632", market: "#49604C", pos: "#007632", neg: "#C8204F", warn: "#85630A",
      overlay: "rgba(22,37,26,0.5)", thumb: "#FFFFFF", r: 16, rCtl: 12, rScale: 1.0, statusBar: "dark-content",
      onDark: false, glow: false,
    },
    dark: {  // Floodlights
      bg: "#090F0A", panel: "#121913", panel2: "#18221A", sideBg: "#0C120D", heroBg: "#0F3B22", heroInk: "#FFFFFF",
      heroDim: "rgba(255,255,255,0.78)", heroLine: "rgba(255,255,255,0.1)", track: "#1F2A21",
      line: "rgba(255,255,255,0.08)", lineStrong: "#6B736C", ink: "#EDF2ED", dim: "#AAB2AB", muted: "#818B83",
      accent: "#40D872", accentInk: "#88E79E", accentFill: "#40D872", onAccent: "#04160A",
      accentSoft: "rgba(64,216,114,0.14)", fav: "#40D872", market: "#AAB2AB", pos: "#40D872", neg: "#FF637E",
      warn: "#F8D25E", overlay: "rgba(0,0,0,0.7)", thumb: "#EDF2ED", r: 16, rCtl: 12, rScale: 1.0,
      statusBar: "light-content", onDark: true, glow: true,
    },
  },
  basketball: {
    light: {  // Hardwood
      bg: "#FBF4EC", panel: "#FFFFFF", panel2: "#F6E8DA", sideBg: "#FFFFFF", heroBg: "#FFFFFF", heroInk: "#2A1A10",
      heroDim: "#7E6350", heroLine: "#EAD5BF", track: "#F1E6DA", line: "#EAD5BF", lineStrong: "#93816E",
      ink: "#2A1A10", dim: "#5A4636", muted: "#7E6350", accent: "#DE5A00", accentInk: "#AE420C",
      accentFill: "#DE5A00", onAccent: "#140A04", accentSoft: "rgba(222,90,0,0.13)", fav: "#AE420C",
      market: "#5A4636", pos: "#007632", neg: "#C8204F", warn: "#85630A", overlay: "rgba(42,26,16,0.5)",
      thumb: "#FFFFFF", r: 12, rCtl: 8, rScale: 0.62, statusBar: "dark-content", onDark: false, glow: false,
    },
    dark: {  // Arena
      bg: "#0C0D11", panel: "#15171D", panel2: "#1C1F26", sideBg: "#0F1014", heroBg: "#111318", heroInk: "#F4F1EC",
      heroDim: "#8C877F", heroLine: "rgba(255,255,255,0.1)", track: "#22262E", line: "rgba(255,255,255,0.08)",
      lineStrong: "#6C7077", ink: "#F4F1EC", dim: "#B5AFA6", muted: "#8C877F", accent: "#FF7A1A",
      accentInk: "#FF9A4D", accentFill: "#FF7A1A", onAccent: "#140A04", accentSoft: "rgba(255,122,26,0.14)",
      fav: "#FF7A1A", market: "#B5AFA6", pos: "#40D872", neg: "#FF637E", warn: "#F8D25E", overlay: "rgba(0,0,0,0.7)",
      thumb: "#F4F1EC", r: 12, rCtl: 8, rScale: 0.62, statusBar: "light-content", onDark: true, glow: true,
    },
  },
  football: {
    light: {  // Gridiron
      bg: "#F2F5FB", panel: "#FFFFFF", panel2: "#E8EDF6", sideBg: "#FFFFFF", heroBg: "#FFFFFF", heroInk: "#142036",
      heroDim: "#626A79", heroLine: "#D6DDE8", track: "#E1E6F0", line: "#D6DDE8", lineStrong: "#7C838F",
      ink: "#142036", dim: "#4E5664", muted: "#626A79", accent: "#245FD4", accentInk: "#245FD4",
      accentFill: "#245FD4", onAccent: "#FFFFFF", accentSoft: "rgba(36,95,212,0.1)", fav: "#245FD4",
      market: "#4E5664", pos: "#007632", neg: "#C8204F", warn: "#85630A", overlay: "rgba(20,32,54,0.5)",
      thumb: "#FFFFFF", r: 6, rCtl: 4, rScale: 0.38, statusBar: "dark-content", onDark: false, glow: false,
    },
    dark: {  // Primetime
      bg: "#070D17", panel: "#0F1724", panel2: "#16202E", sideBg: "#0A111A", heroBg: "#0C141F", heroInk: "#EDF0F6",
      heroDim: "#838992", heroLine: "rgba(255,255,255,0.1)", track: "#1C2738", line: "rgba(255,255,255,0.08)",
      lineStrong: "#6C7179", ink: "#EDF0F6", dim: "#AAB0B9", muted: "#838992", accent: "#5E9EFD",
      accentInk: "#87B6FB", accentFill: "#5E9EFD", onAccent: "#06101F", accentSoft: "rgba(94,158,253,0.16)",
      fav: "#5E9EFD", market: "#AAB0B9", pos: "#40D872", neg: "#FF637E", warn: "#F8D25E", overlay: "rgba(0,0,0,0.7)",
      thumb: "#EDF0F6", r: 6, rCtl: 4, rScale: 0.38, statusBar: "light-content", onDark: true, glow: true,
    },
  },
  tennis: {
    light: {  // Centre court
      bg: "#F6F4FA", panel: "#FFFFFF", panel2: "#EFEBF4", sideBg: "#FFFFFF", heroBg: "#FFFFFF", heroInk: "#251B32",
      heroDim: "#6E6777", heroLine: "#DFDAE6", track: "#E8E4EE", line: "#DFDAE6", lineStrong: "#85808C",
      ink: "#251B32", dim: "#5A5362", muted: "#6E6777", accent: "#8A44C1", accentInk: "#8A44C1",
      accentFill: "#8A44C1", onAccent: "#FFFFFF", accentSoft: "rgba(138,68,193,0.1)", fav: "#8A44C1",
      market: "#5A5362", pos: "#007632", neg: "#C8204F", warn: "#85630A", overlay: "rgba(37,27,50,0.5)",
      thumb: "#FFFFFF", r: 16, rCtl: 12, rScale: 1.0, statusBar: "dark-content", onDark: false, glow: false,
    },
    dark: {  // Night session
      bg: "#0F0C13", panel: "#19151F", panel2: "#221D28", sideBg: "#120F16", heroBg: "#15111A", heroInk: "#F1EFF5",
      heroDim: "#8A8690", heroLine: "rgba(255,255,255,0.1)", track: "#292331", line: "rgba(255,255,255,0.08)",
      lineStrong: "#716E76", ink: "#F1EFF5", dim: "#B1ADB7", muted: "#8A8690", accent: "#BF8FF4",
      accentInk: "#CFAEF8", accentFill: "#BF8FF4", onAccent: "#170B2B", accentSoft: "rgba(191,143,244,0.16)",
      fav: "#BF8FF4", market: "#B1ADB7", pos: "#40D872", neg: "#FF637E", warn: "#F8D25E", overlay: "rgba(0,0,0,0.7)",
      thumb: "#F1EFF5", r: 16, rCtl: 12, rScale: 1.0, statusBar: "light-content", onDark: true, glow: true,
    },
  },
};
for (const [sport, modes] of Object.entries(THEMES))
  for (const [mode, t] of Object.entries(modes)) Object.assign(t, { sport, key: sport + mode, board: sport !== "soccer" });
let C = THEMES.soccer.light;      // the live theme: set by Root on every render

/* the brand mark: a plus inside a ring with one segment per sport. Fixed colours on every screen. */
const MARK = [["M12.67 10.01A18 18 0 0 1 35.33 10.01", "#40D872"], ["M37.99 12.67A18 18 0 0 1 37.99 35.33", "#FF7A1A"], ["M35.33 37.99A18 18 0 0 1 12.67 37.99", "#5E9EFD"], ["M10.01 35.33A18 18 0 0 1 10.01 12.67", "#BF8FF4"]];
function LogoMark({ size = 34 }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 48 48" accessibilityLabel="Plus100">
      <Circle cx="24" cy="24" r="24" fill="#14161A" />
      {MARK.map(([d, c]) => <Path key={c} d={d} stroke={c} strokeWidth="6" fill="none" />)}
      <Path d="M24 17v14M17 24h14" stroke="#FFFFFF" strokeWidth="6" strokeLinecap="round" />
    </Svg>
  );
}
// condensed numerals for the scoreboard; system faces, so nothing to download
const NUM = { fontFamily: Platform.select({ ios: "Avenir Next Condensed", android: "sans-serif-condensed", default: undefined }), fontWeight: "700" };
// bright variants for text sitting on stadium photos and green gradients
const HERO = { home: "#5CE690", away: "#8FC1FF", draw: "#D8E4DA",
               txt: "#FFFFFF", dim: "rgba(255,255,255,0.78)", amber: "#FFD27A" };

const TNUM = { fontVariant: ["tabular-nums"] };

/* ---- kit colors: real team colors, adjusted so they stay readable ---- */
const hexRgb = (h) => {
  if (!h || typeof h !== "string") return null;
  const m = h.replace("#", "");
  if (m.length < 6) return null;
  const v = [0, 2, 4].map((i) => parseInt(m.slice(i, i + 2), 16));
  return v.some(Number.isNaN) ? null : v;
};
const rgbHex = (rgb) =>
  "#" + rgb.map((c) => Math.max(0, Math.min(255, Math.round(c))).toString(16).padStart(2, "0")).join("");
const mixRgb = (rgb, t, to) => rgb.map((c, i) => c + (to[i] - c) * t);
const lumOf = (rgb) => (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255;
function kitColor(hex, onDark) {
  const rgb = hexRgb(hex);
  if (!rgb) return null;
  const L = lumOf(rgb);
  if (onDark && L < 0.42) return rgbHex(mixRgb(rgb, 0.5 - L, [255, 255, 255]));
  if (!onDark && L > 0.68) return rgbHex(mixRgb(rgb, L - 0.45, [30, 40, 34]));
  return rgbHex(rgb);
}
const colorDist = (a, b) => {
  const x = hexRgb(a), y = hexRgb(b);
  return x && y ? Math.hypot(x[0] - y[0], x[1] - y[1], x[2] - y[2]) : 999;
};
function matchColors(home, away, onDark) {
  const fbH = onDark ? HERO.home : C.accent;
  const fbA = onDark ? HERO.away : C.market;
  const h = kitColor(home?.colors?.[0], onDark) || fbH;
  let a = kitColor(away?.colors?.[0], onDark);
  if (!a || colorDist(h, a) < 95) a = kitColor(away?.colors?.[1], onDark);
  if (!a || colorDist(h, a) < 95) a = colorDist(h, fbA) < 95 ? C.warn : fbA;
  return [h, a];
}

/* rating pills: green = strong, amber = decent, grey = background */
const rateColor = (v, good, ok) => (v >= good ? C.pos : v >= ok ? C.warn : C.muted);

// Read once at startup and follow the switch while the app is open. The module
// flag is read at animation time, so no re-render is needed when it flips.
let REDUCE_MOTION = false;
try {
  const p = AccessibilityInfo?.isReduceMotionEnabled?.();
  if (p && typeof p.then === "function") {
    p.then((v) => { REDUCE_MOTION = !!v; }).catch(() => {});
  }
  AccessibilityInfo?.addEventListener?.("reduceMotionChanged", (v) => { REDUCE_MOTION = !!v; });
} catch { /* motion preference is optional; never block startup for it */ }
const springy = () => LayoutAnimation.configureNext(
  LayoutAnimation.create(REDUCE_MOTION ? 1 : 220, LayoutAnimation.Types.easeInEaseOut,
    LayoutAnimation.Properties.opacity));

// kickoff ISO (offset-carrying) -> the viewer's local "DD/MM · HH:MM"
function fmtKickoff(iso, tbc) {
  const d = new Date(iso);
  if (isNaN(d)) return "";
  const two = (n) => String(n).padStart(2, "0");
  const day = `${two(d.getDate())}/${two(d.getMonth() + 1)}`;
  return tbc ? `${day} · time TBC` : `${day} · ${two(d.getHours())}:${two(d.getMinutes())}`;
}

// Root sets this from the oddsFormat setting on every render; fmtOdds reads it.
let ODDS_FMT = "decimal";
function fmtOdds(dec) {
  if (dec == null) return "–";
  const d = Number(dec);
  if (!isFinite(d) || d <= 1) return "–";
  if (ODDS_FMT === "american") {
    return d >= 2 ? `+${Math.round((d - 1) * 100)}` : `${Math.round(-100 / (d - 1))}`;
  }
  return d.toFixed(2);
}

class ErrorBoundary extends React.Component {
  constructor(p) { super(p); this.state = { err: null }; }
  static getDerivedStateFromError(err) { return { err }; }
  render() {
    if (!this.state.err) return this.props.children;
    return (
      <ScrollView style={{ flex: 1, backgroundColor: "#121212" }}
        contentContainerStyle={{ padding: 28, paddingTop: 80 }}>
        <Text style={{ color: "#EAB308", fontSize: 18, fontWeight: "700", marginBottom: 12 }}>
          Plus100 hit an error
        </Text>
        <Text style={{ color: "#F5F4F0", fontSize: 13, lineHeight: 20 }}>
          {String(this.state.err && this.state.err.message)}
        </Text>
        <Text style={{ color: "#7D7B73", fontSize: 11, marginTop: 16, lineHeight: 16 }}>
          {String(this.state.err && this.state.err.stack).slice(0, 900)}
        </Text>
      </ScrollView>
    );
  }
}

export default function App() {
  return (
    <ErrorBoundary>
      <SafeAreaProvider>
        <Root />
      </SafeAreaProvider>
    </ErrorBoundary>
  );
}

const SETTINGS_KEY = "plus100.settings.v1";
const SPORTS = [["soccer", "Soccer"], ["basketball", "Basketball"], ["football", "Football"], ["tennis", "Tennis"]];
const NO_GAME = { home: null, away: null, neutral: false, date: null, prediction: null, props: null, propsMarket: null };

function Root() {
  const insets = useSafeAreaInsets();
  const [server, setServer] = useState(DEFAULT_SERVER);
  const [oddsFormat, setOddsFormat] = useState("decimal");
  const [bankroll, setBankroll] = useState("");
  const [fplId, setFplId] = useState("");
  const [sport, setSport] = useState("soccer");           // soccer | basketball | football | tennis
  const [footballLeague, setFootballLeague] = useState("nfl");
  const [kelly, setKelly] = useState("0.25");             // share of full Kelly behind every stake shown
  const [appearance, setAppearance] = useState("auto");   // auto | light | dark, for every sport
  const [ready, setReady] = useState(false);
  const [tab, setTab] = useState("predict");
  const [home, setHome] = useState(null);
  const [away, setAway] = useState(null);
  const [neutral, setNeutral] = useState(false);  // auto-set on team pick
  const [prediction, setPrediction] = useState(null);
  const [h2h, setH2h] = useState(null);
  const [showDetails, setShowDetails] = useState(false);
  const [meta, setMeta] = useState(null);
  // Each league's pick and results live here so switching tabs (which remounts the
  // screen) never loses them. date = the fixture's start when loaded from the rail.
  const league = { soccer: "soccer", basketball: "nba", football: footballLeague, tennis: "tennis" }[sport];
  const [games, setGames] = useState({});
  const game = games[league] || NO_GAME;
  const patchGame = (patch) => setGames((cur) => ({ ...cur, [league]: { ...(cur[league] || NO_GAME), ...patch } }));
  // Fetched payloads that should survive a tab switch: fixtures rails, NBA teams,
  // parlays, Vs Market scans, fantasy. Keyed by string; cleared when the server changes.
  const [cache, setCache] = useState({});
  const cacheSet = (key, value) => setCache((cur) => ({ ...cur, [key]: value }));
  useEffect(() => { setCache({}); }, [server]);

  const [srv, setSrv] = useState("checking");   // checking | waking | warming | ok | down
  const probeRef = useRef(0);

  const fetchT = (url, ms) => {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), ms);
    return fetch(url, { signal: ctrl.signal }).finally(() => clearTimeout(t));
  };

  const api = async (path, params) => {
    const qs = params
      ? "?" + Object.entries(params).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&")
      : "";
    let r;
    try {
      r = await fetchT(server.replace(/\/$/, "") + path + qs, 90000);
    } catch {
      throw new Error("couldn't reach the server");
    }
    if (r.status === 503) throw new Error("the model is still warming up, give it a minute");
    if (!r.ok) throw new Error(`server error ${r.status}`);
    return r.json();
  };

  // Health probe: wakes a sleeping cloud server, waits out model warmup, and if a
  // saved server address is dead (old Wi-Fi IP, expired tunnel) falls back to the
  // cloud default so the app never strands itself on a stale setting.
  useEffect(() => {
    if (!ready) return;
    let alive = true;
    const id = ++probeRef.current;
    const base = server.replace(/\/$/, "");
    let fellBack = false;
    let failures = 0;
    const loop = async (attempt) => {
      if (!alive || probeRef.current !== id) return;
      try {
        const r = await fetchT(base + "/healthz", 25000);
        if (!r.ok) throw new Error("bad status");
        const h = await r.json();
        if (!alive || probeRef.current !== id) return;
        if (h.model_ready) {
          setSrv("ok");
          fetchT(base + "/api/meta", 30000).then((m) => m.json())
            .then((m) => { if (alive) setMeta(m); }).catch(() => {});
        } else {
          setSrv("warming");
          setTimeout(() => loop(attempt + 1), 8000);
        }
      } catch {
        if (!alive || probeRef.current !== id) return;
        failures += 1;
        if (server !== DEFAULT_SERVER && !fellBack && failures >= 5) {
          fellBack = true;
          // rewrite only the server field so other freshly-saved settings survive
          AsyncStorage.getItem(SETTINGS_KEY).then((raw) => {
            const sv = raw ? JSON.parse(raw) : {};
            sv.server = DEFAULT_SERVER;
            AsyncStorage.setItem(SETTINGS_KEY, JSON.stringify(sv)).catch(() => {});
          }).catch(() => {});
          setServer(DEFAULT_SERVER);
          return;
        }
        setSrv(attempt < 1 ? "checking" : attempt < 10 ? "waking" : "down");
        setTimeout(() => loop(attempt + 1), attempt < 10 ? 7000 : 20000);
      }
    };
    setSrv("checking");
    loop(0);
    return () => { alive = false; };
  }, [ready, server]);

  useEffect(() => {
    const failsafe = setTimeout(() => setReady(true), 2500);   // storage must never block the UI
    try {
      AsyncStorage.getItem(SETTINGS_KEY).then((raw) => {
      if (raw) {
        try {
          const sv = JSON.parse(raw);
          if (sv.server) setServer(sv.server);
          if (sv.oddsFormat) setOddsFormat(sv.oddsFormat);
          if (sv.bankroll != null) setBankroll(String(sv.bankroll));
          if (sv.fplId != null) setFplId(String(sv.fplId));
          // before four sports the stored value "football" meant soccer
          if (sv.v === 2 ? THEMES[sv.sport] : sv.sport === "basketball") setSport(sv.sport);
          if (sv.footballLeague === "cfb") setFootballLeague("cfb");
          if (["0.125", "0.25", "0.5"].includes(sv.kelly)) setKelly(sv.kelly);
          if (["auto", "light", "dark"].includes(sv.appearance)) setAppearance(sv.appearance);
        } catch { /* corrupt settings: fall back to defaults */ }
      }
        clearTimeout(failsafe);
        setReady(true);
      }).catch(() => { clearTimeout(failsafe); setReady(true); });
    } catch {
      clearTimeout(failsafe);
      setReady(true);
    }
    return () => clearTimeout(failsafe);
  }, []);

  const saveSettings = (patch) => {
    const merged = { v: 2, server, oddsFormat, bankroll, fplId, sport, footballLeague, kelly, appearance, ...patch };
    AsyncStorage.setItem(SETTINGS_KEY, JSON.stringify(merged)).catch(() => {});
    if (patch.server != null) setServer(patch.server);
    if (patch.oddsFormat != null) setOddsFormat(patch.oddsFormat);
    if (patch.bankroll != null) setBankroll(patch.bankroll);
    if (patch.fplId != null) setFplId(patch.fplId);
    if (patch.sport != null) setSport(patch.sport);
    if (patch.footballLeague != null) setFootballLeague(patch.footballLeague);
    if (patch.kelly != null) setKelly(patch.kelly);
    if (patch.appearance != null) setAppearance(patch.appearance);
  };
  // Wipe the stored key and return every setting to its default, sport included.
  // Nothing is written back, so a fresh launch starts clean.
  const resetSettings = () => {
    AsyncStorage.removeItem(SETTINGS_KEY).catch(() => {});
    setServer(DEFAULT_SERVER); setOddsFormat("decimal"); setBankroll(""); setFplId("");
    setSport("soccer"); setFootballLeague("nfl"); setKelly("0.25"); setAppearance("auto");
  };

  const shared = {
    api, home, away, setHome, setAway, neutral, setNeutral,
    prediction, setPrediction, h2h, setH2h, meta, game, patchGame, cache, cacheSet,
    server, srv, oddsFormat, bankroll, kelly, fplId, saveSettings, resetSettings, sport, league, appearance,
    setLeague: (lg) => { springy(); saveSettings({ footballLeague: lg }); },
    openDetails: () => setShowDetails(true),
  };

  const TABS = [
    ["predict", "crosshair", "Predict"],
    ["bets", "bar-chart-2", "Edge"],
    ...(sport === "soccer" ? [["parlays", "layers", "Parlays"], ["fpl", "award", "Fantasy"]] : []),
    ["settings", "settings", "Settings"],
  ];
  const switchSport = (sp) => {
    if (sp === sport) return;
    springy(); saveSettings({ sport: sp });
    if (sp !== "soccer" && (tab === "parlays" || tab === "fpl")) setTab("predict");
  };

  const sysScheme = useColorScheme();
  const dark = appearance === "dark" || (appearance === "auto" && sysScheme === "dark");
  C = THEMES[sport][dark ? "dark" : "light"];   // live theme for every screen below
  s = sheetFor(C);
  ODDS_FMT = oddsFormat;
  if (!ready) return <View style={s.root} />;
  return (
    <View style={[s.root, { paddingTop: insets.top + 6, paddingBottom: insets.bottom }]}>
      <StatusBar barStyle={C.statusBar} backgroundColor={C.bg} />
      <View style={s.header}>
        <View style={s.row}>
          <LogoMark size={34} />
          <Text style={[s.wordmark, { marginLeft: 10 }]}>Plus100</Text>
        </View>
      </View>
      <View style={s.sportSw} accessibilityRole="tablist">
        {SPORTS.map(([k, label]) => (
          <Pressable key={k} onPress={() => switchSport(k)} accessibilityRole="tab" hitSlop={6}
            accessibilityState={{ selected: sport === k }}
            style={[s.sportBtn, sport === k && s.sportBtnOn]}>
            <Text style={[s.sportTxt, sport === k && s.sportTxtOn]} numberOfLines={1}>{label}</Text>
          </Pressable>
        ))}
      </View>

      {srv !== "ok" && (
        <View style={s.srvBanner}>
          {srv === "down"
            ? <Feather name="wifi-off" size={14} color={C.warn} />
            : <ActivityIndicator size="small" color={C.accent} />}
          <Text style={s.srvBannerTxt}>
            {srv === "checking" && "Connecting to the prediction server…"}
            {srv === "waking" && "Waking the cloud server. After a quiet spell this takes about a minute."}
            {srv === "warming" && "Server is up, the model is warming. Ready in about two minutes."}
            {srv === "down" && "Can't reach the server. Retrying, or check the address in Settings."}
          </Text>
        </View>
      )}

      <TabFade key={tab} style={{ flex: 1 }}>
        {tab === "predict" && (sport === "soccer" ? <PredictScreen {...shared} />
          : sport === "tennis" ? <TennisScreen {...shared} /> : <LeagueScreen key={league} {...shared} />)}
        {tab === "bets" && <EdgeScreen {...shared} />}
        {tab === "parlays" && <ParlaysScreen {...shared} />}
        {tab === "fpl" && <FPLScreen {...shared} />}
        {tab === "settings" && <SettingsScreen {...shared} />}
      </TabFade>

      <View style={s.nav}>
        {TABS.map(([k, icon, label]) => (
          <Pressable key={k} style={[s.navBtn, tab === k && s.navBtnOn]} onPress={() => setTab(k)}
            accessibilityRole="tab" accessibilityLabel={label} accessibilityState={{ selected: tab === k }}>
            <Feather name={icon} size={19} color={tab === k ? C.accent : C.muted} />
            <Text style={[s.navTxt, tab === k && { color: C.accent, fontWeight: "700" }]}>{label}</Text>
          </Pressable>
        ))}
      </View>

      <ExplainModal visible={showDetails} onClose={() => setShowDetails(false)} p={prediction}
        title={prediction ? `${prediction.home.name} v ${prediction.away.name}` : ""} />
    </View>
  );
}

/* ================= shared visual components ================= */

function TabFade({ children, style }) {
  const a = useRef(new Animated.Value(REDUCE_MOTION ? 1 : 0)).current;
  useEffect(() => {
    Animated.timing(a, { toValue: 1, duration: 240, easing: Easing.out(Easing.quad),
      useNativeDriver: true }).start();
  }, []);
  return (
    <Animated.View style={[style, { opacity: a,
      transform: [{ translateY: a.interpolate({ inputRange: [0, 1], outputRange: [10, 0] }) }] }]}>
      {children}</Animated.View>
  );
}

function CountUp({ value, decimals = 1, suffix = "%", style }) {
  const [shown, setShown] = useState(REDUCE_MOTION ? value : 0);
  const a = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (REDUCE_MOTION) { setShown(value); return; }
    a.setValue(0);
    const id = a.addListener(({ value: t }) => setShown(t * value));
    Animated.timing(a, { toValue: 1, duration: 900,
      easing: Easing.out(Easing.cubic), useNativeDriver: false }).start();
    return () => a.removeListener(id);
  }, [value]);
  return <Text style={[TNUM, style]}>{Number(shown).toFixed(decimals)}{suffix}</Text>;
}

function PressScale({ onPress, style, containerStyle, children, disabled, accessibilityLabel }) {
  const a = useRef(new Animated.Value(1)).current;
  const to = (v, fr, tn) => Animated.spring(a, { toValue: v, friction: fr, tension: tn,
    useNativeDriver: true }).start();
  return (
    <Pressable disabled={disabled} onPress={onPress}
      accessibilityLabel={accessibilityLabel} style={containerStyle}
      onPressIn={() => !REDUCE_MOTION && to(0.96, 6, 220)}
      onPressOut={() => to(1, 5, 180)}>
      <Animated.View style={[style, { transform: [{ scale: a }] }]}>
        {children}
      </Animated.View>
    </Pressable>
  );
}

function StackBar({ segs, height = 12 }) {
  const a = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    a.setValue(0);
    Animated.timing(a, { toValue: 1, duration: REDUCE_MOTION ? 1 : 750,
      easing: Easing.out(Easing.cubic), useNativeDriver: false }).start();
  }, [segs.map((x) => x.frac).join(",")]);
  return (
    <View style={{ height, borderRadius: height / 2, overflow: "hidden",
      flexDirection: "row", backgroundColor: C.panel2 }}>
      {segs.map((sg, i) => (
        <Animated.View key={i} style={{
          width: a.interpolate({ inputRange: [0, 1], outputRange: ["0%", `${sg.frac * 100}%`] }),
          backgroundColor: sg.color }} />
      ))}
    </View>
  );
}

function SectionTitle({ icon, children, note, accent }) {
  return (
    <View style={s.secTitleRow}>
      <Feather name={icon} size={accent ? 16 : 14} color={accent ? C.accent : C.accent} />
      <Text style={[s.h3, accent && { color: C.accent, fontSize: 16 }]}>  {children}</Text>
      {note ? <Text style={s.secNote}>{note}</Text> : null}
    </View>
  );
}

function Card({ children, style, delay = 0 }) {
  const a = useRef(new Animated.Value(REDUCE_MOTION ? 1 : 0)).current;
  useEffect(() => {
    Animated.timing(a, { toValue: 1, duration: 320, delay,
      easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
  }, []);
  return (
    <Animated.View style={[s.card, style, {
      opacity: a,
      transform: [{ translateY: a.interpolate({ inputRange: [0, 1], outputRange: [16, 0] }) }],
    }]}>{children}</Animated.View>
  );
}

function FootballerArt({ size = 100, color = "#FFFFFF" }) {
  // sport-pictogram striker: mid-volley, ball leaving the boot
  return (
    <Svg width={size} height={size} viewBox="0 0 100 100">
      <G stroke={color} strokeWidth="8" strokeLinecap="round" strokeLinejoin="round" fill="none">
        <Line x1="36" y1="24" x2="46" y2="46" />
        <Polyline points="36,26 20,38" />
        <Polyline points="36,26 52,14" />
        <Polyline points="46,46 40,64 28,76" />
        <Polyline points="46,46 62,40 76,30" />
      </G>
      <Circle cx="38" cy="12" r="8" fill={color} />
      <Circle cx="87" cy="23" r="9" fill={color} />
      <G stroke={color} strokeOpacity="0.5" strokeWidth="3" strokeLinecap="round">
        <Line x1="64" y1="10" x2="75" y2="10" />
        <Line x1="58" y1="2" x2="70" y2="2" />
      </G>
    </Svg>
  );
}

function BallDivider() {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 10,
      marginTop: 24, opacity: 0.65 }}>
      <View style={{ height: 1, backgroundColor: C.line, flex: 1 }} />
      <Ionicons name="football" size={14} color={C.muted} />
      <View style={{ height: 1, backgroundColor: C.line, flex: 1 }} />
    </View>
  );
}

function BallLoader({ label }) {
  const y = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (REDUCE_MOTION) return;
    Animated.loop(Animated.sequence([
      Animated.timing(y, { toValue: 1, duration: 430, easing: Easing.in(Easing.quad), useNativeDriver: true }),
      Animated.timing(y, { toValue: 0, duration: 430, easing: Easing.out(Easing.quad), useNativeDriver: true }),
    ])).start();
  }, []);
  return (
    <View style={{ alignItems: "center", marginTop: 26, marginBottom: 8 }}>
      <Animated.View style={{ transform: [
        { translateY: y.interpolate({ inputRange: [0, 1], outputRange: [-18, 0] }) },
        { rotate: y.interpolate({ inputRange: [0, 1], outputRange: ["0deg", "140deg"] }) }] }}>
        <Ionicons name={{ soccer: "football", basketball: "basketball", football: "american-football", tennis: "tennisball" }[C.sport]} size={36} color={C.board ? C.accent : C.ink} />
      </Animated.View>
      <Animated.View style={{ width: 28, height: 5, borderRadius: 3, backgroundColor: C.ink,
        marginTop: 5,
        transform: [{ scaleX: y.interpolate({ inputRange: [0, 1], outputRange: [0.45, 1.15] }) }],
        opacity: y.interpolate({ inputRange: [0, 1], outputRange: [0.15, 0.4] }) }} />
      {label ? <Text style={[s.dimTxt, { marginTop: 14, textAlign: "center" }]}>{label}</Text> : null}
    </View>
  );
}

function TiltIn({ children }) {
  const a = useRef(new Animated.Value(REDUCE_MOTION ? 1 : 0)).current;
  useEffect(() => {
    Animated.timing(a, { toValue: 1, duration: 680,
      easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
  }, []);
  return (
    <Animated.View style={{ opacity: a, transform: [{ perspective: 850 },
      { rotateX: a.interpolate({ inputRange: [0, 1], outputRange: ["24deg", "0deg"] }) },
      { translateY: a.interpolate({ inputRange: [0, 1], outputRange: [26, 0] }) }] }}>
      {children}
    </Animated.View>
  );
}

function StatTile({ label, value, sub, color }) {
  return (
    <View style={s.tile}>
      <Text style={[s.tileVal, TNUM, color ? { color } : null]} numberOfLines={1}
        adjustsFontSizeToFit>{value}</Text>
      <Text style={s.tileLabel}>{label}</Text>
      {sub ? <Text style={[s.tileSub, TNUM]}>{sub}</Text> : null}
    </View>
  );
}

function HBar({ frac, color, height = 7 }) {
  const [w, setW] = useState(0);
  const a = useRef(new Animated.Value(0)).current;
  const target = Math.min(Math.max(frac, 0), 1);
  useEffect(() => {
    if (w > 0) {
      Animated.timing(a, { toValue: target, duration: REDUCE_MOTION ? 1 : 620,
        easing: Easing.out(Easing.cubic), useNativeDriver: false }).start();
    }
  }, [w, target]);
  return (
    <View style={[s.barTrack, { height, borderRadius: height / 2 }]}
      onLayout={(e) => setW(e.nativeEvent.layout.width)}>
      <Animated.View style={{
        width: a.interpolate({ inputRange: [0, 1], outputRange: [0, w] }),
        height: "100%", backgroundColor: color, borderRadius: height / 2,
      }} />
    </View>
  );
}

/* one market line: label (wraps to two lines), bar, %, optional fair price.
   `max` rescales the bar so a family of rows peaks at full width. */
function MarketRow({ label, prob, color, max = 1, fair, height = 6 }) {
  return (
    <View style={s.mktRow}>
      <Text style={s.mktLabel} numberOfLines={2}>{label}</Text>
      <View style={s.mktBar}><HBar frac={prob / max} color={color} height={height} /></View>
      <Text style={[s.mktVal, TNUM]}>{(prob * 100).toFixed(0)}%</Text>
      {fair !== undefined && <Text style={[s.mktFair, TNUM]}>{fmtOdds(fair)}</Text>}
    </View>
  );
}

function Heatmap({ matrix, homeName, awayName }) {
  const N = 6;
  let maxP = 0;   // normalize over the visible 6x6 so shading matches the web
  matrix.slice(0, N).forEach((row) => row.slice(0, N).forEach((v) => { maxP = Math.max(maxP, v); }));
  return (
    <View>
      <View style={s.heatRow}>
        <View style={s.heatHdr} />
        {[...Array(N)].map((_, j) => (
          <View key={j} style={s.heatHdr}><Text style={[s.heatHdrTxt, TNUM]}>{j}</Text></View>
        ))}
      </View>
      {matrix.slice(0, N).map((row, i) => (
        <View key={i} style={s.heatRow}>
          <View style={s.heatHdr}><Text style={[s.heatHdrTxt, TNUM]}>{i}</Text></View>
          {row.slice(0, N).map((v, j) => {
            const t = Math.pow(v / maxP, 0.7);
            return (
              <View key={j} style={[s.heatCell,
                { backgroundColor: `${C.accent}${Math.round(t * 0.82 * 255).toString(16).padStart(2, "0")}` }]}>
                <Text style={[s.heatTxt, TNUM, { color: t > 0.55 ? C.onAccent : C.dim }]}>
                  {(v * 100).toFixed(1)}
                </Text>
              </View>
            );
          })}
        </View>
      ))}
      <Text style={s.axisNote}>
        rows: {homeName} goals · columns: {awayName} goals · cell = % chance of that exact score
      </Text>
    </View>
  );
}

function EloLineChart({ histHome, histAway, nameHome, nameAway, h = 130 }) {
  const [w, setW] = useState(0);
  const all = [...histHome, ...histAway].map((p) => p[1]);
  if (!all.length) return null;
  const min = Math.min(...all) - 20;
  const max = Math.max(...all) + 20;
  const px = 34, py = 8;
  const pts = (hist) => hist.map((p, i) => {
    const x = px + (i / Math.max(hist.length - 1, 1)) * (w - px - 6);
    const y = py + (1 - (p[1] - min) / (max - min)) * (h - py * 2 - 14);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  const firstDate = (histHome[0] || histAway[0] || [""])[0];
  const lastDate = (histHome[histHome.length - 1] || [""])[0];
  return (
    <View onLayout={(e) => setW(e.nativeEvent.layout.width)}>
      {w > 0 && (
      <Svg width={w} height={h}>
        {[min + 20, (min + max) / 2, max - 20].map((v, i) => {
          const y = py + (1 - (v - min) / (max - min)) * (h - py * 2 - 14);
          return (
            <G key={i}>
              <Line x1={px} y1={y} x2={w - 6} y2={y} stroke={C.line} strokeWidth="0.5" />
              <SvgText x={2} y={y + 4} fill={C.muted} fontSize="12">{Math.round(v)}</SvgText>
            </G>
          );
        })}
        <Polyline points={pts(histHome)} fill="none" stroke={C.accent} strokeWidth="2" />
        <Polyline points={pts(histAway)} fill="none" stroke={C.market} strokeWidth="2" />
      </Svg>
      )}
      <View style={s.rowBetween}>
        <Text style={s.axisNote}>{String(firstDate).slice(0, 7)}</Text>
        <View style={s.row}>
          <View style={[s.dot, { backgroundColor: C.accent }]} /><Text style={s.legendTxt}> {nameHome}   </Text>
          <View style={[s.dot, { backgroundColor: C.market }]} /><Text style={s.legendTxt}> {nameAway}</Text>
        </View>
        <Text style={s.axisNote}>{String(lastDate).slice(0, 7)}</Text>
      </View>
    </View>
  );
}
function FormChips({ form }) {
  const col = { W: C.pos, D: C.muted, L: C.neg };
  return (
    <View style={s.rowWrap}>
      {form.map((f, i) => (
        <View key={i} style={[s.fchip, { backgroundColor: col[f.result] }]}
          accessibilityLabel={`${f.result} ${f.score} vs ${f.opponent}`}>
          <Text style={s.fchipTxt}>{f.result}</Text>
        </View>
      ))}
    </View>
  );
}

/* ================= matchup builder ================= */

function TeamSlot({ label, team, active, onPress }) {
  return (
    <PressScale onPress={onPress} containerStyle={{ flex: 1 }}
      style={[s.slotCard, active && s.slotCardOn]}
      accessibilityLabel={`${label} team`}>
      <View style={s.slotSideTag}>
        <Text style={s.slotSideTxt}>{label.toUpperCase()}</Text>
      </View>
      {team && team.badge
        ? <Image source={{ uri: team.badge }} style={s.slotBadge} />
        : <View style={s.slotBadgePh}>
            <Feather name={team ? "shield" : "plus"} size={20} color={active ? C.accent : C.muted} />
          </View>}
      <Text style={s.slotName} numberOfLines={2} adjustsFontSizeToFit>{team ? team.name : `Pick ${label.toLowerCase()}`}</Text>
      <Text style={[s.slotSub, TNUM]} numberOfLines={1}>
        {team
          ? (team.elo_delta
              ? `Elo ${team.elo} → ${team.elo_effective} (${(team.outs || []).length} out)`
              : `Elo ${Math.round(team.elo)}`)
          : "tap to search"}
      </Text>
    </PressScale>
  );
}

function TeamSearch({ api, onPick, placeholder }) {
  const [q, setQ] = useState("");
  const [opts, setOpts] = useState([]);
  const timer = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);
  const search = (text) => {
    setQ(text);
    clearTimeout(timer.current);
    if (text.trim().length < 2) { setOpts([]); return; }
    timer.current = setTimeout(async () => {
      try { setOpts(await api("/api/teams", { q: text.trim() })); }
      catch { setOpts([]); }
    }, 220);
  };
  return (
    <View style={{ marginTop: 10 }}>
      <TextInput style={s.input} value={q} onChangeText={search} autoFocus
        placeholder={placeholder} placeholderTextColor={C.muted} autoCorrect={false} />
      {opts.length > 0 && (
        <View style={s.dropdown}>
          {opts.slice(0, 6).map((t) => (
            <Pressable key={t.id}
              style={({ pressed }) => [s.opt, pressed && { backgroundColor: C.panel2 }]}
              onPress={() => { setQ(""); setOpts([]); onPick(t); }}>
              <Text style={s.optName}>{t.name}</Text>
              <Text style={[s.optSub, TNUM]}>{t.league} · elo {Math.round(t.elo)}</Text>
            </Pressable>
          ))}
        </View>
      )}
    </View>
  );
}

/* ================= probable XI pitch ================= */

const ROW_Y = [0.92, 0.80, 0.685, 0.565];   // GK / DEF / MID / FWD, home half

function PitchSvg({ id, w, h }) {
  return (
    <Svg width={w} height={h}>
      <Defs>
        <SvgGrad id={id} x1="0" y1="0" x2="0" y2="1">
          <Stop offset="0" stopColor="#0F7A3C" />
          <Stop offset="0.5" stopColor="#0B5E2F" />
          <Stop offset="1" stopColor="#0F7A3C" />
        </SvgGrad>
      </Defs>
      <Rect width={w} height={h} fill={`url(#${id})`} />
      {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => i % 2 === 0 && (
        <Rect key={i} y={(h / 8) * i} width={w} height={h / 8}
          fill="#FFFFFF" opacity={0.045} />
      ))}
      <G stroke="#FFFFFF" strokeOpacity={0.35} strokeWidth={1.4} fill="none">
        <Rect x={8} y={8} width={w - 16} height={h - 16} rx={2} />
        <Line x1={8} y1={h / 2} x2={w - 8} y2={h / 2} />
        <Circle cx={w / 2} cy={h / 2} r={w * 0.13} />
        <Rect x={w * 0.2} y={8} width={w * 0.6} height={h * 0.115} />
        <Rect x={w * 0.2} y={h - 8 - h * 0.115} width={w * 0.6} height={h * 0.115} />
        <Rect x={w * 0.36} y={8} width={w * 0.28} height={h * 0.042} />
        <Rect x={w * 0.36} y={h - 8 - h * 0.042} width={w * 0.28} height={h * 0.042} />
      </G>
      <Circle cx={w / 2} cy={h / 2} r={2.2} fill="#FFFFFF" opacity={0.5} />
    </Svg>
  );
}

function PlayerDot({ p, color, delay, x, y, onPress, selected, badge }) {
  const a = useRef(new Animated.Value(REDUCE_MOTION ? 1 : 0)).current;
  // some photo CDNs refuse individual players; fall back to initials rather than
  // leaving an empty circle on the pitch
  const [imgOk, setImgOk] = useState(true);
  useEffect(() => { setImgOk(true); }, [p.img]);
  useEffect(() => {
    Animated.spring(a, { toValue: 1, friction: 6, tension: 130, delay,
      useNativeDriver: true }).start();
  }, []);
  const size = 44;
  if (p.placeholder) {
    return (
      <Animated.View style={{ position: "absolute", left: x - 31, top: y - size / 2 - 4,
        width: 62, alignItems: "center", opacity: 0.55, transform: [{ scale: a }] }}>
        <View style={[s.dotWrap, { borderColor: color, borderStyle: "dashed" }]}>
          <Text style={s.dotInitials}>?</Text>
        </View>
        <Text style={s.dotName} numberOfLines={1}>unknown</Text>
      </Animated.View>
    );
  }
  const last = p.name.split(" ").slice(-1)[0];
  const initials = p.name.split(" ").map((w) => w[0]).filter(Boolean).slice(0, 2).join("");
  return (
    <Animated.View style={{ position: "absolute", left: x - 31, top: y - size / 2 - 4,
      width: 62, alignItems: "center", transform: [{ scale: a }] }}>
      <Pressable onPress={onPress} accessibilityLabel={p.name} hitSlop={6}>
        <View style={[s.dotWrap, { borderColor: selected ? "#FFD24A" : color }]}>
          {p.img && imgOk
            ? <Image source={{ uri: p.img }} style={s.dotImg}
                onError={() => setImgOk(false)} />
            : <Text style={s.dotInitials}>{initials}</Text>}
        </View>
        {badge && (
          <View style={[s.dotBadge, { backgroundColor: badge.color }]}>
            <Text style={[s.dotBadgeTxt, TNUM]}>{badge.text}</Text>
          </View>
        )}
      </Pressable>
      <Text style={s.dotName} numberOfLines={1}>{last}</Text>
    </Animated.View>
  );
}

function XILegend({ team, color }) {
  return (
    <View style={s.row}>
      <View style={[s.dot, { backgroundColor: color, borderWidth: 1, borderColor: C.line }]} />
      <View style={{ marginLeft: 7, flexShrink: 1 }}>
        <Text style={s.xiTeam} numberOfLines={1}>{team.name}</Text>
        <Text style={[s.optSub, TNUM, { marginTop: 1 }]}>
          {team.complete ? team.formation : `probable core · ${team.known} of 11 known`}
        </Text>
      </View>
    </View>
  );
}

function PitchXI({ data, colors }) {
  const [w, setW] = useState(0);
  const [sel, setSel] = useState(null);
  // A handful of names is not a line-up; say so instead of drawing a broken pitch.
  if (data.home.known < 7 || data.away.known < 7) {
    const thin = [data.home, data.away].filter((t) => t.known < 7).map((t) => t.name);
    return (
      <Text style={s.dimTxt}>
        No usable squad list for {thin.join(" or ")} right now. The free squad feed only
        covers clubs in the current Premier League season plus whatever it holds for
        everyone else, so rather than invent a line-up we leave this out. The prediction
        above is unaffected.
      </Text>
    );
  }
  const h = Math.round(w * 1.62);
  const ring = colors || { home: "#FFFFFF", away: "#7CC4FF" };
  const place = (team, side) =>
    team.players.map((p, i) => {
      const fx = (p.slot + 1) / (p.n + 1);
      const x = (side === "home" ? fx : 1 - fx) * w;
      const y = (side === "home" ? ROW_Y[p.row] : 1 - ROW_Y[p.row]) * h;
      return (
        <PlayerDot key={side + p.name} p={p} x={x} y={y}
          color={ring[side]}
          badge={p.p_score != null ? { text: `${Math.round(p.p_score * 100)}%`,
            color: rateColor(p.p_score, 0.25, 0.12) } : null}
          selected={sel && sel.p.name === p.name && sel.side === side}
          delay={REDUCE_MOTION ? 0 : 120 + i * 45}
          onPress={() => { springy();
            setSel(sel && sel.p.name === p.name && sel.side === side ? null : { p, side }); }} />
      );
    });
  return (
    <View>
      <View style={s.rowBetween}>
        <XILegend team={data.home} color={ring.home} />
        <XILegend team={data.away} color={ring.away} />
      </View>
      <View style={{ marginTop: 14 }} onLayout={(e) => setW(e.nativeEvent.layout.width)}>
        {w > 0 && (
          <View style={{ width: w, height: h, borderRadius: 16, overflow: "hidden" }}>
            <PitchSvg id="turfxi" w={w} h={h} />
            {place(data.away, "away")}
            {place(data.home, "home")}
          </View>
        )}
      </View>
      {sel && (
        <View style={s.xiSelRow}>
          {sel.p.img
            ? <Image source={{ uri: sel.p.img }} style={s.xiSelImg} />
            : <View style={[s.xiSelImg, { backgroundColor: C.panel2 }]} />}
          <View style={{ flex: 1, marginLeft: 12 }}>
            <Text style={s.optName}>{sel.p.name}</Text>
            <Text style={s.optSub}>{sel.p.pos} · {data[sel.side].name}</Text>
            {sel.p.p_score != null && (
              <View style={[s.row, { marginTop: 6, gap: 8 }]}>
                <View style={{ flex: 1 }}><HBar frac={sel.p.p_score} color={C.pos} height={6} /></View>
                <Text style={[s.optSub, TNUM, { color: C.pos }]}>
                  scores {(sel.p.p_score * 100).toFixed(0)}% of the time
                </Text>
              </View>
            )}
          </View>
        </View>
      )}
      {((data.home.outs || []).length > 0 || (data.away.outs || []).length > 0) && (
        <View style={s.caveatRow}>
          <Feather name="user-x" size={13} color={C.warn} />
          <Text style={s.caveat}> Likely missing per team news: {[
            ...(data.home.outs || []).map((n) => `${n} (${data.home.name})`),
            ...(data.away.outs || []).map((n) => `${n} (${data.away.name})`),
          ].join(", ")}. They are left off the pitch and the prediction already
          accounts for them.</Text>
        </View>
      )}
      {[data.home, data.away].some((t) => !t.complete) && (
        <Text style={s.axisNote}>
          {[data.home, data.away].filter((t) => !t.complete).map((t) => t.name).join(" and ")}:
          the free squad feed only publishes part of the squad
          {[data.home, data.away].some((t) => !t.complete && t.gk_missing)
            ? ", with no goalkeeper listed" : ""}, so these are shown as the probable
          core rather than a made-up eleven.
        </Text>
      )}
      <Text style={s.axisNote}>{data.note} Tap any player for their role and scoring chance.</Text>
    </View>
  );
}

/* ================= cached fetches ================= */

// Fetch once per key and keep the payload in Root's cache, so a tab switch
// re-renders from memory instead of refetching. A rejection stores { error }.
function useCached(cache, cacheSet, key, load) {
  const val = key ? cache[key] : undefined;
  useEffect(() => {
    if (!key || val !== undefined) return;
    let alive = true;
    load().then((d) => { if (alive) cacheSet(key, d ?? null); })
      .catch((e) => { if (alive) cacheSet(key, { error: String(e.message) }); });
    return () => { alive = false; };
  }, [key, val === undefined]);
  return val;
}

/* ================= live upcoming fixtures ================= */

// One horizontal rail for both sports; the card is the sport's business.
function FixturesRail({ title, note, rows, renderCard }) {
  if (!Array.isArray(rows) || rows.length === 0) return null;
  return (
    <View style={{ marginTop: 22 }}>
      <SectionTitle icon="calendar" note={note}>{title}</SectionTitle>
      <ScrollView horizontal showsHorizontalScrollIndicator={false}
        contentContainerStyle={{ gap: 10, paddingRight: 8 }}>
        {rows.map(renderCard)}
      </ScrollView>
    </View>
  );
}

const fixtureTeam = (f, side) =>
  ({ id: f[`${side}_id`], name: f[side], elo: f[`${side}_elo`], scope: "club", league: f.league });

function FootballFixtureCard({ f, onPress }) {
  const when = fmtKickoff(f.kickoff, f.time_tbc);
  return (
    <PressScale style={s.mqCard} onPress={onPress} accessibilityLabel={`${f.home} v ${f.away}, ${when}`}>
      <Text style={s.mqTag} numberOfLines={1}>{f.league}</Text>
      <Text style={[s.optName, { marginTop: 6, fontSize: 13.5 }]} numberOfLines={1}>{f.home}</Text>
      <Text style={[s.optName, { fontSize: 13.5 }]} numberOfLines={1}>v {f.away}</Text>
      <Text style={[s.mqNames, TNUM]} numberOfLines={1}>{when}</Text>
    </PressScale>
  );
}

/* ================= marquee matchups ================= */

// The biggest games on the real schedule: the fixtures rows already fetched,
// ranked by the two sides' combined rating. No extra requests.
function MarqueeRow({ rows, onLoad }) {
  const top = useMemo(() => (Array.isArray(rows) ? rows : [])
    .filter((f) => f.home_elo != null && f.away_elo != null)
    .sort((a, b) => (b.home_elo + b.away_elo) - (a.home_elo + a.away_elo)).slice(0, 6), [rows]);
  if (top.length === 0) return null;
  return (
    <View style={{ marginTop: 22 }}>
      <SectionTitle icon="star" note="highest combined rating">Marquee matchups</SectionTitle>
      <ScrollView horizontal showsHorizontalScrollIndicator={false}
        contentContainerStyle={{ gap: 10, paddingRight: 8 }}>
        {top.map((f) => (
          <PressScale key={`${f.home_id}:${f.away_id}`} style={s.mqCard}
            onPress={() => onLoad(fixtureTeam(f, "home"), fixtureTeam(f, "away"))}
            accessibilityLabel={`${f.home} v ${f.away}`}>
            <Text style={[s.mqTag, TNUM]} numberOfLines={1}>Elo {Math.round(f.home_elo)} v {Math.round(f.away_elo)}</Text>
            <Text style={[s.optName, { marginTop: 6, fontSize: 13.5 }]} numberOfLines={1}>{f.home}</Text>
            <Text style={[s.optName, { fontSize: 13.5 }]} numberOfLines={1}>v {f.away}</Text>
            <Text style={[s.mqNames, TNUM]} numberOfLines={1}>{fmtKickoff(f.kickoff, f.time_tbc)}</Text>
          </PressScale>
        ))}
      </ScrollView>
    </View>
  );
}

/* ================= predict screen ================= */
function PredictScreen(props) {
  const { api, home, away, setHome, setAway, neutral, setNeutral, meta,
          prediction, setPrediction, h2h, setH2h, openDetails, cache, cacheSet } = props;
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [activeSlot, setActiveSlot] = useState(null);   // "home" | "away" | null
  const [lineup, setLineup] = useState(null);
  const [lineupBusy, setLineupBusy] = useState(false);
  const fixtures = useCached(cache, cacheSet, "fixtures",
    () => api("/api/fixtures/upcoming", { days: 8, limit: 15 }).then((d) => d.fixtures || []));

  const autoNeutral = (a, b) =>
    setNeutral(!!(a && b && a.scope === "intl" && b.scope === "intl"));

  // crest, colours and today's effective rating arrive after the pick; each
  // merge is guarded so a late response never overwrites a newer selection
  const hydrate = (t, set) => {
    for (const path of ["/api/logo", "/api/teamstate"]) {
      api(path, { team_id: t.id })
        .then((info) => set((cur) => (cur && cur.id === t.id ? { ...cur, ...info } : cur)))
        .catch(() => {});
    }
  };

  const loadPair = (ht, at) => {
    springy();
    setHome(ht); setAway(at);
    setNeutral(false);              // a listed fixture is a real home game
    setActiveSlot(null);
    hydrate(ht, setHome); hydrate(at, setAway);
  };

  const pickTeam = (slot, t) => {
    const set = slot === "home" ? setHome : setAway;
    set(t);
    autoNeutral(slot === "home" ? t : home, slot === "home" ? away : t);
    setActiveSlot(slot === "home" && !away ? "away" : null);
    springy();
    hydrate(t, set);
  };

  const swapSides = () => {
    if (!home || !away) return;
    springy();
    const a = home, b = away;
    setHome(b); setAway(a);           // venue roles flip; the neutral toggle stays
    if (prediction) run(b, a);
  };

  const runId = useRef(0);
  const run = async (h = home, a = away, n = neutral) => {
    const id = ++runId.current;             // ignore late responses from older runs
    setBusy(true); setErr(""); setActiveSlot(null);
    setLineup(null); setLineupBusy(true);
    api("/api/lineup", { home: h.id, away: a.id, neutral: n })
      .then((lu) => { if (runId.current === id) setLineup(lu); })
      .catch(() => { if (runId.current === id) setLineup(null); })
      .finally(() => { if (runId.current === id) setLineupBusy(false); });
    try {
      const [p, hh] = await Promise.all([
        api("/api/predict", { home: h.id, away: a.id, neutral: n }),
        api("/api/h2h", { home: h.id, away: a.id }).catch(() => null),
      ]);
      if (runId.current !== id) return;
      setPrediction(p);
      setH2h(hh);
    } catch (e) { if (runId.current === id) setErr(String(e.message)); }
    if (runId.current === id) setBusy(false);
  };

  const p = prediction;
  const m = p?.markets?.one_x_two;
  const [kitH, kitA] = matchColors(home, away, true);     // dark surfaces: hero, turf
  const outcomes = p ? [
    { label: p.home.name, prob: m.home, color: C.accent, fair: m.fair_odds.home },
    { label: "Draw", prob: m.draw, color: C.muted, fair: m.fair_odds.draw },
    { label: p.away.name, prob: m.away, color: C.market, fair: m.fair_odds.away },
  ] : [];
  const top = p ? [...outcomes].sort((a, b) => b.prob - a.prob)[0] : null;

  return (
    <ScrollView contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
      {!p && !busy && (
        <View style={s.banner}>
          <View pointerEvents="none" style={{ position: "absolute", left: -18, right: -18, top: -18, bottom: -18, borderRadius: 20, backgroundColor: C.heroBg }} />
          <View style={{ flex: 1, paddingRight: 10 }}>
            {!!meta?.season && <Text style={s.bannerKicker}>SEASON {meta.season}</Text>}
            <Text style={s.bannerTitle}>Call any match on the planet</Text>
            <Text style={s.bannerSub}>
              <Text style={[TNUM, { fontWeight: "800", color: "#FFFFFF" }]}>
                {meta ? meta.matches.toLocaleString() : "…"}
              </Text> matches · {meta ? meta.teams : "…"} teams · {meta ? meta.leagues : "…"} leagues
            </Text>
          </View>
          <View style={{ zIndex: 2 }}><FootballerArt size={92} /></View>
        </View>
      )}

      {/* -------- matchup builder -------- */}
      <View style={s.slotRow}>
        <TeamSlot label="Home" team={home} active={activeSlot === "home"}
          onPress={() => { springy(); setActiveSlot(activeSlot === "home" ? null : "home"); }} />
        <View style={s.vsWrap}>
          <Text style={s.vsTxt}>VS</Text>
          <Pressable disabled={!home || !away} onPress={swapSides} hitSlop={10}
            accessibilityLabel="Switch home and away"
            style={[s.swapBtn, (!home || !away) && { opacity: 0.35 }]}>
            <Feather name="repeat" size={15} color={C.dim} />
          </Pressable>
        </View>
        <TeamSlot label="Away" team={away} active={activeSlot === "away"}
          onPress={() => { springy(); setActiveSlot(activeSlot === "away" ? null : "away"); }} />
      </View>
      {activeSlot && (
        <TeamSearch api={api} placeholder={`Search the ${activeSlot} team…`}
          onPick={(t) => pickTeam(activeSlot, t)} />
      )}

      <PressScale disabled={!home || !away || busy} onPress={() => run()}
        style={[s.cta, (!home || !away || busy) && s.btnOff]}>
        <Feather name="zap" size={17} color={C.onAccent} />
        <Text style={s.ctaTxt}>{busy ? "Computing…" : "Predict this match"}</Text>
      </PressScale>

      <View style={[s.row, { marginTop: 14, justifyContent: "center" }]}>
        <Switch value={neutral} onValueChange={setNeutral}
          trackColor={{ true: C.accent, false: C.line }} thumbColor="#FFFFFF" />
        <Text style={s.dimTxt}>  neutral venue</Text>
      </View>

      {!!err && <Text style={s.errTxt}>{err}. If this keeps happening, check the server address in Settings.</Text>}
      {busy && <BallLoader label="Kicking off: replaying the full match history…" />}
      {!p && !busy && (
        <>
          <FixturesRail title="Kicking off soon" note="real schedule, next 8 days" rows={fixtures}
            renderCard={(f) => <FootballFixtureCard key={`${f.home_id}:${f.away_id}`} f={f}
              onPress={() => loadPair(fixtureTeam(f, "home"), fixtureTeam(f, "away"))} />} />
          <MarqueeRow rows={fixtures} onLoad={loadPair} />
          <BallDivider />
          <Text style={[s.axisNote, { textAlign: "center", marginTop: 10 }]}>
            Pick two teams, or tap a marquee matchup to load one instantly.
          </Text>
        </>
      )}

      {p && !busy && (
        <>
          {/* -------- hero: outcome probabilities over the likelier winner -------- */}
          <Card delay={0} style={s.heroCard}>
            {(() => {
              const likelier = m.home >= m.away ? home : away;
              const art = likelier?.fanart || home?.fanart || away?.fanart;
              return art ? (
                <>
                  <Image source={{ uri: art }} style={s.heroPhoto} blurRadius={1} />
                  <View style={s.heroShade} />
                </>
              ) : null;
            })()}
            <View style={s.heroRow}>
              <View style={s.heroCol}>
                {home?.badge ? <Image source={{ uri: home.badge }} style={s.heroBadge} />
                  : <View style={[s.heroBadge, s.heroBadgePh]}><Feather name="shield" size={22} color={HERO.dim} /></View>}
                <Text style={s.heroName} numberOfLines={2} adjustsFontSizeToFit>{p.home.name}</Text>
                <View style={s.heroSideTag}><Text style={s.heroSideTxt}>{neutral ? "NEUTRAL" : "HOME"}</Text></View>
                <CountUp value={m.home * 100} style={[s.heroPct, { color: kitH }]} />
                <Text style={[s.heroFair, TNUM]}>fair {fmtOdds(m.fair_odds.home)}</Text>
              </View>
              <View style={[s.heroCol, { flex: 0.7 }]}>
                <Text style={s.heroDrawLbl}>DRAW</Text>
                <CountUp value={m.draw * 100} style={s.heroDraw} />
                <Text style={[s.heroFair, TNUM]}>fair {fmtOdds(m.fair_odds.draw)}</Text>
              </View>
              <View style={s.heroCol}>
                {away?.badge ? <Image source={{ uri: away.badge }} style={s.heroBadge} />
                  : <View style={[s.heroBadge, s.heroBadgePh]}><Feather name="shield" size={22} color={HERO.dim} /></View>}
                <Text style={s.heroName} numberOfLines={2} adjustsFontSizeToFit>{p.away.name}</Text>
                <View style={s.heroSideTag}><Text style={s.heroSideTxt}>{neutral ? "NEUTRAL" : "AWAY"}</Text></View>
                <CountUp value={m.away * 100} style={[s.heroPct, { color: kitA }]} />
                <Text style={[s.heroFair, TNUM]}>fair {fmtOdds(m.fair_odds.away)}</Text>
              </View>
            </View>
            <View style={{ marginTop: 14 }}>
              <StackBar segs={[{ frac: m.home, color: kitH },
                { frac: m.draw, color: (lumOf(hexRgb(kitH) || [0,0,0]) > 0.75 ||
                    lumOf(hexRgb(kitA) || [0,0,0]) > 0.75)
                    ? "rgba(30,42,34,0.55)" : "rgba(255,255,255,0.35)" },
                { frac: m.away, color: kitA }]} />
            </View>
            {!!home?.stadium && !neutral && (
              <View style={[s.row, { justifyContent: "center", marginTop: 12, gap: 5 }]}>
                <Feather name="map-pin" size={12} color={HERO.dim} />
                <Text style={[s.heroFair, TNUM]}>
                  {home.stadium}{home.capacity ? ` · ${Number(home.capacity).toLocaleString()} seats` : ""}
                </Text>
              </View>
            )}
            <View style={s.tileRow}>
              {[
                [`${Number(p.expected_goals.home).toFixed(1)}–${Number(p.expected_goals.away).toFixed(1)}`, "expected goals", HERO.txt],
                ...(() => { const eff = p.home.elo_effective != null && p.away.elo_effective != null;
                  const d = eff ? p.home.elo_effective - p.away.elo_effective : p.model_detail.elo_diff;
                  return [[`${d > 0 ? "+" : ""}${Math.round(d)}`,
                           eff ? "elo edge, today's squads" : "elo edge", HERO.home]]; })(),
                [`${(100 - top.prob * 100).toFixed(0)}%`, "misses anyway", HERO.amber],
              ].map(([v, lbl, col]) => (
                <View key={lbl} style={s.heroTile}>
                  <Text style={[s.heroTileVal, TNUM, { color: col }]} numberOfLines={1}>{v}</Text>
                  <Text style={s.heroTileLbl}>{lbl}</Text>
                </View>
              ))}
            </View>
            <Pressable style={({ pressed }) => [s.heroDetailsBtn, pressed && { opacity: 0.8 }]}
              onPress={openDetails}>
              <Feather name="divide-circle" size={14} color={HERO.txt} />
              <Text style={s.heroDetailsTxt}>  How these numbers were made</Text>
            </Pressable>
          </Card>
          <AnalysisCard p={p} names={{ home: p.home.name, away: p.away.name }} delay={10} />

          {/* -------- how the game opens: first goal + half-time -------- */}
          {p.markets.first_goal && p.markets.half_time && (
            <Card delay={20}>
              <SectionTitle icon="play-circle">How the game opens</SectionTitle>
              {[
                [`${p.home.name} scores first`, p.markets.first_goal.home, C.accent],
                [`${p.away.name} scores first`, p.markets.first_goal.away, C.market],
                ["Neither (0-0)", p.markets.first_goal.none, C.muted],
              ].map(([label, prob, col]) => <MarketRow key={label} label={label} prob={prob} color={col} />)}
              <View style={{ height: 10 }} />
              {[
                [`${p.home.name} ahead at half-time`, p.markets.half_time.home, C.accent],
                ["Level at half-time", p.markets.half_time.draw, C.muted],
                [`${p.away.name} ahead at half-time`, p.markets.half_time.away, C.market],
              ].map(([label, prob, col]) => <MarketRow key={label} label={label} prob={prob} color={col} />)}
              <Text style={s.axisNote}>
                Likeliest half-time score {p.markets.half_time.score} ({(p.markets.half_time.score_prob * 100).toFixed(0)}%),
                and a {(p.markets.half_time.over_05 * 100).toFixed(0)}% chance of a goal before the break.
                {p.model_detail?.first_half_share != null
                  ? ` First halves carry about ${Math.round(p.model_detail.first_half_share * 100)}% of the goals, so half-time leads run smaller than full-time ones.`
                  : ""}
              </Text>
            </Card>
          )}

          {/* -------- probable line-ups on the pitch -------- */}
          <Card delay={60}>
            <SectionTitle icon="users">Probable line-ups</SectionTitle>
            {lineup ? <TiltIn><PitchXI data={lineup} colors={{ home: kitH, away: kitA }} /></TiltIn>
              : lineupBusy ? <BallLoader label="Warming up: pulling squads and player photos…" />
              : <Text style={s.dimTxt}>No public squad data for this pairing yet.</Text>}
          </Card>

          {/* -------- winning margin + scoreline heatmap -------- */}
          <Card delay={70}>
            <SectionTitle icon="grid" note="how far apart they finish">Winning margin</SectionTitle>
            {p.markets.margins ? (() => {
              const mg = p.markets.margins;
              const rows = [
                [`${p.home.name} by 2+`, mg.home_by_2_plus, C.accent],
                [`${p.home.name} by 1`, mg.home_by_1, C.accent],
                ["Level", mg.draw, C.muted],
                [`${p.away.name} by 1`, mg.away_by_1, C.market],
                [`${p.away.name} by 2+`, mg.away_by_2_plus, C.market],
              ];
              const max = Math.max(...rows.map((r) => r[1]), 0.01);
              return (
                <View>
                  {rows.map(([label, prob, col]) => <MarketRow key={label} label={label} prob={prob} color={col} max={max} />)}
                  {!!p.margin_note && <Text style={[s.dimTxt, { marginTop: 8 }]}>{p.margin_note}</Text>}
                </View>
              );
            })() : null}
            <View style={{ marginTop: 12 }}>
              <Heatmap matrix={p.score_matrix} homeName={p.home.name} awayName={p.away.name} />
            </View>
            <Text style={s.axisNote}>
              likeliest single score {p.markets.correct_scores[0].score} ({(p.markets.correct_scores[0].prob * 100).toFixed(1)}%)
            </Text>
          </Card>

          {/* -------- markets -------- */}
          <Card delay={140}>
            <SectionTitle icon="list">Every market, our fair price</SectionTitle>
            {(() => { const mk = p.markets, t25 = mk.totals["2.5"]; return [
              ["Over 2.5 goals", t25.over, t25.fair_over],
              ["Under 2.5 goals", t25.under, t25.fair_under],
              ["Both teams score", mk.btts.yes, mk.btts.fair_yes],
              [`${p.home.name} or draw`, mk.double_chance["1X"], mk.double_chance.fair_odds?.["1X"] ?? null],
              [`${p.home.name} clean sheet`, mk.clean_sheet.home, mk.clean_sheet.fair_odds?.home ?? null],
              [`${p.away.name} clean sheet`, mk.clean_sheet.away, mk.clean_sheet.fair_odds?.away ?? null],
            ]; })().map(([label, prob, fair]) =>
              <MarketRow key={label} label={label} prob={prob} color={C.market} fair={fair} height={5} />)}
            <Text style={s.axisNote}>bet any of these only when a book offers MORE than the fair price</Text>
          </Card>

          {/* -------- scorers and assisters -------- */}
          {Object.entries(p.likely_scorers || {}).map(([team, players]) => {
            const assisters = p.likely_assisters?.[team] || [];
            if (players.length === 0 && assisters.length === 0) return null;
            return (
              <Card key={team}>
                {players.length > 0 && (
                  <>
                    <SectionTitle icon="target">Chance to score · {team}</SectionTitle>
                    {players.slice(0, 5).map((x) => <PlayerProbRow key={x.player} name={x.player} prob={x.prob_to_score} />)}
                  </>
                )}
                {assisters.length > 0 && (
                  <>
                    <SectionTitle icon="share-2">Likely to assist · {team}</SectionTitle>
                    {assisters.slice(0, 5).map((x) => <PlayerProbRow key={x.player} name={x.player} prob={x.prob_to_assist} />)}
                  </>
                )}
              </Card>
            );
          })}

          {/* -------- head to head + form -------- */}
          {h2h && (
            <Card>
              <SectionTitle icon="repeat">Head to head</SectionTitle>
              {h2h.summary.played > 0 ? (
                <>
                  <View style={s.tileRow}>
                    <StatTile label={h2h.teams.home.name} color={C.accent} value={h2h.summary.wins_home} sub="wins" />
                    <StatTile label="draws" value={h2h.summary.draws} sub={`${h2h.summary.played} met`} />
                    <StatTile label={h2h.teams.away.name} color={C.market} value={h2h.summary.wins_away} sub="wins" />
                  </View>
                  {h2h.meetings.slice(0, 5).map((mt, i) => (
                    <View key={i} style={s.meetRow}>
                      <Text style={[s.meetDate, TNUM]}>{mt.date.slice(0, 7)}</Text>
                      <Text style={s.meetMatch} numberOfLines={1}>{mt.home} v {mt.away}</Text>
                      <Text style={[s.meetScore, TNUM]}>{mt.score}</Text>
                    </View>
                  ))}
                </>
              ) : <Text style={s.dimTxt}>These teams have never met in our data.</Text>}

              <SectionTitle icon="activity" note="newest first">Recent form</SectionTitle>
              <Text style={s.smallLabel}>{h2h.teams.home.name}</Text>
              <FormChips form={h2h.form.home} />
              <Text style={[s.smallLabel, { marginTop: 8 }]}>{h2h.teams.away.name}</Text>
              <FormChips form={h2h.form.away} />

              <SectionTitle icon="trending-up">Strength over time (Elo)</SectionTitle>
              <EloLineChart histHome={h2h.elo_history.home} histAway={h2h.elo_history.away}
                nameHome={h2h.teams.home.name} nameAway={h2h.teams.away.name} />
            </Card>
          )}

          {(p.caveats || []).map((c, i) => (
            <View key={i} style={s.caveatRow}>
              <Feather name="alert-triangle" size={13} color={C.warn} />
              <Text style={s.caveat}> {c}</Text>
            </View>
          ))}

          {/* the schedule stays reachable after a prediction: tap to jump matches */}
          <FixturesRail title="Kicking off soon" note="real schedule, next 8 days" rows={fixtures}
            renderCard={(f) => <FootballFixtureCard key={`${f.home_id}:${f.away_id}`} f={f}
              onPress={() => { const ht = fixtureTeam(f, "home"), at = fixtureTeam(f, "away");
                loadPair(ht, at); run(ht, at, false); }} />} />
        </>
      )}
    </ScrollView>
  );
}

/* one player line: name, bar, % (scorers and assisters share it) */
function PlayerProbRow({ name, prob }) {
  return (
    <View style={s.scorerRow}>
      <Text style={s.scorerName} numberOfLines={1}>{name}</Text>
      <View style={{ flex: 1 }}><HBar frac={prob} color={C.accent} /></View>
      <Text style={[s.scorerP, TNUM, { color: rateColor(prob, 0.25, 0.12), fontWeight: "700" }]}>
        {(prob * 100).toFixed(0)}%</Text>
    </View>
  );
}

/* ================= basketball: NBA predict screen ================= */

function SbFixtureCard({ f, onPress }) {
  const when = fmtKickoff(f.kickoff);
  return (
    <PressScale style={s.mqCard} onPress={onPress}
      accessibilityLabel={`${f.away_team?.name} at ${f.home_team?.name}, ${when}`}>
      <Text style={[s.mqTag, TNUM, { color: C.muted, letterSpacing: 1.2 }]} numberOfLines={1}>
        {f.live ? <Text style={{ color: C.accent }}>LIVE · </Text> : null}{when}</Text>
      {[[f.away_team, "AWAY"], [f.home_team, "HOME"]].map(([t, tag]) => (
        <View key={tag} style={[s.rowBetween, { gap: 8, marginTop: tag === "AWAY" ? 8 : 2 }]}>
          <Text style={[s.optName, { fontSize: 14, flexShrink: 1 }]} numberOfLines={1}>{t?.name}</Text>
          <Text style={s.lineHd}>{f.neutral ? "NEUTRAL" : tag}</Text>
        </View>))}
      <Text style={[s.mqNames, NUM, TNUM, { fontSize: 13, color: C.dim }]} numberOfLines={1}>
        {f.book_line || "line tba"}{f.book_total ? `  ·  O/U ${f.book_total}` : ""}</Text>
    </PressScale>
  );
}

function SbSlot({ slot, label, team, active, onPress }) {
  return (
    <PressScale style={[s.slotCard, active && s.slotCardOn]} containerStyle={{ flex: 1 }}
      onPress={onPress} accessibilityLabel={`${slot} team`}>
      <View style={[s.slotSideTag, s.slotSideTagNba]}><Text style={s.slotSideTxt}>{label || slot.toUpperCase()}</Text></View>
      {team?.logo ? <Image source={{ uri: team.logo }} style={s.slotBadge} />
        : <View style={s.slotBadgePh}><Feather name="plus" size={20} color={C.muted} /></View>}
      <Text style={[s.slotName, { fontSize: 14, lineHeight: 18 }]} numberOfLines={2} adjustsFontSizeToFit>
        {team ? team.name : label ? "Pick a player" : `Pick ${slot}`}</Text>
      <Text style={[s.slotSub, TNUM]} numberOfLines={1}>{team ? ratingOf(team) : "tap to search"}</Text>
    </PressScale>
  );
}

// one scoreboard line: logo, name and side, win chance, projected points
function SbTeamLine({ p, side, color, tag }) {
  const t = p[side], team = t;
  const fav = p.win_prob[side] >= p.win_prob[side === "home" ? "away" : "home"];
  return (
    <View style={s.sbRow}>
      {team?.logo ? <Image source={{ uri: team.logo }} style={{ width: 36, height: 36 }} />
        : <View style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: C.panel2 }} />}
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={s.sbName} numberOfLines={2} adjustsFontSizeToFit>{t.name}</Text>
        <Text style={s.sbSide}>{p.neutral_venue ? "NEUTRAL" : tag}
          <Text style={[TNUM, { color: C.dim, letterSpacing: 0 }]}>  · {[t.rank ? `ranked ${t.rank}` : null, t.record, ratingOf(t)].filter(Boolean).join(" · ")}</Text></Text>
      </View>
      <View style={{ alignItems: "flex-end" }}>
        <Text style={[s.sbPts, NUM, TNUM, fav && { color: C.fav }]}>{p.projected[side].toFixed(0)}</Text>
        <View style={{ flexDirection: "row", alignItems: "baseline", gap: 6 }}>
          <CountUp value={p.win_prob[side] * 100} decimals={1} suffix="%" style={[s.sbPct, NUM, { color }]} />
          <Text style={[s.sbFair, TNUM]}>fair {fmtOdds(p.win_prob.fair_odds[side])}</Text>
        </View>
      </View>
    </View>
  );
}

function SbCell({ value, label, on, last }) {
  return (
    <View style={[s.sbCell, last && { borderRightWidth: 0 }]}>
      <Text style={[s.sbCellVal, NUM, TNUM, on && { color: C.fav }]}>{value}</Text>
      <Text style={s.sbCellLbl}>{label}</Text>
    </View>
  );
}

// a two-sided line: the line, left-cover bar + %, right-cover bar + %
function SbLineRow({ line, left, right, lc, rc }) {
  return (
    <View style={s.lineRow}>
      <Text style={[s.lineNum, NUM, TNUM]}>{line}</Text>
      <View style={{ flex: 1 }}><HBar frac={left} color={lc} height={6} /></View>
      <Text style={[s.linePct, NUM, TNUM]}>{(left * 100).toFixed(0)}%</Text>
      <View style={{ flex: 1 }}><HBar frac={right} color={rc} height={6} /></View>
      <Text style={[s.linePct, NUM, TNUM]}>{(right * 100).toFixed(0)}%</Text>
    </View>
  );
}
function SbLineHd({ l, r }) {
  return (
    <View style={[s.lineRow, { borderBottomWidth: 0, paddingVertical: 2 }]}>
      <Text style={[s.lineHd, { width: 54 }]}>LINE</Text>
      <Text style={[s.lineHd, { flex: 1 }]} numberOfLines={1}>{l}</Text><View style={{ width: 44 }} />
      <Text style={[s.lineHd, { flex: 1 }]} numberOfLines={1}>{r}</Text><View style={{ width: 44 }} />
    </View>
  );
}

const restCopy = (t) => t.rest_days == null ? ""
  : t.rest_days <= 1 ? "played yesterday"
  : t.rest_days > 10 ? `${t.rest_days} days since their last game` : `${t.rest_days} days' rest`;

function SbInjuries({ t }) {
  const inj = t.injuries || [];
  return (
    <View>
      <View style={s.sbTeam}>
        <Text style={s.sbTeamName}>{t.name.toUpperCase()}</Text>
        <Text style={s.sbTeamNote} numberOfLines={2}>{restCopy(t)}</Text>
      </View>
      {!!t.starter && <Text style={[s.dimTxt, { fontSize: 13.5, color: C.ink }]}>{t.starter.name} <Text style={{ color: t.starter.is_backup ? C.neg : C.muted }}>{t.starter.pos} · {t.starter.is_backup ? "not the regular starter" : t.starter.status}</Text></Text>}
      {t.injuries_note ? <Text style={s.axisNote}>{t.injuries_note}</Text>
        : t.injuries_unavailable ? <Text style={s.axisNote}>Injury report unavailable right now.</Text>
        : inj.length === 0 ? <Text style={s.axisNote}>No one on the injury report.</Text>
        : inj.slice(0, 12).map((i, k) => (
          <View key={k} style={[s.rowBetween, { paddingVertical: 6, borderTopWidth: k ? 1 : 0, borderTopColor: C.line, gap: 10 }]}>
            <Text style={[s.dimTxt, { fontSize: 13.5, lineHeight: 18, color: C.ink, flexShrink: 1 }]} numberOfLines={1}>
              {i.player}{i.ppg ? <Text style={{ color: C.muted }}>  {i.ppg} ppg</Text> : null}</Text>
            <Text style={[s.smallLabel, { color: C.muted, fontSize: 12.5 }, /^out/i.test(i.status || "") && { color: C.neg, fontWeight: "700" }]}
              numberOfLines={1}>{i.status}{i.detail ? ` · ${i.detail}` : ""}</Text>
          </View>))}
    </View>
  );
}

/* ================= basketball: player props ================= */

const PROP_COLS = [["points", "PTS"], ["rebounds", "REB"], ["assists", "AST"], ["threes", "3PM"]];

// one team's rotation: a header row, then per player the line and the over chance
function PropsTeam({ team, color }) {
  const players = team?.players || [];
  if (players.length === 0) return null;
  return (
    <View style={{ marginTop: 6 }}>
      <View style={[s.propRow, { borderTopWidth: 0, paddingBottom: 2 }]}>
        <Text style={[s.sbTeamName, { flex: 1 }]} numberOfLines={1}>{String(team.name || "").toUpperCase()}</Text>
        {PROP_COLS.map(([, lbl]) => <Text key={lbl} style={[s.lineHd, s.propCell, { textAlign: "center" }]}>{lbl}</Text>)}
      </View>
      {players.map((pl) => {
        const flag = /quest|doubt/i.test(pl.status || "");
        return (
          <View key={pl.name} style={s.propRow}>
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={s.propName} numberOfLines={1}>{pl.name}
                {flag ? <Text style={{ color: C.warn, fontSize: 12 }}>  {pl.status}</Text> : null}</Text>
              <Text style={[s.optSub, TNUM, { marginTop: 1 }]} numberOfLines={1}>
                {pl.pos}{pl.minutes != null ? ` · ${Math.round(pl.minutes)} min` : ""}{pl.games_this_season != null ? ` · ${pl.games_this_season} gp` : ""}</Text>
            </View>
            {PROP_COLS.map(([key, lbl]) => {
              const st = pl.stats?.[key];
              const over = st?.over;
              return (
                <View key={lbl} style={s.propCell}>
                  <Text style={[s.propLine, NUM, TNUM, st?.line_source === "book" && { color: C.accentInk }]}>{st?.line ?? "–"}</Text>
                  <Text style={[s.propOver, NUM, TNUM, over != null && over >= 0.5 && { color }]}>
                    {over != null ? `${Math.round(over * 100)}%` : "–"}</Text>
                </View>
              );
            })}
          </View>
        );
      })}
    </View>
  );
}

function NbaPropsCard({ api, nba, patchNba, kitH, kitA, bankroll, kelly }) {
  const [busy, setBusy] = useState(false);
  const d = nba.props, mk = nba.propsMarket;
  const compare = async () => {
    setBusy(true);
    try {
      patchNba({ propsMarket: await api("/api/nba/props/market", { home: nba.home.id, away: nba.away.id }) });
    } catch (e) {
      patchNba({ propsMarket: { error: "network", errors: [String(e.message)], bets: [] } });
    }
    setBusy(false);
  };
  return (
    <Card delay={210}>
      <SectionTitle icon="user" note="line · chance of over">Player props</SectionTitle>
      {!d ? <BallLoader label="Pulling each rotation's season numbers…" />
        : d.error ? <Text style={s.dimTxt}>Player props didn't load: {d.error}.</Text>
        : (
          <>
            <PropsTeam team={d.home} color={kitH} />
            <PropsTeam team={d.away} color={kitA} />
            {!!d.note && <Text style={[s.axisNote, { marginTop: 12 }]}>{d.note}</Text>}
            {(d.caveats || []).map((c, i) => (
              <View key={i} style={s.caveatRow}>
                <Feather name="alert-triangle" size={13} color={C.warn} /><Text style={s.caveat}> {c}</Text>
              </View>
            ))}
            {!mk && !busy && (
              <Pressable style={({ pressed }) => [s.detailsBtn, pressed && { opacity: 0.8 }]} onPress={compare}>
                <Feather name="bar-chart-2" size={14} color={C.accent} />
                <Text style={s.detailsBtnTxt}>  Compare with the sportsbooks</Text>
              </Pressable>
            )}
            {busy && <BallLoader label="Shopping the sportsbooks for prop prices…" />}
            {mk && !busy && (
              <EdgeResults data={mk} bankroll={bankroll} kelly={kelly} onLog={() => {}}
                emptyNote="The sportsbooks have no prop prices for this game yet." />
            )}
          </>
        )}
    </Card>
  );
}

/* ================= every league but soccer ================= */

const LEAGUES = {
  nba: { title: "CALL ANY NBA GAME", icon: "basketball-outline", rail: "Tipping off soon", neutral: "neutral court", days: 7,
    sub: "Win chance, projected score, spread and total, priced from the sportsbooks' line when one is posted and from our ratings when not." },
  nfl: { title: "CALL ANY NFL GAME", icon: "american-football-outline", rail: "Kicking off soon", neutral: "neutral site", days: 8,
    sub: "The sportsbooks' line and our team and quarterback ratings, with the key numbers 3 and 7 built in, teasers, injuries and weather." },
  cfb: { title: "CALL ANY COLLEGE GAME", icon: "american-football-outline", rail: "Kicking off soon", neutral: "neutral site", days: 30,
    sub: "Opponent-adjusted ratings refitted each week, priced from the sportsbooks' line when one is posted." },
};
const ratingOf = (t) => t.rating_text || `Elo ${t.elo}`;
const pctTxt = (x, d = 0) => `${(x * 100).toFixed(d)}%`;
const signed = (v) => `${v > 0 ? "+" : ""}${v}`;

function Caveats({ list }) {
  return (list || []).map((c, i) => (
    <View key={i} style={s.caveatRow}><Feather name="alert-triangle" size={13} color={C.warn} /><Text style={s.caveat}> {c}</Text></View>
  ));
}

/* the read: verdict, our number beside the books', what moves it, how far to trust it */
function AnalysisCard({ p, names, delay = 40 }) {
  const a = p.analysis;
  if (!a) return null;
  const v = a.verdict, views = (a.market_views || [a.market_view]).filter((x) => x && x.available);
  const lean = v.action === "lean";
  return (
    <Card delay={delay}>
      <SectionTitle icon="crosshair" note={p.basis ? (p.basis === "market" ? "priced from the market" : "priced from our model") : null}>The read</SectionTitle>
      <View style={[s.verdict, lean && { borderLeftColor: C.accent }]}>
        <Text style={[s.lineHd, lean && { color: C.accentInk }]}>{lean ? "LEAN" : "PASS"}{v.pick ? ` · ${v.pick.toUpperCase()}` : ""}</Text>
        <Text style={s.verdictHead}>{v.headline}</Text>
        <Text style={s.dimTxt}>{v.why}</Text>
        {!!v.call && <Text style={[s.axisNote, { marginTop: 6 }]}>Our model's own call: {v.call}</Text>}
      </View>
      {views.map((x) => (
        <View key={x.market} style={s.viewBox}>
          <Text style={s.lineHd}>{x.market.toUpperCase()} · OURS AND THE BOOKS'</Text>
          <View style={s.rowBetween}>
            <Text style={[s.viewNum, NUM, TNUM]}>{x.ours}</Text><Text style={[s.viewNum, NUM, TNUM, { color: C.market }]}>{x.books}</Text>
          </View>
          <Text style={s.axisNote}>{x.stance === "agree" ? "inside the usual noise" : x.stance === "lean" ? "a modest gap" : "a wide gap"}</Text>
        </View>
      ))}
      {a.factors.map((f, i) => (
        <View key={i} style={s.factor}>
          <View style={s.rowBetween}>
            <Text style={s.propName}>{f.label}</Text>
            <Text style={[s.lineHd, f.favours !== "neutral" && { color: C.accentInk }]}>
              {f.favours === "neutral" ? "CONTEXT" : `${String(names[f.favours] || f.favours).toUpperCase()} · ${f.size.toUpperCase()}`}</Text>
          </View>
          <Text style={[s.dimTxt, { fontSize: 13, lineHeight: 18 }]}>{f.detail} <Text style={{ color: C.muted }}>({f.basis})</Text></Text>
        </View>
      ))}
      <Text style={[s.dimTxt, { marginTop: 12 }]}>Confidence in the inputs: <Text style={{ color: C.ink, fontWeight: "700" }}>{a.confidence.level}</Text></Text>
      {a.confidence.reasons.map((r, i) => <Text key={i} style={s.axisNote}>· {r}</Text>)}
      {a.risks.length > 0 && <Text style={[s.dimTxt, { marginTop: 10, color: C.muted }]}>What this cannot see</Text>}
      {a.risks.map((r, i) => <Text key={i} style={s.axisNote}>· {r}</Text>)}
    </Card>
  );
}

/* the worked explanation is written by the server with this game's numbers; the app only lays it out */
function ExplainModal({ visible, onClose, p, title }) {
  const insets = useSafeAreaInsets();
  if (!p) return null;
  return (
    <Modal visible={visible} animationType="slide" onRequestClose={onClose}>
      <View style={[s.root, { paddingTop: Math.max(insets.top, 24) + 6, paddingBottom: insets.bottom }]}>
        <View style={s.rowBetween}>
          <Text style={[s.h2, { padding: 20, marginBottom: 0, flexShrink: 1 }]}>How these numbers were made</Text>
          <Pressable onPress={onClose} style={{ padding: 20 }} accessibilityLabel="Close"><Feather name="x" size={22} color={C.ink} /></Pressable>
        </View>
        <ScrollView contentContainerStyle={s.scroll}>
          <Text style={s.dimTxt}>{title}, step by step with the real values.</Text>
          {(p.explain || []).map((st, i) => (
            <View key={i}>
              <Text style={s.h3}><Text style={[NUM, { color: C.accentInk }]}>STEP {i + 1}  </Text>{st.title}</Text>
              <Text style={s.aboutTxt}>{st.text}</Text>
            </View>
          ))}
          <Caveats list={p.caveats} />
        </ScrollView>
      </View>
    </Modal>
  );
}

function MarginResult({ p, league, api, game, patchGame, onExplain, bankroll, kelly }) {
  const L = LEAGUES[league];
  const kitH = kitColor(p.home.color, C.onDark) || C.ink;
  let kitA = kitColor(p.away.color, C.onDark) || C.lineStrong;
  if (colorDist(kitH, kitA) < 95) kitA = kitColor(p.away.alt, C.onDark) || C.lineStrong;
  const w = p.win_prob, pr = p.projected;
  const ab = (key) => p[key].abbr || p[key].name.toUpperCase();
  const spreadTxt = Math.abs(pr.margin) < 0.05 ? "PICK 'EM" : `${ab(pr.margin >= 0 ? "home" : "away")} -${Math.abs(pr.margin).toFixed(1)}`;
  const cells = p.adjustments.filter((a) => a.applies_to === "margin").slice(0, 3);
  const bmax = Math.max(...p.margin_bands.map((b) => b.prob), 0.01);
  const kmax = p.key_numbers ? Math.max(...p.key_numbers.map((k) => k.prob)) : 1;
  const wx = p.weather ? [p.weather.temperature != null && `${p.weather.temperature}°F`, p.weather.gust != null && `gusts ${p.weather.gust} mph`,
    p.weather.precipitation != null && `${p.weather.precipitation}% chance of rain or snow`].filter(Boolean).join(", ") : "";
  const ts = p.teaser;
  return (
    <>
      <Card delay={0} style={s.heroCard}>
        <View style={s.sbTop}>
          <Text style={[s.sbTopTxt, { color: C.accentInk, flexShrink: 0 }]} numberOfLines={1}>PROJECTED FINAL{p.neutral_venue ? <Text style={{ color: C.muted }}> · NEUTRAL</Text> : null}</Text>
          <View style={{ flex: 1, alignItems: "flex-end" }}>
            <Text style={[s.sbTopTxt, TNUM, { color: C.dim }]} numberOfLines={1} adjustsFontSizeToFit>{spreadTxt} · O/U {pr.total.toFixed(1)}</Text>
            {p.market ? <Text style={[s.sbTopTxt, TNUM, { color: C.muted, fontSize: 10.5 }]} numberOfLines={1}>BOOKS {p.market.text || ""}{p.market.total != null ? ` · O/U ${p.market.total}` : ""}</Text> : null}
          </View>
        </View>
        <SbTeamLine p={p} side="home" color={kitH} tag="HOME" />
        <SbTeamLine p={p} side="away" color={kitA} tag="AWAY" />
        <View style={{ marginTop: 14 }}>
          <StackBar segs={[{ frac: w.home, color: kitH }, { frac: w.away, color: kitA }]} height={6} />
          <View style={s.sbCap}>
            <Text style={[s.sbCapTxt, TNUM, { color: kitH }]}>{ab("home")} {pctTxt(w.home)}</Text>
            <Text style={s.sbCapTxt}>WIN PROBABILITY</Text>
            <Text style={[s.sbCapTxt, TNUM, { color: kitA }]}>{pctTxt(w.away)} {ab("away")}</Text>
          </View>
        </View>
        <View style={s.sbCells}>
          {cells.map((a, i) => <SbCell key={a.key} value={signed(a.value)} label={`${a.label.toLowerCase()}, pts`} on={!!a.value} last={i === cells.length - 1} />)}
        </View>
        <Text style={s.sbNote}>{p.margin_note}{p.model_view && p.basis === "market" ? ` Our ratings alone: ${p.model_view.spread}, total ${p.model_view.total}.` : ""}</Text>
        <Pressable style={({ pressed }) => [s.detailsBtn, pressed && { opacity: 0.8 }]} onPress={onExplain} accessibilityRole="button">
          <Feather name="divide" size={15} color={C.accent} />
          <Text style={s.detailsBtnTxt}>  How these numbers were made</Text>
        </Pressable>
      </Card>
      <AnalysisCard p={p} names={{ home: ab("home"), away: ab("away") }} />
      <Card delay={70}>
        <SectionTitle icon="grid" note="how far apart they finish">Winning margin</SectionTitle>
        {p.margin_bands.map((b) => <MarketRow key={b.key} label={b.label} prob={b.prob} color={b.side === "home" ? kitH : b.side === "away" ? kitA : C.lineStrong} max={bmax} />)}
        <Text style={s.axisNote}>each band is the chance the final margin lands there; bars scale to the likeliest band</Text>
      </Card>
      {!!p.key_numbers && (
        <Card delay={85}>
          <SectionTitle icon="star" note="ends exactly this far apart">Key numbers</SectionTitle>
          {p.key_numbers.map((k) => <MarketRow key={k.margin} label={`by exactly ${k.margin}`} prob={k.prob} color={C.accent} max={kmax} />)}
          <Text style={s.axisNote}>scoring comes in threes and sevens, so half a point through 3 or 7 is worth far more than half a point anywhere else; every spread here already counts that</Text>
        </Card>
      )}
      <Card delay={100}>
        <SectionTitle icon="bar-chart-2" note="chance each side covers">Spread lines</SectionTitle>
        <SbLineHd l={ab("home")} r={ab("away")} />
        {p.spreads.map((x) => <SbLineRow key={x.line} line={`${x.line > 0 ? "+" : ""}${x.line}`} left={x.home_cover} right={x.away_cover} lc={kitH} rc={kitA} />)}
        <Text style={s.axisNote}>lines are from {p.home.name}'s side: a negative number means they are giving points; on a whole number the rest is a push</Text>
      </Card>
      <Card delay={130}>
        <SectionTitle icon="list" note="over / under">Total points</SectionTitle>
        <SbLineHd l="OVER" r="UNDER" />
        {p.totals.map((x) => <SbLineRow key={x.line} line={`${x.line}`} left={x.over} right={x.under} lc={C.accent} rc={C.lineStrong} />)}
        <Text style={s.axisNote}>centred on {pr.total.toFixed(1)}; totals scatter by about {p.inputs.sd_total} points from game to game</Text>
      </Card>
      {!!p.half_time && (
        <Card delay={160}>
          <SectionTitle icon="clock" note={`projected ${p.half_time.proj_home}–${p.half_time.proj_away}`}>At half-time</SectionTitle>
          <MarketRow label={`${p.home.name} ahead`} prob={p.half_time.home} color={kitH} />
          <MarketRow label={`${p.away.name} ahead`} prob={p.half_time.away} color={kitA} />
          <Text style={s.axisNote}>half-time leads carry only part of the full-game margin, so the underdog is closer here than at the final buzzer</Text>
        </Card>
      )}
      {!!ts && (
        <Card delay={170}>
          <SectionTitle icon="divide" note="each leg alone">Six-point teaser legs</SectionTitle>
          {ts.legs.map((l) => (
            <View key={l.side} style={s.meetRow}>
              <Text style={[s.meetMatch, { flex: 1 }]} numberOfLines={2}>{l.team} {signed(l.from)} to {signed(l.to)}{l.crosses_3_and_7 ? "  · crosses 3 and 7" : ""}</Text>
              <Text style={[s.meetScore, NUM, TNUM, { width: 82, fontSize: 15 }]}>{pctTxt(l.win, 1)}</Text>
            </View>))}
          <Text style={s.axisNote}>a two-leg teaser needs each leg to win {Object.entries(ts.break_even).map(([px, v]) => `${pctTxt(v, 1)} at ${px}`).join(", ")}. Since 2002, legs crossing both 3 and 7 won {pctTxt(ts.record.crossing_3_and_7.wins / ts.record.crossing_3_and_7.n, 1)} of {ts.record.crossing_3_and_7.n.toLocaleString()}; all other legs {pctTxt(ts.record.other_legs.wins / ts.record.other_legs.n, 1)}.</Text>
        </Card>
      )}
      <Card delay={190}>
        <SectionTitle icon="users">{league === "cfb" ? "Availability" : "Injuries and rest"}</SectionTitle>
        <SbInjuries t={p.home} /><SbInjuries t={p.away} />
        {!!wx && <Text style={[s.axisNote, { marginTop: 10 }]}>Forecast at kick-off: {wx}.</Text>}
      </Card>
      {league === "nba" && <NbaPropsCard api={api} nba={game} patchNba={patchGame} kitH={kitH} kitA={kitA} bankroll={bankroll} kelly={kelly} />}
      {(p.h2h || []).length > 0 && (
        <Card delay={220}>
          <SectionTitle icon="repeat" note="most recent first">Head to head</SectionTitle>
          {p.h2h.map((g, i) => (
            <View key={i} style={s.meetRow}>
              <Text style={[s.meetDate, TNUM]}>{g.date.slice(0, 7)}</Text>
              <Text style={s.meetMatch} numberOfLines={1}>{g.away} @ {g.home}</Text>
              <Text style={[s.meetScore, NUM, TNUM, { width: 82, fontSize: 15 }]}>{g.score}</Text>
            </View>))}
          {(p.elo_history?.home || []).length > 1 && (
            <>
              <SectionTitle icon="trending-up">Rating over time</SectionTitle>
              <EloLineChart histHome={p.elo_history.home} histAway={p.elo_history.away} nameHome={p.home.name} nameAway={p.away.name} />
            </>
          )}
        </Card>
      )}
      <Caveats list={p.caveats} />
    </>
  );
}

function LeagueScreen({ api, sport, league, setLeague, game, patchGame, cache, cacheSet, bankroll, kelly }) {
  const L = LEAGUES[league];
  const [showMath, setShowMath] = useState(false);
  const { home, away, neutral, date, prediction: p } = game;
  const [active, setActive] = useState(null);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const runId = useRef(0);
  const teams = useCached(cache, cacheSet, `teams:${league}`, () => api(`/api/${league}/teams`));
  const fixtures = useCached(cache, cacheSet, `fixtures:${league}`,
    () => api(`/api/${league}/fixtures`, { days: L.days }).then((d) => d.fixtures || []));
  const teamList = Array.isArray(teams) ? teams : [];

  const pick = (slot, t) => {
    springy(); patchGame({ [slot]: t, date: null });
    setActive(slot === "home" && !away ? "away" : null); setQ("");
  };
  // `when` is the fixture's start (ISO) when the game came off the rail, so the
  // server prices that day's rest and injury report rather than today's
  const run = async (h = home, a = away, n = neutral, when = date) => {
    if (!h || !a) return;
    const id = ++runId.current;
    setBusy(true); setErr(""); setActive(null);
    const dateQ = when ? { date: when } : {};
    patchGame({ props: null, propsMarket: null });
    if (league === "nba")
      api("/api/nba/props", { home: h.id, away: a.id, ...dateQ })
        .then((d) => { if (runId.current === id) patchGame({ props: d }); })
        .catch((e) => { if (runId.current === id) patchGame({ props: { error: String(e.message) } }); });
    try {
      const d = await api(`/api/${league}/predict`, { home: h.id, away: a.id, neutral: n, ...dateQ });
      if (runId.current !== id) return;
      patchGame({ prediction: d });
    } catch (e) { if (runId.current === id) setErr(String(e.message)); }
    if (runId.current === id) setBusy(false);
  };
  const loadPair = (f) => {
    const h = f.home_team, a = f.away_team;
    if (!h?.id || !a?.id) return;
    springy();
    patchGame({ home: h, away: a, neutral: !!f.neutral, date: f.kickoff || null });
    run(h, a, !!f.neutral, f.kickoff || null);
  };
  const swap = () => {
    if (!home || !away) return;
    springy(); patchGame({ home: away, away: home });
    if (p) run(away, home, neutral);
  };
  const opts = teamList.filter((t) => q.trim().length >= 1
    && (t.name.toLowerCase().includes(q.toLowerCase()) || (t.abbr || "").toLowerCase() === q.toLowerCase())).slice(0, 6);
  const rail = <FixturesRail title={L.rail} note={`official schedule, next ${L.days} days`} rows={fixtures}
    renderCard={(f, i) => <SbFixtureCard key={i} f={f} onPress={() => loadPair(f)} />} />;

  return (
    <ScrollView contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
      {sport === "football" && (
        <View style={{ marginBottom: 12 }}>
          <Seg options={[["nfl", "NFL"], ["cfb", "College"]]} value={league} onPick={setLeague} />
        </View>
      )}
      {!p && !busy && (
        <View style={s.nbBanner}>
          <View style={{ flex: 1, paddingRight: 12 }}>
            <Text style={[s.nbTitle, NUM]}>{L.title}</Text>
            <Text style={s.nbSub}>{L.sub}</Text>
          </View>
          <Ionicons name={L.icon} size={58} color={C.accent} />
        </View>
      )}
      <View style={s.slotRow}>
        <SbSlot slot="home" team={home} active={active === "home"}
          onPress={() => { springy(); setActive(active === "home" ? null : "home"); }} />
        <View style={s.vsWrap}>
          <Text style={s.vsTxt}>VS</Text>
          <Pressable disabled={!home || !away} onPress={swap} hitSlop={10} accessibilityLabel="Switch home and away"
            style={[s.swapBtn, (!home || !away) && { opacity: 0.35 }]}><Feather name="repeat" size={15} color={C.dim} /></Pressable>
        </View>
        <SbSlot slot="away" team={away} active={active === "away"}
          onPress={() => { springy(); setActive(active === "away" ? null : "away"); }} />
      </View>
      {active && (
        <View style={{ marginTop: 10 }}>
          <TextInput style={s.input} value={q} onChangeText={setQ} autoFocus placeholder={`Search the ${active} team…`}
            placeholderTextColor={C.muted} autoCorrect={false} keyboardAppearance={C.onDark ? "dark" : "light"} />
          {opts.length > 0 && (
            <View style={s.dropdown}>
              {opts.map((t) => (
                <Pressable key={t.id} style={({ pressed }) => [s.opt, pressed && { backgroundColor: C.panel2 }]} onPress={() => pick(active, t)}>
                  <View style={[s.row, { gap: 10 }]}>
                    {t.logo ? <Image source={{ uri: t.logo }} style={{ width: 26, height: 26 }} /> : null}
                    <View><Text style={s.optName}>{t.name}</Text><Text style={[s.optSub, TNUM]}>{[t.conference, t.record, ratingOf(t)].filter(Boolean).join(" · ")}</Text></View>
                  </View>
                </Pressable>
              ))}
            </View>
          )}
          {teamList.length > 0 && q.trim().length >= 2 && opts.length === 0 && <Text style={[s.axisNote, { marginTop: 8 }]}>No team matches "{q}".</Text>}
          {!!teams?.error && <Text style={s.errTxt}>{teams.error}</Text>}
        </View>
      )}
      <PressScale disabled={!home || !away || busy} onPress={() => run()} style={[s.cta, s.ctaNba, (!home || !away || busy) && s.btnOff]}>
        <Feather name="zap" size={17} color={C.onAccent} />
        <Text style={s.ctaTxt}>{busy ? "Computing…" : "Predict this game"}</Text>
      </PressScale>
      <View style={[s.row, { marginTop: 14, justifyContent: "center" }]}>
        <Switch value={neutral} onValueChange={(v) => patchGame({ neutral: v })}
          trackColor={{ true: C.accent, false: C.track }} thumbColor={C.thumb} />
        <Text style={s.dimTxt}>  {L.neutral}</Text>
      </View>
      {!!err && <Text style={s.errTxt}>{err}. If this keeps happening, check the server address in Settings.</Text>}
      {busy && <BallLoader label="Running the numbers…" />}
      {!p && !busy && rail}
      {p && !busy && (
        <>
          <MarginResult p={p} league={league} api={api} game={game} patchGame={patchGame} bankroll={bankroll} kelly={kelly}
            onExplain={() => setShowMath(true)} />
          <ExplainModal visible={showMath} onClose={() => setShowMath(false)} p={p} title={`${p.away.name} at ${p.home.name}`} />
          {rail}
        </>
      )}
    </ScrollView>
  );
}

/* ================= tennis ================= */

const lastWord = (name) => String(name || "").split(" ").slice(-1)[0];

function TennisScreen({ api, game, patchGame, cache, cacheSet }) {
  const { home: p1, away: p2, prediction: p } = game;
  const tour = game.tour || "atp", surface = game.surface || "hard", bestOf = game.best_of || 3;
  const [showMath, setShowMath] = useState(false);
  const [active, setActive] = useState(null);
  const [q, setQ] = useState("");
  const [opts, setOpts] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const runId = useRef(0);
  const sched = useCached(cache, cacheSet, "fixtures:tennis", () => api("/api/tennis/fixtures", { days: 7 }));

  useEffect(() => {                       // player search runs on the server: there are thousands of players
    if (!active || q.trim().length < 2) { setOpts([]); return; }
    let alive = true;
    const t = setTimeout(() => api("/api/tennis/players", { q: q.trim(), tour })
      .then((d) => { if (alive) setOpts(d.slice(0, 6)); }).catch(() => { if (alive) setOpts([]); }), 220);
    return () => { alive = false; clearTimeout(t); };
  }, [q, active, tour]);

  const run = async (a = p1, b = p2, o = {}) => {
    if (!a || !b) return;
    const id = ++runId.current;
    setBusy(true); setErr(""); setActive(null);
    try {
      const d = await api("/api/tennis/predict", { p1: a.id, p2: b.id, surface: o.surface || surface, best_of: o.best_of || bestOf, tour: o.tour || tour });
      if (runId.current === id) patchGame({ prediction: d });
    } catch (e) { if (runId.current === id) setErr(String(e.message)); }
    if (runId.current === id) setBusy(false);
  };
  const pick = (slot, t) => { springy(); patchGame({ [slot]: t }); setActive(slot === "home" && !p2 ? "away" : null); setQ(""); };
  const setOpt = (patch) => {
    springy();
    if (patch.tour) { patchGame({ ...patch, home: null, away: null, prediction: null }); return; }   // players belong to one tour
    patchGame(patch);
    if (p) run(p1, p2, patch);
  };
  const loadPair = (f) => {
    springy();
    const o = { tour: f.tour, surface: f.surface || surface, best_of: f.best_of };
    patchGame({ home: f.p1, away: f.p2, ...o });
    run(f.p1, f.p2, o);
  };
  const sub = (t) => [t.country, t.rank ? `rank ${t.rank}` : null, `Elo ${t.elo}`].filter(Boolean).join(" · ");
  const fixtures = sched?.fixtures || [];

  return (
    <ScrollView contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
      {!p && !busy && (
        <View style={s.nbBanner}>
          <View style={{ flex: 1, paddingRight: 12 }}>
            <Text style={[s.nbTitle, NUM]}>CALL ANY TENNIS MATCH</Text>
            <Text style={s.nbSub}>Surface ratings for who wins, and a point-by-point model for sets and games, on any ATP or WTA pairing.</Text>
          </View>
          <Ionicons name="tennisball-outline" size={58} color={C.accent} />
        </View>
      )}
      <Seg options={[["atp", "ATP"], ["wta", "WTA"]]} value={tour} onPick={(v) => v !== tour && setOpt({ tour: v })} />
      <View style={[s.slotRow, { marginTop: 10 }]}>
        <SbSlot slot="home" label="PLAYER 1" team={p1 && { ...p1, rating_text: sub(p1) }} active={active === "home"}
          onPress={() => { springy(); setActive(active === "home" ? null : "home"); }} />
        <View style={s.vsWrap}><Text style={s.vsTxt}>VS</Text></View>
        <SbSlot slot="away" label="PLAYER 2" team={p2 && { ...p2, rating_text: sub(p2) }} active={active === "away"}
          onPress={() => { springy(); setActive(active === "away" ? null : "away"); }} />
      </View>
      {active && (
        <View style={{ marginTop: 10 }}>
          <TextInput style={s.input} value={q} onChangeText={setQ} autoFocus placeholder="Search a player…"
            placeholderTextColor={C.muted} autoCorrect={false} keyboardAppearance={C.onDark ? "dark" : "light"} />
          {opts.length > 0 && (
            <View style={s.dropdown}>
              {opts.map((t) => (
                <Pressable key={t.id} style={({ pressed }) => [s.opt, pressed && { backgroundColor: C.panel2 }]} onPress={() => pick(active, t)}>
                  <Text style={s.optName}>{t.name}</Text><Text style={[s.optSub, TNUM]}>{sub(t)}</Text>
                </Pressable>
              ))}
            </View>
          )}
        </View>
      )}
      <View style={{ marginTop: 10, gap: 8 }}>
        <Seg options={[["hard", "Hard"], ["clay", "Clay"], ["grass", "Grass"]]} value={surface} onPick={(v) => setOpt({ surface: v })} />
        <Seg options={[[3, "Best of 3"], [5, "Best of 5"]]} value={bestOf} onPick={(v) => setOpt({ best_of: v })} />
      </View>
      <PressScale disabled={!p1 || !p2 || busy} onPress={() => run()} style={[s.cta, s.ctaNba, (!p1 || !p2 || busy) && s.btnOff]}>
        <Feather name="zap" size={17} color={C.onAccent} />
        <Text style={s.ctaTxt}>{busy ? "Computing…" : "Predict this match"}</Text>
      </PressScale>
      {!!err && <Text style={s.errTxt}>{err}.</Text>}
      {busy && <BallLoader label="Playing the match out point by point…" />}
      {!p && !busy && fixtures.length === 0 && !!sched && (
        <Text style={[s.axisNote, { marginTop: 18 }]}>{[sched.note, sched.next_event ? `Next on the calendar: ${sched.next_event.name}, from ${sched.next_event.start}.` : null].filter(Boolean).join(" ")}</Text>
      )}
      {!busy && <FixturesRail title="On court soon" note="next 7 days" rows={fixtures}
        renderCard={(f, i) => (
          <PressScale key={i} style={s.mqCard} onPress={() => loadPair(f)} accessibilityLabel={`${f.p1.name} against ${f.p2.name}`}>
            <Text style={[s.mqTag, TNUM, { color: C.muted, letterSpacing: 1.2 }]} numberOfLines={1}>{f.tour.toUpperCase()} · {fmtKickoff(f.kickoff)}</Text>
            <Text style={[s.optName, { fontSize: 14, marginTop: 8 }]} numberOfLines={1}>{f.p1.name}</Text>
            <Text style={[s.optName, { fontSize: 14, marginTop: 2 }]} numberOfLines={1}>{f.p2.name}</Text>
            <Text style={[s.mqNames, { fontSize: 12, color: C.dim }]} numberOfLines={1}>{[f.tournament, f.surface].filter(Boolean).join(" · ")}</Text>
          </PressScale>
        )} />}

      {p && !busy && (() => {
        const w = p.win_prob, g = p.games, fav = w.p1 >= w.p2 ? "p1" : "p2";
        const k1 = C.accent, k2 = C.lineStrong;
        const smax = Math.max(...p.sets.map((x) => x.prob));
        const line = (key, col) => (
          <View style={s.sbRow}>
            <View style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: C.panel2, alignItems: "center", justifyContent: "center" }}>
              <Text style={[NUM, TNUM, { color: C.dim, fontSize: 14 }]}>{p[key].rank ?? "–"}</Text></View>
            <View style={{ flex: 1, minWidth: 0 }}>
              <Text style={s.sbName} numberOfLines={2} adjustsFontSizeToFit>{p[key].name}</Text>
              <Text style={[s.sbSide, { letterSpacing: 0 }]} numberOfLines={1}>{p.surface} {p[key].elo_surface} · overall {p[key].elo}</Text>
            </View>
            <View style={{ alignItems: "flex-end" }}>
              <CountUp value={w[key] * 100} decimals={0} suffix="%" style={[s.sbPts, NUM, { color: fav === key ? col : C.dim }]} />
              <Text style={[s.sbFair, TNUM]}>fair {fmtOdds(w.fair_odds[key])}</Text>
            </View>
          </View>);
        return (
          <>
            <Card delay={0} style={s.heroCard}>
              <View style={s.sbTop}>
                <Text style={[s.sbTopTxt, { color: C.accentInk }]} numberOfLines={1}>MATCH WINNER</Text>
                <Text style={[s.sbTopTxt, { color: C.dim }]} numberOfLines={1}>{p.tour.toUpperCase()} · {p.surface.toUpperCase()} · BEST OF {p.best_of}</Text>
              </View>
              {line("p1", k1)}{line("p2", k1)}
              <View style={{ marginTop: 14 }}>
                <StackBar segs={[{ frac: w.p1, color: k1 }, { frac: w.p2, color: k2 }]} height={6} />
              </View>
              <View style={s.sbCells}>
                <SbCell value={`${g.expected_total}`} label="games expected" on />
                <SbCell value={pctTxt(p.first_set[fav])} label={`${lastWord(p[fav].name)} takes set one`} />
                <SbCell value={pctTxt(g.tiebreak_any)} label="at least one tiebreak" last />
              </View>
              <Text style={s.sbNote}>{lastWord(p[fav].name)} wins in straight sets {pctTxt(p.straight_sets[fav])} of the time.</Text>
              <Pressable style={({ pressed }) => [s.detailsBtn, pressed && { opacity: 0.8 }]} onPress={() => setShowMath(true)} accessibilityRole="button">
                <Feather name="divide" size={15} color={C.accent} />
                <Text style={s.detailsBtnTxt}>  How these numbers were made</Text>
              </Pressable>
              <ExplainModal visible={showMath} onClose={() => setShowMath(false)} p={p} title={`${p.p1.name} against ${p.p2.name}`} />
            </Card>
            <AnalysisCard p={p} names={{ p1: lastWord(p.p1.name), p2: lastWord(p.p2.name) }} />
            <Card delay={70}>
              <SectionTitle icon="grid" note={`${lastWord(p.p1.name)} first`}>Set score</SectionTitle>
              {p.sets.map((x) => <MarketRow key={x.score} label={x.score} prob={x.prob} color={x.winner === "p1" ? k1 : k2} max={smax} />)}
              <Text style={s.axisNote}>sets are not independent in real results: a player on form tends to stay on form, so straight sets are likelier than a coin-flip model says</Text>
            </Card>
            <Card delay={100}>
              <SectionTitle icon="list" note="over / under">Total games</SectionTitle>
              <SbLineHd l="OVER" r="UNDER" />
              {g.totals.map((x) => <SbLineRow key={x.line} line={`${x.line}`} left={x.over} right={x.under} lc={C.accent} rc={C.lineStrong} />)}
            </Card>
            <Card delay={130}>
              <SectionTitle icon="bar-chart-2" note={`${lastWord(p.p1.name)}'s line`}>Games handicap</SectionTitle>
              <SbLineHd l={lastWord(p.p1.name).toUpperCase()} r={lastWord(p.p2.name).toUpperCase()} />
              {g.handicaps.map((x) => <SbLineRow key={x.line} line={`${x.line > 0 ? "+" : ""}${x.line}`} left={x.p1_cover} right={x.p2_cover} lc={k1} rc={k2} />)}
            </Card>
            {(p.h2h || []).length > 0 && (
              <Card delay={160}>
                <SectionTitle icon="repeat" note="most recent first">Past meetings</SectionTitle>
                {p.h2h.map((m, i) => (
                  <View key={i} style={s.meetRow}>
                    <Text style={[s.meetDate, TNUM]}>{m.date.slice(0, 7)}</Text>
                    <Text style={s.meetMatch} numberOfLines={1}>{lastWord(p[m.winner].name)} · {m.tournament}</Text>
                    <Text style={[s.meetScore, TNUM, { width: 110, fontSize: 12 }]} numberOfLines={1}>{m.score}</Text>
                  </View>))}
              </Card>
            )}
            {["p1", "p2"].map((key) => (
              <Card key={key} delay={190}>
                <SectionTitle icon="clock">{p[key].name}, last matches</SectionTitle>
                {(p[key].form || []).map((f, i) => (
                  <View key={i} style={s.meetRow}>
                    <Text style={[s.meetDate, TNUM]}>{f.date.slice(5)}</Text>
                    <Text style={s.meetMatch} numberOfLines={1}>{f.won ? "beat" : "lost to"} {f.opp}</Text>
                    <Text style={[s.meetScore, TNUM, { width: 110, fontSize: 12 }]} numberOfLines={1}>{f.score}</Text>
                  </View>))}
              </Card>
            ))}
            <Caveats list={p.caveats} />
          </>
        );
      })()}
    </ScrollView>
  );
}

/* ================= Edge board and bet journal ================= */

const JOURNAL_KEY = "plus100.journal.v1";
const stakeOf = (b, bankroll, kelly) => {
  const pct = Math.min(2, (b.stake_pct || 0) * Number(kelly) / 0.25);
  return { pct, amount: Number(bankroll) > 0 ? Number(bankroll) * pct / 100 : null };
};

function EdgeRow({ b, bankroll, kelly, onLog }) {
  const [logged, setLogged] = useState(false);
  const st = stakeOf(b, bankroll, kelly);
  const vs = b.price_vs_fair_pct;
  return (
    <Card style={b.value ? s.cardGood : null}>
      <View style={[s.row, { gap: 12, alignItems: "flex-start" }]}>
        <View style={[s.gradeBox, !b.grade && { backgroundColor: C.panel2 }]}>
          <Text style={[NUM, { fontSize: b.grade ? 20 : 10, color: b.grade ? C.accentInk : C.muted, letterSpacing: b.grade ? 0 : 1 }]}>{b.grade || "WATCH"}</Text>
        </View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={s.betOutcome}>{b.outcome}</Text>
          {!!b.match && <Text style={[s.axisNote, { marginTop: 2 }]} numberOfLines={1}>{b.match}</Text>}
        </View>
        <View style={{ alignItems: "flex-end" }}>
          <Text style={[NUM, TNUM, { fontSize: 24, color: C.ink }]}>{fmtOdds(b.odds)}</Text>
          <Text style={[s.axisNote, { marginTop: 0 }]} numberOfLines={1}>{b.book}</Text>
        </View>
      </View>
      {vs != null && b.p_market > 0 && (
        <Text style={[s.betLine, TNUM, { color: vs >= 0 ? C.pos : C.neg }]}>{signed(vs)}% against the fair price {fmtOdds(1 / b.p_market)}</Text>
      )}
      {(b.reasons || []).map((r, i) => <Text key={i} style={s.axisNote}>· {r}</Text>)}
      {(b.flags || []).length > 0 && <Text style={[s.axisNote, { color: C.warn }]}>{b.flags.map((f) => String(f).replace(/_/g, " ")).join(" · ")}</Text>}
      {b.value && (
        <Text style={[s.betLine, TNUM]}>
          {st.amount != null ? `stake about $${st.amount.toFixed(0)} (${st.pct.toFixed(2)}% of bankroll)` : `stake ${st.pct.toFixed(2)}% of bankroll (set yours in Settings for amounts)`}
          {b.playable_to ? ` · still a bet down to ${fmtOdds(b.playable_to)}` : ""}
        </Text>
      )}
      <Pressable disabled={logged} style={[s.detailsBtn, { marginTop: 10 }, logged && { opacity: 0.5 }]}
        onPress={() => { onLog(b, st.amount || 0); setLogged(true); }}>
        <Feather name={logged ? "check" : "plus"} size={14} color={C.accent} />
        <Text style={s.detailsBtnTxt}>  {logged ? "In your journal" : "Add to journal"}</Text>
      </Pressable>
    </Card>
  );
}

// Everything under a scan: the tiles, the rows that clear the bar, the near misses, then what the scan cost.
function EdgeResults({ data, bankroll, kelly, onLog, emptyNote }) {
  const rows = data.selected?.bets || data.bets || [];
  const watch = data.selected ? [] : data.watch || [];
  if (data.error && rows.length === 0) {
    return (
      <Card>
        <SectionTitle icon="alert-circle">The odds feed isn't available</SectionTitle>
        <Text style={s.dimTxt}>{data.detail || data.error}</Text>
      </Card>
    );
  }
  return (
    <>
      <View style={s.tileRow}>
        <StatTile label="games priced" value={`${data.fixtures ?? 0}`} />
        <StatTile label="prices checked" value={`${data.all_evaluated ?? 0}`} />
        <StatTile label="clear the bar" value={`${(data.bets || []).length}`} color={C.accent} />
      </View>
      {rows.length === 0 && (
        <Card>
          <SectionTitle icon="info">Nothing to bet right now</SectionTitle>
          <Text style={s.dimTxt}>{data.note || (data.fixtures
            ? "No price beats the fair price by enough to bet. That is the normal state, and passing costs nothing."
            : emptyNote)}</Text>
        </Card>
      )}
      {rows.map((b, i) => <EdgeRow key={i} b={b} bankroll={bankroll} kelly={kelly} onLog={onLog} />)}
      {watch.length > 0 && <Text style={s.h3}>Close, but not a bet</Text>}
      {watch.map((b, i) => <EdgeRow key={`w${i}`} b={b} bankroll={bankroll} kelly={kelly} onLog={onLog} />)}
      <Text style={[s.axisNote, { marginTop: 10 }]}>
        {[data.n_books != null && `${data.n_books} books${data.n_sharp_books ? ", one of them sharp" : ""}`,
          data.cached ? `prices from ${Math.round((data.cache_age_s || 0) / 60)} minutes ago, shared by every user` : "fresh prices",
          data.remaining_credits != null && `odds credits left this month: ${data.remaining_credits}`,
          "an edge is a long-run advantage, never a sure thing"].filter(Boolean).join(" · ")}
      </Text>
      {!!data.method && <Text style={s.axisNote}>{data.method}</Text>}
    </>
  );
}

function Journal({ list, save }) {
  const settled = list.filter((x) => ["won", "lost", "push"].includes(x.status));
  const staked = settled.reduce((t, x) => t + x.stake, 0);
  const profit = settled.reduce((t, x) => t + (x.status === "won" ? x.stake * (x.odds - 1) : x.status === "lost" ? -x.stake : 0), 0);
  const clv = list.filter((x) => x.clv_pct != null);
  const patch = (id, p) => save(list.map((x) => (x.id === id ? { ...x, ...p } : x)));
  return (
    <>
      <View style={s.tileRow}>
        <StatTile label="bets logged" value={`${list.length}`} />
        <StatTile label="return on stakes" value={staked ? `${(profit / staked * 100).toFixed(1)}%` : "–"} color={profit > 0 ? C.pos : profit < 0 ? C.neg : undefined} />
        <StatTile label="average CLV" value={clv.length ? `${(clv.reduce((t, x) => t + x.clv_pct, 0) / clv.length).toFixed(1)}%` : "–"} />
      </View>
      <Text style={s.axisNote}>Closing line value is your price against the last price before the start. Bettors who beat the close win over time; results alone need thousands of bets to say anything. Stored on this phone only.</Text>
      {list.length === 0 && <Text style={[s.dimTxt, { marginTop: 16 }]}>Nothing logged yet. Use "Add to journal" on a price to track it here.</Text>}
      {list.map((x) => (
        <Card key={x.id}>
          <View style={s.rowBetween}>
            <Text style={[s.betOutcome, { flexShrink: 1 }]}>{x.selection}</Text>
            <Text style={[NUM, TNUM, { fontSize: 20, color: C.ink }]}>{fmtOdds(x.odds)}</Text>
          </View>
          <Text style={s.axisNote} numberOfLines={1}>{[x.event, x.book, x.stake ? `$${x.stake.toFixed(0)}` : null, new Date(x.ts * 1000).toLocaleDateString()].filter(Boolean).join(" · ")}</Text>
          <View style={[s.row, { marginTop: 10, gap: 10 }]}>
            <TextInput style={[s.input, { flex: 1, fontSize: 14, paddingVertical: 8 }]} keyboardType="decimal-pad" placeholder="closing price, decimal"
              placeholderTextColor={C.muted} defaultValue={x.closing_odds ? String(x.closing_odds) : ""} accessibilityLabel="Closing price, decimal"
              onEndEditing={(e) => { const c = Number(e.nativeEvent.text); patch(x.id, { closing_odds: c > 1 ? c : null, clv_pct: c > 1 ? (x.odds / c - 1) * 100 : null }); }} />
            <Text style={[NUM, TNUM, { fontSize: 18, width: 74, textAlign: "right", color: x.clv_pct > 0 ? C.pos : x.clv_pct < 0 ? C.neg : C.muted }]}>
              {x.clv_pct != null ? `${signed(Number(x.clv_pct.toFixed(1)))}%` : "CLV –"}</Text>
          </View>
          <Seg options={[["open", "Open"], ["won", "Won"], ["lost", "Lost"], ["push", "Push"]]} value={x.status}
            onPick={(v) => patch(x.id, { status: v, settled_ts: v === "open" ? null : Math.floor(Date.now() / 1000) })} />
          <Pressable style={[s.detailsBtn, { marginTop: 10 }]} onPress={() => save(list.filter((y) => y.id !== x.id))}>
            <Feather name="trash-2" size={14} color={C.dim} /><Text style={[s.detailsBtnTxt, { color: C.dim }]}>  Remove</Text>
          </Pressable>
        </Card>
      ))}
    </>
  );
}

function EdgeScreen({ api, home, away, bankroll, kelly, sport, league, cache, cacheSet }) {
  const soccer = league === "soccer";
  const [view, setView] = useState("board");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [journal, setJournal] = useState([]);
  useEffect(() => { AsyncStorage.getItem(JOURNAL_KEY).then((raw) => { if (raw) setJournal(JSON.parse(raw)); }).catch(() => {}); }, []);
  const saveJournal = (list) => { setJournal(list); AsyncStorage.setItem(JOURNAL_KEY, JSON.stringify(list)).catch(() => {}); };
  const log = (b, stake) => {
    const ts = Math.floor(Date.now() / 1000);
    saveJournal([{ id: `j_${ts}_${Math.random().toString(36).slice(2, 6)}`, ts, sport: b.sport || league, event: b.match || "", commence: b.commence || null,
      market: b.market, selection: b.outcome, line: b.line ?? null, odds: b.odds, book: b.book || "", stake: Math.round(stake * 100) / 100,
      fair_prob: b.p_market ?? null, model_prob: b.p_model ?? null, edge_pct: b.edge_pct ?? null, grade: b.grade || null,
      status: "open", closing_odds: null, clv_pct: null, settled_ts: null, note: "" }, ...journal]);
  };
  // a scan can spend odds credits, so the last result is kept until the next explicit scan
  const pair = soccer && home && away;
  const key = `edge:${league}:${pair ? `${home.id}:${away.id}` : "all"}`;
  const data = cache[key];
  const run = async () => {
    setBusy(true); setErr(""); cacheSet(key, undefined);
    try {
      cacheSet(key, await api(soccer ? "/api/soccer/edges" : `/api/${league}/edges`, pair ? { home: home.id, away: away.id } : undefined));
    } catch (e) { setErr(String(e.message)); }
    setBusy(false);
  };
  const name = { soccer: "soccer", nba: "NBA", nfl: "NFL", cfb: "college football", tennis: "tennis" }[league];
  return (
    <ScrollView contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
      <Text style={s.h2}>Edge board</Text>
      <Seg options={[["board", "Prices"], ["journal", `My bets${journal.length ? ` (${journal.length})` : ""}`]]} value={view} onPick={setView} />
      {view === "journal" ? <View style={{ marginTop: 14 }}><Journal list={journal} save={saveJournal} /></View> : (
        <>
          <Text style={[s.dimTxt, { marginTop: 12 }]}>
            Every posted price has the sportsbook's margin removed, then the fair price is a weighted median across books with the sharpest book carrying the most weight. A bet is listed only when the best price you can take beats that fair price by enough to matter. Most days most prices do not, and passing is the right move.
          </Text>
          <Pressable style={({ pressed }) => [s.btn, busy && s.btnOff, { marginTop: 14, alignItems: "center" }, pressed && { opacity: 0.8 }]} disabled={busy} onPress={run}>
            <Text style={s.btnTxt}>{busy ? "Checking prices…" : pair ? `Price ${home.name} v ${away.name}` : `Scan ${name} prices`}</Text>
          </Pressable>
          {!!err && <Text style={s.errTxt}>{err}</Text>}
          {busy && <BallLoader label="Shopping the sportsbooks for prices…" />}
          {data && !busy && (
            <>
              {data.selected && <Text style={s.h3}>{data.selected.match}</Text>}
              <EdgeResults data={data} bankroll={bankroll} kelly={kelly} onLog={log}
                emptyNote={pair ? "No sportsbook lists this one yet. Prices usually appear a day or two before the start."
                  : `No sportsbook is listing ${name} in this window yet. Lines usually appear a day or two before the start.`} />
            </>
          )}
        </>
      )}
    </ScrollView>
  );
}

/* ================= parlays ================= */
function ParlaysScreen({ api, home, away, neutral, cache, cacheSet }) {
  const key = home && away ? `parlay:${home.id}:${away.id}:${neutral}` : null;
  const data = useCached(cache, cacheSet, key,
    () => api("/api/parlay/suggest", { home: home.id, away: away.id, neutral }));
  const parlays = data?.parlays || [];

  return (
    <ScrollView contentContainerStyle={s.scroll}>
      <Text style={s.h2}>Parlay builds</Text>
      {!home || !away ? (
        <Text style={s.dimTxt}>Pick a match on the Predict tab first.</Text>
      ) : data?.error ? (
        <Text style={s.errTxt}>{data.error}</Text>
      ) : !data ? (
        <BallLoader label="Simulating this match…" />
      ) : (
        <>
          <Text style={s.dimTxt}>
            True hit chance from {data.n_sims != null ? `${Number(data.n_sims).toLocaleString()} simulated matches` : "simulated matches"}.
            Build the combo in your sportsbook and bet ONLY if their payout beats the "take if" number.
            Apply any 4+ leg boost first.
          </Text>
          {parlays.length === 0 && (
            <Card>
              <Text style={s.dimTxt}>
                No parlay clears the bar for this match: every template combo lands under
                {data.min_prob != null ? ` a ${(data.min_prob * 100).toFixed(1)}%` : " the minimum"} real chance,
                which is lottery territory. Skipping is the play.
              </Text>
            </Card>
          )}
          {parlays.map((pl) => (
            <Card key={pl.name}>
              <Text style={s.suggName}>{pl.name}
                {pl.n_legs >= 4 ? "  ·  Boost eligible" : ""}</Text>
              <Text style={s.betOutcome}>{pl.labels.join("  +  ")}</Text>
              <View style={{ marginTop: 10 }}><HBar frac={pl.joint_prob} color={C.accent} /></View>
              <View style={s.tileRow}>
                <StatTile label="hits" value={`${(pl.joint_prob * 100).toFixed(1)}%`} color={C.accent} />
                <StatTile label="fair odds" value={fmtOdds(pl.fair_odds)} />
                <StatTile label="take if ≥" value={fmtOdds(pl.min_quote)} color={C.warn} />
              </View>
              {pl.correlation_boost > 1.15 && (
                <Text style={[s.axisNote, { color: C.market }]}>
                  legs reinforce each other ×{pl.correlation_boost} vs independent, and books often underpay these
                </Text>
              )}
            </Card>
          ))}
        </>
      )}
    </ScrollView>
  );
}

/* ================= fantasy: editable best XI ================= */

const XI_ROW = { GK: 0.90, DEF: 0.70, MID: 0.47, FWD: 0.22 };

/* ================= the persistent model team ================= */

function ModelTeam({ api, cache, cacheSet }) {
  const [w, setW] = useState(0);
  const t = useCached(cache, cacheSet, "fplSquad", () => api("/api/fpl/squad"));
  if (t?.error) return <Text style={s.dimTxt}>{t.detail || t.error}</Text>;
  if (!t) return <BallLoader label="Fetching the team and its live score…" />;
  const byId = Object.fromEntries(t.squad.map((p) => [p.id, p]));
  const xi = t.xi.map((id) => byId[id]).filter(Boolean);
  const bench = t.squad.filter((p) => !t.xi.includes(p.id));
  const capName = byId[t.captain] ? byId[t.captain].name : "";
  const rows = { GK: [], DEF: [], MID: [], FWD: [] };
  xi.forEach((p) => rows[p.pos].push(p));
  const h = Math.round(w * 1.15);
  const move = t.this_week.length
    ? t.this_week.map((x) => `${x.out} out, ${x.in} in (+${x.gain})`).join("; ")
    : "held, nothing cleared the bar, so the free transfer banks";
  return (
    <View>
      <View style={s.tileRow}>
        <StatTile label="actual points" value={t.season_points} color={C.pos} />
        <StatTile label="live this round" value={t.live_gw_points} color={C.accent} />
        <StatTile label="projected next" value={t.projected_points} />
      </View>
      <View style={[s.rowBetween, { marginTop: 10 }]}>
        <Text style={[s.smallLabel, TNUM]}>£{t.bank.toFixed(1)}m banked · {t.banked_transfers} free transfer{t.banked_transfers === 1 ? "" : "s"}</Text>
        <Text style={[s.smallLabel, { color: C.accent, fontWeight: "700" }]}>C: {capName}</Text>
      </View>
      <Text style={[s.dimTxt, { marginTop: 8 }]}>This week: {move}.</Text>
      <View style={{ marginTop: 12 }} onLayout={(e) => setW(e.nativeEvent.layout.width)}>
        {w > 0 && (
          <View style={{ width: w, height: h, borderRadius: 16, overflow: "hidden" }}>
            <PitchSvg id="turfmodel" w={w} h={h} />
            {Object.entries(rows).flatMap(([pos, list]) =>
              list.map((p, i) => (
                <PlayerDot key={p.id}
                  x={((i + 1) / (list.length + 1)) * w} y={XI_ROW[pos] * h}
                  p={{ ...p, img: p.photo }}
                  badge={{ text: p.xpts.toFixed(1), color: rateColor(p.xpts, 5, 3) }}
                  color={p.id === t.captain ? "#FFD24A" : "#FFFFFF"}
                  delay={REDUCE_MOTION ? 0 : 100 + i * 40} />
              )))}
          </View>
        )}
      </View>
      <View style={s.benchRow}>
        <Text style={[s.xiScoreLbl, { marginRight: 10 }]}>bench</Text>
        {bench.map((p) => (
          <View key={p.id} style={{ alignItems: "center", width: 56 }}>
            {p.photo ? <Image source={{ uri: p.photo }} style={s.benchImg} />
              : <View style={[s.benchImg, { backgroundColor: C.panel2 }]} />}
            <Text style={s.benchName} numberOfLines={1}>{p.name}</Text>
            <Text style={[s.benchName, TNUM, { color: C.muted }]}>£{p.price.toFixed(1)}m</Text>
          </View>
        ))}
      </View>
      {t.scores.length > 0 && (
        <Text style={[s.axisNote, { marginTop: 8 }]}>
          Finished rounds: {t.scores.map((x) => `GW${x.gw}: ${x.points}`).join(" · ")}
        </Text>
      )}
      <Text style={s.axisNote}>{t.note}{t.durable === false ? " Warning: durable storage is not connected on this server, so this team's history resets on restart." : ""}</Text>
    </View>
  );
}

/* ================= fantasy premier league ================= */
function PlayerRow({ p, rank, expanded, onToggle }) {
return (
  <Pressable onPress={() => onToggle(p.id)}>
    <View style={s.fplRow}>
      <Text style={[s.fplRank, TNUM]}>{rank}</Text>
      {p.photo ? <Image source={{ uri: p.photo }} style={s.fplFace} />
        : <View style={[s.fplFace, { backgroundColor: C.panel2 }]} />}
      <View style={{ flex: 1 }}>
        <Text style={s.fplName} numberOfLines={1}>
          {p.name}{p.status === "d" ? "  (doubtful)" : ""}
        </Text>
        <Text style={[s.optSub, TNUM]}>
          {p.team} {p.home ? "vs" : "at"} {p.opp} · £{p.price.toFixed(1)}m · owned {p.owned_pct}%
        </Text>
      </View>
      <View style={{ alignItems: "flex-end" }}>
        <View style={[s.ptsPill, { backgroundColor: rateColor(p.xpts, 5, 3) }]}>
          <Text style={[s.ptsPillTxt, TNUM]}>{p.xpts.toFixed(1)}</Text>
        </View>
        <Text style={s.tileLabel}>xPts</Text>
      </View>
    </View>
    {expanded === p.id && (
      <View style={s.fplBreak}>
        {Object.entries(p.breakdown || {}).map(([k, v]) => (
          <View key={k} style={s.rowBetween}>
            <Text style={s.smallLabel}>{k.replace("_", " ")}</Text>
            <Text style={[s.smallLabel, TNUM, { color: v >= 0 ? C.dim : C.neg }]}>
              {v >= 0 ? "+" : ""}{v}
            </Text>
          </View>
        ))}
        {!!p.news && <Text style={[s.axisNote, { color: C.warn }]}>{p.news}</Text>}
      </View>
    )}
  </Pressable>
);
}

function FPLScreen({ api, fplId, cache, cacheSet }) {
  const [pos, setPos] = useState("MID");
  const [expanded, setExpanded] = useState(null);
  const toggleRow = (id) => { springy(); setExpanded((cur) => (cur === id ? null : id)); };
  const gw = useCached(cache, cacheSet, "fplGw", () => api("/api/fpl/gw"));
  const team = useCached(cache, cacheSet,
    fplId && gw && !gw.error ? `fplEntry:${fplId}:${gw.gameweek}` : null,
    () => api(`/api/fpl/entry/${fplId}`));
  const teamErr = team?.error ? (team.detail || team.error) : "";

  if (gw?.error) return <ScrollView contentContainerStyle={s.scroll}><Text style={s.errTxt}>{gw.detail || gw.error}</Text></ScrollView>;
  if (!gw) return <ScrollView contentContainerStyle={s.scroll}><BallLoader label="Loading this gameweek…" /></ScrollView>;

  const days = Math.max(0, Math.ceil((new Date(gw.deadline) - Date.now()) / 86400000));
  const captains = gw.players.slice(0, 5);
  const diffs = gw.players.filter((p) => p.owned_pct < 10).slice(0, 6);
  const byPos = gw.players.filter((p) => p.pos === pos).slice(0, 8);

  return (
    <ScrollView contentContainerStyle={s.scroll}>
      <Text style={s.h2}>Fantasy · {gw.name}</Text>
      <Text style={s.dimTxt}>
        Expected points for every player, adjusted for who they actually face this week
        using the match model. Tap a player to see where the points come from.
      </Text>
      <View style={s.tileRow}>
        <StatTile label="deadline" value={`${days}d`} sub={new Date(gw.deadline).toLocaleDateString()} />
        <StatTile label="fixtures" value={gw.fixtures.length} />
        <StatTile label="players ranked" value={gw.players.length} />
      </View>

      <Card>
        <SectionTitle icon="clipboard">The Plus100 team</SectionTitle>
        <Text style={s.dimTxt}>
          One persistent squad that plays by the real rules: it changes only through
          earned free transfers, never takes a points hit, and its actual score is
          tracked every round.
        </Text>
        <TiltIn><ModelTeam api={api} cache={cache} cacheSet={cacheSet} /></TiltIn>
      </Card>

      <Card>
        <SectionTitle icon="star">Captain picks <Text style={s.secNote}>doubled points</Text></SectionTitle>
        {captains.map((p, i) => <PlayerRow expanded={expanded} onToggle={toggleRow} key={p.id} p={p} rank={i + 1} />)}
      </Card>

      <Card>
        <SectionTitle icon="users">Best by position</SectionTitle>
        <View style={s.segRow}>
          {["GK", "DEF", "MID", "FWD"].map((k) => (
            <Pressable key={k} onPress={() => setPos(k)} style={[s.segBtn, pos === k && s.segBtnOn]}
              accessibilityRole="button" accessibilityState={{ selected: pos === k }}>
              <Text style={[s.segTxt, pos === k && { color: C.onAccent, fontWeight: "700" }]}>{k}</Text>
            </Pressable>
          ))}
        </View>
        {byPos.map((p, i) => <PlayerRow expanded={expanded} onToggle={toggleRow} key={p.id} p={p} rank={i + 1} />)}
      </Card>

      <Card>
        <SectionTitle icon="eye-off" note="under 10% owned">Differentials</SectionTitle>
        <Text style={s.dimTxt}>Strong projected scores that most managers don't have. When they pay off, you climb.</Text>
        {diffs.map((p, i) => <PlayerRow expanded={expanded} onToggle={toggleRow} key={p.id} p={p} rank={i + 1} />)}
      </Card>

      <Card>
        <SectionTitle icon="user-check">My team</SectionTitle>
        {!fplId ? (
          <Text style={s.dimTxt}>
            Add your FPL team ID in Settings and this section grades your actual squad:
            projected points, best captain, weakest starter, and upgrade ideas.
          </Text>
        ) : teamErr ? (
          <Text style={s.dimTxt}>{teamErr}</Text>
        ) : !team ? (
          <BallLoader label="Grading your squad…" />
        ) : (
          <>
            <View style={s.tileRow}>
              <StatTile label={team.entry_name} value={team.projected_points} sub="projected pts" color={C.accent} />
              <StatTile label="best captain" value={team.best_captain ?? "–"} />
              <StatTile label="weakest starter" value={team.weakest_starter ?? "–"} color={C.warn} />
            </View>
            {team.transfer_advice && (
              <View style={[s.ctxNote, { marginTop: 12 }]}>
                <Feather name={team.transfer_advice.action === "transfer" ? "repeat" : "pause-circle"}
                  size={14} color={team.transfer_advice.action === "transfer" ? C.accent : C.muted} />
                <Text style={s.ctxNoteTxt}>
                  {"  "}
                  {team.transfer_advice.action === "transfer" && (
                    <Text style={{ fontWeight: "800", color: C.ink }}>
                      {team.transfer_advice.out} → {team.transfer_advice.in}.{" "}
                    </Text>
                  )}
                  {team.transfer_advice.reason}
                  {team.advice_note ? ` ${team.advice_note}` : ""}
                </Text>
              </View>
            )}
            {team.squad.slice(0, 15).map((p, i) => <PlayerRow expanded={expanded} onToggle={toggleRow} key={p.id} p={p} rank={i + 1} />)}
            {team.upgrade_ideas?.length > 0 && (
              <>
                <SectionTitle icon="trending-up">Upgrade ideas</SectionTitle>
                {team.upgrade_ideas.map((p, i) => <PlayerRow expanded={expanded} onToggle={toggleRow} key={p.id} p={p} rank={i + 1} />)}
              </>
            )}
          </>
        )}
      </Card>

      <Text style={[s.axisNote, { marginTop: 12 }]}>{gw.note}</Text>
    </ScrollView>
  );
}

/* ================= settings ================= */

function Seg({ options, value, onPick }) {
  return (
    <View style={s.segRow}>
      {options.map(([k, label]) => (
        <Pressable key={k} onPress={() => onPick(k)} style={[s.segBtn, value === k && s.segBtnOn]}
          accessibilityRole="button" accessibilityState={{ selected: value === k }}>
          <Text style={[s.segTxt, value === k && { color: C.onAccent, fontWeight: "700" }]}>{label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

function InfoRow({ label, value }) {
  return (
    <View style={s.infoRow}>
      <Text style={s.smallLabel}>{label}</Text>
      <Text style={[s.probLabel, TNUM, { textAlign: "right", flexShrink: 1 }]}>{value}</Text>
    </View>
  );
}

function SettingsScreen({ api, server, srv, oddsFormat, bankroll, kelly, fplId, saveSettings, resetSettings, meta, appearance, league, cache, cacheSet }) {
  const [showAbout, setShowAbout] = useState(false);
  const [fplDraft, setFplDraft] = useState(fplId);
  const [serverDraft, setServerDraft] = useState(server);
  const [bankrollDraft, setBankrollDraft] = useState(bankroll);
  const status = srv === "ok" ? "connected" : srv === "down" ? "not responding" : "connecting";

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
    <ScrollView contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
      <Text style={s.h2}>Settings</Text>

      <Card>
        <SectionTitle icon="hash">Odds format</SectionTitle>
        <Text style={s.dimTxt}>How prices are written throughout the app.</Text>
        <Seg options={[["decimal", "Decimal (2.50)"], ["american", "American (+150)"]]}
          value={oddsFormat} onPick={(v) => saveSettings({ oddsFormat: v })} />
      </Card>

      <Card>
        <SectionTitle icon="sun">Appearance</SectionTitle>
        <Text style={s.dimTxt}>Every sport has a day and a night palette. Auto follows your phone.</Text>
        <Seg options={[["auto", "Auto"], ["light", "Light"], ["dark", "Dark"]]}
          value={appearance} onPick={(v) => saveSettings({ appearance: v })} />
      </Card>

      <Card>
        <SectionTitle icon="credit-card">Bankroll</SectionTitle>
        <Text style={s.dimTxt}>
          The total amount you have set aside for betting. Stake suggestions then show real
          dollar amounts instead of percentages. Stored only on this phone.
        </Text>
        <View style={[s.row, { marginTop: 12, gap: 10 }]}>
          <TextInput style={[s.input, { flex: 1 }]} value={bankrollDraft}
            onChangeText={setBankrollDraft} placeholder="e.g. 500" keyboardType="numeric"
            placeholderTextColor={C.muted} accessibilityLabel="Bankroll" />
          <Pressable style={s.btn} onPress={() => saveSettings({ bankroll: bankrollDraft.trim() })}>
            <Text style={s.btnTxt}>Save</Text>
          </Pressable>
        </View>
      </Card>

      <Card>
        <SectionTitle icon="percent">Stake size</SectionTitle>
        <Text style={s.dimTxt}>
          Stakes on the Edge board are a share of the Kelly stake on the fair price, never more than 2% of bankroll on one bet.
          A quarter keeps most of the growth with far smaller swings, and survives an edge that is overstated.
        </Text>
        <Seg options={[["0.125", "Eighth"], ["0.25", "Quarter"], ["0.5", "Half"]]} value={kelly} onPick={(v) => saveSettings({ kelly: v })} />
      </Card>

      <Card>
        <SectionTitle icon="server">Prediction server</SectionTitle>
        <Text style={s.dimTxt}>
          Where the numbers come from. Your Mac's address on home Wi-Fi, or your cloud
          server's address to use the app anywhere.
        </Text>
        <View style={[s.row, { marginTop: 12, gap: 10 }]}>
          <TextInput style={[s.input, { flex: 1, fontSize: 14 }]} value={serverDraft}
            onChangeText={setServerDraft} autoCapitalize="none" autoCorrect={false}
            placeholder="http://192.168.1.20:8710" placeholderTextColor={C.muted}
            accessibilityLabel="Server address" />
          <Pressable style={s.btn} onPress={() => saveSettings({ server: serverDraft.trim() })}>
            <Text style={s.btnTxt}>Save</Text>
          </Pressable>
        </View>
        <Text style={[s.axisNote, { marginTop: 8 }]}>current: {server}  ·  {status}</Text>
      </Card>

      <Card>
        <SectionTitle icon="database">Data &amp; model</SectionTitle>
        <InfoRow label="soccer results through" value={meta ? meta.data_to : "–"} />
        <InfoRow label="soccer matches stored" value={meta ? meta.matches.toLocaleString() : "–"} />
        <InfoRow label="data refresh" value={meta?.refresh?.auto ? `automatic, ${meta.refresh.auto}` : "automatic"} />
      </Card>

      <Card>
        <SectionTitle icon="heart">Play it safe</SectionTitle>
        <Text style={s.dimTxt}>
          Only bet money you can afford to lose, and take breaks. If it stops being fun,
          call 1-800-GAMBLER. Free, confidential, always open. The About page has the full
          honesty page: what this app can and cannot know.
        </Text>
      </Card>

      <Card>
        <SectionTitle icon="award">Fantasy team ID</SectionTitle>
        <Text style={s.dimTxt}>
          Your FPL team's number. Find it on fantasy.premierleague.com: open the Points page
          and copy the number from the address bar (…/entry/1234567/…). The Fantasy tab then
          grades your actual squad every week.
        </Text>
        <View style={[s.row, { marginTop: 12, gap: 10 }]}>
          <TextInput style={[s.input, { flex: 1 }]} value={fplDraft}
            onChangeText={setFplDraft} placeholder="e.g. 1234567" keyboardType="numeric"
            placeholderTextColor={C.muted} accessibilityLabel="Fantasy team ID" />
          <Pressable style={s.btn} onPress={() => saveSettings({ fplId: fplDraft.replace(/\D/g, "") })}>
            <Text style={s.btnTxt}>Save</Text>
          </Pressable>
        </View>
      </Card>

      <Card>
        <SectionTitle icon="shield">About &amp; honesty page</SectionTitle>
        <Text style={s.dimTxt}>
          What this app is, the current sport's report card, its limits, and the no-liability terms.
        </Text>
        <Pressable style={[s.detailsBtn, { marginTop: 12 }]} onPress={() => setShowAbout(true)}>
          <Feather name="external-link" size={14} color={C.accent} />
          <Text style={s.detailsBtnTxt}>  Open</Text>
        </Pressable>
        <Modal visible={showAbout} animationType="slide" onRequestClose={() => setShowAbout(false)}>
          <AboutModalBody onClose={() => setShowAbout(false)} api={api} meta={meta} league={league} cache={cache} cacheSet={cacheSet} />
        </Modal>
      </Card>

      <Pressable style={[s.detailsBtn, { alignSelf: "center", marginTop: 24 }]}
        onPress={() => {
          resetSettings();
          setServerDraft(DEFAULT_SERVER); setBankrollDraft(""); setFplDraft("");
        }}>
        <Feather name="rotate-ccw" size={14} color={C.dim} />
        <Text style={[s.detailsBtnTxt, { color: C.dim }]}>  Reset all settings</Text>
      </Pressable>
    </ScrollView>
    </KeyboardAvoidingView>
  );
}

function AboutModalBody({ onClose, ...about }) {
  const insets = useSafeAreaInsets();
  return (
    <View style={[s.root, { paddingTop: Math.max(insets.top, 24) + 6, paddingBottom: insets.bottom }]}>
      <View style={s.rowBetween}>
        <Text style={[s.h2, { padding: 20, marginBottom: 0 }]}>About Plus100</Text>
        <Pressable onPress={onClose} style={{ padding: 20 }} accessibilityLabel="Close">
          <Feather name="x" size={22} color={C.ink} />
        </Pressable>
      </View>
      <AboutScreen {...about} />
    </View>
  );
}

/* ================= about ================= */

function AboutSection({ title, children }) {
  return (
    <View>
      <Text style={s.h3}>{title}</Text>
      <Text style={s.aboutTxt}>{children}</Text>
    </View>
  );
}

function AboutScreen({ api, meta, league, cache, cacheSet }) {
  const report = useCached(cache, cacheSet, `report:${league}`, () => api(league === "soccer" ? "/api/soccer/report" : `/api/${league}/report`));
  const fe = meta?.fantasy_eval;
  return (
    <ScrollView contentContainerStyle={s.scroll}>
      <Text style={s.h2}>What Plus100 is, and how it has done</Text>
      <Text style={s.aboutTxt}>
        Plus100 is a statistics tool. It estimates the chance of soccer, basketball, football and tennis outcomes from
        historical results and compares them with sportsbook prices. It is not a sportsbook, does not accept bets, and
        has no connection to any gambling operator.
      </Text>
      <AboutSection title="Where an edge really comes from">
        In every sport we measured, the closing price was a better forecast than our model, and betting the model against
        it lost money. So the model here is a second opinion, and it prices games and markets that have no line yet. A bet
        is only ever flagged when a sportsbook's price is better than the fair price worked out from all the books
        together. That, shopping for the best price, and passing most of the time is how consistent bettors operate.
      </AboutSection>
      <AboutSection title="Chances are not certainty">
        A 60% chance fails 4 times out of 10. Even the strongest flagged bet loses regularly; an edge only shows across
        many bets. There is no 100% win rate, here or anywhere.
      </AboutSection>
      <Text style={s.h3}>Report card</Text>
      {!report ? <BallLoader label="Grading the model…" />
        : report.error || !report.headline ? <Text style={s.aboutTxt}>The report card could not be loaded right now.</Text>
        : (
          <>
            <Text style={s.axisNote}>{report.window} · {Number(report.n).toLocaleString()} games</Text>
            <View style={[s.tileRow, { flexWrap: "wrap" }]}>
              {report.headline.slice(0, 4).map((t) => <StatTile key={t.label} label={t.label.toLowerCase()} value={t.value} />)}
            </View>
            <View style={s.infoRow}><Text style={s.lineHd}>WHEN WE SAID</Text><Text style={s.lineHd}>GAMES · WE SAID · IT HAPPENED</Text></View>
            {report.calibration.map((b) => (
              <InfoRow key={b.bucket} label={b.bucket} value={`${Number(b.n).toLocaleString()} · ${(b.predicted * 100).toFixed(1)}% · ${(b.actual * 100).toFixed(1)}%`} />
            ))}
            <Text style={s.axisNote}>a calibrated model's last two numbers match in every row</Text>
            {(report.vs_market?.rows || []).map((r) => <InfoRow key={r.label} label={r.label} value={r.value} />)}
            {!!report.vs_market?.note && <Text style={s.aboutTxt}>{report.vs_market.note}</Text>}
            <Text style={s.axisNote}>{report.method}</Text>
            {(report.notes || []).map((n, i) => <Text key={i} style={s.axisNote}>{n}</Text>)}
          </>
        )}
      {league === "soccer" && !!fe && (
        <AboutSection title="How good the fantasy projections are">
          {fe.measured !== false && fe.pairs ? "" : "Not yet measured against real results on this server, so treat the projections as estimates. "}{fe.note || ""}
        </AboutSection>
      )}
      <AboutSection title="No liability">
        You alone decide whether, where, and how much to bet. Plus100 and its author accept no
        responsibility for any losses. Nothing here is financial advice. Use only where legal
        and only at legal age.
      </AboutSection>
      <AboutSection title="Bet responsibly">
        Never stake money you cannot afford to lose. Suggested stakes are deliberately small fractions of a bankroll: treat them as caps, not targets.
        If gambling stops being fun, call 1-800-GAMBLER. Free, confidential, and open 24/7.
      </AboutSection>
    </ScrollView>
  );
}

/* ================= styles ================= */
const makeStyles = (C) => { const nba = C.board; const rad = (n) => Math.round(n * C.rScale); return StyleSheet.create({
  root: { flex: 1, backgroundColor: C.bg },
  header: { flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingHorizontal: 20, paddingTop: 8, paddingBottom: 10, gap: 12 },
  sportSw: { flexDirection: "row", backgroundColor: C.panel2, borderRadius: 11, padding: 3, marginHorizontal: 16, marginBottom: 8 },
  sportBtn: { flex: 1, alignItems: "center", paddingHorizontal: 4, paddingVertical: 6, borderRadius: 8, minHeight: 36, justifyContent: "center" },
  sportBtnOn: { backgroundColor: C.panel, shadowColor: "#000", shadowOpacity: 0.08, shadowRadius: 4, elevation: 1 },
  sportTxt: { fontSize: 12.5, fontWeight: "600", color: C.dim },
  sportTxtOn: { color: nba ? C.accentInk : C.accent, fontWeight: "800" },
  wordmark: { color: C.ink, fontSize: 22, fontWeight: "800", letterSpacing: -0.4 },
  srvBanner: { flexDirection: "row", alignItems: "center", gap: 10, marginHorizontal: 20,
    marginBottom: 8, paddingHorizontal: 14, paddingVertical: 10, borderRadius: 12,
    backgroundColor: C.panel, borderWidth: 1, borderColor: C.line },
  srvBannerTxt: { color: C.dim, fontSize: 13, lineHeight: 18, flex: 1 },
  nav: { flexDirection: "row", borderTopWidth: 1, borderTopColor: C.line,
    backgroundColor: nba ? C.panel : C.bg, paddingHorizontal: 8, paddingTop: 6 },
  navBtn: { flex: 1, alignItems: "center", paddingVertical: 9, gap: 3, minHeight: 52,
    borderRadius: 13, marginHorizontal: 2 },
  navBtnOn: { backgroundColor: C.accentSoft },
  navTxt: { color: C.muted, fontSize: 11, fontWeight: "600", letterSpacing: 0.2 },
  scroll: { padding: 20, paddingBottom: 56 },

  h2: nba ? { ...NUM, color: C.ink, fontSize: 30, letterSpacing: 0.4, textTransform: "uppercase", marginBottom: 10 }
    : { color: C.ink, fontSize: 24, fontWeight: "800", letterSpacing: -0.5, marginBottom: 10 },
  h3: nba ? { color: C.dim, fontSize: 12, fontWeight: "700", letterSpacing: 1.6, textTransform: "uppercase" }
    : { color: C.ink, fontSize: 15, fontWeight: "700", letterSpacing: 0.1 },
  secTitleRow: { flexDirection: "row", alignItems: "center", marginTop: 6, marginBottom: 13 },
  secNote: { color: C.muted, fontSize: 12, marginLeft: "auto" },
  dimTxt: { color: C.dim, fontSize: 14.5, lineHeight: 22 },
  smallLabel: { color: C.dim, fontSize: 13 },
  errTxt: { color: C.neg, fontSize: 14, marginTop: 12, lineHeight: 21 },

  card: { backgroundColor: C.panel, borderWidth: 1, borderColor: C.line, borderRadius: rad(18),
    padding: nba ? 16 : 20, marginTop: 16 },
  cardGood: { borderColor: C.pos, backgroundColor: C.accentSoft },
  tileRow: { flexDirection: "row", gap: 10, marginTop: 18 },
  tile: { flex: 1, backgroundColor: C.panel2, borderRadius: rad(14), paddingVertical: 14,
    paddingHorizontal: 8, alignItems: "center" },
  tileVal: { color: C.ink, fontSize: 19, fontWeight: "700" },
  tileLabel: { color: C.muted, fontSize: 11, marginTop: 4, textAlign: "center" },
  tileSub: { color: C.dim, fontSize: 12 },

  slotRow: { flexDirection: "row", alignItems: "stretch", gap: 10 },
  slotCard: { flex: 1, backgroundColor: C.panel, borderWidth: 1.5, borderColor: C.line,
    borderRadius: rad(20), paddingVertical: 20, paddingHorizontal: 10, alignItems: "center",
    justifyContent: "center", minHeight: 136 },
  slotCardOn: { borderColor: C.accent, backgroundColor: C.accentSoft },
  slotBadge: { width: 54, height: 54, borderRadius: 27 },
  slotBadgePh: { width: 54, height: 54, borderRadius: 27, backgroundColor: C.panel2,
    alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: C.line },
  slotName: { color: C.ink, fontSize: 15, fontWeight: "700", marginTop: 10,
    textAlign: "center" },
  slotSub: { color: C.muted, fontSize: 12, marginTop: 3 },
  vsWrap: { alignItems: "center", justifyContent: "center", width: 52 },
  vsTxt: nba ? { ...NUM, color: C.muted, fontSize: 17, letterSpacing: 1.5 }
    : { color: C.dim, fontSize: 17, fontWeight: "900", fontStyle: "italic", letterSpacing: 1 },
  cta: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 9,
    borderRadius: rad(16), minHeight: 54, marginTop: 14, overflow: nba ? "visible" : "hidden" },
  ctaTxt: { color: C.onAccent, fontSize: 16.5, fontWeight: "800", letterSpacing: 0.2 },

  heroCard: { borderColor: C.heroLine, overflow: "hidden", backgroundColor: C.heroBg },
  /* negative insets cancel the card's 20px padding: RN positions absolute children
     inside the padding box on native, so 0-insets leave an uncovered frame there */
  heroPhoto: { position: "absolute", left: -20, right: -20, top: -20, bottom: -20,
    resizeMode: "cover" },
  heroShade: { position: "absolute", left: -20, right: -20, top: -20, bottom: -20,
    backgroundColor: "rgba(7,18,10,0.72)" },
  heroRow: { flexDirection: "row", alignItems: "flex-start", gap: 6 },
  heroCol: { flex: 1, alignItems: "center" },
  heroBadge: { width: 52, height: 52, borderRadius: 26, marginBottom: 8 },
  heroBadgePh: { backgroundColor: "rgba(255,255,255,0.16)", alignItems: "center",
    justifyContent: "center" },
  heroName: { color: HERO.txt, fontSize: 13.5, fontWeight: "700", textAlign: "center" },
  heroPct: { fontSize: 27, fontWeight: "900", marginTop: 3 },
  heroDrawLbl: { color: HERO.dim, fontSize: 10.5, letterSpacing: 2, marginTop: 20 },
  heroDraw: { color: HERO.draw, fontSize: 21, fontWeight: "800", marginTop: 6 },
  heroFair: { color: HERO.dim, fontSize: 12, marginTop: 3 },
  heroTile: { flex: 1, backgroundColor: "rgba(255,255,255,0.13)", borderRadius: 14,
    paddingVertical: 12, paddingHorizontal: 6, alignItems: "center" },
  heroTileVal: { fontSize: 17, fontWeight: "800" },
  heroTileLbl: { color: HERO.dim, fontSize: 10.5, marginTop: 4, textAlign: "center" },
  heroDetailsBtn: { flexDirection: "row", alignItems: "center", marginTop: 14,
    borderWidth: 1, borderColor: "rgba(255,255,255,0.35)", borderRadius: 12,
    paddingHorizontal: 16, paddingVertical: 12, alignSelf: "flex-start", minHeight: 46 },
  heroDetailsTxt: { color: HERO.txt, fontSize: 13.5, fontWeight: "700" },

  banner: { flexDirection: "row", alignItems: "center", borderRadius: 20, padding: 18,
    marginBottom: 18, overflow: "hidden", minHeight: 116 },
  bannerKicker: { color: C.heroDim, fontSize: 12, fontWeight: "800", letterSpacing: 2.2 },
  bannerTitle: { color: "#FFFFFF", fontSize: 20, fontWeight: "900", letterSpacing: -0.4,
    marginTop: 5, lineHeight: 25 },
  bannerSub: { color: C.heroDim, fontSize: 12.5, marginTop: 7 },

  mqCard: { backgroundColor: C.panel, borderWidth: 1, borderColor: C.line, borderRadius: rad(16),
    paddingHorizontal: 14, paddingVertical: 12, width: nba ? 196 : 168 },
  mqTag: { color: C.accent, fontSize: 12, fontWeight: "800", letterSpacing: 0.3 },
  mqNames: { color: C.dim, fontSize: 12, marginTop: 8 },


  dotWrap: { width: 44, height: 44, borderRadius: 22, borderWidth: 2,
    backgroundColor: "rgba(7,10,20,0.55)", alignItems: "center", justifyContent: "center",
    overflow: "hidden" },
  dotImg: { width: 40, height: 40, borderRadius: 20 },
  dotInitials: { color: C.ink, fontSize: 14, fontWeight: "800" },
  dotName: { color: "#FFFFFF", fontSize: 9.5, fontWeight: "700", marginTop: 3,
    textShadowColor: "rgba(0,0,0,0.85)", textShadowRadius: 3, textShadowOffset: { width: 0, height: 1 } },
  dotBadge: { position: "absolute", top: -6, right: -14, minWidth: 30, height: 18,
    borderRadius: 9, paddingHorizontal: 5, alignItems: "center", justifyContent: "center",
    zIndex: 3, borderWidth: 1, borderColor: "rgba(255,255,255,0.7)" },
  dotBadgeTxt: { color: "#FFFFFF", fontSize: 12, fontWeight: "800" },
  ptsPill: { borderRadius: 9, paddingHorizontal: 8, paddingVertical: 3, minWidth: 40,
    alignItems: "center" },
  ptsPillTxt: { color: "#FFFFFF", fontSize: 14.5, fontWeight: "800" },
  xiTeam: { color: C.ink, fontSize: 13.5, fontWeight: "700", maxWidth: 130 },
  xiSelRow: { flexDirection: "row", alignItems: "center", backgroundColor: C.panel2,
    borderRadius: 14, padding: 12, marginTop: 12 },
  xiSelImg: { width: 46, height: 46, borderRadius: 23 },
  xiScoreLbl: { color: C.muted, fontSize: 11 },
  benchRow: { flexDirection: "row", alignItems: "center", marginTop: 12, gap: 6,
    backgroundColor: C.panel2, borderRadius: 14, padding: 10 },
  benchImg: { width: 34, height: 34, borderRadius: 17 },
  benchName: { color: C.dim, fontSize: 12, marginTop: 2, maxWidth: 54 },
  fplFace: { width: 32, height: 32, borderRadius: 16 },
  input: { backgroundColor: C.panel2, borderRadius: rad(12), borderWidth: 1, borderColor: C.line,
    color: C.ink, fontSize: 17, paddingHorizontal: 16, paddingVertical: 14, minHeight: 48 },
  dropdown: { backgroundColor: C.panel, borderRadius: rad(12), borderWidth: 1, borderColor: C.line, marginTop: 6 },
  opt: { paddingHorizontal: 16, paddingVertical: 13, borderBottomWidth: 1, borderBottomColor: C.line,
    minHeight: 48 },
  optName: { color: C.ink, fontSize: 16, fontWeight: "600" },
  optSub: { color: C.muted, fontSize: 13, marginTop: 4 },

  row: { flexDirection: "row", alignItems: "center" },
  rowBetween: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  rowWrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  btn: { backgroundColor: C.accent, borderRadius: rad(14), paddingHorizontal: 24, paddingVertical: 14,
    minHeight: 48, justifyContent: "center" },
  btnOff: { opacity: 0.4 },
  btnTxt: { color: C.onAccent, fontWeight: "700", letterSpacing: 0.2, fontSize: 15.5 },

  ctxNote: { flexDirection: "row", alignItems: "flex-start", marginTop: 10,
    backgroundColor: C.panel2, borderRadius: 12, padding: 12 },
  ctxNoteTxt: { color: C.dim, fontSize: 12.5, lineHeight: 18, flex: 1 },

  swapBtn: { alignItems: "center", justifyContent: "center", alignSelf: "center",
    marginTop: 8, width: 36, height: 36, borderWidth: 1, borderColor: C.line,
    borderRadius: 999, backgroundColor: C.panel },
  slotSideTag: { alignSelf: "center", backgroundColor: C.accentSoft,
    borderWidth: 1, borderColor: C.accent, borderRadius: 999,
    paddingHorizontal: 10, paddingVertical: 2, marginBottom: 8 },
  slotSideTxt: { color: C.accentInk, fontSize: 10, fontWeight: "800", letterSpacing: 1.6 },
  slotSideTagNba: { backgroundColor: "transparent", borderWidth: 0, paddingHorizontal: 0, marginBottom: 6 },
  heroSideTag: { alignSelf: "center", backgroundColor: "rgba(255,255,255,0.16)",
    borderRadius: 999, paddingHorizontal: 9, paddingVertical: 2, marginTop: 3 },
  heroSideTxt: { color: "rgba(255,255,255,0.85)", fontSize: 9, fontWeight: "800",
    letterSpacing: 1.8 },

  probLabel: { color: C.ink, fontSize: 15 },
  dot: { width: 9, height: 9, borderRadius: 5 },
  detailsBtn: { flexDirection: "row", alignItems: "center", marginTop: 18,
    borderWidth: 1, borderColor: C.line, borderRadius: 12, paddingHorizontal: 16,
    paddingVertical: 13, alignSelf: "flex-start", backgroundColor: C.panel2, minHeight: 48 },
  detailsBtnTxt: { color: C.accent, fontSize: 14, fontWeight: "700" },

  barTrack: { backgroundColor: C.panel2, overflow: "hidden", flexGrow: 1, flexShrink: 1 },
  heatCell: { flex: 1, aspectRatio: 1.3, borderRadius: 6, alignItems: "center", justifyContent: "center" },
  heatHdr: { flex: 1, aspectRatio: 1.3, alignItems: "center", justifyContent: "center" },
  heatHdrTxt: { color: C.muted, fontSize: 12 },
  heatTxt: { fontSize: 12, fontWeight: "700" },
  axisNote: { color: C.muted, fontSize: 12, marginTop: 10, lineHeight: 17 },
  legendTxt: { color: C.dim, fontSize: 12 },

  /* market rows: the label takes what is left and wraps; the bar keeps a fixed basis */
  mktRow: { flexDirection: "row", alignItems: "center", marginBottom: 12 },
  mktLabel: { color: C.ink, fontSize: 13.5, lineHeight: 18, flex: 1 },
  mktBar: { flexBasis: 90, flexGrow: 0, flexShrink: 0, marginHorizontal: 10 },
  mktVal: nba ? { ...NUM, color: C.ink, fontSize: 15, width: 44, textAlign: "right" }
    : { color: C.dim, fontSize: 13, width: 38, textAlign: "right" },
  mktFair: { color: C.market, fontSize: 13, width: 46, textAlign: "right", fontWeight: "600" },

  /* player props: hairline rows, name column plus four fixed cells */
  propRow: { flexDirection: "row", alignItems: "center", paddingVertical: 8, gap: 4,
    borderTopWidth: 1, borderTopColor: C.line },
  propCell: { width: 44, alignItems: "center" },
  propName: { color: C.ink, fontSize: 13.5, fontWeight: "600" },
  propLine: { color: C.ink, fontSize: 15, lineHeight: 17 },
  propOver: { color: C.muted, fontSize: 13, lineHeight: 15, marginTop: 1 },

  scorerRow: { flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 12 },
  scorerName: { color: C.ink, fontSize: 14, width: 140 },
  scorerP: { color: C.dim, fontSize: 13, width: 36, textAlign: "right" },

  meetRow: { flexDirection: "row", alignItems: "center", paddingVertical: 10,
    borderTopWidth: 1, borderTopColor: C.line },
  meetDate: { color: C.muted, fontSize: 12, width: 62 },
  meetMatch: { color: C.dim, fontSize: 13.5, flex: 1 },
  meetScore: { color: C.ink, fontSize: 14, fontWeight: "700", width: 40, textAlign: "right" },

  fchip: { width: 30, height: 30, borderRadius: 8, alignItems: "center", justifyContent: "center" },
  fchipTxt: { color: C.onAccent, fontSize: 13, fontWeight: "800" },

  caveatRow: { flexDirection: "row", alignItems: "flex-start", marginTop: 12, paddingRight: 12 },
  caveat: { color: C.warn, fontSize: 13.5, lineHeight: 20, flex: 1 },

  betOutcome: { color: C.ink, fontSize: 16, fontWeight: "700", flexShrink: 1 },
  betLine: { color: C.dim, fontSize: 13.5, marginTop: 8 },
  suggName: { color: C.accent, fontSize: 12.5, fontWeight: "700", letterSpacing: 0.4, marginBottom: 6 },

  segBtn: { flex: 1, paddingVertical: 12, borderRadius: rad(12), borderWidth: 1, borderColor: C.line,
    backgroundColor: C.panel2, alignItems: "center", minHeight: 44 },
  segBtnOn: { backgroundColor: C.accent, borderColor: C.accent },
  segTxt: { color: C.dim, fontSize: 13.5, fontWeight: "600" },
  infoRow: { flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    paddingVertical: 9, borderTopWidth: 1, borderTopColor: C.line, gap: 12 },
  fplRow: { flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 10,
    borderTopWidth: 1, borderTopColor: C.line },
  fplRank: { color: C.muted, fontSize: 12, width: 18, textAlign: "center" },
  fplName: { color: C.ink, fontSize: 15, fontWeight: "600" },
  fplBreak: { backgroundColor: C.panel2, borderRadius: 12, padding: 14, marginBottom: 8, gap: 5 },
  aboutTxt: { color: C.ink, fontSize: 15, lineHeight: 23, marginTop: 8, marginBottom: 10 },

  /* ---- basketball scoreboard ---- */
  nbBanner: { backgroundColor: C.panel, borderWidth: 1, borderColor: C.line, borderRadius: 12,
    padding: 18, marginBottom: 16, flexDirection: "row", alignItems: "center" },
  nbTitle: { color: C.ink, fontSize: 30, letterSpacing: 0.3, marginTop: 6, lineHeight: 32 },
  nbSub: { color: C.dim, fontSize: 13, lineHeight: 19, marginTop: 8 },
  sbTop: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 10,
    paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: C.line },
  sbTopTxt: { color: C.muted, fontSize: 11.5, fontWeight: "700", letterSpacing: 1.1 },
  sbRow: { flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 13,
    borderBottomWidth: 1, borderBottomColor: C.line },
  sbName: { color: C.ink, fontSize: 16.5, fontWeight: "700", letterSpacing: -0.2 },
  sbSide: { color: C.muted, fontSize: 12, fontWeight: "700", letterSpacing: 1.8, marginTop: 3 },
  sbPct: { fontSize: 19, lineHeight: 22, letterSpacing: -0.2 },
  sbFair: { color: C.muted, fontSize: 12 },
  sbPts: { color: C.ink, fontSize: 40, lineHeight: 42, letterSpacing: -1, textAlign: "right" },
  sbCap: { flexDirection: "row", justifyContent: "space-between", marginTop: 8 },
  sbCapTxt: { color: C.muted, fontSize: 12, fontWeight: "700", letterSpacing: 1.4 },
  sbCells: { flexDirection: "row", borderTopWidth: 1, borderTopColor: C.line, marginTop: 14 },
  sbCell: { flex: 1, paddingVertical: 12, paddingHorizontal: 6, borderRightWidth: 1, borderRightColor: C.line, alignItems: "center" },
  sbCellVal: { color: C.ink, fontSize: 24, lineHeight: 26 },
  sbCellLbl: { color: C.muted, fontSize: 10.5, marginTop: 4, textAlign: "center" },
  sbNote: { color: C.dim, fontSize: 13, lineHeight: 19, marginTop: 12 },
  sbTeam: { flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start", gap: 10, marginTop: 12, marginBottom: 4 },
  sbTeamNote: { color: C.muted, fontSize: 12, flex: 1, textAlign: "right", lineHeight: 16 },
  lineRow: { flexDirection: "row", alignItems: "center", gap: 10, paddingVertical: 7, borderBottomWidth: 1, borderBottomColor: C.line },
  lineNum: { color: C.ink, fontSize: 17, width: 54 },
  linePct: { color: C.dim, fontSize: 15, width: 44, textAlign: "right" },
  lineHd: { color: C.muted, fontSize: 10.5, fontWeight: "700", letterSpacing: 1.4 },
  verdict: { borderLeftWidth: 4, borderLeftColor: C.lineStrong, paddingLeft: 12, marginBottom: 12 },
  verdictHead: { color: C.ink, fontSize: 17, fontWeight: "700", marginTop: 2, marginBottom: 4 },
  viewBox: { borderWidth: 1, borderColor: C.line, borderRadius: rad(12), padding: 10, marginBottom: 8 },
  viewNum: { color: C.ink, fontSize: 19 },
  factor: { paddingVertical: 9, borderTopWidth: 1, borderTopColor: C.line },
  gradeBox: { width: 40, height: 40, borderRadius: rad(12), alignItems: "center", justifyContent: "center", backgroundColor: C.accentSoft },
  ctaNba: { backgroundColor: C.accent, shadowColor: C.accent, shadowOpacity: 0.35, shadowRadius: 14,
    shadowOffset: { width: 0, height: 0 }, elevation: 6 },
}); };
const SHEETS = {};
const sheetFor = (theme) => SHEETS[theme.key] || (SHEETS[theme.key] = makeStyles(theme));
let s = sheetFor(C);              // the live style sheet: set by Root on every render
