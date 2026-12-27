"""Numbers for the season page: standings, weapon table, award plates, favourite maps, teamkills.

usage:
  python parse_server_logs.py <logs_dir> targets.json matches.json
  python season_page_numbers.py matches.json <logs_dir> [--until 2026-12-31] [--json out.json]

Reads the per-match output of parse_server_logs.py (W/L, kills, deaths, weapons, kill flags,
aces, entry kills, flash assists) and counts teamkills straight from the logs. Only the
regulars (REGULAR_MIN_MATCHES or more matches) are ranked, as on the page.
"""
import argparse
import glob
import itertools
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict

import parse_server_logs as P

REGULAR_MIN_MATCHES = 30
FAV_MIN_MATCHES = 8
MIN_PLAYERS = 6

CATS = [
    ("AK", {"ak47"}),
    ("M4", {"m4a1", "m4a1_silencer", "m4a1_silencer_off"}),
    ("SMG", {"mac10", "mp9", "mp7", "mp5sd", "ump45", "p90", "bizon"}),
    ("ハンドガン", {"glock", "usp_silencer", "usp_silencer_off", "hkp2000", "p250", "deagle", "fiveseven",
                "tec9", "cz75a", "elite", "revolver"}),
    ("スナイパー", {"awp", "ssg08", "scar20", "g3sg1"}),
    ("ショットガン", {"nova", "xm1014", "mag7", "sawedoff"}),
    ("HEグレネード", {"hegrenade"}),
    ("火炎瓶・焼夷弾", {"inferno", "molotov", "incgrenade"}),
    ("ファマス/ガリル", {"famas", "galilar"}),
]
FLAGS = [("スモーク越しキル", "throughsmoke"), ("壁抜きキル", "penetrated"),
         ("ジャンプ撃ちキル", "attackerinair"), ("目潰し中キル", "attackerblind")]
MAP_JA = {"de_dust2": "ダスト2", "de_inferno": "インフェルノ", "de_mirage": "ミラージュ", "de_ancient": "エインシェント",
          "de_anubis": "アヌビス", "de_nuke": "ニューク", "de_overpass": "オーバーパス", "de_train": "トレイン",
          "de_vertigo": "バーティゴ", "de_cbble": "コブルストーン"}


def wilson(w, n, z=1.96):
    if n == 0:
        return 0.0, 0.0
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def load(path, until):
    ms = [m for m in json.load(open(path, encoding="utf-8")) if len(m["players"]) >= MIN_PLAYERS]
    return [m for m in ms if not until or m["start"][:10] <= until]


