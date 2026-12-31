import gzip
import json
import requests
import pandas as pd
import duckdb
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
HEADERS = {"User-Agent": "Mozilla/5.0"}
host = "site.api" + ".espn.com"
URL = "https://" + "/".join([host, "apis", "site", "v2", "sports", "basketball", "nba", "injuries"])

resp = requests.get(URL, headers=HEADERS, timeout=15)
resp.raise_for_status()
data = resp.json()

pulled_at = datetime.now(timezone.utc)

# Archive compressed raw JSON payload for replayability
archive_dir = ROOT_DIR / "data" / "raw_archive" / pulled_at.strftime("%Y-%m-%d")
archive_dir.mkdir(parents=True, exist_ok=True)
archive_path = archive_dir / f"nba_injuries_{pulled_at.strftime('%H%M%S')}.json.gz"
with gzip.open(archive_path, "wt", encoding="utf-8") as f:
    json.dump({"pulled_at_utc": pulled_at.isoformat(), "payload": data}, f)

rows = []
for team_block in data.get("injuries", []):
    team_name = team_block.get("displayName", "")
    for item in team_block.get("injuries", []):
        athlete = item.get("athlete", {})
        team_info = athlete.get("team", {})
        details = item.get("details", {})

        rows.append({
            "pulled_at_utc": pulled_at,
            "team_name": team_name,
            "team_abbr": team_info.get("abbreviation"),
            "player_name": athlete.get("displayName"),
            "position": athlete.get("position", {}).get("abbreviation"),
            "status": item.get("status"),
            "injury_type": details.get("type"),
            "return_date": details.get("returnDate"),
            "short_comment": item.get("shortComment"),
        })

df = pd.DataFrame(rows)
db_path = str(ROOT_DIR / "sports_warehouse" / "dev.duckdb")

con = duckdb.connect(db_path)
con.execute("CREATE SCHEMA IF NOT EXISTS raw;")
con.execute("CREATE OR REPLACE TABLE raw.nba_injuries AS SELECT * FROM df;")
con.close()

print(f"Loaded {len(df)} active NBA injury records into raw.nba_injuries (archived -> {archive_path.name})")
