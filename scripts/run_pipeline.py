import subprocess
import sys
from pathlib import Path
from datetime import datetime

ROOT_DIR = Path(__file__).resolve().parent.parent
VENV_PYTHON = ROOT_DIR / "venv" / "Scripts" / "python.exe"
VENV_DBT = ROOT_DIR / "venv" / "Scripts" / "dbt.exe"
EXTRACT_SCRIPT = ROOT_DIR / "scripts" / "extract_odds.py"
INJURY_SCRIPT = ROOT_DIR / "scripts" / "extract_injuries.py"
BACKFILL_SCRIPT = ROOT_DIR / "scripts" / "backfill_nba.py"
PLAYER_LOG_SCRIPT = ROOT_DIR / "scripts" / "extract_player_logs.py"
ELO_SCRIPT = ROOT_DIR / "scripts" / "calculate_elo.py"
DBT_PROJECT_DIR = ROOT_DIR / "sports_warehouse"
LOG_FILE = ROOT_DIR / "pipeline.log"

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
        log(f"ERROR in {name}:\n{res.stdout}\n{res.stderr}")
        sys.exit(1)
    if res.stdout.strip():
        log(res.stdout.strip())

def run_pipeline():
    log("=== Starting Full Sports Betting & Elo Pipeline ===")
    run_step("1. Live Odds Extraction (All Sports)", [str(VENV_PYTHON), str(EXTRACT_SCRIPT)])
    run_step("2. Live NBA Injury Report Sync", [str(VENV_PYTHON), str(INJURY_SCRIPT)])
    run_step("3. Recent NBA Results Sync", [str(VENV_PYTHON), str(BACKFILL_SCRIPT)])
    run_step("4. NBA Player Box Scores Sync", [str(VENV_PYTHON), str(PLAYER_LOG_SCRIPT)])
    run_step("5. Rest-Adjusted Elo Engine", [str(VENV_PYTHON), str(ELO_SCRIPT)])
    run_step("6. dbt Build & Data Quality Tests", [str(VENV_DBT), "build"], cwd=DBT_PROJECT_DIR)
    log("=== Pipeline Run Complete ===\n")

if __name__ == "__main__":
    run_pipeline()
