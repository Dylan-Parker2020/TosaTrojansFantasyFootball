"""Rebuild data.json for the Tosa West Trojans site from the league history folder.

Usage: python scripts/build_data.py "<path to history folder>" data.json [--espn espn.json]

The folder is the one kept in OneDrive: Season Recaps/*.docx,
Draft Recaps and Draft Boards/*.xlsx and Rosters and Injuries/*.xlsx.

With --espn, results pulled from ESPN by scripts/fetch_espn.py fill in whatever
the season recap doesn't have yet (weeks with no scores, playoff seeding,
empty playoff brackets). The recap always wins where it has a value.
"""
import argparse
import copy
import glob
import json
import os
import re
import sys

import docx
import openpyxl
from docx.table import Table
from docx.text.paragraph import Paragraph

FULL = {"Adam Justin": "Adam", "Alex Ho": "Alex", "Ben Acker": "Ben", "Brady Ingbretson": "Brady",
        "Calvin Dong": "Calvin", "Collin Jacobi": "Collin", "Colton Scharf": "Colton", "Dylan Parker": "Dylan",
        "Grady Lakatos": "Grady", "Justin Steinike": "Justin", "Mark Schaefer": "Mark", "Nolan Burke": "Nolan",
        "Quinn Raue": "Quinn", "Rece Cepican": "Rece", "Trevor Kuhl": "Trevor", "Tyler Piek": "Tyler",
        "Dalen Tucker": "Dalen"}
QUOTES = '“”"'


def plain(s):
    return (s or '').replace('\xa0', ' ').strip()


def owner(s, loose=False):
    s = plain(s).strip(QUOTES).strip()
    if s in FULL:
        return FULL[s]
    if s in FULL.values():
        return s
    # A new league member: an unquoted "First Last" name.
    if loose and re.fullmatch(r"[A-Z][a-z]+ [A-Z][A-Za-z'\-]+", s):
        FULL[s] = s.split()[0]
        return FULL[s]
    return None


def num(s):
    try:
        return float(plain(s).replace(',', ''))
    except ValueError:
        return None


def clean_team(s):
    return plain(s).strip(QUOTES).strip()


def blocks(d):
    for el in d.element.body.iterchildren():
        tag = el.tag.split('}')[1]
        if tag == 'p':
            yield Paragraph(el, d)
        elif tag == 'tbl':
            yield Table(el, d)


def side(cells):
    o = s = None
    rest = []
    for c in cells:
        if o is None and owner(c):
            o = owner(c)
        elif s is None and plain(c) and num(c) is not None:
            s = num(c)
        elif plain(c):
            rest.append(c)
    if o is None:
        for c in rest:
            if not plain(c).startswith(tuple(QUOTES)) and owner(c, loose=True):
                o = owner(c)
                rest.remove(c)
                break
    return o, s, clean_team(rest[0]) if rest else ''


def matchup(r):
    seeds = None
    if len(r) == 7:
        m = re.findall(r'#(\d+)', r[3])
        seeds = [int(x) for x in m] if len(m) == 2 else None
        left, right = r[0:3], r[4:7]
    elif len(r) == 6:
        left, right = r[0:3], r[3:6]
    else:
        return None
    a, b = side(left), side(right)
    if not a[0] or not b[0]:
        return None
    return [a[0], a[1], a[2], seeds[0] if seeds else None, b[0], b[1], b[2], seeds[1] if seeds else None]


def table_rows(t):
    return [[c.text.strip() for c in r.cells] for r in t.rows]


def standings(rows):
    hdr = rows[0]
    out = []
    for row in rows[1:]:
        d = dict(zip(hdr, row))
        o = owner(d.get('Owner', ''), loose=True)
        if not o:
            continue
        e = {"o": o, "t": clean_team(d.get('Team', ''))}
        for k, kk in [('Rank', 'rank'), ('Seed', 'seed'), ('W', 'w'), ('L', 'l'), ('T', 'tie'), ('PF', 'pf'), ('PA', 'pa')]:
            if k in d and num(d[k]) is not None:
                e[kk] = num(d[k])
        if 'Record' in d:
            e['rec'] = d['Record']
        out.append(e)
    return out


