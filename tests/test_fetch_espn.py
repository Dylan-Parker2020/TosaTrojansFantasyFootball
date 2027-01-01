"""Tests for scripts/fetch_espn.py. Run: python3 -m unittest discover -s tests"""
import contextlib
import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import fetch_espn  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "espn_league_2026.json")
SCRIPT = os.path.join(ROOT, "scripts", "fetch_espn.py")


def load_fixture():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


class TestMapping(unittest.TestCase):
    def setUp(self):
        self.data = load_fixture()
        self.out, self.unmatched = quiet(fetch_espn.transform, self.data, {})

    def test_contract_keys(self):
        self.assertEqual(set(self.out), {"season", "fetched", "regularSeasonWeeks", "teams",
                                         "weeks", "playoffs", "regularSeasonComplete"})
        self.assertEqual(self.out["season"], 2026)
        self.assertEqual(self.out["regularSeasonWeeks"], 14)
        self.assertEqual(len(self.out["teams"]), 16)
        for t in self.out["teams"].values():
            self.assertEqual(set(t), {"owner", "name", "seed", "w", "l", "t", "pf", "pa"})

    def test_full_name_beats_first_name(self):
        owners = {t["name"]: t["owner"] for t in self.out["teams"].values()}
        self.assertEqual(owners["Jacobs and Allen Law Firm"], "Adam")   # Adam Justin
        self.assertEqual(owners["Tosa Underdogs"], "Justin")            # Justin Steinike
        self.assertEqual(owners["MAWK"], "Dylan")

    def test_location_nickname_fallback(self):
        names = {t["owner"]: t["name"] for t in self.out["teams"].values()}
        self.assertEqual(names["Grady"], "Bruh Squad")

    def test_unmatched_falls_back_and_warns(self):
        self.assertEqual(len(self.unmatched), 1)
        self.assertIn("Cal", self.unmatched[0])
        self.assertEqual(self.out["teams"]["5"]["owner"], "Cal")

    def test_game_row_shape_and_rounding(self):
        row = self.out["weeks"][0]["g"][0]
        self.assertEqual(row, ["Nolan", 60.92, "Cook\u2019n Purdy Good",
                               "Brady", 151.7, "T-Dub Krunchers"])
        data = copy.deepcopy(self.data)
        data["schedule"][0]["home"]["totalPoints"] = 60.91999999
        out, _ = quiet(fetch_espn.transform, data, {})
        self.assertEqual(out["weeks"][0]["g"][0][1], 60.92)

    def test_byes_skipped(self):
        data = copy.deepcopy(self.data)
        g = data["schedule"][0]
        del g["away"]
        out, _ = quiet(fetch_espn.transform, data, {})
        self.assertEqual(len(out["weeks"][0]["g"]), 7)
        self.assertTrue(out["weeks"][0]["final"])


class TestFinalWeeks(unittest.TestCase):
    def test_final_and_nonfinal(self):
        out, _ = quiet(fetch_espn.transform, load_fixture(), {})
        self.assertEqual([w["w"] for w in out["weeks"]], list(range(1, 15)))
        self.assertTrue(all(w["final"] for w in out["weeks"][:13]))
        w14 = out["weeks"][13]
        self.assertFalse(w14["final"])
        self.assertEqual(len(w14["g"]), 8)
        for g in w14["g"]:
            self.assertIsNone(g[1])
            self.assertIsNone(g[4])
        self.assertFalse(out["regularSeasonComplete"])

    def test_one_undecided_game_makes_week_nonfinal(self):
        data = load_fixture()
        for g in data["schedule"]:
            if g["matchupPeriodId"] == 3:
                g["winner"] = "UNDECIDED"
                break
        out, _ = quiet(fetch_espn.transform, data, {})
        self.assertFalse(out["weeks"][2]["final"])
        self.assertTrue(all(r[1] is None for r in out["weeks"][2]["g"]))

    def test_complete_when_all_final(self):
        data = load_fixture()
        for g in data["schedule"]:
            if g["matchupPeriodId"] == 14:
                g["winner"] = "HOME"
        out, _ = quiet(fetch_espn.transform, data, {})
        self.assertTrue(out["regularSeasonComplete"])
        self.assertIsNotNone(out["weeks"][13]["g"][0][1])


