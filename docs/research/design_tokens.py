#!/usr/bin/env python
"""Plus100 design tokens: the single source for the five sport themes, light and dark.

Run:  .venv/bin/python docs/research/design_tokens.py
It checks every WCAG pair listed in CHECKS, then writes next to itself:
  design-tokens.json        all tokens, machine readable
  design-tokens.css         reference CSS custom properties (web)
  design-tokens.mobile.js   reference palette objects (React Native)
  design-tokens-tables.md   the token and contrast tables pasted into design-spec.md
Standard library only. Exit code 1 if any check fails.

Contrast is WCAG 2.x relative luminance. Translucent colours are composited
over the surface they sit on before they are measured.
"""
import json, math, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))

# ----------------------------------------------------------------------------- colour maths
def hex2rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def lum(rgb):
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def parse(c, under=None):
    """'#RRGGBB' or 'rgba(r,g,b,a)' -> opaque rgb; rgba is composited over `under`."""
    c = c.strip()
    if c.startswith('#'):
        return hex2rgb(c)
    parts = [float(x) for x in re.match(r'rgba?\(([^)]+)\)', c).group(1).split(',')]
    a = parts[3] if len(parts) > 3 else 1.0
    if a >= 1:
        return tuple(parts[:3])
    if under is None:
        raise ValueError('translucent colour needs a surface: ' + c)
    return tuple(a * f + (1 - a) * u for f, u in zip(parts[:3], under))

def contrast(fg, bg):
    a, b = lum(fg), lum(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)

def oklab(rgb):
    r, g, b = (lin(c) for c in rgb)
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)

def oklch(rgb):
    L, a, b = oklab(rgb)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360

def delta_e(c1, c2):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(oklab(c1), oklab(c2))))

def rgba(hexcol, a):
    r, g, b = hex2rgb(hexcol)
    return 'rgba(%d,%d,%d,%s)' % (r, g, b, ('%.2f' % a).rstrip('0').rstrip('.').replace('0.', '.'))

# Machado, Oliveira and Fernandes (2009) matrices, severity 1.0, applied in linear RGB.
CVD = {
    'deuteranopia': ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881)),
    'protanopia': ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
}

def simulate(rgb, kind):
    v = [lin(c) for c in rgb]
    out = [sum(m * x for m, x in zip(row, v)) for row in CVD[kind]]
    def unlin(x):
        x = max(0.0, min(1.0, x))
        return 255 * (12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055)
    return tuple(unlin(x) for x in out)

# ----------------------------------------------------------------------------- the tokens
THEMES = ['soccer', 'nba', 'nfl', 'cfb', 'tennis']        # the order of the sport picker
NAMES = {'soccer': 'Soccer', 'nba': 'Basketball', 'nfl': 'NFL', 'cfb': 'College Football', 'tennis': 'Tennis'}
MOODS = {('soccer', 'light'): 'Matchday', ('soccer', 'dark'): 'Floodlights',
         ('nba', 'light'): 'Hardwood', ('nba', 'dark'): 'Arena',
         ('nfl', 'light'): 'Gridiron', ('nfl', 'dark'): 'Primetime',
         ('cfb', 'light'): 'Saturday', ('cfb', 'dark'): 'Night game',
         ('tennis', 'light'): 'Centre court', ('tennis', 'dark'): 'Night session'}

# Outcome signals, shared by every theme of a mode. College football overrides `warn`
# because its accent is gold (see BASE).
SIG = {
    'light': dict(pos='#007632', neg='#C8204F', warn='#85630A'),
    'dark':  dict(pos='#40D872', neg='#FF637E', warn='#F8D25E'),
}

