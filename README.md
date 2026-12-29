# Multi-Sport Betting Line Movement & Automated Grading Pipeline

An end-to-end local data engineering pipeline that ingests live multi-sport odds and game scores (NBA, NFL, NHL, NCAAB), transforms and tests data quality using **dbt**, stores historical snapshots in **DuckDB**, grades finished games automatically, and visualizes line movements in **Streamlit**.

## Architecture
1. **Extract & Load (`scripts/extract_odds.py`):** Pulls live scoreboard and odds snapshots from ESPN's public API across multiple leagues and appends timestamped records into `raw.sports_scoreboard` in DuckDB.
2. **Transform & Test (`sports_warehouse/`):**
   - `stg_sports_games`: Deduplicates hourly snapshots using window functions (`ROW_NUMBER()`) and parses point spreads and totals.
   - `fct_line_movement`: Compares opening vs. current lines (`FIRST_VALUE` / `LAST_VALUE`) and flags sharp line moves (`>= 1.5` points).
   - `fct_betting_results`: Automatically grades `Final` games Against the Spread (ATS), Over/Under totals, and sharp-side win rates.
   - Automated `dbt` data tests enforce uniqueness, non-null keys, and accepted grading values on every run.
3. **Orchestration (`scripts/run_pipeline.py`):** Runs extraction followed by `dbt build` on an hourly schedule via Windows Task Scheduler with structured logging.
4. **Visualization (`app.py`):** Interactive Streamlit dashboard for filtering leagues, inspecting line movement timelines, and tracking sharp move win percentages.

## Quickstart
```bash
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts/run_pipeline.py
streamlit run app.py
```
