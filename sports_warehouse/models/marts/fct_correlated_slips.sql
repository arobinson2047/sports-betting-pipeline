{{ config(materialized='table') }}

with enriched_players as (
    select
        player_name,
        team_abbr,
        matchup,
        out_teammate,
        round(pra_injury_delta, 1) as pra_boost,
        round(pra_without, 1) as proj_pra_without_star,
        round(coalesce(pra_volatility, 0), 1) as pra_volatility,
        prop_signal,
        coalesce(abs_spread, 0) as abs_spread,
        round(
            (pra_injury_delta * 10.0)
            - (coalesce(abs_spread, 0) * 2.0)
            - (coalesce(pra_volatility, 0) * 0.5),
            1
        ) as leg_synergy_score
    from {{ ref('fct_nba_player_injury_edges') }}
    where pra_injury_delta >= 2.0
      and coalesce(abs_spread, 0) <= 9.5
),

correlated_pairs as (
    select
        a.matchup || ' + ' || b.matchup as slip_matchups,
        a.player_name || ' (' || a.team_abbr || ') + ' || b.player_name || ' (' || b.team_abbr || ')' as correlated_stack,
        a.player_name as leg_1_player,
        a.team_abbr as leg_1_team,
        a.pra_boost as leg_1_pra_boost,
        a.out_teammate as leg_1_injury_trigger,
        b.player_name as leg_2_player,
        b.team_abbr as leg_2_team,
        b.pra_boost as leg_2_pra_boost,
        b.out_teammate as leg_2_injury_trigger,
        round(a.pra_boost + b.pra_boost, 1) as combined_pra_boost,
        round(greatest(a.abs_spread, b.abs_spread), 1) as max_blowout_spread,
        round((a.leg_synergy_score + b.leg_synergy_score) / 2.0, 1) as slip_synergy_score,
        case
            when (a.pra_boost + b.pra_boost) >= 9.0
                 and greatest(a.abs_spread, b.abs_spread) <= 6.5
                then 'ELITE_CORRELATED_STACK'
            when (a.pra_boost + b.pra_boost) >= 6.0
                then 'STRONG_STACK_LOOK'
            else 'MODERATE_STACK'
        end as stack_tier
    from enriched_players a
    inner join enriched_players b
        on a.team_abbr < b.team_abbr
        and a.player_name <> b.player_name
)

select *
from correlated_pairs
order by slip_synergy_score desc, combined_pra_boost desc
limit 25
