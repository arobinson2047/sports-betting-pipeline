import os
import requests
import duckdb
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = str(ROOT_DIR / "sports_warehouse" / "dev.duckdb")

WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "").strip()

def load_env_if_present():
    env_file = ROOT_DIR / ".env"
    if not WEBHOOK_URL and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("DISCORD_WEBHOOK_URL="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return WEBHOOK_URL

def post_discord(webhook_url: str, embeds: list[dict]):
    if not webhook_url or not embeds:
        return
    for i in range(0, len(embeds), 10):
        resp = requests.post(webhook_url, json={"embeds": embeds[i : i + 10]}, timeout=15)
        resp.raise_for_status()

def run_alerts():
    webhook_url = load_env_if_present()
    if not webhook_url:
        print("DISCORD_WEBHOOK_URL not set; skipping webhook dispatch.")
        return

    con = duckdb.connect(DB_PATH)
    con.execute("CREATE SCHEMA IF NOT EXISTS raw;")
    con.execute("""
        CREATE TABLE IF NOT EXISTS raw.sent_alerts (
            alert_key VARCHAR PRIMARY KEY,
            alert_type VARCHAR,
            game_id VARCHAR,
            sent_at_utc TIMESTAMP
        );
    """)

    embeds = []
    new_keys = []
    now_utc = datetime.now(timezone.utc)

    # 1. Sharp Line Movement Alerts (>= 1.5 pts pre-game)
    sharp_moves = con.execute("""
        SELECT
            l.league,
            l.game_id,
            l.matchup,
            l.opening_spread_text,
            l.closing_spread_text,
            l.home_spread_movement,
            l.home_closing_novig_prob
        FROM main.fct_line_movement l
        WHERE l.line_movement_flag = 'SIGNIFICANT_MOVE'
          AND l.game_timestamp_utc > CURRENT_TIMESTAMP
    """).fetchall()

    for league, game_id, matchup, open_txt, curr_txt, move, novig_p in sharp_moves:
        alert_key = f"SHARP_{game_id}_{curr_txt}"
        already_sent = con.execute(
            "SELECT 1 FROM raw.sent_alerts WHERE alert_key = ?", [alert_key]
        ).fetchone()
        if already_sent:
            continue

        prob_str = f" | Home No-Vig: `{novig_p * 100:.1f}%`" if novig_p is not None else ""
        embeds.append({
            "title": f"Sharp Line Move [{league}]: {matchup}",
            "description": (
                f"**Open:** `{open_txt}` → **Current:** `{curr_txt}` (`{move:+.1f} pts`){prob_str}"
            ),
            "color": 15844367,  # Gold
        })
        new_keys.append((alert_key, "SHARP_MOVE", game_id, now_utc))

    # 2. NBA Elo Value Edges + Injury Context
    nba_edges = con.execute("""
        SELECT
            game_id,
            matchup,
            model_signal,
            model_home_margin,
            vegas_spread_text,
            home_edge_pts,
            home_injuries,
            away_injuries
        FROM main.fct_nba_live_edges
        WHERE model_signal LIKE 'VALUE_%'
          AND game_status = 'Scheduled'
    """).fetchall()

    for game_id, matchup, signal, model_m, vegas_txt, edge_pts, h_inj, a_inj in nba_edges:
        alert_key = f"ELO_{game_id}_{signal}_{vegas_txt}"
        already_sent = con.execute(
            "SELECT 1 FROM raw.sent_alerts WHERE alert_key = ?", [alert_key]
        ).fetchone()
        if already_sent:
            continue

        embeds.append({
            "title": f"NBA Model Edge: {matchup} — {signal}",
            "description": (
                f"**Vegas:** `{vegas_txt}` | **Model Home Margin:** `{model_m:+.1f}` | "
                f"**Edge:** `{edge_pts:+.1f} pts`\n"
                f"**Home Out/DTD:** {h_inj}\n"
                f"**Away Out/DTD:** {a_inj}"
            ),
            "color": 3066993,  # Green
        })
        new_keys.append((alert_key, "NBA_ELO_EDGE", game_id, now_utc))

    # 3. Multi-Book +EV Opportunities
    ev_opps = con.execute("""
        SELECT
            league,
            game_id,
            matchup,
            selection,
            sportsbook,
            american_odds,
            fair_win_prob,
            ev_pct,
            quarter_kelly_pct
        FROM main.fct_ev_opportunities
        WHERE ev_signal IN ('STRONG_EV', 'MODERATE_EV')
          AND game_timestamp_utc > CURRENT_TIMESTAMP
    """).fetchall()

    for league, game_id, matchup, sel, book, odds, fair_p, ev_pct, kelly_pct in ev_opps:
        alert_key = f"EV_{game_id}_{sel}_{book}_{odds}"
        already_sent = con.execute(
            "SELECT 1 FROM raw.sent_alerts WHERE alert_key = ?", [alert_key]
        ).fetchone()
        if already_sent:
            continue

        odds_str = f"+{odds}" if odds > 0 else str(odds)
        embeds.append({
            "title": f"+EV Opportunity [{league}]: {sel} ({odds_str}) @ {book}",
            "description": (
                f"**Matchup:** {matchup}\n"
                f"**Fair Win Prob:** `{fair_p * 100:.1f}%` | **EV:** `+{ev_pct:.2f}%` | "
                f"**0.25x Kelly:** `{kelly_pct:.2f}%`"
            ),
            "color": 3447003,  # Blue
        })
        new_keys.append((alert_key, "PLUS_EV", game_id, now_utc))

    if embeds:
        post_discord(webhook_url, embeds)
        con.executemany("INSERT INTO raw.sent_alerts VALUES (?, ?, ?, ?)", new_keys)
        print(f"Dispatched {len(embeds)} new Discord alert(s).")
    else:
        print("No new unalerted edges, +EV plays, or sharp moves found.")

    con.close()

if __name__ == "__main__":
    run_alerts()
