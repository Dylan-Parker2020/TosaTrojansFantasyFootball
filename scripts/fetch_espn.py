#!/usr/bin/env python3
"""Fetch the current ESPN fantasy football season and write espn.json.

Usage:
    python scripts/fetch_espn.py espn.json
    python scripts/fetch_espn.py espn.json --fixture tests/fixtures/espn_league_2026.json

Environment:
    ESPN_LEAGUE_ID  required (if missing the script exits 0 without writing anything)
    ESPN_S2         optional cookie "espn_s2" (private leagues)
    ESPN_SWID       optional cookie "SWID"   (private leagues)
    ESPN_SEASON     optional; default = this year if month >= 8, else last year

Output shape is the contract in COORD.md (read by scripts/build_data.py).

Bracket ordering (documented choice):
  * Inside every playoff row the team with the LARGER seed number goes first
    (a = worse seed), matching the existing rows in data.json (e.g. [Brady 8, Nolan 1]).
  * Winners bracket ("wb") rows are ordered by the league's fixed layout
    (8v1),(5v4),(6v3),(7v2): each seed gets a slot 0..3 from
    [[1,8],[4,5],[3,6],[2,7]] and a game sorts by the smallest slot of its two
    teams, so later rounds keep the 8/1-5/4 side first.
  * "wcl" and "cl" rows are ordered by the smaller seed number ascending.
  * Games whose seeds are unknown sort last, in ESPN's order.
"""
import argparse
import datetime as _dt
import json
import os
import sys
import time

API = ("https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/{season}"
       "/segments/0/leagues/{league}")
VIEWS = ["mTeam", "mMatchupScore", "mSettings", "mStandings"]
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

# ESPN "First Last" -> first-name key used on the site.
OWNER_NAMES = {
    "Adam Justin": "Adam", "Alex Ho": "Alex", "Ben Acker": "Ben",
    "Brady Ingbretson": "Brady", "Calvin Dong": "Calvin", "Collin Jacobi": "Collin",
    "Colton Scharf": "Colton", "Dylan Parker": "Dylan", "Grady Lakatos": "Grady",
    "Justin Steinike": "Justin", "Mark Schaefer": "Mark", "Nolan Burke": "Nolan",
    "Quinn Raue": "Quinn", "Rece Cepican": "Rece", "Trevor Kuhl": "Trevor",
    "Tyler Piek": "Tyler", "Dalen Tucker": "Dalen",
}
SITE_KEYS = set(OWNER_NAMES.values())
OVERRIDE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "espn_owners.json")

WB_LAYOUT = [[1, 8], [4, 5], [3, 6], [2, 7]]
WB_SLOT = {seed: i for i, pair in enumerate(WB_LAYOUT) for seed in pair}


class EspnAuthError(Exception):
    pass


# --------------------------------------------------------------------------- helpers
def default_season(today=None):
    today = today or _dt.date.today()
    return today.year if today.month >= 8 else today.year - 1


def r2(x):
    if x is None:
        return None
    try:
        return round(float(x), 2)
    except (TypeError, ValueError):
        return None


def norm(s):
    return " ".join(str(s or "").replace("\u2019", "'").split()).lower()


def team_name(team):
    name = (team.get("name") or "").strip()
    if not name:
        name = " ".join(p for p in [(team.get("location") or "").strip(),
                                    (team.get("nickname") or "").strip()] if p)
    return name or team.get("abbrev") or "Team %s" % team.get("id")


