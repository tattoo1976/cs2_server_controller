"""Close the current season and start a fresh one.

Usage (stop controller.py / launcher.py first, or it will overwrite the reset
files with its in-memory data):

    python new_season.py 2026

1. Copies player_elo.json / player_stats.json / match_history.json into
   season_2026/ (refuses if that folder already exists).
2. Starts player_elo.json empty on the "expected" Elo formula; everyone
   re-enters at 1000 the next time they are shuffled.
3. Clears wins/losses/kills/deaths in player_stats.json but keeps steam ids
   and omikuji history. Career K/D still counts the archived seasons
   (player_stats.CAREER_BASE), so team balancing keeps a skill signal.
4. Removes match_history.json; the next match starts a new one.
"""
import json
import shutil
import sys
from pathlib import Path

SEASON_FILES = ("player_elo.json", "player_stats.json", "match_history.json")
SEASON_STAT_KEYS = ("wins", "losses", "kills", "deaths")


def start_new_season(base_dir: Path, season_name: str) -> Path:
    archive_dir = base_dir / f"season_{season_name}"
    if archive_dir.exists():
        raise FileExistsError(f"{archive_dir} already exists; this season was already archived")
    archive_dir.mkdir()

    for name in SEASON_FILES:
        src = base_dir / name
        if src.exists():
            shutil.copy2(src, archive_dir / name)

    elo_payload = {"schema_version": 2, "formula": "expected", "ratings": {}}
    (base_dir / "player_elo.json").write_text(
        json.dumps(elo_payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    stats_path = base_dir / "player_stats.json"
    if stats_path.exists():
        payload = json.loads(stats_path.read_text(encoding="utf-8"))
        players = payload.get("players", payload)
        for stats in players.values():
            for key in SEASON_STAT_KEYS:
                stats.pop(key, None)
        stats_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    history_path = base_dir / "match_history.json"
    if history_path.exists():
        history_path.unlink()

    return archive_dir


def main() -> None:
    if len(sys.argv) != 2:
        print("usage: python new_season.py <ending season, e.g. 2026>")
        sys.exit(1)
    archive_dir = start_new_season(Path(__file__).resolve().parent, sys.argv[1])
    print(f"archived to {archive_dir}; new season started")


if __name__ == "__main__":
    main()
