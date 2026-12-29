import duckdb
import pandas as pd
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = str(ROOT_DIR / "sports_warehouse" / "dev.duckdb")

# NBA Elo Hyperparameters
BASE_ELO = 1500.0
HOME_ADVANTAGE = 100.0    # ~3.5 points of home-court edge
K_FACTOR = 20.0           # Speed of rating updates
SEASON_REGRESSION = 0.75  # Carry over 75% of rating into a new season
B2B_PENALTY = 45.0        # Elo penalty for 0 days rest (back-to-back)
WELL_RESTED_BONUS = 15.0  # Elo bonus for 3+ days rest

con = duckdb.connect(DB_PATH)
games = con.sql("""
    SELECT *
    FROM raw.historical_nba_games
    WHERE season_type IN ('regular-season', 'postseason')
    ORDER BY game_date ASC, game_id ASC
""").df()

ratings = {}
last_game_date = {}
elo_rows = []

def get_rest_adjustment(days_rest: int | None) -> float:
    if days_rest is None or days_rest > 60:
        return 0.0
    if days_rest == 0:
        return -B2B_PENALTY
    if days_rest >= 3:
        return WELL_RESTED_BONUS
    return 0.0

def expected_win_prob(effective_home_elo: float, effective_away_elo: float) -> float:
    diff = (effective_home_elo + HOME_ADVANTAGE) - effective_away_elo
    return 1.0 / (1.0 + 10.0 ** (-diff / 400.0))

for _, row in games.iterrows():
    home = row["home_abbr"]
    away = row["away_abbr"]
    g_date = pd.to_datetime(row["game_date"])

    home_days_rest = None
    away_days_rest = None

    # Calculate days of rest & apply offseason mean regression
    for team in (home, away):
        if team not in ratings:
            ratings[team] = BASE_ELO
        else:
            days_between = (g_date - last_game_date[team]).days - 1
            if team == home:
                home_days_rest = days_between
            else:
                away_days_rest = days_between

            if days_between > 60:
                ratings[team] = (ratings[team] * SEASON_REGRESSION) + (BASE_ELO * (1 - SEASON_REGRESSION))

    # 1. Base pre-game ratings + temporary rest adjustments
    home_elo_pre = ratings[home]
    away_elo_pre = ratings[away]

    home_rest_adj = get_rest_adjustment(home_days_rest)
    away_rest_adj = get_rest_adjustment(away_days_rest)

    eff_home_elo = home_elo_pre + home_rest_adj
    eff_away_elo = away_elo_pre + away_rest_adj

    home_win_prob = expected_win_prob(eff_home_elo, eff_away_elo)
    predicted_home_margin = ((eff_home_elo + HOME_ADVANTAGE) - eff_away_elo) / 28.0

    # 2. Observe actual outcome
    home_score = row["home_score"]
    away_score = row["away_score"]
    actual_margin = home_score - away_score
    home_won = 1.0 if actual_margin > 0 else 0.0

    # 3. Margin-of-Victory multiplier using effective pre-game Elo difference
    winner_elo_diff = (eff_home_elo + HOME_ADVANTAGE - eff_away_elo) if home_won == 1.0 else (eff_away_elo - (eff_home_elo + HOME_ADVANTAGE))
    mov_mult = ((abs(actual_margin) + 3.0) ** 0.8) / (7.5 + 0.006 * winner_elo_diff)

    # 4. Update underlying team ratings for future matchups
    elo_shift = K_FACTOR * mov_mult * (home_won - home_win_prob)
    ratings[home] = home_elo_pre + elo_shift
    ratings[away] = away_elo_pre - elo_shift

    last_game_date[home] = g_date
    last_game_date[away] = g_date

    elo_rows.append({
        "game_id": row["game_id"],
        "game_date": row["game_date"],
        "season_type": row["season_type"],
        "home_abbr": home,
        "away_abbr": away,
        "home_days_rest": home_days_rest,
        "away_days_rest": away_days_rest,
        "home_score": home_score,
        "away_score": away_score,
        "actual_home_margin": actual_margin,
        "home_elo_pre": round(home_elo_pre, 1),
        "away_elo_pre": round(away_elo_pre, 1),
        "elo_win_prob_home": round(home_win_prob, 4),
        "predicted_home_margin": round(predicted_home_margin, 2),
        "closing_spread_text": row["closing_spread_text"],
    })

elo_df = pd.DataFrame(elo_rows)
con.execute("CREATE OR REPLACE TABLE raw.nba_elo_predictions AS SELECT * FROM elo_df;")
current_ratings_df = pd.DataFrame([
    {
        "team_abbr": team,
        "current_elo": round(elo, 1),
        "last_game_date": last_game_date[team].strftime("%Y-%m-%d")
    }
    for team, elo in ratings.items()
])
con.execute("CREATE OR REPLACE TABLE raw.nba_current_elo AS SELECT * FROM current_ratings_df;")

con.close()

print(f"Computed rest-adjusted Elo ratings for {len(elo_df)} historical NBA games!")