def load_overrides(path=OVERRIDE_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
    except FileNotFoundError:
        return {}
    except (ValueError, AttributeError) as e:
        print("WARNING: could not read %s (%s); ignoring it." % (path, e))
        return {}


# --------------------------------------------------------------------------- network
def fetch_league(league_id, season, s2=None, swid=None, retries=4):
    """Return the parsed league JSON. Never logs cookies or the full URL with them."""
    url = API.format(season=season, league=league_id)
    params = [("view", v) for v in VIEWS]
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    cookies = {}
    if s2:
        cookies["espn_s2"] = s2
    if swid:
        cookies["SWID"] = swid
    try:
        import requests  # noqa: F401
        have_requests = True
    except ImportError:
        have_requests = False

    last_err = None
    for attempt in range(retries + 1):
        status, body = None, None
        try:
            if have_requests:
                import requests
                resp = requests.get(url, params=params, headers=headers,
                                    cookies=cookies, timeout=30, allow_redirects=False)
                status, body = resp.status_code, resp.text
            else:
                import urllib.error
                import urllib.parse
                import urllib.request
                h = dict(headers)
                if cookies:
                    h["Cookie"] = "; ".join("%s=%s" % kv for kv in cookies.items())
                req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                                             headers=h)
                try:
                    with urllib.request.urlopen(req, timeout=30) as r:
                        status, body = r.status, r.read().decode("utf-8")
                except urllib.error.HTTPError as e:
                    status, body = e.code, ""
        except Exception as e:  # connection errors: retry
            last_err = "network error: %s" % type(e).__name__
            status = None

        if status in (401, 403):
            raise EspnAuthError(
                "ESPN returned HTTP %d. The league is private or the ESPN_S2/ESPN_SWID "
                "cookies are missing or expired. Log in to fantasy.espn.com in a browser, "
                "re-copy the espn_s2 and SWID cookies, and update the repository secrets."
                % status)
        if status is not None and 300 <= status < 400:
            # ESPN redirects to a login page for private leagues without cookies.
            raise EspnAuthError(
                "ESPN redirected the request (HTTP %d), which usually means the league is "
                "private or the ESPN_S2/ESPN_SWID cookies expired and must be re-copied."
                % status)
        if status == 200:
            try:
                data = json.loads(body)
            except ValueError:
                raise RuntimeError("ESPN returned HTTP 200 but the body was not JSON.")
            if isinstance(data, list):  # some ESPN endpoints wrap the league in a list
                data = data[0] if data else {}
            return data
        if status == 404:
            raise RuntimeError("ESPN returned HTTP 404: league %s / season %s not found. "
                               "Check ESPN_LEAGUE_ID and ESPN_SEASON." % (league_id, season))
        if status is not None and status != 429 and status < 500:
            raise RuntimeError("ESPN returned unexpected HTTP %d." % status)
        if status is not None:
            last_err = "HTTP %d" % status
        if attempt < retries:
            wait = 2 ** attempt * 2
            print("ESPN request failed (%s); retrying in %ds..." % (last_err, wait))
            time.sleep(wait)
    raise RuntimeError("ESPN request failed after %d attempts (%s)." % (retries + 1, last_err))


# --------------------------------------------------------------------------- mapping
def build_owner_map(data, overrides=None):
    """Return ({teamId(str): siteOwner}, [unmatched descriptions])."""
    overrides = overrides if overrides is not None else {}
    members = {}
    for m in data.get("members") or []:
        if isinstance(m, dict) and m.get("id") is not None:
            members[str(m["id"])] = m
    full_lookup = {norm(k): v for k, v in OWNER_NAMES.items()}
    first_lookup = {norm(v): v for v in SITE_KEYS}
    over_norm = {norm(k): v for k, v in overrides.items()}

    result, unmatched = {}, []
    for t in data.get("teams") or []:
        tid = str(t.get("id"))
        owner_ids = []
        if t.get("primaryOwner"):
            owner_ids.append(str(t["primaryOwner"]))
        for o in t.get("owners") or []:
            oid = str(o.get("id") if isinstance(o, dict) else o)
            if oid not in owner_ids:
                owner_ids.append(oid)
        owner_members = [members[o] for o in owner_ids if o in members]
        tname = team_name(t)

        # 1) override file: team id, member displayName, member id, team name
        keys = [tid] + [m.get("displayName") for m in owner_members] + owner_ids + [tname]
        chosen = None
        for k in keys:
            if k is None:
                continue
            if str(k) in overrides:
                chosen = overrides[str(k)]
                break
            if norm(k) in over_norm:
                chosen = over_norm[norm(k)]
                break
        # 2) full-name table
        if not chosen:
            for m in owner_members:
                full = "%s %s" % (m.get("firstName") or "", m.get("lastName") or "")
                if norm(full) in full_lookup:
                    chosen = full_lookup[norm(full)]
                    break
        # 3) fallback: member first name (exact site key if it matches one)
        if not chosen:
            m = owner_members[0] if owner_members else {}
            first = (m.get("firstName") or "").strip()
            chosen = first_lookup.get(norm(first)) or first or m.get("displayName") \
                or "Team %s" % tid
            desc = "team id %s %r (owner %s %s, displayName %r) -> %r" % (
                tid, tname, m.get("firstName"), m.get("lastName"), m.get("displayName"),
                chosen)
            unmatched.append(desc)
        result[tid] = chosen
    return result, unmatched


