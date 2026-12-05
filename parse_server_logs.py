"""Rebuild per-match stats from raw CS2 server logs.

usage: python -I parse_server_logs.py <logs_dir> <targets.json> <out.json>

A match = Console say "Live on 3! GLHF!" ... "Game Over:" (a new GLHF before
Game Over discards the unfinished one). Players are keyed by steam id and
named via targets.json (steam id -> upper-case name).
"""
import glob
import json
import os
import re
import sys
from collections import defaultdict

TS = r"L (\d\d)/(\d\d)/(\d{4}) - (\d\d:\d\d:\d\d): "
PLAYER = r'"(?P<{0}>.+?)<\d+><(?P<{0}_id>[^>]*)><(?P<{0}_team>[^>]*)>"'
KILL = re.compile(TS + PLAYER.format("k") + r" \[[^\]]*\] killed " + PLAYER.format("v")
                  + r' \[[^\]]*\] with "(?P<w>[^"]+)"(?: \((?P<flags>[^)]*)\))?')
FLASH = re.compile(TS + PLAYER.format("a") + r" flash-assisted killing " + PLAYER.format("v"))
START = re.compile(TS + r'"Console<0>" say ""Live on 3! GLHF!""')
PRACTICE = re.compile(r'say ""練習モードで試合を')
NORMAL = re.compile(r'say ""試合を Live on 3 で開始します""')
ROUND = re.compile(TS + r'World triggered "Round_Start"')
OVER = re.compile(TS + r"Game Over: (\S+) \S+ (\S+) score (\d+):(\d+)")


def new_player():
    return defaultdict(int, weapons=defaultdict(int))


def main(logs_dir, targets_path, out_path):
    with open(targets_path, encoding="utf-8") as f:
        steam_to_name = {sid: name.upper() for name, sid in json.load(f).items()}

    def name_of(raw, sid):
        return steam_to_name.get(sid, raw.upper())

    matches, cur, practice = [], None, False
    for path in sorted(glob.glob(os.path.join(logs_dir, "*.log"))):
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if PRACTICE.search(line):
                    practice = True
                elif NORMAL.search(line):
                    practice = False
                m = START.match(line)
                if m:
                    cur = None if practice else {"start": f"{m[3]}-{m[1]}-{m[2]}T{m[4][:5]}",
                                                 "players": defaultdict(new_player), "team": {},
                                                 "round_open": False, "round_kills": defaultdict(int)}
                    continue
                if cur is None:
                    continue
                if ROUND.match(line):
                    cur["round_open"] = True
                    cur["round_kills"] = defaultdict(int)
                    continue
                m = KILL.match(line)
                if m:
                    kbot, vbot = m["k_id"] == "BOT", m["v_id"] == "BOT"
                    k, v = name_of(m["k"], m["k_id"]), name_of(m["v"], m["v_id"])
                    tk = m["k_team"] == m["v_team"]
                    flags = (m["flags"] or "").split()
                    if not vbot:
                        cur["players"][v]["deaths"] += 1
                        cur["team"][v] = m["v_team"]
                    if not kbot and not tk and k != v:
                        p = cur["players"][k]
                        cur["team"][k] = m["k_team"]
                        p["kills"] += 1
                        p["weapons"][m["w"]] += 1
                        for fl in flags:
                            p[fl] += 1
                        if cur["round_open"]:
                            p["entry_kills"] += 1
                            if not vbot:
                                cur["players"][v]["entry_deaths"] += 1
                        cur["round_kills"][k] += 1
                        if cur["round_kills"][k] == 5:
                            p["aces"] += 1
                    cur["round_open"] = False
                    continue
                m = FLASH.match(line)
                if m and m["a_id"] != "BOT" and m["a_team"] != m["v_team"]:
                    cur["players"][name_of(m["a"], m["a_id"])]["flash_assists"] += 1
                    continue
                m = OVER.match(line)
                if m:
                    ct, t = int(m[7]), int(m[8])
                    winner = "CT" if ct > t else "TERRORIST" if t > ct else "DRAW"
                    matches.append({
                        "start": cur["start"], "mode": m[5], "map": m[6], "score": {"CT": ct, "T": t},
                        "winner": winner, "source": os.path.basename(path),
                        "players": {n: {**{k2: v2 for k2, v2 in p.items() if k2 != "weapons"},
                                        "weapons": dict(p["weapons"]), "team": cur["team"].get(n)}
                                    for n, p in cur["players"].items()},
                    })
                    cur = None

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(matches, f, ensure_ascii=False, indent=1)
    print(f"{len(matches)} matches -> {out_path}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
