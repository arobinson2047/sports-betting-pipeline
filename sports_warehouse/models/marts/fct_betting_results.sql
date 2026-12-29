{{ config(materialized='table') }}

WITH line_data AS (
    SELECT * FROM {{ ref('fct_line_movement') }}
),

latest_scores AS (
    SELECT * FROM {{ ref('stg_sports_games') }}
),

joined_games AS (
    SELECT
        l.league,
        l.game_id,
        l.game_timestamp_utc,
        s.game_status,
        l.matchup,
        s.home_abbr,
        s.away_abbr,
        s.home_score,
        s.away_score,
        (s.home_score - s.away_score) AS actual_home_margin,
        (s.home_score + s.away_score) AS actual_total_points,
        l.snapshot_count,
        l.opening_spread_text,
        l.current_spread_text AS closing_spread_text,
        l.spread_movement,
        l.line_movement_flag,
        -- Normalize opening spread to home team perspective (negative = home favored)
        CASE
            WHEN l.opening_spread_text = 'EVEN' THEN 0.0
            WHEN SPLIT_PART(l.opening_spread_text, ' ', 1) = s.home_abbr 
                THEN TRY_CAST(SPLIT_PART(l.opening_spread_text, ' ', 2) AS DOUBLE)
            WHEN SPLIT_PART(l.opening_spread_text, ' ', 1) = s.away_abbr 
                THEN ABS(TRY_CAST(SPLIT_PART(l.opening_spread_text, ' ', 2) AS DOUBLE))
            ELSE NULL
        END AS home_opening_spread,
        -- Normalize closing spread to home team perspective (negative = home favored)
        CASE
            WHEN l.current_spread_text = 'EVEN' THEN 0.0
            WHEN SPLIT_PART(l.current_spread_text, ' ', 1) = s.home_abbr 
                THEN TRY_CAST(SPLIT_PART(l.current_spread_text, ' ', 2) AS DOUBLE)
            WHEN SPLIT_PART(l.current_spread_text, ' ', 1) = s.away_abbr 
                THEN ABS(TRY_CAST(SPLIT_PART(l.current_spread_text, ' ', 2) AS DOUBLE))
            ELSE NULL
        END AS home_closing_spread,
        l.opening_total,
        l.current_total AS closing_total
    FROM line_data l
    INNER JOIN latest_scores s
        ON l.game_id = s.game_id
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
    spread_movement,
    line_movement_flag,

    -- 1. Grade Closing Spread (Home ATS Result)
    CASE
        WHEN game_status != 'Final' OR home_closing_spread IS NULL THEN 'PENDING'
        WHEN (actual_home_margin + home_closing_spread) > 0 THEN 'HOME_COVER'
        WHEN (actual_home_margin + home_closing_spread) < 0 THEN 'AWAY_COVER'
        ELSE 'PUSH'
    END AS closing_ats_result,

    -- 2. Grade Opening Spread (Home ATS Result)
    CASE
        WHEN game_status != 'Final' OR home_opening_spread IS NULL THEN 'PENDING'
        WHEN (actual_home_margin + home_opening_spread) > 0 THEN 'HOME_COVER'
        WHEN (actual_home_margin + home_opening_spread) < 0 THEN 'AWAY_COVER'
        ELSE 'PUSH'
    END AS opening_ats_result,

    -- 3. Grade Closing Over/Under Total
    closing_total,
    CASE
        WHEN game_status != 'Final' OR closing_total IS NULL THEN 'PENDING'
        WHEN actual_total_points > closing_total THEN 'OVER'
        WHEN actual_total_points < closing_total THEN 'UNDER'
        ELSE 'PUSH'
    END AS closing_total_result,

    -- 4. Did the side that sharp money moved toward cover?
    CASE
        WHEN game_status != 'Final' OR spread_movement = 0 OR home_closing_spread IS NULL THEN 'N/A'
        WHEN spread_movement < 0 AND (actual_home_margin + home_closing_spread) > 0 THEN 'SHARP_SIDE_WON'
        WHEN spread_movement > 0 AND (actual_home_margin + home_closing_spread) < 0 THEN 'SHARP_SIDE_WON'
        WHEN (actual_home_margin + home_closing_spread) = 0 THEN 'PUSH'
        ELSE 'SHARP_SIDE_LOST'
    END AS line_move_grade
FROM joined_games
