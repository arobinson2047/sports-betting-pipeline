# Multi-Sport Betting Line Movement, NBA Elo & Injury Pipeline

An end-to-end automated data engineering and sports modeling warehouse built with **Python, dbt, DuckDB, Streamlit, and Windows Task Scheduler**.

## System Architecture
1. **Multi-Sport Odds & Scores Ingestion (`scripts/extract_odds.py`):** Pulls live scoreboard and odds snapshots across NBA, NFL, NHL, and NCAAB into `raw.sports_scoreboard`.
2. **Live Injury Report Sync (`scripts/extract_injuries.py`):** Fetches league-wide NBA player injury statuses (`Out`, `Day-To-Day`) into `raw.nba_injuries`.
3. **Historical Backfill & Rest-Adjusted Elo Engine (`scripts/backfill_nba.py`, `scripts/calculate_elo.py`):**
   - Computes sequential pre-game Elo ratings across ~3,000 historical NBA games with zero look-ahead bias, incorporating home-court advantage, margin-of-victory multipliers, offseason mean reversion, and back-to-back fatigue penalties (`65.81%` historical straight-up accuracy).
4. **Analytics Engineering & Automated Testing (`sports_warehouse/`):**
   - `stg_sports_games`: Deduplicates hourly snapshots using `ROW_NUMBER()` and parses point spreads and totals.
   - `fct_line_movement`: Tracks opening-to-closing spread movement and flags sharp moves (`>= 1.5` pts).
   - `fct_betting_results`: Automatically grades `Final` games Against the Spread (ATS) and Over/Under totals.
   - `fct_nba_live_edges`: Combines live rest-adjusted Elo spreads with Vegas lines and active team injury reports.
   - Enforces 16 automated `dbt` build & data quality tests on every hourly run.
5. **Interactive Dashboard (`app.py`):** Streamlit application displaying live Elo edges with injury context, multi-sport line movements, and historical backtest metrics.

## Quickstart
```bash
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts/run_pipeline.py
streamlit run app.py
```
