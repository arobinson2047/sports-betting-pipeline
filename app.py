@'
import re
from pathlib import Path

p = Path("app.py")
s = p.read_text(encoding="utf-8")

assert "tab6" not in s, "tab6 already exists!"

# 1. Add slips_df query & return value
s = s.replace("return [pd.DataFrame()] * 6", "return [pd.DataFrame()] * 7")
s = s.replace(
    'ratings_df = safe_query(con, "SELECT * FROM raw.nba_current_elo ORDER BY current_elo DESC")',
    'ratings_df = safe_query(con, "SELECT * FROM raw.nba_current_elo ORDER BY current_elo DESC")\n    slips_df = safe_query(con, "SELECT * FROM main.fct_correlated_slips ORDER BY slip_synergy_score DESC")',
)
s = s.replace(
    "return ev_df, live_edges_df, player_edges_df, results_df, backtest_df, ratings_df",
    "return ev_df, live_edges_df, player_edges_df, results_df, backtest_df, ratings_df, slips_df",
)
s = s.replace(
    "ev_df, live_edges_df, player_edges_df, results_df, backtest_df, ratings_df = load_all_tables()",
    "ev_df, live_edges_df, player_edges_df, results_df, backtest_df, ratings_df, slips_df = load_all_tables()",
)

# 2. Add stack badges
s = s.replace('"VALUE_HOME",', '"VALUE_HOME", "ELITE_CORRELATED_STACK",')
s = s.replace('"SOLID_BOOST",', '"SOLID_BOOST", "STRONG_STACK_LOOK",')

# 3. Replace st.tabs allowing newline before [
s, count = re.subn(
    r"tab1,\s*tab2,\s*tab3,\s*tab4,\s*tab5\s*=\s*st\.tabs\(\s*\[.*?\]\s*\)",
    '''tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "🔗 Correlated Slips",
    "💰 Multi-Book +EV Scanner",
    "🎯 NBA Elo Edges & Injuries",
    "🏀 PrizePicks Injury Boosts",
    "📈 Line Movement & Grading",
    "🧪 Elo Backtest & Power Rankings",
])''',
    s,
    count=1,
    flags=re.DOTALL,
)
assert count == 1, "Could not match st.tabs block!"

# 4. Insert with tab6 block before with tab1
tab6_block = '''with tab6:
    st.subheader("🔗 Cross-Team Correlated PrizePicks Stacks")
    if not slips_df.empty:
        tiers = ["ALL"] + sorted(slips_df["stack_tier"].dropna().unique().tolist())
        sel_tier = st.selectbox("Filter by Stack Tier", tiers)
        shown_slips = slips_df if sel_tier == "ALL" else slips_df[slips_df["stack_tier"] == sel_tier]
        styled_slips = shown_slips.style.map(style_signal_badges, subset=["stack_tier"]) if "stack_tier" in shown_slips.columns else shown_slips
        st.dataframe(styled_slips, use_container_width=True, hide_index=True)
    else:
        st.info("No correlated cross-team stacks available right now.")

with tab1:'''

s = s.replace("with tab1:", tab6_block, 1)
compile(s, "app.py", "exec")
p.write_text(s, encoding="utf-8")
print("VERIFIED: 6 tabs written and compiled!")
'@ | Set-Content -Path _patch_app.py -Encoding utf8
python _patch_app.py
Remove-Item _patch_app.py
