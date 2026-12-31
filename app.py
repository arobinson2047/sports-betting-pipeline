code = '''import streamlit as st
import duckdb
import pandas as pd
from pathlib import Path

st.set_page_config(
    page_title="Sports +EV, CLV & NBA Elo Warehouse",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
        .block-container { padding-top: 1.4rem; padding-bottom: 2.5rem; }
        div[data-testid="stMetric"] {
            background-color: #161B22;
            border: 1px solid #30363D;
            padding: 14px 18px;
            border-radius: 10px;
        }
        .hero-card {
            background: linear-gradient(145deg, #161B22 0%, #0D1117 100%);
            border: 1px solid #30363D;
            border-left: 4px solid #10B981;
            border-radius: 10px;
            padding: 16px 18px;
            height: 100%;
        }
        .hero-badge {
            display: inline-block;
            background-color: rgba(16, 185, 129, 0.16);
            color: #34D399;
            border: 1px solid rgba(16, 185, 129, 0.35);
            font-size: 0.72rem;
            font-weight: 700;
            padding: 2px 8px;
            border-radius: 999px;
            margin-bottom: 8px;
            text-transform: uppercase;
        }
        .hero-title { font-size: 1.08rem; font-weight: 700; color: #F0F6FC; margin-bottom: 4px; }
        .hero-sub { font-size: 0.86rem; color: #8B949E; margin-bottom: 10px; }
        .hero-stat { font-size: 1.25rem; font-weight: 800; color: #10B981; }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("📊 Multi-Sport +EV, CLV & NBA Elo Data Warehouse")
st.caption("Automated ELT Pipeline • Python • dbt • DuckDB • GitHub Actions CI/CD")

with st.expander("📘 Quick Guide: How to Read These Stats (For Beginners & Demos)", expanded=False):
    g1, g2, g3 = st.columns(3)
    with g1:
        st.markdown(
            "**1. Spreads & Moneylines**\\n"
            "* **`-` (Minus) = Favorite:** Must win by *more* than the spread (`-5.5`), or risk that amount to win `$100` on a Moneyline (`-150`).\\n"
            "* **`+` (Plus) = Underdog:** Can lose by *fewer* than the spread (`+5.5`), or win that profit on a `$100` Moneyline (`+130`)."
        )
    with g2:
        st.markdown(
            "**2. +EV & Closing Line Value (CLV)**\\n"
            "* **`+EV %`:** Flags when a sportsbook offers better odds than the de-vigged sharp market consensus.\\n"
            "* **`Quarter-Kelly`:** Recommended conservative bankroll sizing (`0.25x` Kelly).\\n"
            "* **`CLV`:** Beating the closing line before tip-off."
        )
    with g3:
        st.markdown(
            "**3. NBA Elo & PrizePicks Splits**\\n"
            "* **`Elo Rating`:** Team power rating (`1500` = average), adjusted for rest days and missing starters.\\n"
            "* **`PrizePicks Splits`:** Shows how much a healthy player's `PRA` jumps when a star teammate is `Out`."
        )

DB_PATH = str(Path(__file__).resolve().parent / "sports_warehouse" / "dev.duckdb")


def safe_query(con, query: str) -> pd.DataFrame:
    try:
        return con.sql(query).df()
    except Exception:
        return pd.DataFrame()


def pick_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    for c in candidates:
        if c in df.columns:
            return c
    return None


def render_hero_card(badge: str, title: str, subtitle: str, stat: str) -> str:
    return (
        '<div class="hero-card">'
        f'<div class="hero-badge">{badge}</div>'
        f'<div class="hero-title">{title}</div>'
        f'<div class="hero-sub">{subtitle}</div>'
        f'<div class="hero-stat">{stat}</div>'
        "</div>"
    )


@st.cache_data(ttl=120)
def load_all_tables():
    if not Path(DB_PATH).exists():
        return [pd.DataFrame()] * 7
    con = duckdb.connect(DB_PATH, read_only=True)
    ev_df = safe_query(con, "SELECT * FROM main.fct_ev_opportunities")
    live_edges_df = safe_query(con, "SELECT * FROM main.fct_nba_live_edges")
    player_edges_df = safe_query(con, "SELECT * FROM main.fct_nba_player_injury_edges")
    results_df = safe_query(con, "SELECT * FROM main.fct_betting_results")
    backtest_df = safe_query(con, "SELECT * FROM main.fct_nba_elo_backtest")
    ratings_df = safe_query(con, "SELECT * FROM raw.nba_current_elo ORDER BY current_elo DESC")
    slips_df = safe_query(con, "SELECT * FROM main.fct_correlated_slips ORDER BY slip_synergy_score DESC")
    con.close()

    if not ev_df.empty and "ev_pct" in ev_df.columns:
        ev_df = ev_df.sort_values("ev_pct", ascending=False)
    if not live_edges_df.empty and "home_edge_pts" in live_edges_df.columns:
        live_edges_df = live_edges_df.reindex(
            live_edges_df["home_edge_pts"].abs().sort_values(ascending=False).index
        )
    if not player_edges_df.empty and "pra_injury_delta" in player_edges_df.columns:
        player_edges_df = player_edges_df.sort_values("pra_injury_delta", ascending=False)
    if not results_df.empty and "game_timestamp_utc" in results_df.columns:
        results_df = results_df.sort_values("game_timestamp_utc", ascending=False)
    if not backtest_df.empty and "game_date" in backtest_df.columns:
        backtest_df = backtest_df.sort_values("game_date", ascending=False)

    return ev_df, live_edges_df, player_edges_df, results_df, backtest_df, ratings_df, slips_df


ev_df, live_edges_df, player_edges_df, results_df, backtest_df, ratings_df, slips_df = load_all_tables()



def style_signal_badges(val):
    s = str(val).upper()
    if any(
        k in s
        for k in [
            "VALUE_HOME",
            "VALUE_AWAY",
            "STRONG_PRIZEPICKS",
            "SIGNIFICANT_MOVE",
            "SHARP_SIDE_WON",
            "WIN",
            "OVER",
            "HIGH_EV",
        ]
    ):
        return "background-color: rgba(16, 185, 129, 0.22); color: #34D399; font-weight: 700;"
    if any(k in s for k in ["SOLID_BOOST", "MINOR_MOVE", "HOME_COVER", "AWAY_COVER", "MODERATE"]):
        return "background-color: rgba(59, 130, 246, 0.22); color: #60A5FA; font-weight: 600;"
    if any(k in s for k in ["LOSS", "SHARP_SIDE_LOST", "UNDER", "FADE"]):
        return "background-color: rgba(239, 68, 68, 0.20); color: #F87171; font-weight: 600;"
    if any(k in s for k in ["NO_EDGE", "NO_MOVE", "PENDING", "NEUTRAL"]):
        return "color: #8B949E;"
    return ""


def style_ev_numbers(val):
    try:
        num = float(val)
        if num >= 3.0:
            return "background-color: rgba(16, 185, 129, 0.25); color: #34D399; font-weight: 700;"
        if num > 0:
            return "background-color: rgba(16, 185, 129, 0.12); color: #6EE7B7; font-weight: 600;"
    except (ValueError, TypeError):
        pass
    return ""


st.subheader("🔥 Top Model Edges Today")
h1, h2, h3 = st.columns(3)

with h1:
    if not ev_df.empty and "ev_pct" in ev_df.columns and ev_df["ev_pct"].max() > 0:
        top_ev = ev_df.iloc[0]
        matchup_c = pick_col(ev_df, ["matchup", "game", "event_name", "away_team"])
        book_c = pick_col(ev_df, ["sportsbook", "bookmaker", "book_title", "book_key"])
        side_c = pick_col(ev_df, ["selection", "outcome_name", "side", "team", "bet_side"])
        price_c = pick_col(ev_df, ["american_odds", "price", "odds_american", "book_odds"])
        title_txt = (
            f"{top_ev[side_c]} ({top_ev[price_c]})"
            if side_c and price_c
            else str(top_ev.get(matchup_c, "Top +EV Play"))
        )
        sub_txt = f"{top_ev.get(matchup_c, '')} • Book: {top_ev.get(book_c, 'Best Price')}"
        stat_txt = f"+{top_ev['ev_pct']:.2f}% EV"
    else:
        title_txt, sub_txt, stat_txt = (
            "Scanning Multi-Book Lines",
            "Waiting for next pre-game +EV discrepancy",
            "0.00% EV",
        )
    st.markdown(
        render_hero_card("💰 Top +EV Market Edge", title_txt, sub_txt, stat_txt),
        unsafe_allow_html=True,
    )

with h2:
    if not live_edges_df.empty and "home_edge_pts" in live_edges_df.columns:
        top_nba = live_edges_df.iloc[0]
        title_txt = (
            f"{top_nba.get('away_team', 'AWAY')} @ {top_nba.get('home_team', 'HOME')} — "
            f"{top_nba.get('model_signal', 'MODEL_EDGE')}"
        )
        sub_txt = f"Vegas Line: {top_nba.get('vegas_spread_text', '')} | Injury-Adjusted Elo"
        stat_txt = f"{abs(float(top_nba['home_edge_pts'])):.1f} pt Model Edge"
    else:
        title_txt, sub_txt, stat_txt = (
            "No NBA Slate Active",
            "Next NBA slate loads automatically before tip-off",
            "Standby",
        )
    st.markdown(
        render_hero_card("🎯 Top NBA Elo Spread Edge", title_txt, sub_txt, stat_txt),
        unsafe_allow_html=True,
    )

with h3:
    if not player_edges_df.empty and "pra_injury_delta" in player_edges_df.columns:
        top_prop = player_edges_df.iloc[0]
        player_c = pick_col(player_edges_df, ["player_name", "player", "beneficiary_player"])
        team_c = pick_col(player_edges_df, ["team_abbr", "team"])
        out_c = pick_col(player_edges_df, ["out_teammates", "missing_star", "injured_teammate"])
        title_txt = (
            f"{top_prop.get(player_c, 'Top Usage Beneficiary')} ({top_prop.get(team_c, 'NBA')})"
        )
        sub_txt = (
            f"With {top_prop[out_c]} Out"
            if out_c and pd.notna(top_prop[out_c])
            else "Teammate Injury Usage Split"
        )
        stat_txt = f"+{float(top_prop['pra_injury_delta']):.1f} PRA Boost"
    else:
        title_txt, sub_txt, stat_txt = (
            "No Injury Usage Splits Yet",
            "Updates automatically when starters are ruled Out",
            "Standby",
        )
    st.markdown(
        render_hero_card("🏀 Top PrizePicks Usage Split", title_txt, sub_txt, stat_txt),
        unsafe_allow_html=True,
    )

st.write("")

k1, k2, k3, k4 = st.columns(4)
ev_count = int((ev_df["ev_pct"] > 0).sum()) if not ev_df.empty and "ev_pct" in ev_df.columns else 0
nba_edge_count = (
    int(live_edges_df["model_signal"].astype(str).str.startswith("VALUE").sum())
    if not live_edges_df.empty and "model_signal" in live_edges_df.columns
    else 0
)
prop_count = (
    int((player_edges_df["prop_signal"] == "STRONG_PRIZEPICKS_LOOK").sum())
    if not player_edges_df.empty and "prop_signal" in player_edges_df.columns
    else 0
)
win_acc = (
    f"{backtest_df['straight_up_correct'].mean() * 100:.1f}%"
    if not backtest_df.empty and "straight_up_correct" in backtest_df.columns
    else "N/A"
)

k1.metric("Live +EV Plays", ev_count)
k2.metric("NBA Model Value Edges", nba_edge_count)
k3.metric("Strong PrizePicks Boosts", prop_count)
k4.metric("Historical Elo Win %", win_acc)

st.divider()

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(
    [
        "💰 Multi-Book +EV Scanner",
        "🎯 NBA Elo Edges & Injuries",
        "🏀 PrizePicks Injury Boosts",
        "📈 Line Movement & Grading",
        "🧪 Elo Backtest & Power Rankings",
        "🔗 Correlated Slips",
    ]
)

with tab1:
    st.subheader("Multi-Sportsbook Positive Expected Value (+EV) Opportunities")
    if ev_df.empty:
        st.info(
            "No active +EV rows available right now—check back after the next 2-hour GitHub Actions pipeline sync."
        )
    else:
        min_ev = st.slider("Minimum +EV % Threshold", 0.0, 10.0, 0.5, 0.5)
        shown_ev = ev_df[ev_df["ev_pct"] >= min_ev] if "ev_pct" in ev_df.columns else ev_df
        styled_ev = shown_ev.style
        if "ev_pct" in shown_ev.columns:
            styled_ev = styled_ev.map(style_ev_numbers, subset=["ev_pct"])
        badge_cols = [c for c in ["ev_tier", "signal", "market_type"] if c in shown_ev.columns]
        if badge_cols:
            styled_ev = styled_ev.map(style_signal_badges, subset=badge_cols)
        st.dataframe(styled_ev, use_container_width=True, hide_index=True)

with tab2:
    st.subheader("Rest- & Injury-Adjusted NBA Elo vs. Sportsbook Spreads")
    if not live_edges_df.empty:
        badge_cols = [c for c in ["model_signal"] if c in live_edges_df.columns]
        styled_edges = (
            live_edges_df.style.map(style_signal_badges, subset=badge_cols)
            if badge_cols
            else live_edges_df
        )
        st.dataframe(styled_edges, use_container_width=True, hide_index=True)
    else:
        st.info("No NBA games currently scheduled on the board.")

with tab3:
    st.subheader("PrizePicks Player Usage Splits When Star Teammates Are Out")
    if not player_edges_df.empty:
        c1, c2 = st.columns(2)
        min_pra = c1.slider("Minimum PRA Boost (+Pts/Reb/Ast)", 0.0, 15.0, 2.5, 0.5)
        no_blowouts = c2.checkbox("Filter Out Blowout Risks (Spread > 8.5 pts)", value=True)
        filt_props = (
            player_edges_df[player_edges_df["pra_injury_delta"] >= min_pra]
            if "pra_injury_delta" in player_edges_df.columns
            else player_edges_df.copy()
        )
        if no_blowouts and "abs_spread" in filt_props.columns:
            filt_props = filt_props[filt_props["abs_spread"].fillna(0) <= 8.5]
        badge_cols = [c for c in ["prop_signal"] if c in filt_props.columns]
        styled_props = (
            filt_props.style.map(style_signal_badges, subset=badge_cols)
            if badge_cols
            else filt_props
        )
        st.dataframe(styled_props, use_container_width=True, hide_index=True)
    else:
        st.info("No qualifying teammate injury splits for today's slate.")

with tab4:
    st.subheader("Multi-Sport Opening vs. Closing Lines & Automated Grading")
    if not results_df.empty:
        if "league" in results_df.columns:
            leagues = ["ALL"] + sorted(results_df["league"].dropna().unique().tolist())
            sel_league = st.selectbox("Filter by League", leagues)
            filt_res = (
                results_df if sel_league == "ALL" else results_df[results_df["league"] == sel_league]
            )
        else:
            filt_res = results_df
        badge_cols = [
            c
            for c in [
                "line_movement_flag",
                "closing_ats_result",
                "closing_total_result",
                "line_move_grade",
            ]
            if c in filt_res.columns
        ]
        styled_res = (
            filt_res.style.map(style_signal_badges, subset=badge_cols)
            if badge_cols
            else filt_res
        )
        st.dataframe(styled_res, use_container_width=True, hide_index=True)
    else:
        st.info("No historical line movement or graded games found.")

with tab5:
    if not backtest_df.empty:
        b1, b2, b3 = st.columns(3)
        b1.metric("Historical Games Backtested", f"{len(backtest_df):,}")
        if "straight_up_correct" in backtest_df.columns:
            b2.metric(
                "Straight-Up Win Accuracy",
                f"{backtest_df['straight_up_correct'].mean() * 100:.2f}%",
            )
        if {"actual_home_margin", "predicted_home_margin"}.issubset(backtest_df.columns):
            mae = (
                (backtest_df["actual_home_margin"] - backtest_df["predicted_home_margin"])
                .abs()
                .mean()
            )
            b3.metric("Average Margin Error (MAE)", f"{mae:.2f} pts")
    st.subheader("Current NBA Team Elo Power Rankings")
    if not ratings_df.empty:
        if {"team_abbr", "current_elo"}.issubset(ratings_df.columns):
            st.bar_chart(ratings_df.set_index("team_abbr")["current_elo"])
        st.dataframe(ratings_df, use_container_width=True, hide_index=True)
'''

with open("app.py", "w", encoding="utf-8") as f:
    f.write(code)

compile(code, "app.py", "exec")
print("Saved app.py successfully, lines:", len(code.splitlines()))

with tab6:
    st.subheader("🔗 Cross-Team Correlated PrizePicks Stacks")
    if not slips_df.empty:
        tiers = ["ALL"] + sorted(slips_df["stack_tier"].dropna().unique().tolist())
        sel_tier = st.selectbox("Filter by Stack Tier", tiers)
        shown_slips = slips_df if sel_tier == "ALL" else slips_df[slips_df["stack_tier"] == sel_tier]
        styled_slips = shown_slips.style.map(style_signal_badges, subset=["stack_tier"]) if "stack_tier" in shown_slips.columns else shown_slips
        st.dataframe(styled_slips, use_container_width=True, hide_index=True)
    else:
        st.info("No correlated cross-team stacks available right now.")