def bracket(label):
    l = (label or '').lower()
    return 'wcl' if 'winner' in l else 'cl' if 'consolation' in l else 'wb'


def parse_season(path):
    d = docx.Document(path)
    title, stats, weeks, po, seed, final, divs = '', [], {}, [], [], [], {}
    cur, sub = None, None
    for b in blocks(d):
        if isinstance(b, Paragraph):
            t, st = b.text.strip(), b.style.name
            if not t:
                continue
            if st == 'Heading 1':
                title = t
                continue
            if st == 'Heading 2':
                sub = None
                m = re.match(r'NFL Week (\d+)\s*/\s*Playoff Round (\d+)', t)
                m2 = re.match(r'NFL Week (\d+)$', t)
                m3 = re.match(r'Post-Week (\d+) Standings', t)
                if m:
                    cur = {"k": "po", "r": {"r": int(m.group(2)), "nfl": int(m.group(1))}}
                    po.append(cur['r'])
                elif m2 or m3:
                    w = int((m2 or m3).group(1))
                    weeks.setdefault(w, {"w": w, "g": [], "n": []})
                    cur = {"k": "wk" if m2 else "st", "w": w}
                elif t.startswith('Playoff Seeding'):
                    cur = {"k": "seed"}
                elif t.startswith('Final Standings'):
                    cur = {"k": "final"}
                elif t.startswith('Season Stat'):
                    cur = {"k": "stats"}
                else:
                    cur = {"k": "other"}
                continue
            if st != 'List Paragraph' and cur and cur['k'] in ('po', 'st'):
                sub = t
                continue
            if cur and cur['k'] == 'stats':
                stats.append(t)
            elif cur and cur['k'] in ('wk', 'st'):
                weeks[cur['w']]['n'].append(t)
            elif cur is None or cur['k'] == 'other':
                stats.append(t) if not weeks else None
        else:
            rows = table_rows(b)
            if not cur:
                continue
            k = cur['k']
            if k == 'wk':
                for r in rows:
                    g = matchup(r)
                    if g:
                        weeks[cur['w']]['g'].append([g[0], g[1], g[2], g[4], g[5], g[6]])
            elif k == 'po':
                lst = cur['r'].setdefault(bracket(sub), [])
                for r in rows:
                    g = matchup(r)
                    if g:
                        lst.append(g)
            elif k == 'st':
                st_rows = standings(rows)
                if sub and cur['w'] == min(weeks):
                    for e in st_rows:
                        divs[e['o']] = sub
            elif k == 'seed':
                seed = standings(rows)
            elif k == 'final':
                final = standings(rows)
    # stats come as "Label: value" lines, sometimes with the detail on the next line
    pairs = []
    for l in stats:
        if ':' in l and not l.startswith('('):
            a, v = l.split(':', 1)
            pairs.append([a.strip(), v.strip()])
        elif pairs:
            pairs[-1][1] = (pairs[-1][1] + ' — ' + l.strip('() ')).strip(' —')
    label = re.search(r'\((.*?)\)', title)
    teams = re.search(r'(\d+)\s*[Tt]eams', title)
    return {
        "label": label.group(1) if label else '',
        "teams": int(teams.group(1)) if teams else len({o for w in weeks.values() for g in w['g'] for o in (g[0], g[3])}),
        "stats": [p for p in pairs if p[1]],
        "weeks": [weeks[w] for w in sorted(weeks)],
        "po": po,
        "div": divs if len(set(divs.values())) > 1 else {},
        "seed": [[e['o'], e['t'], e.get('w'), e.get('l'), e.get('tie'), e.get('pf'), e.get('pa')] for e in seed],
        "final": [[int(e['rank']), e['o'], e['t'], e.get('rec', ''), e.get('pf'), e.get('pa')] for e in final if 'rank' in e],
    }


