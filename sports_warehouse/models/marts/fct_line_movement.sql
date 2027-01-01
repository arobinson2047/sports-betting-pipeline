{{ config(materialized='table') }}

WITH raw_snapshots AS (
    SELECT
        league,
        CAST(game_id AS VARCHAR) AS game_id,
        CAST(game_date AS TIMESTAMP) AS game_timestamp_utc,
        status AS game_status,
        home_team,
        home_abbr,
        away_team,
        away_abbr,
        CAST(pulled_at_utc AS TIMESTAMP) AS pulled_at_utc,
        spread_details,
        -- Normalize every snapshot to Home Team perspective (- = home favored)
        CASE
            WHEN spread_details = 'EVEN' THEN 0.0
            WHEN SPLIT_PART(spread_details, ' ', 1) = home_abbr
                THEN TRY_CAST(SPLIT_PART(spread_details, ' ', 2) AS DOUBLE)
            WHEN SPLIT_PART(spread_details, ' ', 1) = away_abbr
                THEN ABS(TRY_CAST(SPLIT_PART(spread_details, ' ', 2) AS DOUBLE))
            ELSE NULL
        END AS home_spread,
        CAST(over_under AS DOUBLE) AS over_under_line,
        TRY_CAST(home_moneyline AS DOUBLE) AS home_ml,
        TRY_CAST(away_moneyline AS DOUBLE) AS away_ml
    FROM {{ source('raw_sports', 'sports_scoreboard') }}
    WHERE spread_details IS NOT NULL
      AND CAST(pulled_at_utc AS TIMESTAMP) < CAST(game_date AS TIMESTAMP)
),

line_extremes AS (
    SELECT DISTINCT
        league,
        game_id,
        game_timestamp_utc,
        home_abbr,
        away_abbr,
        FIRST_VALUE(pulled_at_utc) OVER (PARTITION BY game_id ORDER BY pulled_at_utc ASC) AS first_pulled_utc,
        LAST_VALUE(pulled_at_utc) OVER (
            PARTITION BY game_id ORDER BY pulled_at_utc ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS closing_pulled_utc,
        FIRST_VALUE(spread_details) OVER (PARTITION BY game_id ORDER BY pulled_at_utc ASC) AS opening_spread_text,
        LAST_VALUE(spread_details) OVER (
            PARTITION BY game_id ORDER BY pulled_at_utc ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS closing_spread_text,
        FIRST_VALUE(home_spread) OVER (PARTITION BY game_id ORDER BY pulled_at_utc ASC) AS home_opening_spread,
        LAST_VALUE(home_spread) OVER (
            PARTITION BY game_id ORDER BY pulled_at_utc ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS home_closing_spread,
        FIRST_VALUE(over_under_line) OVER (PARTITION BY game_id ORDER BY pulled_at_utc ASC) AS opening_total,
        LAST_VALUE(over_under_line) OVER (
            PARTITION BY game_id ORDER BY pulled_at_utc ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS closing_total,
        LAST_VALUE(home_ml) OVER (
            PARTITION BY game_id ORDER BY pulled_at_utc ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS home_closing_ml,
        LAST_VALUE(away_ml) OVER (
            PARTITION BY game_id ORDER BY pulled_at_utc ASC
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS away_closing_ml,
        COUNT(*) OVER (PARTITION BY game_id) AS pregame_snapshot_count
    FROM raw_snapshots
),

devigged AS (
    SELECT
        *,
        CASE
            WHEN home_closing_ml < 0 THEN ABS(home_closing_ml) / (ABS(home_closing_ml) + 100.0)
            WHEN home_closing_ml > 0 THEN 100.0 / (home_closing_ml + 100.0)
            ELSE NULL
        END AS home_raw_prob,
        CASE
            WHEN away_closing_ml < 0 THEN ABS(away_closing_ml) / (ABS(away_closing_ml) + 100.0)
            WHEN away_closing_ml > 0 THEN 100.0 / (away_closing_ml + 100.0)
            ELSE NULL
        END AS away_raw_prob
    FROM line_extremes
)

SELECT
    league,
    game_id,
    game_timestamp_utc,
    away_abbr || ' @ ' || home_abbr AS matchup,
    pregame_snapshot_count,
    opening_spread_text,
    closing_spread_text,
    home_opening_spread,
    home_closing_spread,
    ROUND(home_closing_spread - home_opening_spread, 2) AS home_spread_movement,
    opening_total,
    closing_total,
    ROUND(closing_total - opening_total, 2) AS total_movement,
    home_closing_ml,
    away_closing_ml,
    ROUND(home_raw_prob / NULLIF(home_raw_prob + away_raw_prob, 0), 4) AS home_closing_novig_prob,
    ROUND(away_raw_prob / NULLIF(home_raw_prob + away_raw_prob, 0), 4) AS away_closing_novig_prob,
    CASE
        WHEN ABS(home_closing_spread - home_opening_spread) >= 1.5 THEN 'SIGNIFICANT_MOVE'
        WHEN ABS(home_closing_spread - home_opening_spread) > 0 THEN 'MINOR_MOVE'
        ELSE 'NO_MOVE'
    END AS line_movement_flag,
    first_pulled_utc,
    closing_pulled_utc,
FROM devigged
QUALIFY ROW_NUMBER() OVER (PARTITION BY game_id ORDER BY closing_pulled_utc DESC, pregame_snapshot_count DESC) = 1
