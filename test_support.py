"""Keep tests away from the real data files.

Controller code saves player_stats.json / targets.json / player_elo.json /
match_history.json as a side effect, and a test once overwrote the real
targets.json with its fake players. Every test module calls
isolate_data_files() from setUpModule so those writes land in a temp dir.
"""
import tempfile
from pathlib import Path
from unittest import mock

import match_history
import player_elo
import player_stats

_patchers: list = []
_tmpdir = None


def isolate_data_files() -> None:
    global _tmpdir
    _tmpdir = tempfile.TemporaryDirectory()
    base = Path(_tmpdir.name)
    _patchers[:] = [
        mock.patch.object(player_stats, "PLAYER_STATS_FILE", str(base / "player_stats.json")),
        mock.patch.object(player_stats, "TARGETS_FILE", str(base / "targets.json")),
        mock.patch.object(player_elo, "PLAYER_ELO_FILE", str(base / "player_elo.json")),
        mock.patch.object(match_history, "HISTORY_FILE", base / "match_history.json"),
    ]
    for p in _patchers:
        p.start()


def restore_data_files() -> None:
    for p in reversed(_patchers):
        p.stop()
    _patchers.clear()
    if _tmpdir is not None:
        _tmpdir.cleanup()
