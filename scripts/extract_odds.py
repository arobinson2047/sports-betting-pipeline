import requests
import pandas as pd
import duckdb
from datetime import datetime, timezone
from pathlib import Path

TEAM_LEAGUES = {
    "NBA": ("basketball", "nba"),
    "NCAAB": ("basketball", "mens-college-basketball"),
    "NFL": ("football", "nfl"),
    "NCAAF": ("football", "college-football"),
    "NHL": ("hockey", "nhl"),
    "EPL": ("soccer", "eng.1"),
    "UCL": ("soccer", "uefa.champions"),
    "MLS": ("soccer", "usa.1"),
}

TENNIS_TOURS = {
    "ATP": ("tennis", "atp"),
    "WTA": ("tennis", "wta"),
}

HEADERS = {"User-Agent": "Mozilla/5.0"}
host = "site.api" + ".espn.com"

rows = []
pulled_at = datetime.now(timezone.utc)

# 1. Extract Team Sports (NBA, NCAAB, NFL, NCAAF, NHL, Soccer)
for league_code, (sport, league_slug) in TEAM_LEAGUES.items():
    url = "https://" + "/".join([host, "apis", "site", "v2", "sports", sport, league_slug, "scoreboard"])
    try:
        response = requests.get(url, headers=HEADERS, timeout=15)
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        print(f"Warning: Failed to fetch {league_code}: {e}")
        continue

    for event in data.get("events", []):
        comp = event["competitions"][0]
        competitors = comp["competitors"]

        home = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
        away = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])

        odds_list = comp.get("odds", [])
        odds = odds_list[0] if odds_list else {}

        odds_list = comp.get("odds") or []
        odds = odds_list[0] if (odds_list and isinstance(odds_list[0], dict)) else {}

        rows.append({
            "pulled_at_utc": pulled_at,
            "league": league_code,
            "game_id": f"{league_code}_{event['id']}",
            "game_date": event["date"],
            "status": event["status"]["type"]["description"],
            "home_team": home["team"]["displayName"],
            "home_abbr": home["team"].get("abbreviation", home["team"]["shortDisplayName"]),
            "home_score": int(home.get("score") or 0),
            "away_team": away["team"]["displayName"],
            "away_abbr": away["team"].get("abbreviation", away["team"]["shortDisplayName"]),
            "away_score": int(away.get("score") or 0),
            "odds_provider": (odds.get("provider") or {}).get("name"),
            "spread_details": odds.get("details"),
            "over_under": odds.get("overUnder"),
        })


# 2. Extract Tennis (Nested inside tournament groupings)
for tour_code, (sport, tour_slug) in TENNIS_TOURS.items():
    url = "https://" + "/".join([host, "apis", "site", "v2", "sports", sport, tour_slug, "scoreboard"])
    try:
        response = requests.get(url, headers=HEADERS, timeout=15)
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        print(f"Warning: Failed to fetch {tour_code}: {e}")
        continue

    for event in data.get("events", []):
        for grouping in event.get("groupings", []):
            for comp in grouping.get("competitions", []):
                competitors = comp.get("competitors", [])
                if len(competitors) < 2:
                    continue
                p1, p2 = competitors[0], competitors[1]
                p1_name = p1.get("athlete", {}).get("displayName", "Player 1")
                p2_name = p2.get("athlete", {}).get("displayName", "Player 2")

                rows.append({
                    "pulled_at_utc": pulled_at,
                    "league": tour_code,
                    "game_id": f"{tour_code}_{comp['id']}",
                    "game_date": comp.get("date", event["date"]),
                    "status": comp.get("status", {}).get("type", {}).get("description", "Scheduled"),
                    "home_team": p1_name,
                    "home_abbr": p1_name.split()[-1].upper(),
                    "home_score": int(p1.get("score") or 0),
                    "away_team": p2_name,
                    "away_abbr": p2_name.split()[-1].upper(),
                    "away_score": int(p2.get("score") or 0),
                    "odds_provider": None,
                    "spread_details": None,
                    "over_under": None,
                })

df = pd.DataFrame(rows)

ROOT_DIR = Path(__file__).resolve().parent.parent
db_path = str(ROOT_DIR / "sports_warehouse" / "dev.duckdb")

con = duckdb.connect(db_path)
con.execute("CREATE SCHEMA IF NOT EXISTS raw;")
con.execute("CREATE TABLE IF NOT EXISTS raw.sports_scoreboard AS SELECT * FROM df WHERE 1=0;")
con.execute("INSERT INTO raw.sports_scoreboard SELECT * FROM df;")
con.close()

print(f"Loaded {len(df)} total rows across {df['league'].nunique()} leagues into raw.sports_scoreboard")
