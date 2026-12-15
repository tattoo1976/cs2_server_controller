import unittest
from unittest import mock

from team_utils import balanced_shuffle, smart_shuffle_balanced
from test_support import isolate_data_files, restore_data_files


def setUpModule() -> None:
    isolate_data_files()


def tearDownModule() -> None:
    restore_data_files()


class TeamUtilsTests(unittest.TestCase):
    def test_balanced_shuffle_keeps_even_player_counts_equal(self) -> None:
        players = [f"p{i}" for i in range(8)]
        ratings = {
            "p0": 100,
            "p1": 100,
            "p2": 100,
            "p3": 100,
            "p4": 1000,
            "p5": 1000,
            "p6": 1000,
            "p7": 1000,
        }

        team_ct, team_t = balanced_shuffle(players, ratings.__getitem__)

        self.assertEqual(len(team_ct), 4)
        self.assertEqual(len(team_t), 4)

    def test_balanced_shuffle_allows_one_player_difference_for_odd_counts(self) -> None:
        players = [f"p{i}" for i in range(9)]

        team_ct, team_t = balanced_shuffle(players, lambda _player: 1000)

        self.assertEqual({len(team_ct), len(team_t)}, {4, 5})

    def test_balanced_shuffle_does_not_always_start_first_player_on_ct(self) -> None:
        ratings = {"p0": 3, "p1": 1, "p2": 2, "p3": 2}
        sides = set()
        for _ in range(40):
            team_ct, team_t = balanced_shuffle(list(ratings), ratings.__getitem__)
            self.assertEqual({frozenset(team_ct), frozenset(team_t)}, {frozenset({"p0", "p1"}), frozenset({"p2", "p3"})})
            sides.add("p0" in team_ct)
        self.assertEqual(sides, {True, False})

    def test_smart_shuffle_balances_career_kd(self) -> None:
        kd = {"p0": 2.0, "p1": 1.8, "p2": 1.0, "p3": 1.0, "p4": 0.4, "p5": 0.2}
        with mock.patch("team_utils.get_balance_kd", side_effect=kd.__getitem__):
            for _ in range(20):
                team1, team2 = smart_shuffle_balanced(list(kd))
                gap = abs(sum(kd[p] for p in team1) - sum(kd[p] for p in team2))
                self.assertLessEqual(gap, 0.1 + 1e-9)

    def test_smart_shuffle_varies_lineup_among_near_ties(self) -> None:
        players = [f"p{i}" for i in range(10)]
        seen = set()
        with mock.patch("team_utils.get_balance_kd", return_value=1.0):
            for _ in range(30):
                team1, _ = smart_shuffle_balanced(players)
                seen.add(frozenset(team1))

        self.assertGreater(len(seen), 1)

if __name__ == "__main__":
    unittest.main()
