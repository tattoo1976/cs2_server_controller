from dataclasses import dataclass, field
from typing import Dict, Set, List, Optional, Tuple
from config import MAX_ROUNDS


@dataclass
class MatchState:
    # Match flow
    first_round_announced: bool = False
    ct_wins: int = 0
    t_wins: int = 0
    round_number: int = 0
    last_round_winner: Optional[str] = None

    # 実況関連
    silence_comment_given: bool = False # ← これを追加！

    # Flags
    live_started: bool = False
    match_finished: bool = True
    side_switch_announced: bool = False
    round_awp_taunt_sent: bool = field(default=False)
 
    # Ready / coin
    rdy_ct: bool = False
    rdy_t: bool = False
    coin_used: bool = False
    coin_winner: Optional[str] = None
    side_select_active: bool = False

    # Per-player trackers
    headshot_streaks: Dict[str, int] = field(default_factory=dict)
    kill_streaks: Dict[str, int] = field(default_factory=dict)
    silent_streaks: Dict[str, int] = field(default_factory=dict)
    headshot_kills: Dict[str, int] = field(default_factory=dict)
    round_kills: Dict[str, int] = field(default_factory=dict)
    # Enemy kills only, for the real 5-kill ace in match history. round_kills
    # follows the "伝説の6キル" settings (ace_kill_count / ace_include_teamkills).
    round_enemy_kills: Dict[str, int] = field(default_factory=dict)
    # Whether this round's first kill (the entry) has happened yet.
    round_entry_taken: bool = False
    # Kills count toward stats only after our "Live on 3! GLHF!" shows up in
    # the server log, so kills during the !lo3 restart countdown are ignored.
    stats_counting: bool = False

    # Alive sets (player names)
    alive_ct: Set[str] = field(default_factory=set)
    alive_t: Set[str] = field(default_factory=set)

    # Clutch
    clutch_active: bool = False
    clutch_player: Optional[str] = None
    clutch_enemy_count: int = 0
    clutch_team: Optional[str] = None

    # Misc flags
    tkm_connected: bool = False
    awp_tkm_announced: bool = False

    # 1v1 tracking
    past_1v1_pairs: Set[Tuple[str, str]] = field(default_factory=set)
    one_v_one_announced: bool = False

    # Scores
    ct_score: int = 0
    t_score: int = 0

    # Timers
    round_start_time: Optional[float] = None
    last_kill_time: Optional[float] = None
    last_score_diff: int = 0

    # Streaks
    streak_team: Optional[str] = None
    streak_count: int = 0

    # Derived
    WIN_ROUNDS: int = field(init=False)

    # Commands
    chat_commands_enabled: bool = True
    pause_requested: bool = False

    # Temp/team mappings
    temp_player_teams: Dict[str, str] = field(default_factory=dict)
    player_teams: Dict[str, str] = field(default_factory=dict)

    # Commentary
    commentary_enabled: bool = True

    # Map / debug / accolades
    current_map: str = "de_dust2"
    debug_enabled: bool = False
    accolades: List[Tuple[str, str, float]] = field(default_factory=list)

    # Account mappings
    accountid_to_name: Dict[str, str] = field(default_factory=dict)
    accountid_to_steamid: Dict[str, str] = field(default_factory=dict)
    name_to_steam: Dict[str, str] = field(default_factory=dict)
    steam_to_name: Dict[str, str] = field(default_factory=dict)

    # Player lists used for match recording
    ct_players: List[str] = field(default_factory=list)
    t_players: List[str] = field(default_factory=list)

    # Round tracking
    rounds_played: int = 0
    last_flow_comment_round: int = 0
    ct_match_point_announced: bool = False
    t_match_point_announced: bool = False
    last_side_switch_round: int = 0
    round_weapons_ct: Set[str] = field(default_factory=set)
    round_weapons_t: Set[str] = field(default_factory=set)
    json_parse_error_count: int = 0
    json_recovery_count: int = 0

    # Anti-spam message tracking
    last_comment_at: Dict[str, float] = field(default_factory=dict)
    round_comment_keys: Set[str] = field(default_factory=set)

    # Announcer persona picked for the current match (index into ANNOUNCER_DUOS)
    announcer_duo_index: Optional[int] = None

    # Practice mode: commentary stays on, but kill/death, ELO, and match-result
    # recording are skipped so practice matches don't pollute stats.
    practice_mode: bool = False

    # Wingman (2v2) mode: uses wingman_max_rounds instead of max_rounds for
    # WIN_ROUNDS/side-switch/overtime timing.
    wingman_mode: bool = False

    # Players to set up as a Wingman match once the map (re)load triggered by
    # !wingman finishes. Deliberately NOT cleared by reset() -- it needs to
    # survive the state.reset() that the map-change handler itself performs.
    pending_wingman_players: Optional[List[str]] = None

    # Deathmatch mode (game_type 1 / game_mode 2). Like wingman_mode, used to
    # know whether to restore game_mode when leaving it.
    dm_mode: bool = False

    # Set by !dm right before its map (re)load; deliberately NOT cleared by
    # reset() so it survives the map-change handler's own reset() call.
    pending_dm: bool = False

    # Retakes mode (game_type 0 / game_mode 0 / sv_skirmish_id 12).
    retake_mode: bool = False

    # Set by !retake right before its map (re)load; deliberately NOT cleared
    # by reset() so it survives the map-change handler's own reset() call.
    pending_retake: bool = False

    # !prac (aim practice) mode: gamemode_competitive.cfg's bot_quota_mode
    # "competitive" re-applies itself around every round, undoing our
    # bot_quota override -- so while this is active we re-assert it each
    # round start (see handle_round_start).
    prac_mode_active: bool = False
    prac_enemy_bot_cmd: Optional[str] = None
    prac_bot_quota: int = 0

    # !pause toggles: pause_requested = armed for next round start,
    # match_paused = currently paused via mp_pause_match.
    match_paused: bool = False

    # Per-match history, written out at game over (skipped in practice mode).
    match_map: Optional[str] = None
    match_records: Dict[str, dict] = field(default_factory=dict)
    # Team balance at the last !smartshuffle/!kdshuffle, saved with the match
    # so we can later check which metric actually predicts close games.
    shuffle_info: Optional[dict] = None

    def __post_init__(self):
        # Compute derived values
        """
        インスタンスの初期化が完了したら、WIN_ROUNDS などの派生値を計算します。
        """
        self.WIN_ROUNDS = MAX_ROUNDS // 2 + 1

    def reset(self) -> None:
        """新しい一致のために状態をデフォルトにリセットします (構成から派生したフィールドを保持します)。"""
        self.first_round_announced = False
        self.silence_comment_given = False # ← ここに追加！
        self.ct_wins = 0
        self.t_wins = 0
        self.round_number = 0
        self.last_round_winner = None

        self.live_started = False
        self.match_finished = True
        self.side_switch_announced = False

        self.rdy_ct = False
        self.rdy_t = False

        self.coin_used = False
        self.coin_winner = None
        self.side_select_active = False

        self.headshot_streaks.clear()
        self.kill_streaks.clear()
        self.silent_streaks.clear()
        self.headshot_kills.clear()
        self.round_kills.clear()
        self.round_enemy_kills.clear()
        self.round_entry_taken = False
        self.stats_counting = False

        self.alive_ct.clear()
        self.alive_t.clear()

        self.clutch_active = False
        self.clutch_player = None
        self.clutch_enemy_count = 0
        self.clutch_team = None

        self.tkm_connected = False
        self.awp_tkm_announced = False

        self.past_1v1_pairs.clear()
        self.one_v_one_announced = False

        self.ct_score = 0
        self.t_score = 0

        self.round_start_time = None
        self.last_kill_time = None
        self.last_score_diff = 0

        self.streak_team = None
        self.streak_count = 0

        # WIN_ROUNDS remains derived from MAX_ROUNDS

        self.chat_commands_enabled = True
        self.pause_requested = False

        self.temp_player_teams.clear()
        self.player_teams.clear()

        self.commentary_enabled = True
        self.debug_enabled = False
        self.accolades.clear()

        self.accountid_to_name.clear()
        self.accountid_to_steamid.clear()
        self.name_to_steam.clear()
        self.steam_to_name.clear()

        self.ct_players.clear()
        self.t_players.clear()

        self.rounds_played = 0
        self.last_flow_comment_round = 0
        self.ct_match_point_announced = False
        self.t_match_point_announced = False
        self.last_side_switch_round = 0
        self.round_weapons_ct.clear()
        self.round_weapons_t.clear()
        self.json_parse_error_count = 0
        self.json_recovery_count = 0
        self.last_comment_at.clear()
        self.round_comment_keys.clear()
        self.announcer_duo_index = None
        self.practice_mode = False
        self.wingman_mode = False
        self.dm_mode = False
        self.retake_mode = False
        self.prac_mode_active = False
        self.prac_enemy_bot_cmd = None
        self.prac_bot_quota = 0
        self.match_paused = False
        self.match_map = None
        self.match_records.clear()
        self.shuffle_info = None


