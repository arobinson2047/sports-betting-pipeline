{{ config(materialized='table') }}

WITH line_data AS (
    SELECT * FROM {{ ref('fct_line_movement') }}
),

latest_scores AS (
    SELECT * FROM {{ ref('stg_sports_games') }}
),

nba_edges AS (
    SELECT * FROM {{ ref('fct_nba_live_edges') }}
),

joined_games AS (
    SELECT
        l.league,
        l.game_id,
        l.game_timestamp_utc,
        s.game_status,
        l.matchup,
        s.home_score,
        s.away_score,
        (s.home_score - s.away_score) AS actual_home_margin,
        (s.home_score + s.away_score) AS actual_total_points,
        l.pregame_snapshot_count,
        l.opening_spread_text,
        l.closing_spread_text,
        l.home_opening_spread,
        l.home_closing_spread,
        l.home_spread_movement,
        l.line_movement_flag,
        l.opening_total,
        l.closing_total,
        l.home_closing_novig_prob,
        l.away_closing_novig_prob,
        -- Model fields (NBA)
        e.model_signal,
        e.model_home_margin,
        e.vegas_home_spread AS signal_home_spread,
        e.home_edge_pts,
        CASE
            WHEN e.home_elo IS NOT NULL AND e.away_elo IS NOT NULL THEN
                ROUND(1.0 / (1.0 + POWER(10.0, -((e.home_elo + 100.0) - e.away_elo) / 400.0)), 4)
            ELSE NULL
        END AS model_home_win_prob
    FROM line_data l
    INNER JOIN latest_scores s
        ON l.game_id = s.game_id
    LEFT JOIN nba_edges e
        ON l.game_id = e.game_id
)

SELECT
    league,
    game_id,
    game_timestamp_utc,
    game_status,
    matchup,
    away_score || ' - ' || home_score AS final_score,
    actual_home_margin,
    actual_total_points,
    opening_spread_text,
    closing_spread_text,
    home_spread_movement,
    line_movement_flag,

    -- 1. Closing ATS Grade
    CASE
        WHEN game_status != 'Final' OR home_closing_spread IS NULL THEN 'PENDING'
        WHEN (actual_home_margin + home_closing_spread) > 0 THEN 'HOME_COVER'
        WHEN (actual_home_margin + home_closing_spread) < 0 THEN 'AWAY_COVER'
        ELSE 'PUSH'
    END AS closing_ats_result,

    -- 2. Closing Total Grade
    closing_total,
    CASE
        WHEN game_status != 'Final' OR closing_total IS NULL THEN 'PENDING'
        WHEN actual_total_points > closing_total THEN 'OVER'
        WHEN actual_total_points < closing_total THEN 'UNDER'
        ELSE 'PUSH'
    END AS closing_total_result,

    -- 3. Sharp Money Movement Grade
    CASE
        WHEN game_status != 'Final' OR home_spread_movement = 0 OR home_closing_spread IS NULL THEN 'N/A'
        WHEN home_spread_movement < 0 AND (actual_home_margin + home_closing_spread) > 0 THEN 'SHARP_SIDE_WON'
        WHEN home_spread_movement > 0 AND (actual_home_margin + home_closing_spread) < 0 THEN 'SHARP_SIDE_WON'
        WHEN (actual_home_margin + home_closing_spread) = 0 THEN 'PUSH'
        ELSE 'SHARP_SIDE_LOST'
    END AS line_move_grade,

    -- 4. Model CLV Metrics (NBA)
    model_signal,
    model_home_margin,
    signal_home_spread,
    home_closing_spread,
    CASE
        WHEN model_signal LIKE 'VALUE_HOME%' THEN ROUND(signal_home_spread - home_closing_spread, 2)
        WHEN model_signal LIKE 'VALUE_AWAY%' THEN ROUND(home_closing_spread - signal_home_spread, 2)
        ELSE NULL
    END AS model_spread_clv_pts,
    model_home_win_prob,
    home_closing_novig_prob,
    CASE
        WHEN model_signal LIKE 'VALUE_HOME%' AND home_closing_novig_prob IS NOT NULL
            THEN ROUND((home_closing_novig_prob - (1.0 - model_home_win_prob)) * 100, 2)
        WHEN model_signal LIKE 'VALUE_AWAY%' AND away_closing_novig_prob IS NOT NULL
            THEN ROUND((away_closing_novig_prob - model_home_win_prob) * 100, 2)
        ELSE NULL
    END AS model_prob_clv_pct
FROM joined_games
