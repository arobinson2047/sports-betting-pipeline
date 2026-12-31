# Multi-Sport +EV, Closing Line Value (CLV) & NBA Elo Data Warehouse

[![Pipeline CI/CD](https://github.com)](https://github.com)
[![Live Streamlit App](https://shields.io)](https://streamlit.app)

An end-to-end, automated sports betting data engineering and analytics platform built with **Python, dbt, DuckDB, Streamlit, Docker, and GitHub Actions**.

**Live Interactive Dashboard:** [sports-ev-elo-warehouse.streamlit.app](https://streamlit.app)

The pipeline ingests live multi-sport odds across multiple sportsbooks, tracks player injury reports and box-score logs, computes rest- and injury-adjusted NBA Elo ratings without look-ahead bias, calculates de-vigged Closing Line Value (CLV) and Positive Expected Value (`+EV`) opportunities, enforces automated dbt data contracts, and dispatches deduplicated alerts to Discord.

---

## Architecture

```mermaid
flowchart LR
    subgraph Ingestion [1. Extraction & Raw Data Lake]
        A[Multi-Sport Scoreboard & Odds] --> E[data/raw_archive/*.json.gz]
        B[Multi-Book Event Odds] --> E
        C[NBA Injury Reports & Box Scores] --> E
        A & B & C --> D[(DuckDB: raw schema)]
    end

    subgraph Modeling [2. Feature Engineering & Warehouse]
        D --> F[Rest & Injury-Adjusted Elo Engine]
        F --> D
        D --> G[dbt Staging & Seeds]
        G --> H[dbt Marts & 15+ Quality Tests]
    end

    subgraph Serving [3. Serving & Orchestration]
        H --> I[Streamlit 5-Tab Live Dashboard]
        H --> J[Deduplicated Discord Webhook Bot]
        K[GitHub Actions Cron: Every 2h] -.-> Ingestion
    end
```

---

## Core Engineering & Quantitative Features

* **Multi-Book `+EV` & Fractional Kelly Scanner (`fct_ev_opportunities`):**
  * Ingests live moneyline and spread prices across multiple sportsbooks simultaneously.
  * Weights books by market sharpness (`dim_sportsbooks.csv`) to derive **de-vigged fair win probabilities**, surfacing positive Expected Value (`% EV`) edges and **Quarter-Kelly (`0.25x`)** bankroll sizing.
* **Leakage-Free Closing Line Value (`fct_line_movement` & `fct_betting_results`):**
  * Strictly isolates pre-tipoff snapshots (`pulled_at_utc < game_timestamp_utc`) to eliminate in-play data leakage.
  * Computes de-vigged closing probabilities and grades historical Elo signals against closing spreads (`model_spread_clv_pts`) and closing probabilities (`model_prob_clv_pct`).
* **Player-Impact Injury Elo & PrizePicks Usage Splits (`fct_nba_live_edges`, `fct_nba_player_injury_edges`):**
  * Quantifies individual player on-court impact from historical box scores (`stg_nba_player_logs`) and dynamically penalizes team Elo ratings when high-impact starters are ruled `Out`.
  * Calculates teammate *with/without* PRA (Points + Rebounds + Assists) usage bumps for player prop analysis.
* **Replayable Raw Data Lake & Automated Quality Contracts:**
  * Archives every upstream JSON response as timestamped `.json.gz` files (`data/raw_archive/YYYY-MM-DD/`) prior to flattening for deterministic historical replay.
  * Enforces `unique`, `not_null`, `accepted_values`, and probability-bound (`0 <= p <= 1`) tests via `dbt build`.
* **24/7 Free Cloud CI/CD & Deduplicated Alerting:**
  * Orchestrated via **GitHub Actions** every 2 hours on Ubuntu runners, persisting state directly to DuckDB for zero-cost hosting on **Streamlit Community Cloud**.
  * Tracks sent notifications in `raw.sent_alerts` so Discord webhook alerts only fire on newly detected edges or sharp moves (`>= 1.5` pts).

---

## Project Structure

```text
sports-betting-pipeline/
├── .github/workflows/pipeline.yml   # Automated 2-hour CI/CD orchestration
├── scripts/
│   ├── extract_odds.py              # Multi-sport scoreboard, spreads, totals & moneylines
│   ├── extract_multibook_odds.py    # Multi-sportsbook odds ingestion + .json.gz archival
│   ├── extract_injuries.py          # Daily NBA injury report sync + .json.gz archival
│   ├── extract_player_logs.py       # NBA player box-score ingestion
│   ├── backfill_nba.py              # Historical & recent NBA results sync
│   ├── calculate_elo.py             # Sequential, leakage-free NBA Elo engine
│   ├── send_alerts.py               # Deduplicated Discord webhook dispatcher
│   └── run_pipeline.py              # Cross-platform end-to-end orchestrator
├── sports_warehouse/
│   ├── models/staging/              # Deduplication & source definitions
│   ├── models/marts/                # +EV, CLV, line movement, Elo edges & prop marts
│   ├── seeds/dim_sportsbooks.csv    # Sportsbook sharpness & vig weighting dimension
│   ├── tests/                       # Custom singular SQL data quality tests
│   └── profiles.yml                 # Portable DuckDB profile
├── app.py                           # 5-tab interactive Streamlit dashboard
├── Dockerfile                       # Containerized dashboard & pipeline runtime
└── docker-compose.yml               # Multi-service local orchestration
```

---

## Quickstart

### Option 1: Run Locally (Python 3.12)
```bash
git clone https://github.com
cd sports-betting-pipeline
python -m venv venv
source venv/bin/activate  # On Windows: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Run full ETL + Elo + dbt build
python scripts/run_pipeline.py

# Launch dashboard
streamlit run app.py
```

### Option 2: Run with Docker
```bash
docker compose up --build dashboard
```

---

## Disclaimer
*This project is built strictly for data engineering, statistical modeling, and educational portfolio demonstration. It does not constitute financial or betting advice.*
