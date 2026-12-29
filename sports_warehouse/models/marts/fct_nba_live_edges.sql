{{ config(materialized='table') }}

WITH live_nba AS (
    SELECT *
    FROM {{ ref('stg_sports_games') }}
    WHERE league = 'NBA'
),

elo AS (
    SELECT *
    FROM {{ source('raw_sports', 'nba_current_elo') }}
),

joined AS (
    SELECT
        g.game_id,
        g.game_timestamp_utc,
        g.game_status,
        g.away_abbr || ' @ ' || g.home_abbr AS matchup,
        g.home_abbr,
        g.away_abbr,
        h.current_elo AS home_elo,
        a.current_elo AS away_elo,
        DATEDIFF('day', CAST(h.last_game_date AS DATE), CAST(g.game_timestamp_utc AS DATE)) - 1 AS home_days_rest,
        DATEDIFF('day', CAST(a.last_game_date AS DATE), CAST(g.game_timestamp_utc AS DATE)) - 1 AS away_days_rest,
        g.spread_details AS vegas_spread_text,
        CASE
            WHEN g.spread_details = 'EVEN' THEN 0.0
            WHEN g.favored_team_abbr = g.home_abbr THEN g.point_spread
            WHEN g.favored_team_abbr = g.away_abbr THEN ABS(g.point_spread)
            ELSE NULL
        END AS vegas_home_spread
    FROM live_nba g
    LEFT JOIN elo h ON g.home_abbr = h.team_abbr
    LEFT JOIN elo a ON g.away_abbr = a.team_abbr
),

adjusted AS (
    SELECT
        *,
        CASE
            WHEN home_days_rest = 0 THEN -45.0
            WHEN home_days_rest >= 3 AND home_days_rest <= 60 THEN 15.0
            ELSE 0.0
        END AS home_rest_adj,
        CASE
            WHEN away_days_rest = 0 THEN -45.0
            WHEN away_days_rest >= 3 AND away_days_rest <= 60 THEN 15.0
            ELSE 0.0
        END AS away_rest_adj
    FROM joined
)

SELECT
    game_id,
    game_timestamp_utc,
    game_status,
    matchup,
    home_elo,
    away_elo,
    home_days_rest,
    away_days_rest,
    ROUND(((home_elo + home_rest_adj + 100.0) - (away_elo + away_rest_adj)) / 28.0, 1) AS model_home_margin,
    vegas_spread_text,
    vegas_home_spread,
    ROUND((((home_elo + home_rest_adj + 100.0) - (away_elo + away_rest_adj)) / 28.0) + vegas_home_spread, 1) AS home_edge_pts,
    CASE
        WHEN vegas_home_spread IS NULL THEN 'NO_LINE'
        WHEN (((home_elo + home_rest_adj + 100.0) - (away_elo + away_rest_adj)) / 28.0) + vegas_home_spread >= 2.5 
            THEN 'VALUE_HOME (' || home_abbr || ')'
        WHEN (((home_elo + home_rest_adj + 100.0) - (away_elo + away_rest_adj)) / 28.0) + vegas_home_spread <= -2.5 
            THEN 'VALUE_AWAY (' || away_abbr || ')'
        ELSE 'NO_EDGE'
    END AS model_signal
FROM adjusted