BASE = {
  'soccer': {
    'light': dict(bg='#F2F7F0', panel='#FFFFFF', panel2='#EAF2E6', sideBg='#FFFFFF', heroBg='#0E713A', heroInk='#FFFFFF',
                  heroDim='rgba(255,255,255,.85)', track='#EAF2E6', line='#D9E5D4', lineStrong='#7D8D7D',
                  ink='#16251A', dim='#49604C', muted='#5B715E',
                  accent='#0C9D45', accentInk='#007632', accentFill='#007632', onAccent='#FFFFFF', softA=.12, r=16, rCtl=12, rScale=1.0),
    'dark':  dict(bg='#090F0A', panel='#121913', panel2='#18221A', sideBg='#0C120D', heroBg='#0F3B22', heroInk='#FFFFFF',
                  heroDim='rgba(255,255,255,.78)', track='#1F2A21', line='rgba(255,255,255,.08)', lineStrong='#6B736C',
                  ink='#EDF2ED', dim='#AAB2AB', muted='#818B83',
                  accent='#40D872', accentInk='#88E79E', accentFill='#40D872', onAccent='#04160A', softA=.14, r=16, rCtl=12, rScale=1.0),
  },
  'nba': {
    'light': dict(bg='#FBF4EC', panel='#FFFFFF', panel2='#F6E8DA', sideBg='#FFFFFF', heroBg='#FFFFFF', heroInk='#2A1A10',
                  track='#F1E6DA', line='#EAD5BF', lineStrong='#93816E',
                  ink='#2A1A10', dim='#5A4636', muted='#7E6350',
                  accent='#DE5A00', accentInk='#AE420C', accentFill='#DE5A00', onAccent='#140A04', softA=.13, r=12, rCtl=8, rScale=.62),
    'dark':  dict(bg='#0C0D11', panel='#15171D', panel2='#1C1F26', sideBg='#0F1014', heroBg='#111318', heroInk='#F4F1EC',
                  track='#22262E', line='rgba(255,255,255,.08)', lineStrong='#6C7077',
                  ink='#F4F1EC', dim='#B5AFA6', muted='#8C877F',
                  accent='#FF7A1A', accentInk='#FF9A4D', accentFill='#FF7A1A', onAccent='#140A04', softA=.14, r=12, rCtl=8, rScale=.62),
  },
  'nfl': {
    'light': dict(bg='#F2F5FB', panel='#FFFFFF', panel2='#E8EDF6', sideBg='#FFFFFF', heroBg='#FFFFFF', heroInk='#142036',
                  track='#E1E6F0', line='#D6DDE8', lineStrong='#7C838F',
                  ink='#142036', dim='#4E5664', muted='#626A79',
                  accent='#245FD4', accentInk='#245FD4', accentFill='#245FD4', onAccent='#FFFFFF', softA=.10, r=6, rCtl=4, rScale=.38),
    'dark':  dict(bg='#070D17', panel='#0F1724', panel2='#16202E', sideBg='#0A111A', heroBg='#0C141F', heroInk='#EDF0F6',
                  track='#1C2738', line='rgba(255,255,255,.08)', lineStrong='#6C7179',
                  ink='#EDF0F6', dim='#AAB0B9', muted='#838992',
                  accent='#5E9EFD', accentInk='#87B6FB', accentFill='#5E9EFD', onAccent='#06101F', softA=.16, r=6, rCtl=4, rScale=.38),
  },
  'cfb': {
    'light': dict(bg='#F5F5F1', panel='#FFFFFF', panel2='#EEEDE6', sideBg='#FFFFFF', heroBg='#FFFFFF', heroInk='#21211D',
                  track='#E8E7DF', line='#DEDDD4', lineStrong='#848379',
                  ink='#21211D', dim='#58574C', muted='#6C6A5E',
                  accent='#A57D07', accentInk='#7F6002', accentFill='#7F6002', onAccent='#FFFFFF', softA=.14, r=12, rCtl=8, rScale=.62,
                  warn='#AE4A0F'),
    'dark':  dict(bg='#0E0D0A', panel='#191713', panel2='#211F1B', sideBg='#12100E', heroBg='#151310', heroInk='#F3F0EA',
                  track='#292621', line='rgba(255,255,255,.08)', lineStrong='#747067',
                  ink='#F3F0EA', dim='#B4AFA6', muted='#8C877D',
                  accent='#F9C426', accentInk='#FFDA7E', accentFill='#F9C426', onAccent='#1F1A05', softA=.13, r=12, rCtl=8, rScale=.62,
                  warn='#FF9C52'),
  },
  'tennis': {
    'light': dict(bg='#F6F4FA', panel='#FFFFFF', panel2='#EFEBF4', sideBg='#FFFFFF', heroBg='#FFFFFF', heroInk='#251B32',
                  track='#E8E4EE', line='#DFDAE6', lineStrong='#85808C',
                  ink='#251B32', dim='#5A5362', muted='#6E6777',
                  accent='#8A44C1', accentInk='#8A44C1', accentFill='#8A44C1', onAccent='#FFFFFF', softA=.10, r=16, rCtl=12, rScale=1.0),
    'dark':  dict(bg='#0F0C13', panel='#19151F', panel2='#221D28', sideBg='#120F16', heroBg='#15111A', heroInk='#F1EFF5',
                  track='#292331', line='rgba(255,255,255,.08)', lineStrong='#716E76',
                  ink='#F1EFF5', dim='#B1ADB7', muted='#8A8690',
                  accent='#BF8FF4', accentInk='#CFAEF8', accentFill='#BF8FF4', onAccent='#170B2B', softA=.16, r=16, rCtl=12, rScale=1.0),
  },
}

