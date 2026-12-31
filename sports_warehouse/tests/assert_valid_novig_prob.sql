SELECT
    game_id,
    home_closing_novig_prob,
    away_closing_novig_prob
FROM {{ ref('fct_line_movement') }}
WHERE (home_closing_novig_prob IS NOT NULL AND (home_closing_novig_prob < 0 OR home_closing_novig_prob > 1))
   OR (away_closing_novig_prob IS NOT NULL AND (away_closing_novig_prob < 0 OR away_closing_novig_prob > 1))
