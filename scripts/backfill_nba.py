import requests
import pandas as pd
import duckdb
from datetime import datetime, timedelta
from pathlib import Path
import time

HEADERS = {"User-Agent": "Mozilla/5.0"}
host = "site.api" + ".espn.com"
BASE_URL = "https://" + "/".join([host, "apis", "site", "v2", "sports", "basketball", "nba", "scoreboard"])

# Pull the 2024-25 season through today
START_DATE = datetime.now() - timedelta(days=3)

END_DATE = datetime.now() - timedelta(days=1)

rows = []
current_date = START_DATE

print(f"Fetching historical NBA games from {START_DATE.date()} to {END_DATE.date()}...")

while current_date <= END_DATE:
    date_str = current_date.strftime("%Y%m%d")
    try:
        resp = requests.get(BASE_URL, params={"dates": date_str}, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        
        for event in data.get("events", []):
            status = event["status"]["type"]["description"]
            if status != "Final":
                continue
                
            comp = event["competitions"][0]
            competitors = comp["competitors"]
            home = next(c for c in competitors if c["homeAway"] == "home")
            away = next(c for c in competitors if c["homeAway"] == "away")
            
            odds_list = comp.get("odds", [])
            odds = odds_list[0] if odds_list else {}

            rows.append({
                "game_id": f"NBA_{event['id']}",
                "game_date": event["date"][:10],
                "season_type": event.get("season", {}).get("slug", "regular-season"),
                "home_team": home["team"]["displayName"],
                "home_abbr": home["team"]["abbreviation"],
                "home_score": int(home["score"]),
                "away_team": away["team"]["displayName"],
                "away_abbr": away["team"]["abbreviation"],
                "away_score": int(away["score"]),
                "closing_spread_text": odds.get("details"),
                "closing_over_under": odds.get("overUnder"),
            })
    except Exception as e:
        print(f"Skipping {date_str}: {e}")
    
    # Print progress every 30 days
    if current_date.day == 1:
        print(f"  Processed through {current_date.strftime('%Y-%m')} ({len(rows)} final games collected)...")
        
    current_date += timedelta(days=1)
    time.sleep(0.05)  # Polite rate limit

df = pd.DataFrame(rows).drop_duplicates(subset=["game_id"])

ROOT_DIR = Path(__file__).resolve().parent.parent
db_path = str(ROOT_DIR / "sports_warehouse" / "dev.duckdb")

con = duckdb.connect(db_path)
con.execute("CREATE SCHEMA IF NOT EXISTS raw;")
con.execute("CREATE TABLE IF NOT EXISTS raw.historical_nba_games AS SELECT * FROM df WHERE 1=0;")
con.execute("DELETE FROM raw.historical_nba_games WHERE game_id IN (SELECT game_id FROM df);")
con.execute("INSERT INTO raw.historical_nba_games SELECT * FROM df;")
con.close()


print(f"Done! Loaded {len(df)} historical NBA games into raw.historical_nba_games.")