def fix_known_typos(seasons):
    """Corrections for typos found in the recap docs. Each only applies if the typo is still there."""
    s = seasons.get('2017')
    if s:
        for w in s['weeks']:
            if w['w'] == 3:
                for g in w['g']:
                    if g[0] == 'Nolan' and g[3] == 'Nolan':
                        g[3], g[5] = 'Tyler', 'I Should Be In Playoffs'
    s = seasons.get('2018')
    if s:
        for e in s['seed']:
            if e[0] == 'Dylan' and e[5] is None:
                e[5] = 1277.48
        for e in s['final']:
            if e[1] == 'Dylan' and e[4] is None:
                e[4] = 1277.48


# ---------------- spreadsheets ----------------
POS = {'FFFF99FF': 'QB', 'FF47D359': 'RB', 'FFFFFF99': 'WR', 'FF61CBF3': 'TE', 'FFBFBFBF': 'DST', 'FFF7C7AC': 'K'}


def fill(c):
    try:
        return POS.get(c.fill.fgColor.rgb) if c.fill and c.fill.fill_type else None
    except Exception:
        return None


def txt(v):
    return re.sub(r'\s+', ' ', str(v)).strip() if v is not None else ''


def find(src, pattern):
    hits = sorted(glob.glob(os.path.join(src, '**', pattern), recursive=True))
    return hits


def drafts(src):
    out = {}
    for path in find(src, 'Draft Boards.xlsx')[:1]:
        wb = openpyxl.load_workbook(path)
        for name in wb.sheetnames:
            if not re.fullmatch(r'\d{4}', name):
                continue
            y = int(name)
            ws = wb[name]
            order = [txt(c.value) for c in ws[1]][1:]
            order = [h for h in order if h]
            rounds = []
            if order:
                for r in ws.iter_rows(min_row=2, max_row=min(ws.max_row, 24)):
                    if not isinstance(r[0].value, (int, float)):
                        continue
                    row = [{"p": txt(r[i + 1].value), "pos": fill(r[i + 1])} if r[i + 1].value else None
                           for i in range(len(order))]
                    if any(row):
                        rounds.append(row)
            trades = []
            if rounds:
                for r in ws.iter_rows(min_row=20, max_row=ws.max_row):
                    for c in r:
                        m = re.match(r'(\w+) Receives \(From (\w+)\):', txt(c.value))
                        if not m:
                            continue
                        picks, rr = [], c.row + 2
                        while rr <= ws.max_row:
                            pk, pl = ws.cell(rr, c.column).value, ws.cell(rr, c.column + 1).value
                            if (pk is None and pl is None) or 'Receives' in txt(pk):
                                break
                            picks.append([txt(pk), txt(pl)])
                            rr += 1
                        trades.append({"to": m.group(1), "from": m.group(2), "picks": picks})
            d = {"order": order, "rounds": rounds, "trades": trades}
            if not rounds and f'{y}A' in wb.sheetnames:
                wa = wb[f'{y}A']
                mgrs = [txt(c.value) for c in wa[1] if c.value]
                d["rosters"] = {m: [{"p": txt(wa.cell(r, i + 1).value), "pos": fill(wa.cell(r, i + 1))}
                                    for r in range(2, wa.max_row + 1) if wa.cell(r, i + 1).value]
                                for i, m in enumerate(mgrs)}
            if rounds or d.get("rosters"):
                out[y] = d
    return out


GROUPS = ('Quarterback', 'Running Back', 'Wide Receiver', 'Tight End', 'Kicker', 'Defense')


def recaps(src):
    out = {}
    for path in find(src, '* Draft Recap.xlsx'):
        y = int(re.match(r'(\d{4})', os.path.basename(path)).group(1))
        ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
        grid = [[txt(c) for c in r] for r in ws.iter_rows(values_only=True)]
        groups = []
        for ri, row in enumerate(grid):
            for ci, v in enumerate(row):
                if v in GROUPS and ri + 1 < len(grid) and ci < len(grid[ri + 1]) and grid[ri + 1][ci] == 'Draft Slot':
                    items = []
                    for r2 in grid[ri + 2:]:
                        if ci >= len(r2) or not r2[ci] or r2[ci] == 'Draft Slot' or r2[ci] in GROUPS:
                            break
                        items.append([r2[ci], r2[ci + 1] if ci + 1 < len(r2) else '', r2[ci + 2] if ci + 2 < len(r2) else ''])
                    groups.append({"pos": v, "items": items})
        out[y] = groups
    return out


