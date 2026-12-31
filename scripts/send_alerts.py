import os
import requests
import duckdb
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = str(ROOT_DIR / "sports_warehouse" / "dev.duckdb")


def get_env_var(key: str, default: str = "") -> str:
    val = os.getenv(key, "").strip()
    if val:
        return val
    env_file = ROOT_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{key}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return default


def post_discord(webhook_url: str, embeds: list[dict], username: str = "Sports +EV & Elo Bot") -> bool:
    if not webhook_url or not embeds:
        return False
    clean_url = webhook_url.removesuffix("/github").strip()
    try:
        for i in range(0, len(embeds), 10):
            payload = {
                "username": username,
                "embeds": embeds[i : i + 10],
            }
            resp = requests.post(clean_url, json=payload, timeout=15)
            resp.raise_for_status()
        return True
    except Exception as exc:
        print(f"Warning: Discord webhook failed for {username}: {exc}")
        return False



def run_alerts():
    default_webhook = get_env_var("DISCORD_WEBHOOK_URL")
    ev_webhook = get_env_var("EV_WEBHOOK_URL", default_webhook)
    injury_webhook = get_env_var("INJURY_WEBHOOK_URL", default_webhook)
    free_webhook = get_env_var("FREE_WEBHOOK_URL")


    if not any([default_webhook, ev_webhook, injury_webhook, free_webhook]):
        print("No Discord webhook URLs configured; skipping webhook dispatch.")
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

    ev_embeds = []
    injury_embeds = []
    general_embeds = []
    free_preview_embeds = []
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
        if con.execute("SELECT 1 FROM raw.sent_alerts WHERE alert_key = ?", [alert_key]).fetchone():
            continue

        prob_str = f" | Home No-Vig: `{novig_p * 100:.1f}%`" if novig_p is not None else ""
        general_embeds.append({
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
        if con.execute("SELECT 1 FROM raw.sent_alerts WHERE alert_key = ?", [alert_key]).fetchone():
            continue

        embed = {
            "title": f"NBA Model Edge: {matchup} — {signal}",
            "description": (
                f"**Vegas:** `{vegas_txt}` | **Model Home Margin:** `{model_m:+.1f}` | "
                f"**Edge:** `{edge_pts:+.1f} pts`\n"
                f"**Home Out/DTD:** {h_inj}\n"
                f"**Away Out/DTD:** {a_inj}"
            ),
            "color": 3066993,  # Emerald Green
        }
        general_embeds.append(embed)
        if not free_preview_embeds:
            free_preview_embeds.append(embed)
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
        ORDER BY ev_pct DESC
    """).fetchall()

    for league, game_id, matchup, sel, book, odds, fair_p, ev_pct, kelly_pct in ev_opps:
        alert_key = f"EV_{game_id}_{sel}_{book}_{odds}"
        if con.execute("SELECT 1 FROM raw.sent_alerts WHERE alert_key = ?", [alert_key]).fetchone():
            continue

        odds_str = f"+{odds}" if odds > 0 else str(odds)
        ev_embeds.append({
            "title": f"+EV Opportunity [{league}]: {sel} ({odds_str}) @ {book}",
            "description": (
                f"**Matchup:** {matchup}\n"
                f"**Fair Win Prob:** `{fair_p * 100:.1f}%` | **EV:** `+{ev_pct:.2f}%` | "
                f"**0.25x Kelly:** `{kelly_pct:.2f}%`"
            ),
            "color": 3447003,  # Royal Blue
        })
        new_keys.append((alert_key, "PLUS_EV", game_id, now_utc))

    # 4. Correlated PrizePicks Injury Stacks (Top 5 Elite/Strong Stacks per Slate)
    try:
        correlated_slips = con.execute("""
            SELECT
                correlated_stack,
                slip_matchups,
                leg_1_injury_trigger,
                leg_2_injury_trigger,
                combined_pra_boost,
                max_blowout_spread,
                slip_synergy_score,
                stack_tier
            FROM main.fct_correlated_slips
            WHERE stack_tier IN ('ELITE_CORRELATED_STACK', 'STRONG_STACK_LOOK')
            ORDER BY slip_synergy_score DESC
            LIMIT 5
        """).fetchall()

        today_str = now_utc.strftime("%Y-%m-%d")
        for stack, matchups, trig1, trig2, pra_boost, max_sp, synergy, tier in correlated_slips:
            alert_key = f"STACK_{today_str}_{stack}"
            if con.execute("SELECT 1 FROM raw.sent_alerts WHERE alert_key = ?", [alert_key]).fetchone():
                continue

            injury_embeds.append({
                "title": f"🔗 {tier}: {stack}",
                "description": (
                    f"**Games:** {matchups}\n"
                    f"**Combined PRA Boost:** `+{pra_boost:.1f}` | **Synergy Score:** `{synergy:.1f}` | "
                    f"**Max Spread:** `{max_sp:.1f} pts`\n"
                    f"**Triggers:** Leg 1 (`{trig1} Out`) • Leg 2 (`{trig2} Out`)"
                ),
                "color": 10181046,  # Purple
            })
            new_keys.append((alert_key, "CORRELATED_STACK", today_str, now_utc))
    except Exception as exc:
        print(f"Skipping correlated slips alerts (table not ready): {exc}")

    # Dispatch to configured Discord channels
    total_sent = 0
    if ev_embeds and ev_webhook:
        post_discord(ev_webhook, ev_embeds, username="+EV Market Scanner")
        total_sent += len(ev_embeds)
    if injury_embeds and injury_webhook:
        post_discord(injury_webhook, injury_embeds, username="Injury Alpha & Stacks")
        total_sent += len(injury_embeds)
    if general_embeds and default_webhook:
        post_discord(default_webhook, general_embeds, username="NBA Elo & Sharp Moves")
        total_sent += len(general_embeds)
    if free_preview_embeds and free_webhook:
        post_discord(free_webhook, free_preview_embeds[:1], username="Daily Free Edge")

    if new_keys:
        unique_keys = list({row[0]: row for row in new_keys}.values())
        con.executemany("INSERT OR IGNORE INTO raw.sent_alerts VALUES (?, ?, ?, ?)", unique_keys)
        print(f"Dispatched {total_sent} new Discord alert(s) across configured channels.")
    else:
        print("No new unalerted edges, +EV plays, stacks, or sharp moves found.")


    con.close()


if __name__ == "__main__":
    run_alerts()
