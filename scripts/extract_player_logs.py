import requests
import pandas as pd
import duckdb
from pathlib import Path
import time

HEADERS = {"User-Agent": "Mozilla/5.0"}
host = "site.api" + ".espn.com"
SUMMARY_URL = "https://" + "/".join([host, "apis", "site", "v2", "sports", "basketball", "nba", "summary"])

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = str(ROOT_DIR / "sports_warehouse" / "dev.duckdb")

con = duckdb.connect(DB_PATH)
con.execute("CREATE SCHEMA IF NOT EXISTS raw;")
con.execute("""
    CREATE TABLE IF NOT EXISTS raw.nba_player_logs (
        game_id VARCHAR,
        game_date DATE,
        team_abbr VARCHAR,
        player_id VARCHAR,
        player_name VARCHAR,
        minutes DOUBLE,
        pts INTEGER,
        reb INTEGER,
        ast INTEGER,
        fg3m INTEGER,
        fga INTEGER,
        fta INTEGER,
        tov INTEGER
    );
""")

# Find recent NBA games (last 45 days) not yet in raw.nba_player_logs
missing_games = con.sql("""
    SELECT game_id, game_date
    FROM raw.historical_nba_games
    WHERE CAST(game_date AS DATE) >= CURRENT_DATE - INTERVAL 45 DAY
      AND game_id NOT IN (SELECT DISTINCT game_id FROM raw.nba_player_logs)
    ORDER BY game_date DESC
""").df()

print(f"Fetching box scores for {len(missing_games)} recent NBA games...")

rows = []
for _, g in missing_games.iterrows():
    espn_event_id = g["game_id"].replace("NBA_", "")
    try:
        resp = requests.get(SUMMARY_URL, params={"event": espn_event_id}, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        data = resp.json()

        for team_block in data.get("boxscore", {}).get("players", []):
            team_abbr = team_block["team"]["abbreviation"]
            stat_block = team_block["statistics"][0]
            keys = stat_block["keys"]

            idx_min = keys.index("minutes")
            idx_pts = keys.index("points")
            idx_reb = keys.index("rebounds")
            idx_ast = keys.index("assists")
            idx_fg = keys.index("fieldGoalsMade-fieldGoalsAttempted")
            idx_3p = keys.index("threePointFieldGoalsMade-threePointFieldGoalsAttempted")
            idx_ft = keys.index("freeThrowsMade-freeThrowsAttempted")
            idx_tov = keys.index("turnovers")

            for athlete_row in stat_block.get("athletes", []):
                if athlete_row.get("didNotPlay") or not athlete_row.get("stats"):
                    continue
                stats = athlete_row["stats"]
                athlete = athlete_row["athlete"]

                fga = int(stats[idx_fg].split("-")[1])
                fg3m = int(stats[idx_3p].split("-")[0])
                fta = int(stats[idx_ft].split("-")[1])

                rows.append({
                    "game_id": g["game_id"],
                    "game_date": g["game_date"],
                    "team_abbr": team_abbr,
                    "player_id": str(athlete["id"]),
                    "player_name": athlete["displayName"],
                    "minutes": float(stats[idx_min]),
                    "pts": int(stats[idx_pts]),
                    "reb": int(stats[idx_reb]),
                    "ast": int(stats[idx_ast]),
                    "fg3m": fg3m,
                    "fga": fga,
                    "fta": fta,
                    "tov": int(stats[idx_tov]),
                })
    except Exception as e:
        print(f"Skipped {g['game_id']}: {e}")
    time.sleep(0.05)

if rows:
    df = pd.DataFrame(rows)
    con.execute("INSERT INTO raw.nba_player_logs SELECT * FROM df;")
    print(f"Inserted {len(df)} player box-score rows into raw.nba_player_logs.")
else:
    print("No new player box scores to insert.")

con.close()