def build(theme, mode):
    t = dict(SIG[mode]); t.update(BASE[theme][mode])
    soft = t.pop('softA')
    dark = mode == 'dark'
    t['market'] = t['dim']                                  # the books are always the theme's neutral, never a second hue
    t['accentSoft'] = rgba(t['accent'], soft)
    t['overlay'] = 'rgba(0,0,0,.7)' if dark else rgba(t['ink'], .5)
    t['shadow'] = 'none' if dark else '0 1px 2px %s, 0 8px 24px %s' % (rgba(t['ink'], .05), rgba(t['ink'], .06))
    t['glow'] = ('0 0 0 1px %s, 0 0 24px %s' % (rgba(t['accent'], .35), rgba(t['accent'], .18))) if dark else 'none'
    t.setdefault('heroDim', t['muted'])
    t['heroLine'] = 'rgba(255,255,255,.1)' if dark else t['line']
    t['thumb'] = t['ink'] if dark else '#FFFFFF'
    t['fav'] = t['accent'] if dark else t['accentInk']
    t['statusBar'] = 'light-content' if dark else 'dark-content'
    t['onDark'] = dark
    t['mood'] = MOODS[(theme, mode)]
    return t

TOK = {th: {m: build(th, m) for m in ('light', 'dark')} for th in THEMES}

