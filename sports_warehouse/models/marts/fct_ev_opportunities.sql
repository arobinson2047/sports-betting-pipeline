{{ config(materialized='table') }}

WITH latest_pull AS (
    SELECT MAX(pulled_at_utc) AS max_pulled_at
    FROM {{ source('raw_sports', 'multibook_odds') }}
),

latest_books AS (
    SELECT
        m.league,
        m.game_id,
        CAST(m.game_date AS TIMESTAMP) AS game_timestamp_utc,
        m.away_abbr || ' @ ' || m.home_abbr AS matchup,
        m.home_abbr,
        m.away_abbr,
        m.provider_name,
        COALESCE(s.sportsbook_key, LOWER(REPLACE(m.provider_name, ' ', '_'))) AS sportsbook_key,
        COALESCE(s.market_tier, 'retail_soft') AS market_tier,
        COALESCE(s.vig_weight, 0.50) AS vig_weight,
        TRY_CAST(m.home_moneyline AS DOUBLE) AS home_ml,
        TRY_CAST(m.away_moneyline AS DOUBLE) AS away_ml,
        m.spread_details,
        m.pulled_at_utc
    FROM {{ source('raw_sports', 'multibook_odds') }} m
    INNER JOIN latest_pull lp
        ON m.pulled_at_utc = lp.max_pulled_at
    LEFT JOIN {{ ref('dim_sportsbooks') }} s
        ON LOWER(m.provider_name) = LOWER(s.provider_name)
    WHERE m.home_moneyline IS NOT NULL
      AND m.away_moneyline IS NOT NULL
),

devigged_books AS (
    SELECT
        *,
        CASE
            WHEN home_ml < 0 THEN ABS(home_ml) / (ABS(home_ml) + 100.0)
            WHEN home_ml > 0 THEN 100.0 / (home_ml + 100.0)
            ELSE NULL
        END AS home_raw_prob,
        CASE
            WHEN away_ml < 0 THEN ABS(away_ml) / (ABS(away_ml) + 100.0)
            WHEN away_ml > 0 THEN 100.0 / (away_ml + 100.0)
            ELSE NULL
        END AS away_raw_prob,
        CASE
            WHEN home_ml < 0 THEN 1.0 + (100.0 / ABS(home_ml))
            WHEN home_ml > 0 THEN 1.0 + (home_ml / 100.0)
            ELSE NULL
        END AS home_decimal_odds,
        CASE
            WHEN away_ml < 0 THEN 1.0 + (100.0 / ABS(away_ml))
            WHEN away_ml > 0 THEN 1.0 + (away_ml / 100.0)
            ELSE NULL
        END AS away_decimal_odds
    FROM latest_books
),

book_fair_probs AS (
    SELECT
        *,
        home_raw_prob / NULLIF(home_raw_prob + away_raw_prob, 0) AS book_home_novig,
        away_raw_prob / NULLIF(home_raw_prob + away_raw_prob, 0) AS book_away_novig
    FROM devigged_books
),

consensus_benchmark AS (
    SELECT
        game_id,
        COUNT(DISTINCT sportsbook_key) AS books_priced,
        SUM(book_home_novig * vig_weight) / NULLIF(SUM(vig_weight), 0) AS fair_home_prob,
        SUM(book_away_novig * vig_weight) / NULLIF(SUM(vig_weight), 0) AS fair_away_prob
    FROM book_fair_probs
    GROUP BY game_id
    HAVING COUNT(DISTINCT sportsbook_key) >= 2
),

evaluated_sides AS (
    -- Home Moneyline Opportunities
    SELECT
        b.league,
        b.game_id,
        b.game_timestamp_utc,
        b.matchup,
        b.home_abbr AS selection,
        'MONEYLINE' AS market_type,
        b.provider_name AS sportsbook,
        b.market_tier,
        c.books_priced,
        CAST(b.home_ml AS INTEGER) AS american_odds,
        ROUND(b.home_decimal_odds, 3) AS decimal_odds,
        ROUND(c.fair_home_prob, 4) AS fair_win_prob,
        ROUND(((c.fair_home_prob * b.home_decimal_odds) - 1.0) * 100.0, 2) AS ev_pct,
        ROUND(
            GREATEST(
                0.0,
                (((b.home_decimal_odds - 1.0) * c.fair_home_prob - (1.0 - c.fair_home_prob))
                / NULLIF(b.home_decimal_odds - 1.0, 0)) * 0.25 * 100.0
            ),
            2
        ) AS quarter_kelly_pct
    FROM book_fair_probs b
    INNER JOIN consensus_benchmark c ON b.game_id = c.game_id

    UNION ALL

    -- Away Moneyline Opportunities
    SELECT
        b.league,
        b.game_id,
        b.game_timestamp_utc,
        b.matchup,
        b.away_abbr AS selection,
        'MONEYLINE' AS market_type,
        b.provider_name AS sportsbook,
        b.market_tier,
        c.books_priced,
        CAST(b.away_ml AS INTEGER) AS american_odds,
        ROUND(b.away_decimal_odds, 3) AS decimal_odds,
        ROUND(c.fair_away_prob, 4) AS fair_win_prob,
        ROUND(((c.fair_away_prob * b.away_decimal_odds) - 1.0) * 100.0, 2) AS ev_pct,
        ROUND(
            GREATEST(
                0.0,
                (((b.away_decimal_odds - 1.0) * c.fair_away_prob - (1.0 - c.fair_away_prob))
                / NULLIF(b.away_decimal_odds - 1.0, 0)) * 0.25 * 100.0
            ),
            2
        ) AS quarter_kelly_pct
    FROM book_fair_probs b
    INNER JOIN consensus_benchmark c ON b.game_id = c.game_id
)

SELECT
    *,
    CASE
        WHEN ev_pct >= 3.0 THEN 'STRONG_EV'
        WHEN ev_pct >= 1.5 THEN 'MODERATE_EV'
        WHEN ev_pct > 0.0 THEN 'MARGINAL_EV'
        ELSE 'NO_EV'
    END AS ev_signal
FROM evaluated_sides
ORDER BY ev_pct DESC
