import os
import shutil
import subprocess
import sys
import requests
from pathlib import Path
from datetime import datetime

ROOT_DIR = Path(__file__).resolve().parent.parent
VENV_PYTHON = Path(sys.executable)
VENV_DBT = Path(shutil.which("dbt") or (VENV_PYTHON.parent / "dbt"))
EXTRACT_SCRIPT = ROOT_DIR / "scripts" / "extract_odds.py"
MULTIBOOK_SCRIPT = ROOT_DIR / "scripts" / "extract_multibook_odds.py"
INJURY_SCRIPT = ROOT_DIR / "scripts" / "extract_injuries.py"
BACKFILL_SCRIPT = ROOT_DIR / "scripts" / "backfill_nba.py"
PLAYER_LOG_SCRIPT = ROOT_DIR / "scripts" / "extract_player_logs.py"
ELO_SCRIPT = ROOT_DIR / "scripts" / "calculate_elo.py"
ALERTS_SCRIPT = ROOT_DIR / "scripts" / "send_alerts.py"
DBT_PROJECT_DIR = ROOT_DIR / "sports_warehouse"
LOG_FILE = ROOT_DIR / "pipeline.log"


def get_webhook_url() -> str:
    url = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    env_file = ROOT_DIR / ".env"
    if not url and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("DISCORD_WEBHOOK_URL="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return url

def notify_failure(step_name: str, error_text: str):
    webhook_url = get_webhook_url()
    if not webhook_url:
        return
    try:
        requests.post(
            webhook_url,
            json={
                "embeds": [{
                    "title": f"Pipeline Failure: {step_name}",
                    "description": f"```{error_text[:1500]}```",
                    "color": 15158332,  # Red
                }]
            },
            timeout=10,
        )
    except Exception:
        pass

def log(message: str):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {message}"
    print(line)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def run_step(name: str, cmd: list[str], cwd: Path | None = None):
    log(f"Running {name}...")
    res = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True)
    if res.returncode != 0:
        err_msg = f"{res.stdout}\n{res.stderr}".strip()
        log(f"ERROR in {name}:\n{err_msg}")
        notify_failure(name, err_msg)
        sys.exit(1)
    if res.stdout.strip():
        log(res.stdout.strip())

def run_pipeline():
    log("=== Starting Full Sports Betting & Elo Pipeline ===")
    run_step("1. Live Odds Extraction (All Sports)", [str(VENV_PYTHON), str(EXTRACT_SCRIPT)])
    run_step("1b. Multi-Book Odds Extraction", [str(VENV_PYTHON), str(MULTIBOOK_SCRIPT)])
    run_step("2. Live NBA Injury Report Sync", [str(VENV_PYTHON), str(INJURY_SCRIPT)])
    run_step("3. Recent NBA Results Sync", [str(VENV_PYTHON), str(BACKFILL_SCRIPT)])
    run_step("4. NBA Player Box Scores Sync", [str(VENV_PYTHON), str(PLAYER_LOG_SCRIPT)])
    run_step("5. Rest-Adjusted Elo Engine", [str(VENV_PYTHON), str(ELO_SCRIPT)])
    run_step("6. dbt Build & Data Quality Tests", [str(VENV_DBT), "build"], cwd=DBT_PROJECT_DIR)
    run_step("7. Dispatch Discord Alerts", [str(VENV_PYTHON), str(ALERTS_SCRIPT)])
    log("=== Pipeline Run Complete ===\n")

if __name__ == "__main__":
    run_pipeline()
