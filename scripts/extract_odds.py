import requests
import pandas as pd
import duckdb
from datetime import datetime, timezone
from pathlib import Path

LEAGUES = {
    "NBA": ("basketball", "nba"),
    "NFL": ("football", "nfl"),
    "NHL": ("hockey", "nhl"),
    "NCAAB": ("basketball", "mens-college-basketball"),
}

HEADERS = {"User-Agent": "Mozilla/5.0"}
host = "site.api" + ".espn.com"

rows = []
pulled_at = datetime.now(timezone.utc)

# 1. Extract across all configured leagues
for league_code, (sport, league_slug) in LEAGUES.items():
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

        home = next(c for c in competitors if c["homeAway"] == "home")
        away = next(c for c in competitors if c["homeAway"] == "away")

        odds_list = comp.get("odds", [])
        odds = odds_list[0] if odds_list else {}

        rows.append({
            "pulled_at_utc": pulled_at,
            "league": league_code,
            "game_id": f"{league_code}_{event['id']}",
            "game_date": event["date"],
            "status": event["status"]["type"]["description"],
            "home_team": home["team"]["displayName"],
            "home_abbr": home["team"]["abbreviation"],
            "home_score": int(home.get("score", 0)),
            "away_team": away["team"]["displayName"],
            "away_abbr": away["team"]["abbreviation"],
            "away_score": int(away.get("score", 0)),
            "odds_provider": odds.get("provider", {}).get("name"),
            "spread_details": odds.get("details"),
            "over_under": odds.get("overUnder"),
        })

df = pd.DataFrame(rows)

# 2. Load into unified DuckDB raw table
ROOT_DIR = Path(__file__).resolve().parent.parent
db_path = str(ROOT_DIR / "sports_warehouse" / "dev.duckdb")

con = duckdb.connect(db_path)
con.execute("CREATE SCHEMA IF NOT EXISTS raw;")
con.execute("CREATE TABLE IF NOT EXISTS raw.sports_scoreboard AS SELECT * FROM df WHERE 1=0;")
con.execute("INSERT INTO raw.sports_scoreboard SELECT * FROM df;")
con.close()

print(f"Loaded {len(df)} total rows across {df['league'].nunique()} leagues into raw.sports_scoreboard at {pulled_at}")
