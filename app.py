import streamlit as st
import duckdb
import pandas as pd
from pathlib import Path

st.set_page_config(page_title="Sports Betting & PrizePicks Data Warehouse", layout="wide")
st.title("📊 Multi-Sport Line Movement, NBA Elo & PrizePicks Warehouse")

DB_PATH = str(Path(__file__).resolve().parent / "sports_warehouse" / "dev.duckdb")

@st.cache_data(ttl=60)
def load_data():
    con = duckdb.connect(DB_PATH, read_only=True)
    results_df = con.sql("SELECT * FROM main.fct_betting_results ORDER BY game_timestamp_utc").df()
    live_edges_df = con.sql("SELECT * FROM main.fct_nba_live_edges ORDER BY ABS(home_edge_pts) DESC").df()
    player_edges_df = con.sql("SELECT * FROM main.fct_nba_player_injury_edges ORDER BY pra_injury_delta DESC").df()
    backtest_df = con.sql("SELECT * FROM main.fct_nba_elo_backtest ORDER BY game_date DESC").df()
    ratings_df = con.sql("SELECT * FROM raw.nba_current_elo ORDER BY current_elo DESC").df()
    con.close()
    return results_df, live_edges_df, player_edges_df, backtest_df, ratings_df

results_df, live_edges_df, player_edges_df, backtest_df, ratings_df = load_data()

tab1, tab2, tab3, tab4 = st.tabs([
    "🏀 PrizePicks Injury Boosts",
    "🎯 Live NBA Elo Edges & Injuries",
    "📈 Multi-Sport Line Board",
    "🧪 Elo Backtest Lab"
])

with tab1:
    st.subheader("PrizePicks PRA Boosts When Star Teammates Are Out")
    col_f1, col_f2 = st.columns(2)
    min_delta = col_f1.slider("Minimum PRA Injury Boost (+Pts/Reb/Ast)", min_value=0.0, max_value=15.0, value=3.0, step=0.5)
    hide_blowouts = col_f2.checkbox("Hide Blowout Risks (Spread > 8.5 pts)", value=False)

    filtered_props = player_edges_df[player_edges_df["pra_injury_delta"] >= min_delta].copy()
    if hide_blowouts:
        filtered_props = filtered_props[filtered_props["abs_spread"].fillna(0) <= 8.5]

    st.dataframe(
        filtered_props[[
            "matchup", "vegas_spread_text", "team_abbr", "player_name", "out_teammate",
            "prop_signal",
            "pra_with", "pra_without", "pra_injury_delta",
            "pr_without", "pr_injury_delta",
            "pa_without", "pa_injury_delta",
            "games_with", "games_without", "avg_min", "pra_volatility"
        ]],
        use_container_width=True,
        hide_index=True
    )

with tab2:
    st.subheader("Tonight's NBA Rest-Adjusted Elo vs. Vegas Spreads + Injury Context")
    st.dataframe(
        live_edges_df[[
            "matchup", "game_status", "model_signal", "home_edge_pts",
            "model_home_margin", "vegas_spread_text",
            "home_days_rest", "away_days_rest",
            "home_out_count", "away_out_count",
            "home_injuries", "away_injuries"
        ]],
        use_container_width=True,
        hide_index=True
    )

with tab3:
    st.subheader("Live Multi-Sport Line Movement & Automated Grading")
    leagues = ["ALL"] + sorted(results_df["league"].unique().tolist())
    selected_league = st.selectbox("Filter by League (NBA, NFL, NCAAF, NHL, Soccer, Tennis)", leagues)
    filtered_df = results_df if selected_league == "ALL" else results_df[results_df["league"] == selected_league]
    
    display_cols = [
        "league", "matchup", "game_status", "final_score",
        "opening_spread_text", "closing_spread_text", "spread_movement",
        "line_movement_flag", "closing_ats_result", "closing_total_result"
    ]
    st.dataframe(filtered_df[display_cols], use_container_width=True, hide_index=True)

with tab4:
    col1, col2, col3 = st.columns(3)
    col1.metric("Historical Games Tested", f"{len(backtest_df):,}")
    col2.metric("Straight-Up Win Accuracy", f"{backtest_df['straight_up_correct'].mean()*100:.2f}%")
    mae = (backtest_df["actual_home_margin"] - backtest_df["predicted_home_margin"]).abs().mean()
    col3.metric("Margin MAE (Points)", f"{mae:.2f}")

    st.subheader("Current NBA Team Elo Power Rankings")
    st.dataframe(ratings_df, use_container_width=True, hide_index=True)