# web custom property  <-  mobile key  (order = order of the tables)
ROWS = [
    ('--bg', 'bg', 'Page background. Also meta theme-color and the Android status bar.'),
    ('--panel', 'panel', 'Cards, sheets, dropdowns.'),
    ('--panel2', 'panel2', 'Inset fills: tiles, input wells, row hover, segmented trough.'),
    ('--side-bg', 'sideBg', 'Desktop sidebar, phone header and tab bar.'),
    ('--hero-bg', 'heroBg', 'Result header surface: scoreboard, tennis match card, soccer hero without a photo.'),
    ('--hero-ink', 'heroInk', 'Primary text on --hero-bg.'),
    ('--hero-dim', 'heroDim', 'Secondary text on --hero-bg.'),
    ('--hero-line', 'heroLine', 'Border of the result header.'),
    ('--track', 'track', 'Empty part of bars and meters, skeleton blocks.'),
    ('--line', 'line', 'Hairlines and card borders. Decorative, no contrast requirement.'),
    ('--line-strong', 'lineStrong', 'Edges of controls (inputs, unselected chips, switch off-track) and the neutral data mark: the "under" bar and the second competitor when no team colours exist. At least 3 to 1 on every surface and on --track.'),
    ('--ink', 'ink', 'Primary text and key numbers. Also the combined-estimate bar and the first competitor when no team colours exist.'),
    ('--dim', 'dim', 'Secondary text.'),
    ('--muted', 'muted', 'Labels, captions, metadata.'),
    ('--accent', 'accent', 'The one accent, as a mark: our model\'s bars, active indicators, switch on-track.'),
    ('--accent-ink', 'accentInk', 'The accent as text: links, active labels, the focus ring.'),
    ('--accent-fill', 'accentFill', 'Filled controls that carry text: primary button, grade A chip, play chip.'),
    ('--on-accent', 'onAccent', 'Text and icons on --accent-fill.'),
    ('--accent-soft', 'accentSoft', 'Tint behind the active nav item, selected rows, rows that clear the bar.'),
    ('--fav', 'fav', "The favourite's projected score and win chance."),
    ('--market', 'market', 'The sportsbooks: market bars and book numbers. Always the theme neutral.'),
    ('--pos', 'pos', 'A realised good outcome: won, profit, positive closing line value.'),
    ('--neg', 'neg', 'Lost, negative value, player out, errors.'),
    ('--warn', 'warn', 'Caution: caveats, stale prices, doubtful players, assumptions.'),
    ('--overlay', 'overlay', 'Scrim behind modals and sheets.'),
    ('--thumb', 'thumb', 'Switch thumb.'),
    ('--shadow', 'shadow', 'Raised cards (light only).'),
    ('--glow', 'glow', 'Primary button halo (dark only).'),
    ('--r', 'r', 'Corner radius of cards and panels.'),
    ('--r-ctl', 'rCtl', 'Corner radius of buttons, inputs, chips.'),
]
JS_ONLY = [('rScale', 'Multiplier for the radii hard-coded in makeStyles (replaces the old rad() rule).'),
           ('statusBar', 'StatusBar barStyle.'), ('onDark', 'true on dark themes (kit colour adjustment).')]

# ----------------------------------------------------------------------------- checks
TEXT_SURF = ['bg', 'panel', 'panel2']
CHECKS = [   # (label, foreground token, surfaces, minimum)
    ('Primary text', 'ink', TEXT_SURF, 4.5),
    ('Secondary text', 'dim', TEXT_SURF, 4.5),
    ('Labels and captions', 'muted', TEXT_SURF, 4.5),
    ('Accent text and focus ring', 'accentInk', TEXT_SURF, 4.5),
    ('Accent text on the active tint', 'accentInk', ['accentSoft@panel', 'accentSoft@bg', 'accentSoft@sideBg'], 4.5),
    ('Button label', 'onAccent', ['accentFill'], 4.5),
    ('Accent marks (bars, switch, indicators)', 'accent', TEXT_SURF + ['track'], 3.0),
    ('Market text', 'market', TEXT_SURF, 4.5),
    ('Market bars', 'market', ['track'], 3.0),
    ('Won / profit text', 'pos', TEXT_SURF, 4.5),
    ('Lost / error text', 'neg', TEXT_SURF, 4.5),
    ('Caution text', 'warn', TEXT_SURF, 4.5),
    ('Control edge and neutral bars', 'lineStrong', TEXT_SURF + ['track'], 3.0),
    ('First competitor bar against the second', 'ink', ['lineStrong'], 3.0),
    ('Result header text', 'heroInk', ['heroBg'], 4.5),
    ('Result header secondary text', 'heroDim', ['heroBg'], 4.5),
    ('Favourite numerals on the result header', 'fav', ['heroBg', 'panel'], 3.0),
    ('Text on the sidebar and tab bar', 'dim', ['sideBg'], 4.5),
    ('Muted text on the sidebar and tab bar', 'muted', ['sideBg'], 4.5),
]

