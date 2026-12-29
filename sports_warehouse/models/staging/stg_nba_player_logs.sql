SELECT
    game_id,
    CAST(game_date AS DATE) AS game_date,
    team_abbr,
    player_id,
    player_name,
    CAST(minutes AS DOUBLE) AS minutes,
    pts,
    reb,
    ast,
    fg3m,
    (pts + reb + ast) AS pra,
    (pts + reb) AS pr,
    (pts + ast) AS pa,
    (reb + ast) AS ra,
    ROUND(fga + 0.44 * fta + tov, 1) AS usage_events
FROM {{ source('raw_sports', 'nba_player_logs') }}
WHERE minutes > 0
