#!/usr/bin/env python3
"""
SpinEdge data collector for WTT / ITTF senior singles results.

Downloads WTT's official per-event results files and turns them into a
SQLite database (and CSVs). For SpinEdge itself only `scan` is needed:
`spinedge wtt convert-results` reads the raw files directly.

Commands
--------
  scan     Download results files for a range of event IDs (skips 404s).
  build    Parse every downloaded file into data/wtt_results.db.
  export   Write the database tables to data/csv/*.csv.
  summary  Print a quick overview of what was collected.

Typical first run
-----------------
  pip install requests brotli
  python scripts/spinedge_collect.py scan --start 2000 --end 3400   (from backend/)
  uv run spinedge wtt convert-results    # raw files -> data/wtt/results_matches.csv
  uv run spinedge wtt import --matches data/wtt/results_matches.csv

Optional, the collector's own database and CSVs (men's and women's):
  python scripts/spinedge_collect.py build
  python scripts/spinedge_collect.py export
  python scripts/spinedge_collect.py summary

Notes
-----
* The results host always sends Brotli-compressed JSON, so the `brotli`
  package is required for `requests` to decode it.
* Event names and official tiers are NOT in the results files. `build`
  infers a tier from the draw shape; correct or name events by adding rows
  to data/events_meta.csv (columns: event_id,name,tier).
* Only senior Men's and Women's Singles are kept, plus the singles
  rubbers inside team ties. Doubles, youth and para events are skipped.
* Be polite: keep the delay at 1 second or more, and check WTT's and the
  ITTF's terms of use before using the data commercially.
"""

import argparse
import csv
import json
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

BASE_URL = (
    "https://wtt-web-frontdoor-cthahjeqhbh6aqe3.a01.azurefd.net/"
    "websitearchivedresults/{event_id}/officialresult/officialresult.json"
)
USER_AGENT = "SpinEdge-research-collector/0.1 (personal, non-commercial research)"

SINGLES_PREFIXES = ("TTEMSINGLES", "TTEWSINGLES")
TEAM_PREFIXES = ("TTEMTEAM", "TTEWTEAM")
SINGLES_SUBEVENTS = {"Men Singles": "MS", "Women Singles": "WS"}

ROUND_NAMES = {
    "FNL-": "F",
    "SFNL": "SF",
    "QFNL": "QF",
    "8FNL": "R16",
    "R32-": "R32",
    "R64-": "R64",
    "R128": "R128",
}


# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------

def paths(data_dir: Path) -> dict:
    return {
        "raw": data_dir / "raw",
        "missing": data_dir / "raw" / "_missing.json",
        "db": data_dir / "wtt_results.db",  # not spinedge.db: that is the demo database
        "csv": data_dir / "csv",
        "meta": data_dir / "events_meta.csv",
    }


# --------------------------------------------------------------------------
# scan
# --------------------------------------------------------------------------

def load_missing(path: Path) -> set:
    if path.exists():
        return set(json.loads(path.read_text()))
    return set()


def save_missing(path: Path, missing: set) -> None:
    path.write_text(json.dumps(sorted(missing)))


def fetch_event(session, event_id: int, retries: int = 3):
    """Return (status, parsed_json_or_None)."""
    url = BASE_URL.format(event_id=event_id)
    for attempt in range(retries):
        try:
            resp = session.get(url, timeout=60)
        except Exception as exc:  # network hiccup: back off and retry
            wait = 5 * (attempt + 1)
            print(f"  {event_id}: network error ({exc.__class__.__name__}), retry in {wait}s")
            time.sleep(wait)
            continue
        if resp.status_code == 404:
            return 404, None
        if resp.status_code == 200:
            try:
                return 200, resp.json()
            except ValueError:
                return "bad-json", None
        wait = 10 * (attempt + 1)
        print(f"  {event_id}: HTTP {resp.status_code}, retry in {wait}s")
        time.sleep(wait)
    return "failed", None


