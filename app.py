import streamlit as st
import duckdb
import pandas as pd
from pathlib import Path

st.set_page_config(page_title="Sports Betting & PrizePicks Data Warehouse", layout="wide")
st.title("Multi-Sport +EV, Closing Line Value (CLV) & NBA Elo Warehouse")

DB_PATH = str(Path(__file__).resolve().parent / "sports_warehouse" / "dev.duckdb")

@st.cache_data(ttl=60)
def load_data():
    con = duckdb.connect(DB_PATH, read_only=True)
    ev_df = con.sql("SELECT * FROM main.fct_ev_opportunities ORDER BY ev_pct DESC").df()
    results_df = con.sql("SELECT * FROM main.fct_betting_results ORDER BY game_timestamp_utc DESC").df()
    live_edges_df = con.sql("SELECT * FROM main.fct_nba_live_edges ORDER BY ABS(home_edge_pts) DESC").df()
    player_edges_df = con.sql("SELECT * FROM main.fct_nba_player_injury_edges ORDER BY pra_injury_delta DESC").df()
    backtest_df = con.sql("SELECT * FROM main.fct_nba_elo_backtest ORDER BY game_date DESC").df()
    ratings_df = con.sql("SELECT * FROM raw.nba_current_elo ORDER BY current_elo DESC").df()
    con.close()
    return ev_df, results_df, live_edges_df, player_edges_df, backtest_df, ratings_df

ev_df, results_df, live_edges_df, player_edges_df, backtest_df, ratings_df = load_data()

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "Multi-Book +EV Scanner",
    "Live NBA Elo & Injury Edges",
    "PrizePicks Injury Boosts",
    "Multi-Sport Line & CLV Board",
    "Elo Backtest Lab"
])

with tab1:
    st.subheader("Real-Time Multi-Book +EV & Quarter-Kelly Sizing")
    col_e1, col_e2, col_e3 = st.columns(3)
    min_ev = col_e1.slider("Minimum Expected Value (% EV)", min_value=-5.0, max_value=15.0, value=0.5, step=0.5)
    ev_leagues = ["ALL"] + sorted(ev_df["league"].dropna().unique().tolist())
    sel_ev_league = col_e2.selectbox("League", ev_leagues, key="ev_league")
    books = ["ALL"] + sorted(ev_df["sportsbook"].dropna().unique().tolist())
    sel_book = col_e3.selectbox("Sportsbook", books, key="ev_book")

    filtered_ev = ev_df[ev_df["ev_pct"] >= min_ev].copy()
    if sel_ev_league != "ALL":
        filtered_ev = filtered_ev[filtered_ev["league"] == sel_ev_league]
    if sel_book != "ALL":
        filtered_ev = filtered_ev[filtered_ev["sportsbook"] == sel_book]

    k1, k2, k3 = st.columns(3)
    positive_ev = ev_df[ev_df["ev_pct"] > 0]
    k1.metric("Active +EV Plays", f"{len(positive_ev):,}")
    k2.metric("Top Edge (% EV)", f"{positive_ev['ev_pct'].max():.2f}%" if not positive_ev.empty else "0.00%")
    k3.metric("Sportsbooks Tracked", f"{ev_df['sportsbook'].nunique()}")

    st.dataframe(
        filtered_ev[[
            "league", "matchup", "selection", "sportsbook", "market_tier",
            "ev_signal", "american_odds", "fair_win_prob", "ev_pct",
            "quarter_kelly_pct", "books_priced"
        ]],
        use_container_width=True,
        hide_index=True
    )

with tab2:
    st.subheader("Tonight's NBA Injury-Adjusted Elo vs. Vegas Spreads")
    st.dataframe(
        live_edges_df[[
            "matchup", "game_status", "model_signal", "home_edge_pts",
            "raw_model_home_margin", "model_home_margin", "vegas_spread_text",
            "home_days_rest", "away_days_rest",
            "home_out_count", "away_out_count",
            "home_injuries", "away_injuries"
        ]],
        use_container_width=True,
        hide_index=True
    )

with tab3:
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

with tab4:
    st.subheader("Pre-Game Line Movement, De-Vigged Closing Lines & Model CLV")
    clv_valid = results_df.dropna(subset=["model_spread_clv_pts"])
    c1, c2, c3 = st.columns(3)
    c1.metric("Graded Games Tracked", f"{len(results_df[results_df['game_status'] == 'Final']):,}")
    c2.metric(
        "Avg Model Spread CLV",
        f"{clv_valid['model_spread_clv_pts'].mean():+.2f} pts" if not clv_valid.empty else "N/A"
    )
    c3.metric(
        "Beat Closing Line %",
        f"{(clv_valid['model_spread_clv_pts'] > 0).mean() * 100:.1f}%" if not clv_valid.empty else "N/A"
    )

    leagues = ["ALL"] + sorted(results_df["league"].dropna().unique().tolist())
    selected_league = st.selectbox("Filter by League", leagues, key="results_league")
    filtered_df = results_df if selected_league == "ALL" else results_df[results_df["league"] == selected_league]

    display_cols = [
        "league", "matchup", "game_status", "final_score",
        "opening_spread_text", "closing_spread_text", "home_spread_movement",
        "home_closing_novig_prob", "line_movement_flag",
        "model_signal", "model_spread_clv_pts", "model_prob_clv_pct",
        "closing_ats_result", "closing_total_result"
    ]
    st.dataframe(filtered_df[display_cols], use_container_width=True, hide_index=True)

with tab5:
    col1, col2, col3 = st.columns(3)
    col1.metric("Historical Games Tested", f"{len(backtest_df):,}")
    col2.metric("Straight-Up Win Accuracy", f"{backtest_df['straight_up_correct'].mean()*100:.2f}%")
    mae = (backtest_df["actual_home_margin"] - backtest_df["predicted_home_margin"]).abs().mean()
    col3.metric("Margin MAE (Points)", f"{mae:.2f}")

    st.subheader("Current NBA Team Elo Power Rankings")
    st.dataframe(ratings_df, use_container_width=True, hide_index=True)