def _side(side):
    if not isinstance(side, dict) or side.get("teamId") is None:
        return None
    return str(side["teamId"]), side.get("totalPoints")


def _bracket_key(tier):
    tier = (tier or "").upper()
    if tier == "WINNERS_BRACKET":
        return "wb"
    if tier == "WINNERS_CONSOLATION_LADDER":
        return "wcl"
    return "cl"


def transform(data, overrides=None, now=None):
    settings = data.get("settings") or {}
    sched_settings = settings.get("scheduleSettings") or {}
    status = data.get("status") or {}
    schedule = [g for g in (data.get("schedule") or []) if isinstance(g, dict)]

    reg_weeks = sched_settings.get("matchupPeriodCount")
    if not isinstance(reg_weeks, int) or reg_weeks <= 0:
        none_periods = [g.get("matchupPeriodId") for g in schedule
                        if (g.get("playoffTierType") or "NONE") == "NONE"
                        and isinstance(g.get("matchupPeriodId"), int)]
        reg_weeks = max(none_periods) if none_periods else 0
        print("WARNING: settings.scheduleSettings.matchupPeriodCount missing; "
              "using %d regular-season weeks." % reg_weeks)

    owners, unmatched = build_owner_map(data, overrides)
    teams_raw = {str(t.get("id")): t for t in data.get("teams") or []}
    names = {tid: team_name(t) for tid, t in teams_raw.items()}
    seeds = {}
    for tid, t in teams_raw.items():
        s = t.get("playoffSeed")
        seeds[tid] = s if isinstance(s, int) and s > 0 else None

    teams_out = {}
    for tid, t in teams_raw.items():
        ov = ((t.get("record") or {}).get("overall") or {})
        teams_out[tid] = {
            "owner": owners.get(tid), "name": names[tid], "seed": seeds[tid],
            "w": int(ov.get("wins") or 0), "l": int(ov.get("losses") or 0),
            "t": int(ov.get("ties") or 0),
            "pf": r2(ov.get("pointsFor")) or 0.0, "pa": r2(ov.get("pointsAgainst")) or 0.0,
        }

    def who(tid):
        return owners.get(tid, "Team %s" % tid), names.get(tid, "Team %s" % tid)

    by_period = {}
    for g in schedule:
        p = g.get("matchupPeriodId")
        if isinstance(p, int):
            by_period.setdefault(p, []).append(g)

    # ---- regular season
    weeks = []
    for p in range(1, reg_weeks + 1):
        games = [g for g in by_period.get(p, []) if _side(g.get("home")) and _side(g.get("away"))]
        final = bool(games) and all((g.get("winner") or "UNDECIDED") != "UNDECIDED"
                                    for g in games)
        rows = []
        for g in games:
            (ht, hs), (at, as_) = _side(g["home"]), _side(g["away"])
            ho, hn = who(ht)
            ao, an = who(at)
            rows.append([ho, r2(hs) if final else None, hn,
                         ao, r2(as_) if final else None, an])
        weeks.append({"w": p, "final": final, "g": rows})

    # ---- playoffs
    matchup_periods = sched_settings.get("matchupPeriods") or {}
    playoffs = []
    for r, p in enumerate(sorted(k for k in by_period if k > reg_weeks), start=1):
        nfl = p
        sp = matchup_periods.get(str(p))
        if isinstance(sp, list) and sp and all(isinstance(x, int) for x in sp):
            nfl = max(sp)
        rnd = {"r": r, "nfl": nfl, "wb": [], "wcl": [], "cl": []}
        keyed = {"wb": [], "wcl": [], "cl": []}
        for idx, g in enumerate(by_period[p]):
            h, a = _side(g.get("home")), _side(g.get("away"))
            if not h or not a:
                continue  # playoff bye
            decided = (g.get("winner") or "UNDECIDED") != "UNDECIDED"
            sides = []
            for tid, pts in (h, a):
                o, n = who(tid)
                sides.append((seeds.get(tid), [o, r2(pts) if decided else None, n,
                                               seeds.get(tid)]))
            # larger seed number first (unknown seeds keep ESPN home/away order)
            if sides[0][0] is not None and sides[1][0] is not None and sides[0][0] < sides[1][0]:
                sides.reverse()
            row = sides[0][1] + sides[1][1]
            bk = _bracket_key(g.get("playoffTierType"))
            known = [s for s, _ in sides if s is not None]
            if bk == "wb":
                slots = [WB_SLOT[s] for s in known if s in WB_SLOT]
                key = (0, min(slots), min(known)) if slots else (1, 99, idx)
            else:
                key = (0, min(known), 0) if known else (1, 99, idx)
            keyed[bk].append((key, idx, row))
        for bk in keyed:
            rnd[bk] = [row for _, _, row in sorted(keyed[bk])]
        playoffs.append(rnd)

    season = data.get("seasonId")
    return {
        "season": season,
        "fetched": (now or _dt.datetime.now(_dt.timezone.utc)).replace(microsecond=0).isoformat(),
        "regularSeasonWeeks": reg_weeks,
        "teams": teams_out,
        "weeks": weeks,
        "playoffs": playoffs,
        "regularSeasonComplete": bool(weeks) and all(w["final"] for w in weeks),
    }, unmatched


