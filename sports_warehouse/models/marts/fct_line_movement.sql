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
        pulled_at_utc,
        spread_details,
        CASE 
            WHEN spread_details = 'EVEN' THEN 0.0
            WHEN spread_details IS NOT NULL THEN TRY_CAST(SPLIT_PART(spread_details, ' ', 2) AS DOUBLE)
            ELSE NULL 
        END AS parsed_spread,
        CAST(over_under AS DOUBLE) AS over_under_line
    FROM {{ source('raw_sports', 'sports_scoreboard') }}
    WHERE spread_details IS NOT NULL
),

line_extremes AS (
    SELECT DISTINCT
        league,
        game_id,
        game_timestamp_utc,
        game_status,
        home_abbr,
        away_abbr,
        FIRST_VALUE(pulled_at_utc) OVER (PARTITION BY game_id ORDER BY pulled_at_utc ASC) AS first_pulled_utc,
        LAST_VALUE(pulled_at_utc) OVER (
            PARTITION BY game_id ORDER BY pulled_at_utc ASC 
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS last_pulled_utc,
        FIRST_VALUE(spread_details) OVER (PARTITION BY game_id ORDER BY pulled_at_utc ASC) AS opening_spread_text,
        LAST_VALUE(spread_details) OVER (
            PARTITION BY game_id ORDER BY pulled_at_utc ASC 
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS current_spread_text,
        FIRST_VALUE(parsed_spread) OVER (PARTITION BY game_id ORDER BY pulled_at_utc ASC) AS opening_spread,
        LAST_VALUE(parsed_spread) OVER (
            PARTITION BY game_id ORDER BY pulled_at_utc ASC 
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS current_spread,
        FIRST_VALUE(over_under_line) OVER (PARTITION BY game_id ORDER BY pulled_at_utc ASC) AS opening_total,
        LAST_VALUE(over_under_line) OVER (
            PARTITION BY game_id ORDER BY pulled_at_utc ASC 
            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
        ) AS current_total,
        COUNT(*) OVER (PARTITION BY game_id) AS snapshot_count
    FROM raw_snapshots
)

SELECT
    league,
    game_id,
    game_timestamp_utc,
    game_status,
    away_abbr || ' @ ' || home_abbr AS matchup,
    snapshot_count,
    opening_spread_text,
    current_spread_text,
    ROUND(current_spread - opening_spread, 2) AS spread_movement,
    opening_total,
    current_total,
    ROUND(current_total - opening_total, 2) AS total_movement,
    CASE 
        WHEN ABS(current_spread - opening_spread) >= 1.5 THEN 'SIGNIFICANT_MOVE'
        WHEN ABS(current_spread - opening_spread) > 0 THEN 'MINOR_MOVE'
        ELSE 'NO_MOVE'
    END AS line_movement_flag,
    first_pulled_utc,
    last_pulled_utc
FROM line_extremes
