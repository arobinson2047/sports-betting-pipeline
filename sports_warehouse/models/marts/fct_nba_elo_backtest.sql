{{ config(materialized='table') }}

WITH base AS (
    SELECT
        game_id,
        CAST(game_date AS DATE) AS game_date,
        season_type,
        away_abbr || ' @ ' || home_abbr AS matchup,
        home_abbr,
        away_abbr,
        home_score,
        away_score,
        actual_home_margin,
        home_elo_pre,
        away_elo_pre,
        elo_win_prob_home,
        predicted_home_margin,
        closing_spread_text,
        -- Normalize Vegas closing spread to home team perspective (negative = home favored)
        CASE
            WHEN closing_spread_text = 'EVEN' THEN 0.0
            WHEN SPLIT_PART(closing_spread_text, ' ', 1) = home_abbr 
                THEN TRY_CAST(SPLIT_PART(closing_spread_text, ' ', 2) AS DOUBLE)
            WHEN SPLIT_PART(closing_spread_text, ' ', 1) = away_abbr 
                THEN ABS(TRY_CAST(SPLIT_PART(closing_spread_text, ' ', 2) AS DOUBLE))
            ELSE NULL
        END AS vegas_home_spread
    FROM {{ source('raw_sports', 'nba_elo_predictions') }}
),

edges AS (
    SELECT
        *,
        -- Convert Elo predicted margin into spread notation (negative = home favored)
        ROUND(-predicted_home_margin, 2) AS elo_home_spread,
        -- Edge > 0 means Elo likes the HOME team more than Vegas; Edge < 0 means Elo likes AWAY
        ROUND(predicted_home_margin + vegas_home_spread, 2) AS home_spread_edge,
        CASE
            WHEN (elo_win_prob_home >= 0.5 AND actual_home_margin > 0)
              OR (elo_win_prob_home < 0.5 AND actual_home_margin < 0) THEN 1
            ELSE 0
        END AS straight_up_correct
    FROM base
)

SELECT
    *,
    CASE
        WHEN vegas_home_spread IS NULL OR ABS(home_spread_edge) < 2.5 THEN 'NO_PLAY'
        WHEN home_spread_edge >= 2.5 AND (actual_home_margin + vegas_home_spread) > 0 THEN 'WIN'
        WHEN home_spread_edge <= -2.5 AND (actual_home_margin + vegas_home_spread) < 0 THEN 'WIN'
        WHEN (actual_home_margin + vegas_home_spread) = 0 THEN 'PUSH'
        ELSE 'LOSS'
    END AS elo_ats_pick_grade
FROM edges
