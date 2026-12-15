"""Per-match, per-player stats rebuilt from raw CS2 server logs.

usage:
  python season_stats.py <logs_dir> [--out stats.json] [--since 2026-02-14] [--until 2026-12-31]
  python season_stats.py <logs_dir> --karte          # season table for the 11-ish regulars
  python season_stats.py <logs_dir> --trend          # monthly K/D and ADR per player

Used for the season page (一言カルテ, 推移グラフ). A match is the window from
the console "Live on 3! GLHF!" to "Game Over" (same rule as parse_server_logs.py),
practice-mode matches and windows with fewer than 6 players are dropped.

Where each number comes from:
- kills / deaths / weapons / entry / trades / multikills: kill lines (all rounds,
  teamkills and bots excluded).
- assists / flash assists: "assisted killing" lines.
- dmg, ud (utility damage), ef (enemies flashed), rounds: the server's cumulative
  round_stats JSON. The last block is printed at the start of the final round,
  so these leave out the final round in both damage and rounds (ADR is still a
  fair per-round average).
- flash quality: "threw flashbang" and "blinded for X by" lines.
Players are keyed by steam id and named from player_stats.json (current names,
so renamed players stay merged), then targets.json.
"""
import argparse
import glob
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime

import parse_server_logs as P

MIN_PLAYERS = 6
TRADE_SECONDS = 5
REGULAR_MIN_MATCHES = 30

TS = re.compile(r"^L (\d\d)/(\d\d)/(\d{4}) - (\d\d):(\d\d):(\d\d)")
STEAM_PLAYER = r'"[^"]*<\d+><(\[U:1:\d+\]|BOT)><(CT|TERRORIST)>"'
KILL = re.compile(STEAM_PLAYER + r' \[[^\]]*\] killed ' + STEAM_PLAYER
                  + r' \[[^\]]*\] with "([^"]+)"(.*)$')
ASSIST = re.compile(STEAM_PLAYER + r" (flash-assisted|assisted) killing " + STEAM_PLAYER)
THROW = re.compile(STEAM_PLAYER + r" threw (flashbang|hegrenade|molotov|incgrenade|smokegrenade|decoy)")
BLIND = re.compile(STEAM_PLAYER + r" blinded for ([\d.]+) by " + STEAM_PLAYER)
RS_PLAYER = re.compile(r'"player_\d+" : "([^"]+)"')
RS_SCORE = re.compile(r'"score_(t|ct)" : "(\d+)"')
SNIPERS = {"awp", "ssg08", "scar20", "g3sg1"}
FIRE = {"inferno", "molotov", "incgrenade"}
# round_stats field positions (accountid, team, money, kills, deaths, assists, dmg, ...)
RS_FIELDS = {"dmg": 6, "ef": 11, "ud": 12}


def _time(line):
    m = TS.match(line)
    return datetime(int(m[3]), int(m[1]), int(m[2]), int(m[4]), int(m[5]), int(m[6])) if m else None


def load_names(base="."):
    names = {}
    try:
        with open(os.path.join(base, "targets.json"), encoding="utf-8") as f:
            names.update({sid: n.upper() for n, sid in json.load(f).items()})
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(base, "player_stats.json"), encoding="utf-8") as f:
            data = json.load(f)
        for n, v in data.get("players", data).items():
            if isinstance(v, dict) and v.get("steam_id"):
                names[v["steam_id"]] = n.upper()
    except (OSError, ValueError):
        pass
    return names


class _Match:
    def __init__(self, line):
        self.start = _time(line)
        self.p = defaultdict(lambda: defaultdict(float))
        self.round_kills = defaultdict(int)
        self.first = True
        self.recent = []          # (time, killer, killer_team, victim) this round
        self.last_throw = {}      # steam -> (time, kind)
        self.rs = None            # last complete round_stats block
        self.rs_by = {}           # steam -> (stats, rounds) from the last block they were in
        self.block = None
        self.log_names = {}

    def end_round(self):
        for s, n in self.round_kills.items():
            if n == 2:
                self.p[s]["k2"] += 1
            elif n >= 3:
                self.p[s]["k3plus"] += 1
                if n == 4:
                    self.p[s]["k4"] += 1
                if n >= 5:
                    self.p[s]["k5"] += 1
        self.round_kills = defaultdict(int)
        self.recent = []
        self.first = True


def parse(logs_dir, since=None, until=None):
    matches = []
    cur = None
    practice = False
    for path in sorted(glob.glob(os.path.join(logs_dir, "*.log"))):
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if P.PRACTICE.search(line):
                    practice = True
                elif P.NORMAL.search(line):
                    practice = False
                if P.START.match(line):
                    cur = None if practice else _Match(line)
                    continue
                if cur is None:
                    continue
                _feed(cur, line)
                m = P.OVER.match(line)
                if m:
                    cur.end_round()
                    if cur.rs and len(cur.rs["p"]) >= MIN_PLAYERS:
                        matches.append(_finish(cur, m))
                    cur = None
    if since:
        matches = [m for m in matches if m["date"] >= since]
    if until:
        matches = [m for m in matches if m["date"] <= until]
    return matches


