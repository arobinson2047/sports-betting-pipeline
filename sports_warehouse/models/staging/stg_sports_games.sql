WITH ranked_snapshots AS (
    SELECT
        pulled_at_utc,
        league,
        CAST(game_id AS VARCHAR) AS game_id,
        CAST(game_date AS TIMESTAMP) AS game_timestamp_utc,
        status AS game_status,
        home_team,
        home_abbr,
        home_score,
        away_team,
        away_abbr,
        away_score,
        odds_provider,
        spread_details,
        CAST(over_under AS DOUBLE) AS over_under_line,
        ROW_NUMBER() OVER (
            PARTITION BY game_id 
            ORDER BY pulled_at_utc DESC
        ) AS snapshot_rank
    FROM {{ source('raw_sports', 'sports_scoreboard') }}
)

SELECT
    game_id,
    league,
    game_timestamp_utc,
    game_status,
    home_team,
    home_abbr,
    home_score,
    away_team,
    away_abbr,
    away_score,
    odds_provider,
    spread_details,
    CASE 
        WHEN spread_details = 'EVEN' THEN 'EVEN'
        WHEN spread_details IS NOT NULL THEN SPLIT_PART(spread_details, ' ', 1)
        ELSE NULL 
    END AS favored_team_abbr,
    CASE 
        WHEN spread_details = 'EVEN' THEN 0.0
        WHEN spread_details IS NOT NULL THEN TRY_CAST(SPLIT_PART(spread_details, ' ', 2) AS DOUBLE)
        ELSE NULL 
    END AS point_spread,
    over_under_line,
    pulled_at_utc AS last_updated_utc
FROM ranked_snapshots
WHERE snapshot_rank = 1