class TestOverrides(unittest.TestCase):
    def test_override_by_team_id_and_display_name(self):
        data = load_fixture()
        out, unmatched = quiet(fetch_espn.transform, data, {"5": "Calvin"})
        self.assertEqual(out["teams"]["5"]["owner"], "Calvin")
        self.assertEqual(unmatched, [])
        out, unmatched = quiet(fetch_espn.transform, data, {"calvind": "Calvin"})
        self.assertEqual(out["teams"]["5"]["owner"], "Calvin")
        # override wins over the built-in table
        out, _ = quiet(fetch_espn.transform, data, {"1": "Dalen"})
        self.assertEqual(out["teams"]["1"]["owner"], "Dalen")
        self.assertTrue(any(r[0] == "Dalen" or r[3] == "Dalen"
                            for r in out["weeks"][0]["g"]))

    def test_load_overrides_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "o.json")
            with open(p, "w") as f:
                json.dump({"5": "Calvin", "bad": 3}, f)
            self.assertEqual(fetch_espn.load_overrides(p), {"5": "Calvin"})
            self.assertEqual(fetch_espn.load_overrides(os.path.join(d, "missing.json")), {})

    def test_repo_override_file_is_valid(self):
        with open(os.path.join(ROOT, "scripts", "espn_owners.json")) as f:
            data = json.load(f)
        self.assertIsInstance(data, dict)
        known = {"Adam", "Alex", "Ben", "Brady", "Calvin", "Collin", "Colton", "Dylan", "Grady",
                 "Justin", "Mark", "Nolan", "Quinn", "Rece", "Trevor", "Tyler", "Dalen"}
        for k, v in data.items():
            self.assertIn(v, known, k)

    def setUp(self):
        self.out, _ = quiet(fetch_espn.transform, load_fixture(), {})

    def test_rounds_and_keys(self):
        po = self.out["playoffs"]
        self.assertEqual([(r["r"], r["nfl"]) for r in po], [(1, 15), (2, 16), (3, 17)])
        self.assertEqual([len(po[0][k]) for k in ("wb", "wcl", "cl")], [4, 0, 4])
        self.assertEqual([len(po[1][k]) for k in ("wb", "wcl", "cl")], [2, 2, 4])
        self.assertEqual([len(po[2][k]) for k in ("wb", "wcl", "cl")], [1, 3, 4])

    def test_row_shape_seeds_and_order(self):
        r1 = self.out["playoffs"][0]["wb"]
        self.assertEqual([(g[3], g[7]) for g in r1], [(8, 1), (5, 4), (6, 3), (7, 2)])
        self.assertEqual(r1[0][:4], ["Brady", None, "T-Dub Krunchers", 8])
        self.assertEqual(len(r1[0]), 8)
        self.assertTrue(all(g[1] is None and g[5] is None for g in r1))
        r2 = self.out["playoffs"][1]["wb"]
        self.assertEqual([(g[3], g[7]) for g in r2], [(4, 1), (3, 2)])

    def test_other_tier_goes_to_cl_and_decided_scores_kept(self):
        data = load_fixture()
        for g in data["schedule"]:
            if g["matchupPeriodId"] == 15 and g["playoffTierType"] == "LOSERS_CONSOLATION_LADDER":
                g["playoffTierType"] = "SOMETHING_NEW"
            if g["matchupPeriodId"] == 15 and g["playoffTierType"] == "WINNERS_BRACKET":
                g["winner"] = "HOME"
                g["home"]["totalPoints"] = 101.234
        out, _ = quiet(fetch_espn.transform, data, {})
        self.assertEqual(len(out["playoffs"][0]["cl"]), 4)
        self.assertEqual(out["playoffs"][0]["wb"][0][5], 101.23)

    def test_missing_seed_is_null(self):
        data = load_fixture()
        for t in data["teams"]:
            t.pop("playoffSeed", None)
        out, _ = quiet(fetch_espn.transform, data, {})
        self.assertTrue(all(t["seed"] is None for t in out["teams"].values()))
        self.assertTrue(all(g[3] is None and g[7] is None for g in out["playoffs"][0]["wb"]))


class TestCli(unittest.TestCase):
    def run_script(self, args, env_extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith("ESPN_")}
        env.update(env_extra)
        return subprocess.run([sys.executable, SCRIPT] + args, env=env,
                              capture_output=True, text=True)

    def test_missing_league_id_exits_0_without_writing(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "espn.json")
            p = self.run_script([out], {})
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("ESPN_LEAGUE_ID", p.stdout)
            self.assertFalse(os.path.exists(out))

    def test_fixture_run_masks_secrets(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "espn.json")
            p = self.run_script([out, "--fixture", FIXTURE],
                                {"ESPN_S2": "SECRETS2VALUE", "ESPN_SWID": "{SWIDVAL}"})
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("::add-mask::SECRETS2VALUE", p.stdout)
            self.assertIn("::add-mask::{SWIDVAL}", p.stdout)
            self.assertEqual(p.stdout.count("SECRETS2VALUE"), 1)
            with open(out, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["season"], 2026)

    def test_auth_error_exits_nonzero(self):
        def boom(*a, **k):
            raise fetch_espn.EspnAuthError("private or cookies expired")
        with mock.patch.dict(os.environ, {"ESPN_LEAGUE_ID": "1"}), \
                mock.patch.object(fetch_espn, "fetch_league", boom), \
                tempfile.TemporaryDirectory() as d:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = fetch_espn.main([os.path.join(d, "espn.json")])
            self.assertNotEqual(rc, 0)
            self.assertIn("cookies", buf.getvalue())

    def test_http_403_raises_auth_error(self):
        class Resp:
            status_code = 403
            text = ""
        with mock.patch("requests.get", return_value=Resp()):
            with self.assertRaises(fetch_espn.EspnAuthError):
                fetch_espn.fetch_league("1", 2026, "s2", "swid")

    def test_default_season(self):
        import datetime as dt
        self.assertEqual(fetch_espn.default_season(dt.date(2026, 12, 31)), 2026)
        self.assertEqual(fetch_espn.default_season(dt.date(2027, 1, 5)), 2026)
        self.assertEqual(fetch_espn.default_season(dt.date(2027, 8, 1)), 2027)


if __name__ == "__main__":
    unittest.main()