def _feed(c, line):
    if c.block is not None:
        m = RS_SCORE.search(line)
        if m:
            c.block["score"][m.group(1)] = int(m.group(2))
            return
        m = RS_PLAYER.search(line)
        if m:
            v = [x.strip() for x in m.group(1).split(",")]
            if v[0] != "0":
                c.block["p"][f"[U:1:{v[0]}]"] = {k: float(v[i]) for k, i in RS_FIELDS.items()}
            return
        if "JSON_END" in line:
            rounds = c.block["score"].get("t", 0) + c.block["score"].get("ct", 0)
            for s, v in c.block["p"].items():
                c.rs_by[s] = (v, rounds)
            c.rs, c.block = c.block, None
        return
    if '"name": "round_stats"' in line:
        c.block = {"score": {}, "p": {}}
        return
    if 'World triggered "Round_Start"' in line:
        c.end_round()
        return
    m = KILL.search(line)
    if m:
        a, at, v, vt, w, mods = m.groups()
        if a == "BOT" or at == vt:
            return
        t = _time(line)
        pa = c.p[a]
        pa["kills"] += 1
        if v != "BOT":
            c.p[v]["deaths"] += 1
        c.round_kills[a] += 1
        if "headshot" in mods:
            pa["hs"] += 1
        if "throughsmoke" in mods:
            pa["smoke"] += 1
        if "penetrated" in mods:
            pa["wall"] += 1
        if w == "hegrenade":
            pa["he"] += 1
        elif w in FIRE:
            pa["fire"] += 1
        elif w in SNIPERS:
            pa["sniper"] += 1
        if c.first:
            pa["entry_kills"] += 1
            c.p[v]["entry_deaths"] += 1
            c.first = False
        for tt, ka, kat, kv in reversed(c.recent):
            if ka == v and kat == vt and (t - tt).total_seconds() <= TRADE_SECONDS:
                pa["trades"] += 1
                c.p[kv]["traded"] += 1
                break
        c.recent.append((t, a, at, v))
        lt = c.last_throw.pop(v, None)
        if lt and (t - lt[0]).total_seconds() <= 3 and lt[1] == "flashbang":
            c.p[v]["died_after_flash"] += 1
        return
    m = ASSIST.search(line)
    if m:
        a, at, kind, v, vt = m.groups()
        if a != "BOT" and at != vt:
            c.p[a]["flash_assists" if kind == "flash-assisted" else "assists"] += 1
        return
    m = THROW.search(line)
    if m:
        s, _, kind = m.groups()
        if kind == "flashbang":
            c.p[s]["flashes"] += 1
        c.last_throw[s] = (_time(line), kind)
        return
    m = BLIND.search(line)
    if m:
        v, vt, dur, a, at = m.groups()
        if a == "BOT":
            return
        if v == a:
            c.p[a]["blind_self"] += 1
        elif vt == at:
            c.p[a]["blind_team"] += 1
        else:
            c.p[a]["blind_enemy"] += 1
            if float(dur) >= 2:
                c.p[a]["blind_enemy_2s"] += 1


def _finish(c, over):
    players = {}
    for s, (stats, rounds) in c.rs_by.items():  # anyone who showed up in a stats block
        d = {k: int(v) for k, v in c.p[s].items()}
        d.update({k: int(v) for k, v in stats.items()})
        d["stat_rounds"] = rounds
        players[s] = d
    return {
        "date": c.start.strftime("%Y-%m-%d"),
        "start": c.start.strftime("%Y-%m-%dT%H:%M"),
        "map": over.group(6),
        "score": {"ct": int(over.group(7)), "t": int(over.group(8))},
        "players": players,
    }


def totals(matches, names):
    t = defaultdict(lambda: defaultdict(float))
    for m in matches:
        for s, d in m["players"].items():
            n = names.get(s, s)
            t[n]["matches"] += 1
            for k, v in d.items():
                t[n][k] += v
    return t