def teamkills(logs_dir, until, names):
    """Teamkills in live (non-practice) windows; bots excluded. Returns {killer: Counter(victim)}."""
    tk = defaultdict(Counter)
    live = practice = False
    pend = []
    for path in sorted(glob.glob(os.path.join(logs_dir, "*.log"))):
        for line in open(path, encoding="utf-8", errors="replace"):
            if P.PRACTICE.search(line):
                practice = True
            elif P.NORMAL.search(line):
                practice = False
            m = P.START.match(line)
            if m:
                live, pend = not practice, []
                day = f"{m[3]}-{m[1]}-{m[2]}"
                continue
            if not live:
                continue
            m = P.KILL.match(line)
            if m and m["k_team"] == m["v_team"] and "BOT" not in (m["k_id"], m["v_id"]) and m["k_id"] != m["v_id"]:
                pend.append((names.get(m["k_id"], m["k"].upper()), names.get(m["v_id"], m["v"].upper())))
            if P.OVER.match(line):
                if not until or day <= until:
                    for k, v in pend:
                        tk[k][v] += 1
                live, pend = False, []
    return tk


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("matches")
    ap.add_argument("logs_dir")
    ap.add_argument("--until")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    ms = load(a.matches, a.until)
    print(f"matches: {len(ms)} ({ms[0]['start'][:10]} .. {ms[-1]['start'][:10]})")

    T = defaultdict(lambda: defaultdict(float))
    W = defaultdict(Counter)
    permap = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    best_kills = (0, "", "")
    for m in ms:
        for n, p in m["players"].items():
            t = T[n]
            t["g"] += 1
            if m["winner"] == "DRAW":
                t["d"] += 1
            elif p.get("team") == m["winner"]:
                t["w"] += 1
            elif p.get("team"):
                t["l"] += 1
            for k, v in p.items():
                if isinstance(v, (int, float)):
                    t[k] += v
            W[n].update(p.get("weapons", {}))
            pm = permap[n][m["map"]]
            pm[0] += p.get("kills", 0)
            pm[1] += p.get("deaths", 0)
            pm[2] += 1
            if p.get("kills", 0) > best_kills[0]:
                best_kills = (p["kills"], n, f"{m['start'][5:10]} {MAP_JA.get(m['map'], m['map'])}")
    reg = sorted([n for n in T if T[n]["g"] >= REGULAR_MIN_MATCHES], key=lambda n: n)
    out = {"matches": len(ms)}

    std = []
    for n in reg:
        t = T[n]
        dec = t["w"] + t["l"]
        lo, hi = wilson(t["w"], dec)
        std.append({"name": n, "g": int(t["g"]), "w": int(t["w"]), "l": int(t["l"]), "wr": round(t["w"] / dec, 3),
                    "lo": round(lo, 3), "hi": round(hi, 3), "kd": round(t["kills"] / t["deaths"], 2),
                    "elo": int(1000 + 25 * (t["w"] - t["l"]))})
    out["standings"] = std
    print("\n== standings (by win rate)")
    for s in sorted(std, key=lambda s: -s["wr"]):
        print(f"{s['name']:28} {s['g']:3} {s['w']}-{s['l']}  {s['wr']*100:5.1f}%  [{s['lo']:.3f},{s['hi']:.3f}]  K/D {s['kd']:.2f}  ELO {s['elo']}")

    def top2(vals):
        order = sorted(set(vals.values()), reverse=True)
        first = [n for n in reg if vals[n] == order[0]]
        second = [n for n in reg if len(order) > 1 and vals[n] == order[1]] if len(first) == 1 else []
        return first, order[0], second, (order[1] if len(order) > 1 else None)

    rows = []
    for label, ws in CATS:
        rows.append((label, {n: sum(c for w, c in W[n].items() if w in ws) for n in reg}))
    rows.append(("ナイフ", {n: sum(c for w, c in W[n].items() if "knife" in w or "bayonet" in w) for n in reg}))
    rows.append(("ヘッドショット率", {n: round(T[n]["headshot"] / T[n]["kills"] * 100) for n in reg}))
    rows.append(("ACE", {n: int(T[n]["aces"]) for n in reg}))
    rows.append(("エントリーキル（1試合平均）", {n: round(T[n]["entry_kills"] / T[n]["g"], 2) for n in reg}))
    for label, fl in FLAGS:
        rows.append((label, {n: int(T[n][fl]) for n in reg}))
    rows.append(("フラッシュアシスト", {n: int(T[n]["flash_assists"]) for n in reg}))
    wp = []
    print("\n== weapon / play table (1st / 2nd)")
    for label, vals in rows:
        f, fk, s, sk = top2(vals)
        suffix = "%" if label == "ヘッドショット率" else ""
        wp.append({"w": label, "first": f, "fk": f"{fk}{suffix}", "second": s, "sk": f"{sk}{suffix}" if s else ""})
        print(f"{label:20} {'/'.join(f)} {fk}{suffix}  |  {'/'.join(s)} {sk if s else ''}")
    out["weapons"] = wp
    out["weapon_counts"] = {n: dict(W[n]) for n in reg}
    tec9 = {n: W[n].get("tec9", 0) for n in reg}
    print("\nTec-9:", sorted(tec9.items(), key=lambda x: -x[1])[:4])
    print("most kills in a match:", best_kills)
    print("total aces:", int(sum(T[n]["aces"] for n in T)))

    fav = []
    print("\n== favourite map (best K/D vs own, maps with", FAV_MIN_MATCHES, "+ matches)")
    for n in reg:
        avg = T[n]["kills"] / T[n]["deaths"]
        cands = [(k / d, mp, g) for mp, (k, d, g) in permap[n].items() if g >= FAV_MIN_MATCHES and d]
        kd, mp, g = max(cands)
        small = [(k / d, mp2, g2) for mp2, (k, d, g2) in permap[n].items() if 4 <= g2 < FAV_MIN_MATCHES and d and k / d > kd]
        fav.append({"name": n, "map": MAP_JA.get(mp, mp), "kd": round(kd, 2), "avg": round(avg, 2), "g": g,
                    "small": [(MAP_JA.get(m2, m2), g2, round((k2 / avg - 1) * 100)) for k2, m2, g2 in small]})
        print(f"{n:28} {MAP_JA.get(mp, mp)} {kd:.2f} vs {avg:.2f} (+{(kd/avg-1)*100:.0f}%) {g}試合  small-sample better: {fav[-1]['small']}")
    out["fav"] = fav

    names = {}
    try:
        tg = json.load(open("targets.json", encoding="utf-8"))
        names = {sid: n.upper() for n, sid in tg.items()}
        st = json.load(open("player_stats.json", encoding="utf-8"))
        names.update({v["steam_id"]: n.upper() for n, v in st.get("players", st).items() if v.get("steam_id")})
    except (OSError, ValueError):
        pass
    tk = teamkills(a.logs_dir, a.until, names)
    print("\n== teamkills:", sum(sum(c.values()) for c in tk.values()))
    for k, c in sorted(tk.items(), key=lambda i: -sum(i[1].values())):
        print(f"{k:28} {sum(c.values())}  {dict(c)}")
    out["teamkills"] = {k: dict(c) for k, c in tk.items()}
    zero = [n for n in reg if n not in tk]
    print("no teamkills:", [(n, int(T[n]["g"])) for n in zero])
    if a.json:
        json.dump(out, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