def cmd_scan(args) -> None:
    try:
        import requests
        import brotli  # noqa: F401  (needed so requests can decode the responses)
    except ImportError:
        sys.exit("Install the dependencies first:  pip install requests brotli")

    p = paths(args.data_dir)
    p["raw"].mkdir(parents=True, exist_ok=True)
    missing = load_missing(p["missing"])

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept-Encoding": "br, gzip"})

    found = skipped = not_found = failed = 0
    ids = range(args.start, args.end + 1)
    print(f"Scanning event IDs {args.start}-{args.end} ({len(ids)} IDs, {args.delay}s delay)")
    for event_id in ids:
        out = p["raw"] / f"{event_id}.json"
        if out.exists() and not args.refresh:
            skipped += 1
            continue
        if event_id in missing and not args.recheck_missing:
            skipped += 1
            continue

        status, data = fetch_event(session, event_id)
        if status == 200 and isinstance(data, list) and data:
            out.write_text(json.dumps(data))
            missing.discard(event_id)
            found += 1
            first = data[0].get("startDateLocal", "?")
            print(f"  {event_id}: {len(data)} matches (first match {first})")
        elif status in (404, 200):
            missing.add(event_id)
            not_found += 1
        else:
            failed += 1
            print(f"  {event_id}: gave up ({status})")

        if (found + not_found + failed) % 25 == 0:
            save_missing(p["missing"], missing)
        time.sleep(args.delay)

    save_missing(p["missing"], missing)
    print(f"Done. new files: {found}, not found: {not_found}, failed: {failed}, skipped: {skipped}")


# --------------------------------------------------------------------------
# Parsing helpers
# --------------------------------------------------------------------------

def parse_utc(match_card: dict):
    dt = (match_card.get("matchDateTime") or {}).get("startDateUTC")
    if not dt:
        return None
    try:
        return datetime.strptime(dt, "%m/%d/%Y %H:%M:%S").strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def parse_duration(match_card: dict):
    dur = (match_card.get("matchDateTime") or {}).get("duration")
    if not dur:
        return None
    try:
        h, m, s = (int(x) for x in dur.split(":"))
        return h * 3600 + m * 60 + s
    except ValueError:
        return None


def parse_games(game_scores: str):
    """'11-5,11-8,5-11,0-0' -> [(11, 5), (11, 8), (5, 11)] (unplayed 0-0 games dropped)."""
    games = []
    for g in (game_scores or "").split(","):
        g = g.strip()
        if "-" not in g:
            continue
        a, _, b = g.partition("-")
        try:
            a, b = int(a), int(b)
        except ValueError:
            continue
        if a == 0 and b == 0:
            continue
        games.append((a, b))
    return games


def parse_overall(overall: str):
    """'3-1' -> (3, 1, ''), '0-3 INJ' -> (0, 3, 'INJ'). Returns (None, None, flag) if unreadable."""
    overall = (overall or "").strip()
    parts = overall.split()
    flag = " ".join(parts[1:]).upper() if len(parts) > 1 else ""
    if not parts or "-" not in parts[0]:
        return None, None, flag or overall.upper()
    a, _, b = parts[0].partition("-")
    try:
        return int(a), int(b), flag
    except ValueError:
        return None, None, flag


def round_info(document_code: str):
    code = document_code[22:26] if len(document_code) >= 26 else ""
    if code.startswith("RND"):
        return "Q" + code[3:].strip("-"), True
    if code.startswith("QE"):  # "Qualification Elimination Round" after qualifying groups
        return "QE", True
    if code.startswith("GP"):
        return "G" + code[2:].strip("-"), False
    return ROUND_NAMES.get(code, code.strip("-") or "?"), False


def single_player(competitor: dict):
    players = competitor.get("players") or []
    if len(players) != 1:
        return None
    pl = players[0]
    pid = str(pl.get("playerId") or competitor.get("competitiorId") or "").strip()
    if not pid.isdigit():
        return None
    return {
        "id": int(pid),
        "name": (pl.get("playerName") or competitor.get("competitiorName") or "").strip(),
        "org": (pl.get("playerOrgCode") or competitor.get("competitiorOrg") or "").strip(),
        "irm": (competitor.get("irm") or "").strip().upper(),
    }


