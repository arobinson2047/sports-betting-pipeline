{{ config(materialized='table') }}

WITH logs AS (
    SELECT * FROM {{ ref('stg_nba_player_logs') }}
),

player_baseline AS (
    SELECT
        player_id,
        player_name,
        team_abbr,
        COUNT(*) AS games_played,
        ROUND(AVG(minutes), 1) AS avg_min,
        ROUND(AVG(pts), 1) AS avg_pts,
        ROUND(AVG(reb), 1) AS avg_reb,
        ROUND(AVG(ast), 1) AS avg_ast,
        ROUND(AVG(pra), 1) AS baseline_pra,
        ROUND(STDDEV(pra), 1) AS pra_volatility
    FROM logs
    GROUP BY 1, 2, 3
    HAVING COUNT(*) >= 5 AND AVG(minutes) >= 15.0
),

team_games AS (
    SELECT DISTINCT team_abbr, game_id
    FROM logs
),

out_players AS (
    SELECT DISTINCT
        team_abbr,
        player_name AS out_teammate
    FROM {{ source('raw_sports', 'nba_injuries') }}
    WHERE status = 'Out'
      AND team_abbr IS NOT NULL
),

splits AS (
    SELECT
        b.team_abbr,
        b.player_id,
        b.player_name,
        o.out_teammate,
        b.avg_min,
        b.avg_pts,
        b.avg_reb,
        b.avg_ast,
        b.baseline_pra,
        b.pra_volatility,
        COUNT(CASE WHEN t_log.minutes >= 15 THEN 1 END) AS games_with,
        COUNT(CASE WHEN t_log.game_id IS NULL THEN 1 END) AS games_without,
        -- PRA Splits
        ROUND(AVG(CASE WHEN t_log.minutes >= 15 THEN p_log.pra END), 1) AS pra_with,
        ROUND(AVG(CASE WHEN t_log.game_id IS NULL THEN p_log.pra END), 1) AS pra_without,
        -- Points + Rebounds (PR) Splits
        ROUND(AVG(CASE WHEN t_log.minutes >= 15 THEN p_log.pr END), 1) AS pr_with,
        ROUND(AVG(CASE WHEN t_log.game_id IS NULL THEN p_log.pr END), 1) AS pr_without,
        -- Points + Assists (PA) Splits
        ROUND(AVG(CASE WHEN t_log.minutes >= 15 THEN p_log.pa END), 1) AS pa_with,
        ROUND(AVG(CASE WHEN t_log.game_id IS NULL THEN p_log.pa END), 1) AS pa_without
    FROM player_baseline b
    INNER JOIN out_players o
        ON b.team_abbr = o.team_abbr
       AND b.player_name != o.out_teammate
    INNER JOIN team_games tg
        ON b.team_abbr = tg.team_abbr
    INNER JOIN logs p_log
        ON tg.game_id = p_log.game_id
       AND b.player_id = p_log.player_id
    LEFT JOIN logs t_log
        ON tg.game_id = t_log.game_id
       AND b.team_abbr = t_log.team_abbr
       AND t_log.player_name = o.out_teammate
    WHERE b.player_name NOT IN (SELECT out_teammate FROM out_players WHERE team_abbr = b.team_abbr)
    GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9, 10
),

live_games AS (
    SELECT
        home_abbr,
        away_abbr,
        away_abbr || ' @ ' || home_abbr AS matchup,
        spread_details AS vegas_spread_text,
        ABS(point_spread) AS abs_spread
    FROM {{ ref('stg_sports_games') }}
    WHERE league = 'NBA'
)

SELECT
    g.matchup,
    g.vegas_spread_text,
    g.abs_spread,
    s.team_abbr,
    s.player_name,
    s.out_teammate,
    s.avg_min,
    s.games_with,
    s.games_without,
    -- PRA
    s.pra_with,
    s.pra_without,
    ROUND(s.pra_without - s.pra_with, 1) AS pra_injury_delta,
    -- PR (Points + Rebounds)
    s.pr_with,
    s.pr_without,
    ROUND(s.pr_without - s.pr_with, 1) AS pr_injury_delta,
    -- PA (Points + Assists)
    s.pa_with,
    s.pa_without,
    ROUND(s.pa_without - s.pa_with, 1) AS pa_injury_delta,
    -- Component baselines
    s.avg_pts,
    s.avg_reb,
    s.avg_ast,
    s.pra_volatility,
    CASE
        WHEN (s.pra_without - s.pra_with) >= 4.0 AND COALESCE(g.abs_spread, 0) <= 8.5 THEN 'STRONG_PRIZEPICKS_LOOK'
        WHEN (s.pra_without - s.pra_with) >= 3.0 THEN 'SOLID_BOOST'
        ELSE 'NEUTRAL'
    END AS prop_signal
FROM splits s
INNER JOIN live_games g
    ON s.team_abbr = g.home_abbr OR s.team_abbr = g.away_abbr
WHERE s.games_without >= 2
  AND s.games_with >= 2
ORDER BY pra_injury_delta DESC
