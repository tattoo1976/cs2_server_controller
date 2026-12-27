import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import new_season
import player_elo
import player_stats
from test_support import isolate_data_files, restore_data_files


def setUpModule() -> None:
    isolate_data_files()


def tearDownModule() -> None:
    restore_data_files()


class PersistenceTests(unittest.TestCase):
    def test_load_stats_supports_legacy_layout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            stats_path = Path(td) / "player_stats.json"
            stats_path.write_text(
                json.dumps({"ALICE": {"wins": 3, "losses": 1}}, ensure_ascii=False),
                encoding="utf-8",
            )
            with mock.patch.object(player_stats, "PLAYER_STATS_FILE", str(stats_path)):
                player_stats.PLAYER_STATS.clear()
                player_stats.load_stats()
                self.assertEqual(player_stats.PLAYER_STATS["ALICE"]["wins"], 3)

    def test_save_stats_writes_schema_layout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            stats_path = Path(td) / "player_stats.json"
            with mock.patch.object(player_stats, "PLAYER_STATS_FILE", str(stats_path)):
                player_stats.PLAYER_STATS.clear()
                player_stats.PLAYER_STATS["ALICE"] = {"wins": 1, "losses": 0}
                player_stats.save_stats()
            payload = json.loads(stats_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema_version"], player_stats.PLAYER_STATS_SCHEMA_VERSION)
            self.assertIn("ALICE", payload["players"])

    def test_load_elo_supports_legacy_layout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            elo_path = Path(td) / "player_elo.json"
            elo_path.write_text(json.dumps({"ALICE": 1200}), encoding="utf-8")
            with mock.patch.object(player_elo, "PLAYER_ELO_FILE", str(elo_path)):
                player_elo.PLAYER_ELO.clear()
                player_elo.load_elo()
                self.assertEqual(player_elo.PLAYER_ELO["ALICE"], 1200)

    def test_save_elo_writes_schema_layout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            elo_path = Path(td) / "player_elo.json"
            with mock.patch.object(player_elo, "PLAYER_ELO_FILE", str(elo_path)):
                player_elo.PLAYER_ELO.clear()
                player_elo.PLAYER_ELO["ALICE"] = 1100
                player_elo.save_elo()
            payload = json.loads(elo_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema_version"], player_elo.PLAYER_ELO_SCHEMA_VERSION)
            self.assertEqual(payload["ratings"]["ALICE"], 1100)

    def test_load_targets_normalizes_uppercase_keys(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            targets_path = Path(td) / "targets.json"
            targets_path.write_text(
                json.dumps({"tattoo": "[U:1:6111605]"}, ensure_ascii=False),
                encoding="utf-8",
            )
            with mock.patch.object(player_stats, "TARGETS_FILE", str(targets_path)):
                player_stats.TARGETS.clear()
                player_stats.load_targets()
                self.assertIn("TATTOO", player_stats.TARGETS)

    def test_update_elo_flat_formula_moves_everyone_by_k(self) -> None:
        with mock.patch.object(player_elo, "ELO_FORMULA", player_elo.ELO_FORMULA_FLAT),                 mock.patch.object(player_elo, "save_elo"),                 mock.patch.dict(player_elo.PLAYER_ELO, {"A": 1200, "B": 800}, clear=True):
            player_elo.update_elo("CT", ["A"], ["B"])
            self.assertEqual(player_elo.PLAYER_ELO, {"A": 1225, "B": 775})

    def test_update_elo_expected_formula_scales_by_win_probability(self) -> None:
        with mock.patch.object(player_elo, "ELO_FORMULA", player_elo.ELO_FORMULA_EXPECTED),                 mock.patch.object(player_elo, "save_elo"),                 mock.patch.dict(player_elo.PLAYER_ELO, {"A": 1000, "B": 1000, "C": 1200, "D": 800}, clear=True):
            # Even teams: the winner gains K/2.
            player_elo.update_elo("CT", ["A"], ["B"])
            self.assertEqual((player_elo.PLAYER_ELO["A"], player_elo.PLAYER_ELO["B"]), (1016, 984))
            # Favourite (1200 vs 800, ~91%) winning gains only a little...
            player_elo.update_elo("CT", ["C"], ["D"])
            self.assertEqual((player_elo.PLAYER_ELO["C"], player_elo.PLAYER_ELO["D"]), (1203, 797))
            # ...and the underdog winning gains a lot.
            player_elo.update_elo("TERRORIST", ["C"], ["D"])
            self.assertEqual((player_elo.PLAYER_ELO["C"], player_elo.PLAYER_ELO["D"]), (1174, 826))

    def test_load_elo_reads_formula_and_defaults_to_flat(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            elo_path = Path(td) / "player_elo.json"
            with mock.patch.object(player_elo, "PLAYER_ELO_FILE", str(elo_path)),                     mock.patch.object(player_elo, "ELO_FORMULA", player_elo.ELO_FORMULA_FLAT):
                elo_path.write_text(json.dumps({"schema_version": 2, "formula": "expected", "ratings": {}}), encoding="utf-8")
                player_elo.load_elo()
                self.assertEqual(player_elo.ELO_FORMULA, "expected")
                elo_path.write_text(json.dumps({"schema_version": 2, "ratings": {"A": 1000}}), encoding="utf-8")
                player_elo.load_elo()
                self.assertEqual(player_elo.ELO_FORMULA, "flat")

    def test_career_kd_adds_archived_seasons(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            season_dir = Path(td) / "season_2026"
            season_dir.mkdir()
            (season_dir / "player_stats.json").write_text(
                json.dumps({"schema_version": 2, "players": {"ALICE": {"kills": 90, "deaths": 60}}}),
                encoding="utf-8",
            )
            with mock.patch.object(player_stats, "SEASON_ARCHIVE_GLOB", str(Path(td) / "season_*" / "player_stats.json")),                     mock.patch.dict(player_stats.PLAYER_STATS, {"ALICE": {"kills": 10, "deaths": 0}}, clear=True):
                player_stats.load_career_base()
                self.assertEqual(player_stats.get_kd_ratio("alice"), 10.0)
                self.assertAlmostEqual(player_stats.get_career_kd_ratio("alice"), 100 / 60)
            player_stats.CAREER_BASE.clear()

    def test_renamed_player_keeps_stats_elo_and_career_kd(self) -> None:
        sid = "[U:1:346393628]"
        with mock.patch.dict(player_stats.PLAYER_STATS, {
                    "OLDNAME": {"wins": 5, "losses": 0, "steam_id": sid, "omikuji": {"date": "x"}},
                    "NEWNAME": {"wins": 3, "losses": 2, "kills": 97, "deaths": 62, "steam_id": sid},
                    "OTHER": {"wins": 1, "losses": 1, "steam_id": "[U:1:1]"}}, clear=True), \
                mock.patch.dict(player_elo.PLAYER_ELO, {"OLDNAME": 1125, "NEWNAME": 1025, "OTHER": 1000}, clear=True), \
                mock.patch.object(player_elo, "save_elo"):
            merged = player_stats.merge_renamed_player("newname", sid)
            player_elo.merge_renamed_elo("newname", merged)
            self.assertEqual(merged, ["OLDNAME"])
            self.assertEqual(player_stats.PLAYER_STATS["NEWNAME"], {
                "wins": 8, "losses": 2, "kills": 97, "deaths": 62, "steam_id": sid, "omikuji": {"date": "x"}})
            self.assertNotIn("OLDNAME", player_stats.PLAYER_STATS)
            # Flat ELO 1000+25*(8-2): each name's gain is carried over.
            self.assertEqual(player_elo.PLAYER_ELO, {"NEWNAME": 1150, "OTHER": 1000})
            self.assertEqual(player_stats.merge_renamed_player("newname", sid), [])

            # Career K/D from an archived season follows the steam id, not the name.
            player_stats.CAREER_BASE_BY_STEAM[sid] = (100, 50)
            try:
                self.assertAlmostEqual(player_stats.get_career_kd_ratio("newname"), 197 / 112)
            finally:
                player_stats.CAREER_BASE_BY_STEAM.clear()

    def test_balance_kd_shrinks_small_samples_toward_one(self) -> None:
        with mock.patch.dict(player_stats.PLAYER_STATS, {
                    "NEWBIE": {"kills": 17, "deaths": 4}, "REGULAR": {"kills": 609, "deaths": 832}}, clear=True):
            player_stats.CAREER_BASE.clear()
            player_stats.CAREER_BASE_BY_STEAM.clear()
            self.assertAlmostEqual(player_stats.get_balance_kd("newbie"), 167 / 154)  # raw 4.25
            self.assertAlmostEqual(player_stats.get_balance_kd("regular"), 759 / 982)  # raw 0.73
            self.assertEqual(player_stats.get_balance_kd("nobody"), 1.0)

    def test_balance_kd_uses_per_player_prior_and_fades(self) -> None:
        with mock.patch.dict(player_stats.BALANCE_KD_PRIOR_BY_STEAM, {"[U:1:9]": 1.10}, clear=True), \
                mock.patch.dict(player_stats.TARGETS, {}, clear=True), \
                mock.patch.dict(player_stats.PLAYER_STATS, {
                    "VET": {"kills": 0, "deaths": 0, "steam_id": "[U:1:9]"}}, clear=True):
            player_stats.CAREER_BASE.clear()
            player_stats.CAREER_BASE_BY_STEAM.clear()
            self.assertAlmostEqual(player_stats.get_balance_kd("vet"), 1.10)
            player_stats.PLAYER_STATS["VET"].update(kills=150, deaths=150)  # really plays at 1.0
            self.assertAlmostEqual(player_stats.get_balance_kd("vet"), 315 / 300)

    def test_balance_kd_starts_from_last_season_and_moves_to_this_one(self) -> None:
        with mock.patch.dict(player_stats.BALANCE_KD_PRIOR_BY_STEAM, {}, clear=True), \
                mock.patch.dict(player_stats.TARGETS, {}, clear=True), \
                mock.patch.dict(player_stats.PLAYER_STATS, {
                    "RISER": {"kills": 0, "deaths": 0, "steam_id": "[U:1:7]"}}, clear=True), \
                mock.patch.dict(player_stats.CAREER_BASE, {}, clear=True), \
                mock.patch.dict(player_stats.CAREER_BASE_BY_STEAM, {"[U:1:7]": (600, 1000)}, clear=True):
            last = (600 + 150) / (1000 + 150)  # last season 0.60, barely shrunk
            self.assertAlmostEqual(player_stats.get_balance_kd("riser"), last)
            # ~10 matches at 1.0 this season: halfway, not buried under 1000 old deaths
            player_stats.PLAYER_STATS["RISER"].update(kills=150, deaths=150)
            self.assertAlmostEqual(player_stats.get_balance_kd("riser"), (150 + last * 150) / 300)

    def test_new_season_archives_and_resets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "player_elo.json").write_text(json.dumps({"schema_version": 2, "ratings": {"ALICE": 1300}}), encoding="utf-8")
            (base / "player_stats.json").write_text(json.dumps({"schema_version": 2, "players": {
                "ALICE": {"wins": 5, "losses": 1, "kills": 90, "deaths": 60, "steam_id": "[U:1:1]", "last_omikuji_weapon": "AWP"},
            }}), encoding="utf-8")
            (base / "match_history.json").write_text("[]", encoding="utf-8")

            archive = new_season.start_new_season(base, "2026")

            self.assertEqual(json.loads((archive / "player_elo.json").read_text(encoding="utf-8"))["ratings"], {"ALICE": 1300})
            self.assertTrue((archive / "match_history.json").exists())
            self.assertEqual(json.loads((base / "player_elo.json").read_text(encoding="utf-8")),
                             {"schema_version": 2, "formula": "expected", "ratings": {}})
            self.assertEqual(json.loads((base / "player_stats.json").read_text(encoding="utf-8"))["players"]["ALICE"],
                             {"steam_id": "[U:1:1]", "last_omikuji_weapon": "AWP"})
            self.assertFalse((base / "match_history.json").exists())
            with self.assertRaises(FileExistsError):
                new_season.start_new_season(base, "2026")


if __name__ == "__main__":
    unittest.main()
