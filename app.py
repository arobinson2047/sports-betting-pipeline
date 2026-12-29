import streamlit as st
import duckdb
import pandas as pd
from pathlib import Path

st.set_page_config(page_title="Sports Betting Data Warehouse", layout="wide")
st.title("📊 Multi-Sport Line Movement & Grading Dashboard")

DB_PATH = str(Path(__file__).resolve().parent / "sports_warehouse" / "dev.duckdb")

@st.cache_data(ttl=60)
def load_data():
    # read_only=True prevents locking conflicts with the hourly Windows scheduler
    con = duckdb.connect(DB_PATH, read_only=True)
    results_df = con.sql("SELECT * FROM main.fct_betting_results ORDER BY game_timestamp_utc").df()
    raw_df = con.sql("""
        SELECT 
            league,
            game_id,
            away_abbr || ' @ ' || home_abbr AS matchup,
            pulled_at_utc,
            spread_details,
            CASE 
                WHEN spread_details = 'EVEN' THEN 0.0
                WHEN spread_details IS NOT NULL THEN TRY_CAST(SPLIT_PART(spread_details, ' ', 2) AS DOUBLE)
                ELSE NULL 
            END AS parsed_spread,
            CAST(over_under AS DOUBLE) AS over_under
        FROM raw.sports_scoreboard
        WHERE spread_details IS NOT NULL
        ORDER BY pulled_at_utc ASC
    """).df()
    con.close()
    return results_df, raw_df

results_df, raw_df = load_data()

# Sidebar Filters
st.sidebar.header("Filters")
leagues = ["ALL"] + sorted(results_df["league"].unique().tolist())
selected_league = st.sidebar.selectbox("Select League", leagues)
only_sharp = st.sidebar.checkbox("Only Show Line Moves (> 0 pts)", value=False)

filtered_df = results_df.copy()
if selected_league != "ALL":
    filtered_df = filtered_df[filtered_df["league"] == selected_league]
if only_sharp:
    filtered_df = filtered_df[filtered_df["spread_movement"].abs() > 0]

# Top KPI Metrics
graded_df = filtered_df[filtered_df["game_status"] == "Final"]
sharp_graded = graded_df[graded_df["line_move_grade"].isin(["SHARP_SIDE_WON", "SHARP_SIDE_LOST"])]
sharp_wins = (sharp_graded["line_move_grade"] == "SHARP_SIDE_WON").sum()
sharp_win_rate = f"{(sharp_wins / len(sharp_graded) * 100):.1f}%" if len(sharp_graded) > 0 else "N/A"

col1, col2, col3, col4 = st.columns(4)
col1.metric("Tracked Games", len(filtered_df))
col2.metric("Significant Moves (>=1.5)", (filtered_df["line_movement_flag"] == "SIGNIFICANT_MOVE").sum())
col3.metric("Graded Final Games", len(graded_df))
col4.metric("Sharp Line Move Win %", sharp_win_rate)

# Main Board Table
st.subheader("Live Odds Board & Automated Grading")
display_cols = [
    "league", "matchup", "game_status", "final_score",
    "opening_spread_text", "closing_spread_text", "spread_movement",
    "line_movement_flag", "closing_ats_result", "closing_total_result", "line_move_grade"
]
st.dataframe(filtered_df[display_cols], use_container_width=True, hide_index=True)

# Interactive Line Movement Timeline Chart
st.subheader("📈 Historical Line Movement Tracker")
if not filtered_df.empty:
    selected_matchup = st.selectbox("Select a Matchup to Inspect Snapshots", filtered_df["matchup"].unique())
    game_history = raw_df[raw_df["matchup"] == selected_matchup]
    
    if len(game_history) > 1:
        st.line_chart(game_history.set_index("pulled_at_utc")[["parsed_spread", "over_under"]])
    else:
        st.info("Only 1 snapshot captured so far for this game—check back after the next hourly scheduled run to see the timeline curve!")