def match_row(event_id: int, mc: dict, sub_event: str, is_team_rubber: bool):
    """Turn one singles match card into a row dict, or None if it isn't usable."""
    comps = mc.get("competitiors") or []
    if len(comps) != 2:
        return None
    p1, p2 = single_player(comps[0]), single_player(comps[1])
    if not p1 or not p2:
        return None

    doc = mc.get("documentCode") or ""
    round_name, is_qual = round_info(doc)
    games = parse_games(mc.get("resultsGameScores") or mc.get("gameScores"))
    g1, g2, flag = parse_overall(mc.get("resultOverallScores") or mc.get("overallScores"))

    irms = {p1["irm"], p2["irm"]} - {"", "OK"}
    if flag == "WO" or "WO" in irms or (not games and g1 is not None and g1 + g2 > 0):
        status = "walkover"
    elif flag in ("INJ", "RET") or irms & {"INJ", "RET", "DNF"}:
        status = "retired"
    elif irms & {"DSQ", "DQ"} or flag in ("DSQ", "DQ"):
        status = "disqualified"
    elif g1 is None or not games:
        status = "unknown"
    else:
        status = "completed"

    if g1 is None or g2 is None or g1 == g2:
        winner = None
    else:
        winner = p1["id"] if g1 > g2 else p2["id"]

    best_of = (mc.get("matchConfig") or {}).get("bestOfXGames")
    return {
        "event_id": event_id,
        "document_code": doc,
        "sub_event": sub_event,
        "round": round_name,
        "is_qualifying": int(is_qual),
        "is_team_rubber": int(is_team_rubber),
        "description": mc.get("subEventDescription"),
        "start_utc": parse_utc(mc),
        "duration_sec": parse_duration(mc),
        "best_of": best_of,
        "p1_id": p1["id"], "p1_name": p1["name"], "p1_org": p1["org"],
        "p2_id": p2["id"], "p2_name": p2["name"], "p2_org": p2["org"],
        "p1_games": g1, "p2_games": g2,
        "winner_id": winner,
        "status": status,
        "game_scores": ",".join(f"{a}-{b}" for a, b in games),
        "p1_points": sum(a for a, _ in games),
        "p2_points": sum(b for _, b in games),
        "n_games": len(games),
        "venue": mc.get("venueName"),
    }


def rows_from_event_file(event_id: int, data: list):
    """Yield singles match rows from one event's results file."""
    for item in data:
        mc = item.get("match_card") or {}
        doc = (mc.get("documentCode") or item.get("documentCode") or "")
        sub_type = item.get("subEventType") or ""

        if doc.startswith(SINGLES_PREFIXES) and sub_type in SINGLES_SUBEVENTS:
            row = match_row(event_id, mc, SINGLES_SUBEVENTS[sub_type], False)
            if row:
                yield row

        elif doc.startswith(TEAM_PREFIXES):
            sub_event = "MS" if doc.startswith("TTEMTEAM") else "WS"
            parent = mc.get("teamParentData") or {}
            rubbers = ((parent.get("extended_info") or {}).get("matches")) or []
            for rubber in rubbers:
                rmc = (rubber or {}).get("match_result")
                if rmc:
                    row = match_row(event_id, rmc, sub_event, True)
                    if row:
                        yield row


def infer_tier(rows: list, sub_types: set) -> str:
    """Best guess of the event tier from its draw shape. Override in events_meta.csv."""
    if any(r["is_team_rubber"] for r in rows):
        return "Team championships"
    singles = [r for r in rows if not r["is_team_rubber"]]
    if not singles:
        return "Unknown"
    rounds = Counter(r["round"] for r in singles)
    has_qual = any(r["is_qualifying"] for r in singles)
    has_groups = any(k.startswith("G") for k in rounds)
    has_doubles = any("Doubles" in s for s in sub_types)
    genders = max(1, len({r["sub_event"] for r in singles}))
    r64_per_gender = rounds.get("R64", 0) / genders

    if rounds.get("R128"):
        return "World Championships (individual)"
    if has_groups and rounds.get("R32") and not rounds.get("R64") and has_doubles:
        return "Contender"  # Contenders run qualifying groups before a 32-player main draw
    if has_groups:
        return "Group-stage event (World Cup / continental)"
    if rounds.get("R16") and not rounds.get("R32") and not has_qual:
        return "WTT Finals"
    if rounds.get("R32") and not rounds.get("R64") and not has_qual and not has_doubles:
        return "WTT Champions"
    if r64_per_gender >= 30:
        return "Grand Smash (or large-draw event)"
    if r64_per_gender >= 12:
        return "Star Contender"
    if rounds.get("R32") and (has_qual or has_doubles):
        return "Contender"
    return "Unknown"