def karte_rows(t, min_matches=REGULAR_MIN_MATCHES):
    rows = {}
    for n, d in t.items():
        g = d["matches"]
        if g < min_matches or not d["deaths"] or not d["kills"]:
            continue
        duels = d["entry_kills"] + d["entry_deaths"]
        rows[n] = {
            "matches": int(g),
            "kills_pm": d["kills"] / g, "deaths_pm": d["deaths"] / g, "kd": d["kills"] / d["deaths"],
            "hs_pct": d["hs"] / d["kills"] * 100,
            "assists_pm": d["assists"] / g, "assists_per_kill": d["assists"] / d["kills"],
            "flash_assists": int(d["flash_assists"]),
            "entry_kills_pm": d["entry_kills"] / g, "entry_deaths_pm": d["entry_deaths"] / g,
            "opening_win_pct": d["entry_kills"] / duels * 100 if duels else 0,
            "adr": d["dmg"] / d["stat_rounds"], "util_dmg_pr": d["ud"] / d["stat_rounds"],
            "enemies_flashed_pr": d["ef"] / d["stat_rounds"],
            "trades_pm": d["trades"] / g, "k2_pm": d["k2"] / g, "k3plus_pm": d["k3plus"] / g,
            "k4": int(d["k4"]), "k5": int(d["k5"]),
            "smoke": int(d["smoke"]), "wall": int(d["wall"]), "he": int(d["he"]), "fire": int(d["fire"]),
            "sniper": int(d["sniper"]),
            "flashes": int(d["flashes"]),
            "blind_enemy_per_flash": d["blind_enemy"] / d["flashes"] if d["flashes"] else 0,
            "blind_enemy_2s_per_flash": d["blind_enemy_2s"] / d["flashes"] if d["flashes"] else 0,
        }
    return rows


def monthly(matches, names, players):
    """Monthly K/D and ADR per player, with the range luck alone would give.

    The band is season value +/- 1.96 standard errors for that month's sample.
    The standard error uses the ratio-estimator linearization with the
    player's season-wide per-match spread, so a month only falls outside the
    band when it is unlikely under the player's usual level.
    """
    per = defaultdict(list)  # name -> [(month, kills, deaths, dmg, rounds)]
    for m in matches:
        for s, d in m["players"].items():
            n = names.get(s, s)
            if n in players:
                per[n].append((m["date"][:7], d.get("kills", 0), d.get("deaths", 0),
                               d.get("dmg", 0), d.get("stat_rounds", 0)))
    out = {}
    for n, rows in per.items():
        K = sum(r[1] for r in rows) / max(sum(r[2] for r in rows), 1)
        A = sum(r[3] for r in rows) / max(sum(r[4] for r in rows), 1)
        var_k = sum((r[1] - K * r[2]) ** 2 for r in rows) / max(len(rows) - 1, 1)
        var_a = sum((r[3] - A * r[4]) ** 2 for r in rows) / max(len(rows) - 1, 1)
        months = {}
        for mon in sorted({r[0] for r in rows}):
            mr = [r for r in rows if r[0] == mon]
            k, d, dmg, rd = (sum(r[i] for r in mr) for i in (1, 2, 3, 4))
            months[mon] = {
                "matches": len(mr),
                "kd": round(k / d, 3) if d else None,
                "kd_se": round((len(mr) * var_k) ** 0.5 / d, 3) if d else None,
                "adr": round(dmg / rd, 1) if rd else None,
                "adr_se": round((len(mr) * var_a) ** 0.5 / rd, 1) if rd else None,
            }
        out[n] = {"kd": round(K, 3), "adr": round(A, 1), "months": months}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logs_dir")
    ap.add_argument("--out", help="write per-match JSON here")
    ap.add_argument("--since")
    ap.add_argument("--until")
    ap.add_argument("--karte", action="store_true")
    ap.add_argument("--trend", action="store_true")
    ap.add_argument("--min-matches", type=int, default=REGULAR_MIN_MATCHES)
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    names = load_names()
    matches = parse(a.logs_dir, a.since, a.until)
    print(f"matches: {len(matches)} ({matches[0]['date']} .. {matches[-1]['date']})" if matches else "matches: 0")
    t = totals(matches, names)
    rows = karte_rows(t, a.min_matches)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"matches": matches, "names": names, "karte": rows,
                       "monthly": monthly(matches, names, rows)}, f, ensure_ascii=False, indent=1)
        print(f"wrote {a.out}")
    if a.karte:
        keys = list(next(iter(rows.values())).keys()) if rows else []
        for k in keys:
            if k == "matches":
                continue
            order = sorted(rows, key=lambda n: -rows[n][k])
            print(f"{k:26}", "  ".join(f"{n}:{rows[n][k]:.2f}" if isinstance(rows[n][k], float)
                                     else f"{n}:{rows[n][k]}" for n in order))
    if a.trend:
        for n, tr in monthly(matches, names, rows).items():
            cells = []
            for mon, v in tr["months"].items():
                flag = ""
                if v["kd"] is not None and abs(v["kd"] - tr["kd"]) > 1.96 * v["kd_se"]:
                    flag += "K" + ("+" if v["kd"] > tr["kd"] else "-")
                if v["adr"] is not None and abs(v["adr"] - tr["adr"]) > 1.96 * v["adr_se"]:
                    flag += "A" + ("+" if v["adr"] > tr["adr"] else "-")
                cells.append(f"{mon[5:]}:{v['kd']:.2f}/{v['adr']:.0f}({v['matches']}){flag}")
            print(f"{n} [season {tr['kd']:.2f}/{tr['adr']:.0f}]", "  ".join(cells))


if __name__ == "__main__":
    main()
