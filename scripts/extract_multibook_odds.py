import gzip
import json
import requests
import pandas as pd
import duckdb
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = str(ROOT_DIR / "sports_warehouse" / "dev.duckdb")

LEAGUE_PATHS = {
    "NBA": ("basketball", "nba"),
    "NCAAB": ("basketball", "mens-college-basketball"),
    "NFL": ("football", "nfl"),
    "NCAAF": ("football", "college-football"),
    "NHL": ("hockey", "nhl"),
}

HEADERS = {"User-Agent": "Mozilla/5.0"}
CORE_HOST = "sports.core.api" + ".espn.com"

def extract_multibook():
    pulled_at = datetime.now(timezone.utc)
    con = duckdb.connect(DB_PATH)

    # Pull upcoming games already synced in raw.sports_scoreboard
    upcoming = con.execute("""
        SELECT DISTINCT
            league,
            game_id,
            SPLIT_PART(game_id, '_', 2) AS raw_event_id,
            game_date,
            home_team,
            home_abbr,
            away_team,
            away_abbr
        FROM raw.sports_scoreboard
        WHERE status = 'Scheduled'
          AND league IN ('NBA', 'NCAAB', 'NFL', 'NCAAF', 'NHL')
    """).fetchall()

    rows = []
    raw_archive = {}

    for league, game_id, event_id, game_date, home_team, home_abbr, away_team, away_abbr in upcoming:
        sport, league_slug = LEAGUE_PATHS[league]
        url = (
            f"https://{CORE_HOST}/v2/sports/{sport}/leagues/{league_slug}"
            f"/events/{event_id}/competitions/{event_id}/odds"
        )
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
            if resp.status_code == 404:
                continue
            resp.raise_for_status()
            data = resp.json()
            raw_archive[game_id] = data
        except Exception as e:
            print(f"Warning: Multi-book odds fetch failed for {game_id}: {e}")
            continue

        for item in data.get("items", []):
            provider = item.get("provider") or {}
            home_odds = item.get("homeTeamOdds") or {}
            away_odds = item.get("awayTeamOdds") or {}

            rows.append({
                "pulled_at_utc": pulled_at,
                "league": league,
                "game_id": game_id,
                "game_date": game_date,
                "home_team": home_team,
                "home_abbr": home_abbr,
                "away_team": away_team,
                "away_abbr": away_abbr,
                "provider_id": str(provider.get("id", "")),
                "provider_name": provider.get("name"),
                "spread_details": item.get("details"),
                "spread": item.get("spread"),
                "over_under": item.get("overUnder"),
                "home_moneyline": home_odds.get("moneyLine"),
                "away_moneyline": away_odds.get("moneyLine"),
                "home_spread_odds": home_odds.get("spreadOdds"),
                "away_spread_odds": away_odds.get("spreadOdds"),
            })

    # Archive raw multi-book JSON
    archive_dir = ROOT_DIR / "data" / "raw_archive" / pulled_at.strftime("%Y-%m-%d")
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_path = archive_dir / f"multibook_odds_{pulled_at.strftime('%H%M%S')}.json.gz"
    with gzip.open(archive_path, "wt", encoding="utf-8") as f:
        json.dump({"pulled_at_utc": pulled_at.isoformat(), "events": raw_archive}, f)

    if rows:
        df = pd.DataFrame(rows)
        con.execute("CREATE SCHEMA IF NOT EXISTS raw;")
        con.execute("CREATE TABLE IF NOT EXISTS raw.multibook_odds AS SELECT * FROM df WHERE 1=0;")
        con.execute("INSERT INTO raw.multibook_odds BY NAME SELECT * FROM df;")
        print(
            f"Loaded {len(df)} multi-book rows across {df['provider_name'].nunique()} sportsbooks "
            f"(archived -> {archive_path.name})"
        )
    else:
        print("No scheduled multi-book odds rows returned.")

    con.close()

if __name__ == "__main__":
    extract_multibook()