def surface(t, name):
    if '@' in name:
        top, under = name.split('@')
        return parse(t[top], parse(t[under]))
    return parse(t[name])

def run_checks():
    out, fails = {}, []
    for th in THEMES:
        for m in ('light', 'dark'):
            t = TOK[th][m]
            for label, fg, surfs, need in CHECKS:
                if th == 'soccer' and label.startswith('Favourite'):
                    surfs = ['panel']                      # soccer's hero uses its own on-photo colours
                vals = []
                for s in surfs:
                    bgc = surface(t, s)
                    vals.append(contrast(parse(t[fg], bgc), bgc))
                out[(th, m, label)] = (vals, min(vals), need, surfs)
                if min(vals) < need:
                    fails.append('%s %s: %s = %.2f (needs %.1f)' % (th, m, label, min(vals), need))
    return out, fails

# ----------------------------------------------------------------------------- outputs
def css_value(key, v):
    return '%dpx' % v if key in ('r', 'rCtl') else str(v)

def emit_css():
    L = ['/* Plus100 design tokens. GENERATED by docs/research/design_tokens.py: edit the script, not this file.',
         '   Apply with <html data-sport="soccer|nba|nfl|cfb|tennis"> plus class "dark" on the same element.',
         '   The selectors match any element, so a subtree can carry its own theme (the specimen page does this). */',
         ':root, [data-sport] {',
         '  --font: "Inter", -apple-system, "Segoe UI", Roboto, sans-serif;',
         '  --num: "Barlow Condensed", "Inter", sans-serif;',
         '  --side-a: var(--ink); --side-b: var(--line-strong);   /* two competitors when no kit colours exist */',
         '  /* old names, kept as aliases for one release so the migration can be done in steps */',
         '  --green: var(--accent); --green-deep: var(--accent-ink); --green-dim: var(--accent-soft); --pitch: var(--accent-fill);',
         '  --blue: var(--market); --red: var(--neg); --amber: var(--warn);',
         '  --fb-home: var(--side-a); --fb-away: var(--side-b); --track-sw: var(--line-strong); --sw-bg: var(--panel2);',
         '  --blend: var(--ink); --under: var(--line-strong);',
         '  --dd-shadow: var(--shadow);',
         '}',
         '.dark { --dd-shadow: 0 12px 40px rgba(0,0,0,.6); }']
    for th in THEMES:
        for m in ('light', 'dark'):
            t = TOK[th][m]
            sel = '[data-sport="%s"]%s' % (th, '.dark' if m == 'dark' else '')
            if th == 'soccer' and m == 'light':
                sel = ':root, ' + sel                      # soccer light is the fallback before the head script runs
            L.append('/* %s, %s: %s */' % (NAMES[th], m, t['mood']))
            L.append(sel + ' {')
            line = '  '
            for var, key, _ in ROWS:
                piece = '%s: %s; ' % (var, css_value(key, t[key]))
                if len(line) + len(piece) > 118:
                    L.append(line.rstrip()); line = '  '
                line += piece
            L.append(line.rstrip())
            L.append('  color-scheme: %s;' % m)
            L.append('}')
    return '\n'.join(L) + '\n'