def roster_files(src):
    files = {}
    for path in find(src, '* Rosters and Injuries.xlsx'):
        files[int(re.match(r'(\d{4})', os.path.basename(path)).group(1))] = path
    return files


def trades_and_faab(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    trades, faab = [], []
    if 'Trades' in wb.sheetnames:
        g = [[txt(c) for c in r] for r in wb['Trades'].iter_rows(values_only=True)]
        for ri, row in enumerate(g):
            for ci, v in enumerate(row):
                if not (re.search(r'\(.*(Week|Preseason).*\)', v) and ri + 1 < len(g)):
                    continue
                a = g[ri + 1][ci] if ci < len(g[ri + 1]) else ''
                b = g[ri + 1][ci + 1] if ci + 1 < len(g[ri + 1]) else ''
                ma, mb = re.match(r'(\w+) Received', a), re.match(r'(\w+) Received', b)
                if not (ma and mb):
                    continue
                ga, gb = [], []
                for r2 in g[ri + 2:]:
                    x = r2[ci] if ci < len(r2) else ''
                    y = r2[ci + 1] if ci + 1 < len(r2) else ''
                    if re.search(r'\((Week|Preseason)', x) or 'Received' in x or (not x and not y):
                        break
                    if x:
                        ga.append(x)
                    if y:
                        gb.append(y)
                trades.append({"date": v, "a": ma.group(1), "b": mb.group(1), "ag": ga, "bg": gb})
    if 'FAAB Adds' in wb.sheetnames:
        g = [[txt(c) for c in r] for r in wb['FAAB Adds'].iter_rows(values_only=True)]
        for ri, row in enumerate(g):
            for ci0, v in enumerate(row):
                if not ((v == 'Preseason' or re.match(r'Week \d+$', v)) and ri + 1 < len(g)):
                    continue
                nxt = g[ri + 1]
                ci = ci0 if ci0 < len(nxt) and nxt[ci0] == 'Team' else ci0 - 1 if ci0 > 0 and nxt[ci0 - 1] == 'Team' else None
                if ci is None:
                    continue
                for r2 in g[ri + 2:]:
                    if ci >= len(r2) or not r2[ci] or r2[ci] == 'Team' or r2[ci] == 'Preseason' or r2[ci].startswith('Week'):
                        break
                    price = num(r2[ci + 2]) if ci + 2 < len(r2) else None
                    faab.append({"wk": v, "o": r2[ci], "p": r2[ci + 1] if ci + 1 < len(r2) else '', "$": price})
    return trades, faab


def weekly(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    res = {}
    names = set(FULL.values())
    for ws in wb.worksheets:
        name = ws.title.replace('Injuries', '').strip()
        if name not in names:
            continue
        hdr = [txt(c) for c in next(ws.iter_rows(values_only=True))]
        cols = [i for i, h in enumerate(hdr) if h and i > 0]
        rows, inj = [], None
        for r in ws.iter_rows(min_row=2, values_only=True):
            r = [txt(c) for c in r]
            if r and r[0] == 'Injured':
                inj = [r[i] if i < len(r) else '' for i in cols]
            if not r or r[0] in ('Players', 'Injured', ''):
                continue
            vals = [r[i] if i < len(r) else '' for i in cols]
            if any(vals):
                rows.append([r[0]] + vals)
        last = max([i for i in range(len(cols)) if any(row[i + 1] for row in rows)], default=-1)
        res[name] = {"cols": [hdr[i] for i in cols][:last + 1], "rows": [row[:last + 2] for row in rows],
                     "inj": (inj or [])[:last + 1]}
    return res


# ---------------- ESPN ----------------
def _pair(g, a=0, b=3):
    return frozenset((g[a], g[b]))


def _oriented(g, o, a=0, sa=1, b=3, sb=4):
    """Scores of game g as (score of owner o, score of the other side)."""
    return (g[sa], g[sb]) if g[a] == o else (g[sb], g[sa])


def _fill_scores(recap_rows, espn_rows, a, sa, b, sb, where):
    """Fill null recap scores from the matching ESPN game; warn on disagreements. Returns True if anything changed."""
    by_pair = {_pair(g, a, b): g for g in espn_rows}
    changed = False
    for g in recap_rows:
        e = by_pair.get(_pair(g, a, b))
        if not e:
            continue
        es = _oriented(e, g[a], a, sa, b, sb)
        et = (e[a + 2], e[b + 2]) if e[a] == g[a] else (e[b + 2], e[a + 2])
        for idx, val in ((a + 2, et[0]), (b + 2, et[1])):
            if not g[idx] and val:
                g[idx] = val
        for idx, val in ((sa, es[0]), (sb, es[1])):
            if val is None:
                continue
            if g[idx] is None:
                g[idx] = val
                changed = True
            elif abs(g[idx] - val) > 0.5:
                print(f'WARNING: {where}: recap has {g[a]} {g[sa]} - {g[b]} {g[sb]}, '
                      f'ESPN has {g[a]} {es[0]} - {g[b]} {es[1]}; keeping the recap')
                break
    return changed


def _win_pct(t):
    gp = (t.get('w') or 0) + (t.get('l') or 0) + (t.get('t') or 0)
    return ((t.get('w') or 0) + 0.5 * (t.get('t') or 0)) / gp if gp else 0


def merge_espn(seasons, espn):
    """Merge ESPN results into seasons in place (recap is authoritative). Returns the list of weeks filled.

    Only empty spots are filled: null scores and blank team names in games the recap
    already lists (matched by owner pair), weeks the recap doesn't have at all,
    an empty playoff seeding and empty playoff brackets. Anything with an owner
    the site doesn't know (a name scripts/espn_owners.json should map) is skipped.
    """
    y = str(espn['season'])
    teams = espn.get('teams') or {}
    known = set(FULL.values())
    unknown = set()

    def ok(owners):
        bad = {o for o in owners if o not in known}
        unknown.update(bad)
        return not bad

    if y not in seasons:
        if not any(w.get('final') for w in espn.get('weeks') or []):
            print(f'Season {y} has no recap and no finished ESPN weeks yet; nothing to add')
            return []
        print(f'Season {y} has no recap yet; building it from ESPN')
        seasons[y] = {"label": "", "teams": len(teams), "stats": [], "weeks": [], "po": [],
                      "div": {}, "seed": [], "final": []}
    s = seasons[y]
    filled = []
    rs_weeks = espn.get('regularSeasonWeeks')
    weeks = {w['w']: w for w in s['weeks']}
    for ew in espn.get('weeks') or []:
        n = ew['w']
        if not ew.get('final') or (rs_weeks and n > rs_weeks) or not ew.get('g'):
            continue
        rows = [list(g) for g in ew['g'] if ok((g[0], g[3]))]
        rw = weeks.get(n)
        if rw is None or not rw['g']:
            if len(rows) < len(ew['g']):
                print(f'WARNING: {y} week {n}: skipped, ESPN has owners the site does not know')
                continue
            if rw is None:
                weeks[n] = {"w": n, "g": rows, "n": []}
            else:
                rw['g'] = rows
            filled.append(n)
        elif _fill_scores(rw['g'], rows, 0, 1, 3, 4, f'{y} week {n}'):
            filled.append(n)
    s['weeks'] = [weeks[n] for n in sorted(weeks)]

    done = espn.get('regularSeasonComplete')
    if not s['seed'] and done and teams:
        ts = list(teams.values())
        if ok(t.get('owner') for t in ts):
            seeded = sorted((t for t in ts if t.get('seed') is not None), key=lambda t: t['seed'])
            rest = sorted((t for t in ts if t.get('seed') is None),
                          key=lambda t: (-_win_pct(t), -(t.get('pf') or 0)))
            s['seed'] = [[t['owner'], t.get('name', ''), t.get('w'), t.get('l'), t.get('t'), t.get('pf'), t.get('pa')]
                         for t in seeded + rest]
        else:
            print(f'WARNING: {y} playoff seeding not filled, ESPN has owners the site does not know')

    rounds = {p['r']: p for p in s['po']}
    for ep in espn.get('playoffs') or []:
        rp = rounds.get(ep['r'])
        for k in ('wb', 'wcl', 'cl'):
            eg = [list(g) for g in ep.get(k) or []]
            if not eg:
                continue
            if rp and rp.get(k):
                _fill_scores(rp[k], [g for g in eg if ok((g[0], g[4]))], 0, 1, 4, 5,
                             f'{y} playoff round {ep["r"]} ({k})')
            elif not done:
                continue  # ESPN's bracket is only a projection until the regular season ends
            elif not ok(o for g in eg for o in (g[0], g[4])):
                print(f'WARNING: {y} playoff round {ep["r"]} ({k}) not filled, ESPN has owners the site does not know')
            else:
                if rp is None:
                    rp = rounds[ep['r']] = {"r": ep['r'], "nfl": ep.get('nfl')}
                rp[k] = eg
    s['po'] = [rounds[r] for r in sorted(rounds)]
    if unknown:
        print(f'::warning::ESPN owners not known to the site: {", ".join(sorted(unknown))}. '
              f'Their games were skipped; map them in scripts/espn_owners.json')
    return filled


def main(src, out, espn_path=None):
    recap_files = find(src, '* Season.docx')
    if not recap_files:
        sys.exit(f'No "<year> Season.docx" files found under {src}')
    seasons = {}
    for f in recap_files:
        m = re.match(r'(\d{4}) Season\.docx$', os.path.basename(f))
        if m:
            seasons[m.group(1)] = parse_season(f)
    fix_known_typos(seasons)
    rf = roster_files(src)
    moves_year = max((y for y, p in rf.items() if 'Trades' in openpyxl.load_workbook(p, read_only=True).sheetnames), default=None)
    trades, faab = trades_and_faab(rf[moves_year]) if moves_year else ([], [])
    full = {v: k for k, v in FULL.items()}
    data = {
        "full": full, "seasons": seasons, "champ2015": "Justin",
        "drafts": drafts(src), "recap": recaps(src),
        "movesYear": moves_year, "trades2026": trades, "faab2026": faab,
        "weekly": {y: weekly(p) for y, p in sorted(rf.items(), reverse=True)},
    }
    if espn_path:
        try:
            with open(espn_path, encoding='utf-8') as fh:
                espn = json.load(fh)
            merged = copy.deepcopy(seasons)  # only keep the merge if it all works
            filled = merge_espn(merged, espn)
            seasons.clear()
            seasons.update(merged)
            data["espn"] = {"season": espn['season'], "fetched": espn.get('fetched'), "weeksFromEspn": filled}
            print(f'ESPN {espn["season"]}: filled weeks {filled or "none"}')
        except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
            print(f'::warning::Could not use ESPN results from {espn_path}: {e!r}; building from the recaps only')
    games = sum(len(w['g']) for s in seasons.values() for w in s['weeks'])
    if games < 500:
        sys.exit(f'Only {games} games found; refusing to overwrite {out}')
    if 'espn' in data:
        # Don't republish the site just because ESPN was checked again: if nothing
        # else changed since the last build, keep the last fetch time.
        try:
            with open(out, encoding='utf-8') as fh:
                old = json.load(fh)
            new = json.loads(json.dumps(data, ensure_ascii=False))
            if old.get('espn') and {**old, 'espn': {**old['espn'], 'fetched': None}} == \
                    {**new, 'espn': {**new['espn'], 'fetched': None}}:
                data['espn']['fetched'] = old['espn']['fetched']
        except (OSError, ValueError, AttributeError):
            pass
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(',', ':'))
    print(f'Wrote {out}: {len(seasons)} seasons, {games} regular-season games')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Rebuild data.json from the league history folder.')
    ap.add_argument('src', help='league history folder')
    ap.add_argument('out', nargs='?', default='data.json')
    ap.add_argument('--espn', help='espn.json from scripts/fetch_espn.py (optional)')
    a = ap.parse_args()
    main(a.src, a.out, a.espn)