# --------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------

SCHEMA = """
DROP TABLE IF EXISTS events;
DROP TABLE IF EXISTS players;
DROP TABLE IF EXISTS matches;

CREATE TABLE events (
    event_id        INTEGER PRIMARY KEY,
    name            TEXT,
    tier            TEXT,
    tier_source     TEXT,      -- 'inferred' or 'manual'
    venue           TEXT,
    first_match_utc TEXT,
    last_match_utc  TEXT,
    n_singles       INTEGER,
    sub_events      TEXT
);

CREATE TABLE players (
    player_id   INTEGER PRIMARY KEY,
    name        TEXT,
    org         TEXT,
    first_seen  TEXT,
    last_seen   TEXT,
    n_matches   INTEGER
);

CREATE TABLE matches (
    match_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id        INTEGER,
    document_code   TEXT,
    sub_event       TEXT,     -- MS or WS
    round           TEXT,     -- F, SF, QF, R16, R32, R64, R128, Q1.., G01..
    is_qualifying   INTEGER,
    is_team_rubber  INTEGER,
    description     TEXT,
    start_utc       TEXT,
    duration_sec    INTEGER,
    best_of         INTEGER,
    p1_id INTEGER, p1_name TEXT, p1_org TEXT,
    p2_id INTEGER, p2_name TEXT, p2_org TEXT,
    p1_games INTEGER, p2_games INTEGER,
    winner_id       INTEGER,
    status          TEXT,     -- completed, retired, walkover, disqualified, unknown
    game_scores     TEXT,
    p1_points INTEGER, p2_points INTEGER,
    n_games         INTEGER,
    venue           TEXT,
    UNIQUE (event_id, document_code)
);

CREATE INDEX idx_matches_time ON matches (start_utc);
CREATE INDEX idx_matches_p1 ON matches (p1_id);
CREATE INDEX idx_matches_p2 ON matches (p2_id);
"""


def load_meta(path: Path) -> dict:
    meta = {}
    if path.exists():
        with path.open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                try:
                    meta[int(row["event_id"])] = row
                except (KeyError, ValueError):
                    continue
    return meta


def cmd_build(args) -> None:
    p = paths(args.data_dir)
    files = sorted(p["raw"].glob("[0-9]*.json"), key=lambda f: int(f.stem))
    if not files:
        sys.exit(f"No results files in {p['raw']}. Run `scan` first.")

    meta = load_meta(p["meta"])
    con = sqlite3.connect(p["db"])
    con.executescript(SCHEMA)

    match_cols = None
    total = 0
    for f in files:
        event_id = int(f.stem)
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
        except ValueError:
            print(f"  {event_id}: unreadable file, skipped")
            continue
        sub_types = {item.get("subEventType") or "" for item in data}
        rows = list(rows_from_event_file(event_id, data))
        if not rows:
            continue  # youth, para, doubles-only or empty events

        m = meta.get(event_id, {})
        tier = (m.get("tier") or "").strip()
        inferred = infer_tier(rows, sub_types)
        # In Contenders the groups are a qualifying stage, not the main draw.
        if (tier or inferred) == "Contender":
            for r in rows:
                if r["round"].startswith("G"):
                    r["is_qualifying"] = 1

        if match_cols is None:
            match_cols = list(rows[0].keys())
        con.executemany(
            f"INSERT OR IGNORE INTO matches ({','.join(match_cols)}) "
            f"VALUES ({','.join('?' * len(match_cols))})",
            [tuple(r[c] for c in match_cols) for r in rows],
        )

        times = sorted(r["start_utc"] for r in rows if r["start_utc"])
        con.execute(
            "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)",
            (
                event_id,
                (m.get("name") or "").strip() or None,
                tier or inferred,
                "manual" if tier else "inferred",
                Counter(r["venue"] for r in rows).most_common(1)[0][0],
                times[0] if times else None,
                times[-1] if times else None,
                len(rows),
                ";".join(sorted(s for s in sub_types if s)),
            ),
        )
        total += len(rows)

    con.execute(
        """
        INSERT INTO players
        SELECT pid, name, org, MIN(t), MAX(t), COUNT(*) FROM (
            SELECT p1_id AS pid, p1_name AS name, p1_org AS org, start_utc AS t FROM matches
            UNION ALL
            SELECT p2_id, p2_name, p2_org, start_utc FROM matches
        ) GROUP BY pid
        """
    )
    con.commit()
    n_events = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    n_players = con.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    con.close()
    print(f"Built {p['db']}: {n_events} events, {total} singles matches, {n_players} players")


