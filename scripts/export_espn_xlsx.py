"""Turn espn.json (from scripts/fetch_espn.py) into a spreadsheet of ESPN's results.

Usage: python scripts/export_espn_xlsx.py espn.json [output folder, default exports]

Writes "<output folder>/<season> ESPN Results.xlsx" with a Standings sheet, one
"Week N" sheet per week laid out like the recap matchup tables, and a Playoffs
sheet. Weeks that aren't final yet show the matchups with blank scores.
"""
import io
import json
import os
import re
import sys
import zipfile

import openpyxl
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

BOLD = Font(bold=True)
NUM = '0.00'
ROUNDS = {1: 'Round 1', 2: 'Semifinals', 3: 'Championship'}
KINDS = (('wb', "Winner's bracket"), ('wcl', "Winner's consolation"), ('cl', 'Consolation'))


def header(ws, row, labels):
    for i, v in enumerate(labels, 1):
        c = ws.cell(row, i, v)
        c.font = BOLD
        c.alignment = Alignment(horizontal='center')


def put(ws, row, values, num_cols=(), int_cols=()):
    for i, v in enumerate(values, 1):
        c = ws.cell(row, i, v)
        if i in num_cols and isinstance(v, (int, float)):
            c.number_format = NUM
        elif i in int_cols and isinstance(v, (int, float)):
            c.number_format = '0'


def widths(ws):
    for col in ws.columns:
        longest = max((len(str(c.value)) for c in col if c.value is not None), default=0)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(longest + 2, 6), 40)


def num(v):
    return float(v) if isinstance(v, (int, float)) else None


def standings(wb, espn):
    ws = wb.active
    ws.title = 'Standings'
    header(ws, 1, ['Seed', 'Owner', 'Team', 'W', 'L', 'T', 'PF', 'PA'])
    teams = list((espn.get('teams') or {}).values())

    def pct(t):
        gp = (t.get('w') or 0) + (t.get('l') or 0) + (t.get('t') or 0)
        return ((t.get('w') or 0) + 0.5 * (t.get('t') or 0)) / gp if gp else 0

    teams.sort(key=lambda t: (t.get('seed') is None, t.get('seed') or 0, -pct(t), -(t.get('pf') or 0)))
    for r, t in enumerate(teams, 2):
        put(ws, r, [t.get('seed'), t.get('owner'), t.get('name'), t.get('w'), t.get('l'), t.get('t'),
                    num(t.get('pf')), num(t.get('pa'))], num_cols=(7, 8), int_cols=(1, 4, 5, 6))
    ws.freeze_panes = 'A2'
    widths(ws)


def week_sheet(wb, wk):
    ws = wb.create_sheet(f'Week {wk["w"]}')
    final = wk.get('final')
    header(ws, 1, ['Owner', 'Team', 'Score', 'vs', 'Score', 'Team', 'Owner'])
    for r, g in enumerate(wk.get('g') or [], 2):
        a, sa, ta, b, sb, tb = g
        put(ws, r, [a, ta, num(sa) if final else None, 'vs', num(sb) if final else None, tb, b], num_cols=(3, 5))
        ws.cell(r, 4).alignment = Alignment(horizontal='center')
    if not final:
        ws.cell(len(wk.get('g') or []) + 3, 1, 'Not final yet').font = Font(italic=True)
    widths(ws)


def playoffs(wb, espn):
    ws = wb.create_sheet('Playoffs')
    row = 1
    for p in sorted(espn.get('playoffs') or [], key=lambda p: p.get('r', 0)):
        ws.cell(row, 1, f'{ROUNDS.get(p.get("r"), "Round %s" % p.get("r"))} (NFL Week {p.get("nfl")})').font = Font(bold=True, size=13)
        row += 1
        for k, label in KINDS:
            games = p.get(k) or []
            if not games:
                continue
            ws.cell(row, 1, label).font = Font(bold=True, italic=True)
            row += 1
            header(ws, row, ['Seed', 'Owner', 'Team', 'Score', 'vs', 'Score', 'Team', 'Owner', 'Seed'])
            row += 1
            for g in games:
                a, sa, ta, da, b, sb, tb, db = g
                put(ws, row, [da, a, ta, num(sa), 'vs', num(sb), tb, b, db], num_cols=(4, 6), int_cols=(1, 9))
                ws.cell(row, 5).alignment = Alignment(horizontal='center')
                row += 1
        row += 1
    if row == 1:
        ws.cell(1, 1, 'No playoff games yet').font = Font(italic=True)
    widths(ws)


def save_stable(wb, path):
    """Save so the same results always give the same bytes (no timestamps), so the
    weekly job only commits the file when ESPN's results actually change."""
    buf = io.BytesIO()
    wb.save(buf)
    stamp = '2000-01-01T00:00:00Z'
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as src, \
            zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == 'docProps/core.xml':
                data = re.sub(rb'(<dcterms:(?:created|modified)[^>]*>)[^<]*', rb'\g<1>' + stamp.encode(), data)
            zi = zipfile.ZipInfo(info.filename, date_time=(2000, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = info.external_attr
            dst.writestr(zi, data)


def main(src, out_dir='exports'):
    with open(src, encoding='utf-8') as fh:
        espn = json.load(fh)
    wb = openpyxl.Workbook()
    standings(wb, espn)
    for wk in sorted(espn.get('weeks') or [], key=lambda w: w['w']):
        week_sheet(wb, wk)
    playoffs(wb, espn)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f'{espn["season"]} ESPN Results.xlsx')
    save_stable(wb, path)
    print(f'Wrote {path}')
    return path


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'exports')