def emit_js():
    L = ['/* Plus100 design tokens for React Native. GENERATED by docs/research/design_tokens.py: edit the script, not this file.',
         '   Usage: C = THEMES[sport][dark ? "dark" : "light"];   sport is soccer | nba | nfl | cfb | tennis.',
         '   Old key -> new key: chalk -> ink, lime -> accent, limeDeep -> accentInk, limeDim and pitchDim -> accentSoft,',
         '   pitch -> accentFill, sky -> market, red -> neg, amber -> warn, heroBorder -> heroLine, secIcon -> accent,',
         '   bannerKicker -> accentInk, bannerSub -> dim, loaderShadow -> ink, underBar -> lineStrong.',
         '   Removed: pitchDeep, gradFrom, gradTo, heroFrom, heroTo (no gradients). */',
         'export const THEMES = {']
    for th in THEMES:
        L.append('  %s: {' % th)
        for m in ('light', 'dark'):
            t = TOK[th][m]
            keys = [k for _, k, _ in ROWS if k not in ('shadow', 'glow')] + [k for k, _ in JS_ONLY]
            parts = []
            for k in keys:
                v = t[k]
                if isinstance(v, str) and v.startswith('rgba'):
                    v = re.sub(r'(?<!\d)\.(\d)', r'0.\1', v)          # 0.85, not .85, as the app already writes them
                parts.append('%s: %s' % (k, ('true' if v else 'false') if isinstance(v, bool) else json.dumps(v)))
            parts.append('glow: %s' % ('true' if t['glow'] != 'none' else 'false'))
            parts.append('sport: %s' % json.dumps(th))
            body, line = [], '      '
            for p in parts:
                if len(line) + len(p) > 116:
                    body.append(line.rstrip()); line = '      '
                line += p + ', '
            body.append(line.rstrip())
            L.append('    %s: {  // %s' % (m, t['mood']))
            L.extend(body)
            L.append('    },')
        L.append('  },')
    L.append('};')
    return '\n'.join(L) + '\n'

def fmt(v):
    return '%.2f' % v

def emit_tables(results):
    L = []
    for th in THEMES:
        lt, dk = TOK[th]['light'], TOK[th]['dark']
        L.append('#### %s: light "%s", dark "%s"' % (NAMES[th], lt['mood'], dk['mood']))
        L.append('')
        L.append('| Web variable | Mobile key | Light | Dark |')
        L.append('|---|---|---|---|')
        for var, key, _ in ROWS:
            L.append('| `%s` | `%s` | `%s` | `%s` |' % (var, key, css_value(key, lt[key]), css_value(key, dk[key])))
        for key, _ in JS_ONLY:
            L.append('| (none) | `%s` | `%s` | `%s` |' % (key, json.dumps(lt[key]).strip('"'), json.dumps(dk[key]).strip('"')))
        L.append('')
    L.append('<!-- contrast -->')
    for th in THEMES:
        L.append('#### %s: measured contrast' % NAMES[th])
        L.append('')
        L.append('| Pair (foreground on surfaces) | Needs | Light ratios | Light worst | Dark ratios | Dark worst |')
        L.append('|---|---|---|---|---|---|')
        for label, fg, _surfs, need in CHECKS:
            lv, lw, _, surfs = results[(th, 'light', label)]
            dv, dw, _, _ = results[(th, 'dark', label)]
            names = ', '.join(s.replace('accentSoft@', 'tint over ') for s in surfs)
            L.append('| %s: `%s` on %s | %.1f | %s | **%s** | %s | **%s** |' % (
                label, fg, names, need, ' / '.join(fmt(v) for v in lv), fmt(lw), ' / '.join(fmt(v) for v in dv), fmt(dw)))
        L.append('')
    return '\n'.join(L) + '\n'

