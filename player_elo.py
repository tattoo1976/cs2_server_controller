import json
import logging
import os
import tempfile
from typing import Any, Dict

logger = logging.getLogger(__name__)

PLAYER_ELO: Dict[str, int] = {}
PLAYER_ELO_FILE = "player_elo.json"
PLAYER_ELO_SCHEMA_VERSION = 2

# How update_elo moves ratings. "flat" (2026 season): +-k for every player no
# matter who the opponent was, which made ELO = 1000 + 25*(wins - losses).
# "expected": real Elo, scaled by the win probability implied by the team
# averages. Stored in player_elo.json so each season keeps its own formula;
# new_season.py starts new seasons on "expected".
ELO_FORMULA_FLAT = "flat"
ELO_FORMULA_EXPECTED = "expected"
ELO_FORMULA = ELO_FORMULA_FLAT
ELO_K_EXPECTED = 32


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


def _normalize_elo_payload(raw: Any) -> Dict[str, int]:
    if not isinstance(raw, dict):
        return {}

    if "schema_version" in raw and "ratings" in raw and isinstance(raw["ratings"], dict):
        source = raw["ratings"]
    elif "ratings" in raw and isinstance(raw["ratings"], dict):
        source = raw["ratings"]
    else:
        # Legacy layout: {"PLAYER": 1000, ...}
        source = raw

    result: Dict[str, int] = {}
    for name, elo in source.items():
        if not isinstance(name, str):
            continue
        try:
            result[name] = int(elo)
        except (TypeError, ValueError):
            continue
    return result


def load_elo() -> None:
    """Load ELO ratings from disk with legacy compatibility."""
    global PLAYER_ELO, ELO_FORMULA
    if not os.path.exists(PLAYER_ELO_FILE):
        PLAYER_ELO.clear()
        return

    with open(PLAYER_ELO_FILE, "r", encoding="utf-8") as f:
        raw = json.load(f)

    PLAYER_ELO.clear()
    PLAYER_ELO.update(_normalize_elo_payload(raw))
    ELO_FORMULA = raw.get("formula", ELO_FORMULA_FLAT) if isinstance(raw, dict) else ELO_FORMULA_FLAT


def save_elo() -> None:
    """Save ELO ratings as schema-versioned JSON."""
    filtered = {k: v for k, v in PLAYER_ELO.items() if not is_bot(k)}
    payload = {
        "schema_version": PLAYER_ELO_SCHEMA_VERSION,
        "formula": ELO_FORMULA,
        "ratings": filtered,
    }
    _atomic_write_json(PLAYER_ELO_FILE, payload)
    logger.debug("saved ELO: %s", json.dumps(payload, indent=2, ensure_ascii=False))


def get_elo(player: str) -> int:
    return PLAYER_ELO.get(player.upper(), 1000)


def expected_score(own_avg: float, opponent_avg: float) -> float:
    """Elo win probability for a team averaging own_avg against opponent_avg."""
    return 1 / (1 + 10 ** ((opponent_avg - own_avg) / 400))


def update_elo(winner_team: str, ct_players: list[str], t_players: list[str], k: int = 25) -> None:
    winner_team = winner_team.upper()
    ct_players = [p for p in ct_players if not is_bot(p)]
    t_players = [p for p in t_players if not is_bot(p)]
    for player in ct_players + t_players:
        PLAYER_ELO.setdefault(player.upper(), 1000)

    if ELO_FORMULA == ELO_FORMULA_EXPECTED and ct_players and t_players:
        ct_avg = sum(PLAYER_ELO[p.upper()] for p in ct_players) / len(ct_players)
        t_avg = sum(PLAYER_ELO[p.upper()] for p in t_players) / len(t_players)
        ct_result = 1.0 if winner_team == "CT" else 0.0
        ct_delta = round(ELO_K_EXPECTED * (ct_result - expected_score(ct_avg, t_avg)))
        t_delta = -ct_delta
    else:
        ct_delta = k if winner_team == "CT" else -k
        t_delta = k if winner_team == "TERRORIST" else -k

    for player in ct_players:
        PLAYER_ELO[player.upper()] += ct_delta
    for player in t_players:
        PLAYER_ELO[player.upper()] += t_delta

    logger.debug("ELO updated (%s): %s", ELO_FORMULA, PLAYER_ELO)
    save_elo()


def get_all_elo() -> Dict[str, int]:
    return PLAYER_ELO.copy()


def ensure_players_initialized(players: list[str], default_elo: int = 1000) -> list[str]:
    """Ensure players exist in ELO table; return newly added names."""
    added: list[str] = []
    for player in players:
        name = player.upper()
        if is_bot(name):
            continue
        if name not in PLAYER_ELO:
            PLAYER_ELO[name] = default_elo
            added.append(name)
    if added:
        save_elo()
    return added


def is_bot(name: str) -> bool:
    u = name.upper()
    return u.startswith("BOT") or u == "BOT"


def merge_renamed_elo(new_name: str, old_names: list[str], base: int = 1000) -> None:
    """Carry old names' rating gains/losses over to new_name (see merge_renamed_player)."""
    new = new_name.upper()
    olds = [o.upper() for o in old_names if o.upper() in PLAYER_ELO and o.upper() != new]
    if not olds:
        return
    merged = PLAYER_ELO.get(new, base)
    for old in olds:
        merged += PLAYER_ELO.pop(old) - base
    PLAYER_ELO[new] = merged
    save_elo()
