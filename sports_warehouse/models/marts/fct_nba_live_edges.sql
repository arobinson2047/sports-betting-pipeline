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

player_value AS (
    SELECT
        team_abbr,
        player_name,
        COUNT(*) AS games_played,
        AVG(minutes) AS avg_min,
        AVG(pra) AS avg_pra,
        -- Estimate net points above a replacement-level rotation player (~12 PRA, 18 MPG),
        -- discounted by 50% for bench minute redistribution and converted to Elo (* 28.0)
        GREATEST(
            0.0,
            ROUND((((AVG(pra) - 12.0) * 0.25) + ((AVG(minutes) - 18.0) * 0.08)) * 0.50 * 28.0, 1)
        ) AS player_elo_value
    FROM {{ ref('stg_nba_player_logs') }}
    GROUP BY 1, 2
    HAVING COUNT(*) >= 5 AND AVG(minutes) >= 18.0
),

team_injuries AS (
    SELECT
        i.team_abbr,
        COUNT(*) FILTER (WHERE i.status = 'Out') AS out_count,
        -- Cap total team injury Elo penalty at -120.0 (~4.3 pts)
        -LEAST(
            120.0,
            COALESCE(SUM(pv.player_elo_value) FILTER (WHERE i.status = 'Out'), 0.0)
        ) AS injury_elo_adj,
        STRING_AGG(
            i.player_name || ' (' || i.status ||
            CASE
                WHEN i.status = 'Out' AND pv.player_elo_value > 0
                    THEN ', -' || ROUND(pv.player_elo_value / 28.0, 1) || ' pts'
                ELSE ''
            END || ')',
            ', ' ORDER BY COALESCE(pv.player_elo_value, 0) DESC, i.player_name
        ) AS injury_list
    FROM {{ source('raw_sports', 'nba_injuries') }} i
    LEFT JOIN player_value pv
        ON i.team_abbr = pv.team_abbr
       AND i.player_name = pv.player_name
    WHERE i.team_abbr IS NOT NULL
    GROUP BY i.team_abbr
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
        COALESCE(hi.out_count, 0) AS home_out_count,
        COALESCE(hi.injury_elo_adj, 0.0) AS home_injury_elo_adj,
        COALESCE(hi.injury_list, 'None') AS home_injuries,
        COALESCE(ai.out_count, 0) AS away_out_count,
        COALESCE(ai.injury_elo_adj, 0.0) AS away_injury_elo_adj,
        COALESCE(ai.injury_list, 'None') AS away_injuries,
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
    LEFT JOIN team_injuries hi ON g.home_abbr = hi.team_abbr
    LEFT JOIN team_injuries ai ON g.away_abbr = ai.team_abbr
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
    home_injury_elo_adj,
    away_injury_elo_adj,
    ROUND(((home_elo + home_rest_adj + 100.0) - (away_elo + away_rest_adj)) / 28.0, 1) AS raw_model_home_margin,
    ROUND(((home_elo + home_rest_adj + home_injury_elo_adj + 100.0) - (away_elo + away_rest_adj + away_injury_elo_adj)) / 28.0, 1) AS model_home_margin,
    vegas_spread_text,
    vegas_home_spread,
    ROUND((((home_elo + home_rest_adj + home_injury_elo_adj + 100.0) - (away_elo + away_rest_adj + away_injury_elo_adj)) / 28.0) + vegas_home_spread, 1) AS home_edge_pts,
    CASE
        WHEN vegas_home_spread IS NULL THEN 'NO_LINE'
        WHEN (((home_elo + home_rest_adj + home_injury_elo_adj + 100.0) - (away_elo + away_rest_adj + away_injury_elo_adj)) / 28.0) + vegas_home_spread >= 2.5
            THEN 'VALUE_HOME (' || home_abbr || ')'
        WHEN (((home_elo + home_rest_adj + home_injury_elo_adj + 100.0) - (away_elo + away_rest_adj + away_injury_elo_adj)) / 28.0) + vegas_home_spread <= -2.5
            THEN 'VALUE_AWAY (' || away_abbr || ')'
        ELSE 'NO_EDGE'
    END AS model_signal,
    home_out_count,
    home_injuries,
    away_out_count,
    away_injuries
FROM adjusted