def distinctness():
    L = ['#### Accent separation between themes', '',
         'Euclidean distance in OKLab between the `--accent` values of two themes (0.02 is roughly one just-noticeable step). Hue is the OKLCH hue angle.', '']
    worst = {}
    for m in ('light', 'dark'):
        L.append('| %s | %s |' % (m.capitalize(), ' | '.join(NAMES[t] for t in THEMES)))
        L.append('|---|' + '---|' * len(THEMES))
        best = None
        for a in THEMES:
            row = []
            for b in THEMES:
                if a == b:
                    row.append('.')
                    continue
                d = delta_e(parse(TOK[a][m]['accent']), parse(TOK[b][m]['accent']))
                row.append('%.2f' % d)
                if best is None or d < best[0]:
                    best = (d, a, b)
            _, _, H = oklch(parse(TOK[a][m]['accent']))
            L.append('| %s `%s` (hue %d) | %s |' % (NAMES[a], TOK[a][m]['accent'], round(H), ' | '.join(row)))
        worst[m] = best
        L.append('')
    L += ['#### Signal separation inside each theme', '',
          'Smallest OKLab distance between any two of accent text, market, won, lost and caution, as text colours. Soccer is the one planned overlap: its accent and "won" are the same green.', '',
          '| Theme | Light: closest pair | Dark: closest pair |', '|---|---|---|']
    mins = {}
    for th in THEMES:
        cells = []
        for m in ('light', 'dark'):
            t = TOK[th][m]
            keys = ['accentInk', 'market', 'pos', 'neg', 'warn']
            best = None
            for i in range(len(keys)):
                for j in range(i + 1, len(keys)):
                    if th == 'soccer' and {keys[i], keys[j]} == {'accentInk', 'pos'}:
                        continue
                    d = delta_e(parse(t[keys[i]]), parse(t[keys[j]]))
                    if best is None or d < best[0]:
                        best = (d, keys[i], keys[j])
            mins[(th, m)] = best
            cells.append('`%s` vs `%s`: %.2f' % (best[1], best[2], best[0]))
        L.append('| %s | %s | %s |' % (NAMES[th], cells[0], cells[1]))
    L += ['', '#### Won versus lost under colour-vision deficiency', '',
          'OKLab distance between `--pos` and `--neg` after simulating the deficiency (Machado et al. 2009, severity 1.0). The pair stays apart mainly in lightness, which is why won and lost must never be told apart by colour alone (rule R9).', '',
          '| Mode | Normal vision | Deuteranopia | Protanopia |', '|---|---|---|---|']
    cvd = {}
    for m in ('light', 'dark'):
        p, n = parse(SIG[m]['pos']), parse(SIG[m]['neg'])
        row = [delta_e(p, n)] + [delta_e(simulate(p, k), simulate(n, k)) for k in ('deuteranopia', 'protanopia')]
        cvd[m] = row
        L.append('| %s | %.2f | %.2f | %.2f |' % (m.capitalize(), *row))
    return '\n'.join(L) + '\n', mins, worst, cvd

def main():
    results, fails = run_checks()
    dist_md, mins, worst, cvd = distinctness()
    with open(os.path.join(HERE, 'design-tokens.json'), 'w') as f:
        json.dump(TOK, f, indent=1)
    with open(os.path.join(HERE, 'design-tokens.css'), 'w') as f:
        f.write(emit_css())
    with open(os.path.join(HERE, 'design-tokens.mobile.js'), 'w') as f:
        f.write(emit_js())
    with open(os.path.join(HERE, 'design-tokens-tables.md'), 'w') as f:
        f.write(emit_tables(results) + '\n<!-- distinct -->\n' + dist_md)
    text = [(w, k) for k, (v, w, need, s) in results.items() if need == 4.5]
    ui = [(w, k) for k, (v, w, need, s) in results.items() if need == 3.0]
    print('%d pairs checked over %d theme-modes (%d ratios); %d failed' % (
        len(results), len(THEMES) * 2, sum(len(v[0]) for v in results.values()), len(fails)))
    print('lowest text pair: %.2f  %s' % min(text))
    print('lowest non-text pair: %.2f  %s' % min(ui))
    for m in ('light', 'dark'):
        print('closest accents, %s: %s vs %s  %.3f' % (m, worst[m][1], worst[m][2], worst[m][0]))
    for k, v in sorted(mins.items()):
        print('  closest signals %-7s %-5s %s vs %s  %.3f' % (k[0], k[1], v[1], v[2], v[0]))
    print('pos vs neg  normal / deuteranopia / protanopia:', {m: ['%.2f' % x for x in r] for m, r in cvd.items()})
    for f_ in fails:
        print('FAIL', f_)
    return 1 if fails else 0

if __name__ == '__main__':
    sys.exit(main())