# --------------------------------------------------------------------------
# export / summary
# --------------------------------------------------------------------------

def cmd_export(args) -> None:
    p = paths(args.data_dir)
    if not p["db"].exists():
        sys.exit("No database yet. Run `build` first.")
    p["csv"].mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p["db"])
    for table, order in (("events", "first_match_utc"), ("players", "player_id"),
                         ("matches", "start_utc")):
        cur = con.execute(f"SELECT * FROM {table} ORDER BY {order}")
        out = p["csv"] / f"{table}.csv"
        with out.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow([d[0] for d in cur.description])
            writer.writerows(cur)
        print(f"  wrote {out}")
    con.close()


def cmd_summary(args) -> None:
    p = paths(args.data_dir)
    if not p["db"].exists():
        sys.exit("No database yet. Run `build` first.")
    con = sqlite3.connect(p["db"])
    q = lambda sql: con.execute(sql).fetchall()  # noqa: E731

    print("Matches by year and gender:")
    for year, sub, n in q("SELECT substr(start_utc,1,4), sub_event, COUNT(*) FROM matches "
                          "GROUP BY 1,2 ORDER BY 1,2"):
        print(f"  {year}  {sub}  {n}")
    print("\nMatch status:")
    for status, n in q("SELECT status, COUNT(*) FROM matches GROUP BY 1 ORDER BY 2 DESC"):
        print(f"  {status:<13}{n}")
    print("\nEvents by inferred/manual tier:")
    for tier, n in q("SELECT tier, COUNT(*) FROM events GROUP BY 1 ORDER BY 2 DESC"):
        print(f"  {n:>4}  {tier}")
    print("\nMost recent events:")
    for row in q("SELECT event_id, substr(first_match_utc,1,10), tier, venue, n_singles "
                 "FROM events ORDER BY first_match_utc DESC LIMIT 8"):
        print(f"  {row[0]}  {row[1]}  {row[2]:<36} {row[3]}  ({row[4]} matches)")
    con.close()


# --------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description="SpinEdge WTT results collector")
    ap.add_argument("--data-dir", type=Path, default=Path("data"),
                    help="where raw files, the database and CSVs live (default: ./data)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", help="download results files for a range of event IDs")
    s.add_argument("--start", type=int, required=True)
    s.add_argument("--end", type=int, required=True)
    s.add_argument("--delay", type=float, default=1.5, help="seconds between requests (keep >= 1)")
    s.add_argument("--refresh", action="store_true", help="re-download files you already have")
    s.add_argument("--recheck-missing", action="store_true", help="retry IDs that were 404 before")
    s.set_defaults(func=cmd_scan)

    sub.add_parser("build", help="parse raw files into SQLite").set_defaults(func=cmd_build)
    sub.add_parser("export", help="write CSVs from the database").set_defaults(func=cmd_export)
    sub.add_parser("summary", help="print an overview").set_defaults(func=cmd_summary)

    args = ap.parse_args()
    if getattr(args, "delay", 1.5) < 1:
        sys.exit("Please keep --delay at 1 second or more.")
    args.func(args)


if __name__ == "__main__":
    main()