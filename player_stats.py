import glob
import json
import logging
import os
import tempfile
from typing import Any, Dict, Tuple

logger = logging.getLogger(__name__)

PLAYER_STATS: Dict[str, Dict[str, Any]] = {}
TARGETS: Dict[str, str] = {}

PLAYER_STATS_FILE = "player_stats.json"
TARGETS_FILE = "targets.json"
PLAYER_STATS_SCHEMA_VERSION = 2

# Kills/deaths from finished seasons (season_*/player_stats.json, written by
# new_season.py). Team balancing uses career K/D so it still has a skill
# signal right after a season reset.
SEASON_ARCHIVE_GLOB = os.path.join("season_*", "player_stats.json")
CAREER_BASE: Dict[str, Tuple[int, int]] = {}
# Same sums keyed by steam id, so a player who renamed keeps their career K/D.
CAREER_BASE_BY_STEAM: Dict[str, Tuple[int, int]] = {}

# Counters added together when an old name's record is folded into a new one.
MERGE_COUNTERS = ("wins", "losses", "kills", "deaths")


def _atomic_write_json(path: str, payload: dict) -> None:
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def _normalize_stats_payload(raw: Any) -> Dict[str, Dict[str, Any]]:
    if not isinstance(raw, dict):
        return {}

    if "schema_version" in raw and "players" in raw and isinstance(raw["players"], dict):
        return raw["players"]

    if "players" in raw and isinstance(raw["players"], dict):
        return raw["players"]

    # Legacy layout: {"PLAYER": {"wins": 1, "losses": 0}, ...}
    return {
        str(name): stats
        for name, stats in raw.items()
        if isinstance(name, str) and isinstance(stats, dict)
    }


def load_stats() -> None:
    """Load player stats from disk with legacy compatibility."""
    global PLAYER_STATS
    if not os.path.exists(PLAYER_STATS_FILE):
        PLAYER_STATS.clear()
        logger.info("player stats file not found; starting with empty stats")
        load_career_base()
        return

    with open(PLAYER_STATS_FILE, "r", encoding="utf-8") as f:
        raw = json.load(f)

    PLAYER_STATS.clear()
    PLAYER_STATS.update(_normalize_stats_payload(raw))
    logger.info("loaded player stats: %d players", len(PLAYER_STATS))
    load_career_base()


def load_career_base() -> None:
    """Sum kills/deaths from archived seasons into CAREER_BASE."""
    CAREER_BASE.clear()
    CAREER_BASE_BY_STEAM.clear()
    for path in sorted(glob.glob(SEASON_ARCHIVE_GLOB)):
        try:
            with open(path, "r", encoding="utf-8") as f:
                players = _normalize_stats_payload(json.load(f))
        except (OSError, json.JSONDecodeError):
            logger.exception("failed to read archived season stats: %s", path)
            continue
        for name, stats in players.items():
            k, d = CAREER_BASE.get(name.upper(), (0, 0))
            CAREER_BASE[name.upper()] = (k + stats.get("kills", 0), d + stats.get("deaths", 0))
            steam_id = stats.get("steam_id")
            if steam_id:
                k, d = CAREER_BASE_BY_STEAM.get(steam_id, (0, 0))
                CAREER_BASE_BY_STEAM[steam_id] = (k + stats.get("kills", 0), d + stats.get("deaths", 0))


def save_stats() -> None:
    """Save stats as schema-versioned JSON."""
    payload = {
        "schema_version": PLAYER_STATS_SCHEMA_VERSION,
        "players": PLAYER_STATS,
    }
    _atomic_write_json(PLAYER_STATS_FILE, payload)
    logger.info("saved player stats: %d players", len(PLAYER_STATS))