# --------------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out", help="output path, e.g. espn.json")
    ap.add_argument("--fixture", help="read a saved ESPN API response instead of the network")
    args = ap.parse_args(argv)

    s2 = os.environ.get("ESPN_S2", "").strip()
    swid = os.environ.get("ESPN_SWID", "").strip()
    for secret in (s2, swid):
        if secret:
            print("::add-mask::%s" % secret)

    league_id = os.environ.get("ESPN_LEAGUE_ID", "").strip()
    season_env = os.environ.get("ESPN_SEASON", "").strip()
    try:
        season = int(season_env) if season_env else default_season()
    except ValueError:
        print("ESPN_SEASON=%r is not a year." % season_env)
        return 2

    if args.fixture:
        with open(args.fixture, encoding="utf-8") as f:
            data = json.load(f)
        print("Read ESPN data from fixture %s" % args.fixture)
    else:
        if not league_id:
            print("ESPN_LEAGUE_ID is not set; skipping the ESPN fetch (no %s written). "
                  "Add the ESPN_LEAGUE_ID repository secret to enable it." % args.out)
            return 0
        print("Fetching ESPN league %s, season %d (cookies: %s)" % (
            league_id, season, "yes" if (s2 and swid) else "no"))
        try:
            data = fetch_league(league_id, season, s2 or None, swid or None)
        except EspnAuthError as e:
            print("ERROR: %s" % e)
            return 1
        except RuntimeError as e:
            print("ERROR: %s" % e)
            return 1

    if data.get("seasonId") is None:
        data["seasonId"] = season
    out, unmatched = transform(data, load_overrides())
    if unmatched:
        print("WARNING: %d ESPN team(s) did not match a known owner; add them to "
              "scripts/espn_owners.json as {\"<team id or displayName>\": \"FirstName\"}:"
              % len(unmatched))
        for u in unmatched:
            print("  - " + u)

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    done = sum(1 for w in out["weeks"] if w["final"])
    print("Wrote %s: season %s, %d teams, %d/%d regular-season weeks final, %d playoff "
          "round(s), regularSeasonComplete=%s" % (
              args.out, out["season"], len(out["teams"]), done, out["regularSeasonWeeks"],
              len(out["playoffs"]), out["regularSeasonComplete"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