def load_targets() -> None:
    """Load name->steam mapping used for player resolution."""
    global TARGETS
    if not os.path.exists(TARGETS_FILE):
        TARGETS.clear()
        logger.info("targets file not found; starting with empty targets")
        return

    with open(TARGETS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    TARGETS.clear()
    if isinstance(data, dict):
        # Normalize keys to uppercase for stable lookups.
        TARGETS.update({str(k).upper(): str(v) for k, v in data.items()})
    logger.info("loaded targets: %d entries", len(TARGETS))


def save_targets() -> None:
    """Save name->steam mapping."""
    try:
        _atomic_write_json(TARGETS_FILE, TARGETS)
        logger.info("saved targets: %d entries", len(TARGETS))
    except Exception as e:  # pragma: no cover - defensive
        logger.exception("failed to save targets: %s", e)


def get_steam_id(player: str) -> str | None:
    """Get steam id for player from stats first, then targets fallback."""
    name = player.upper()
    stats = PLAYER_STATS.get(name)
    if stats:
        steam_id = stats.get("steam_id")
        if steam_id:
            return steam_id
    return TARGETS.get(name)


def is_bot(player: str) -> bool:
    """Best-effort bot detection."""
    steam_id = get_steam_id(player)
    return steam_id == "BOT" or steam_id is None


def increment_kills(player: str) -> None:
    name = player.upper()
    stats = PLAYER_STATS.setdefault(name, {})
    stats["kills"] = stats.get("kills", 0) + 1


def increment_deaths(player: str) -> None:
    name = player.upper()
    stats = PLAYER_STATS.setdefault(name, {})
    stats["deaths"] = stats.get("deaths", 0) + 1


def get_kills(player: str) -> int:
    return PLAYER_STATS.get(player.upper(), {}).get("kills", 0)


def get_deaths(player: str) -> int:
    return PLAYER_STATS.get(player.upper(), {}).get("deaths", 0)


def _kd(k: int, d: int) -> float:
    return k / d if d > 0 else float(k) if k > 0 else 1.0


def get_kd_ratio(player: str) -> float:
    return _kd(get_kills(player), get_deaths(player))


def _career_base(player: str) -> Tuple[int, int]:
    """Archived kills/deaths, by steam id first so renames keep their history."""
    steam_id = get_steam_id(player)
    if steam_id in CAREER_BASE_BY_STEAM:
        return CAREER_BASE_BY_STEAM[steam_id]
    return CAREER_BASE.get(player.upper(), (0, 0))


def get_career_kd_ratio(player: str) -> float:
    """K/D over all seasons (archived + current)."""
    base_k, base_d = _career_base(player)
    return _kd(base_k + get_kills(player), base_d + get_deaths(player))


# Team balancing starts each season from the past seasons' K/D, counted as
# about 10 matches (150 deaths): ~half this season after 10, mostly this
# season after ~30. Newcomers start from 1.0 (or their BALANCE_KD_PRIOR_BY_STEAM
# guess) the same way, so a 17-4 first match (K/D 4.25) can't wreck the teams.
BALANCE_KD_PRIOR_DEATHS = 150

# Starting guess for known newcomers, by steam id (default 1.0). It's only the
# prior: real kills/deaths take over after ~10 matches, so a wrong guess fades.
BALANCE_KD_PRIOR_BY_STEAM: Dict[str, float] = {
    "[U:1:320368]": 1.10,  # ITOSIN: ex-CS1.6 Japan national player, new to our maps (2026-12)
    "[U:1:346393628]": 1.50,  # FEMBOYネコチヤン(紫): real K/D 1.74, 11-2 while balanced as 1.29 (2026-12)
}


def _past_seasons_kd(player: str) -> float:
    """Archived seasons' K/D, shrunk toward the starting guess (1.0 unless set)."""
    base_k, base_d = _career_base(player)
    guess = BALANCE_KD_PRIOR_BY_STEAM.get(get_steam_id(player) or "", 1.0)
    return (base_k + guess * BALANCE_KD_PRIOR_DEATHS) / (base_d + BALANCE_KD_PRIOR_DEATHS)


def get_balance_kd(player: str) -> float:
    """This season's K/D, starting from the past seasons' K/D.

    The past seasons count as BALANCE_KD_PRIOR_DEATHS deaths (~10 matches) at
    their K/D, so after about 10 matches this season the number is half this
    season, and after ~30 it is mostly this season. Improvement or a slump shows
    up within weeks instead of being buried under a whole year of old matches.
    Players with no past season start from the starting guess as before.
    """
    prior_kd = _past_seasons_kd(player)
    k = get_kills(player) + prior_kd * BALANCE_KD_PRIOR_DEATHS
    d = get_deaths(player) + BALANCE_KD_PRIOR_DEATHS
    return k / d


def merge_renamed_player(new_name: str, steam_id: str) -> list[str]:
    """Fold records kept under other names with this steam id into new_name.

    Stats are keyed by name, so a player who changes their Steam name would
    otherwise start over. Returns the old names that were merged (upper-case).
    """
    new = new_name.upper()
    old_names = [n for n, s in PLAYER_STATS.items() if n != new and s.get("steam_id") == steam_id]
    if not old_names:
        return []
    target = PLAYER_STATS.setdefault(new, {})
    for old in old_names:
        old_stats = PLAYER_STATS.pop(old)
        for key in MERGE_COUNTERS:
            if key in old_stats or key in target:
                target[key] = target.get(key, 0) + old_stats.get(key, 0)
        for key, value in old_stats.items():
            target.setdefault(key, value)
    target["steam_id"] = steam_id
    logger.info("merged renamed player %s into %s (%s)", old_names, new, steam_id)
    return old_names
