import subprocess
import sys
from pathlib import Path
from datetime import datetime

ROOT_DIR = Path(__file__).resolve().parent.parent
VENV_PYTHON = ROOT_DIR / "venv" / "Scripts" / "python.exe"
VENV_DBT = ROOT_DIR / "venv" / "Scripts" / "dbt.exe"
EXTRACT_SCRIPT = ROOT_DIR / "scripts" / "extract_odds.py"
DBT_PROJECT_DIR = ROOT_DIR / "sports_warehouse"
LOG_FILE = ROOT_DIR / "pipeline.log"

def log(message: str):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {message}"
    print(line)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def run_pipeline():
    log("=== Starting Sports Betting Data Pipeline ===")
    
    # Step 1: Extract & Load raw odds
    log("Step 1: Running extract_odds.py...")
    extract_res = subprocess.run([str(VENV_PYTHON), str(EXTRACT_SCRIPT)], capture_output=True, text=True)
    if extract_res.returncode != 0:
        log(f"ERROR in extract_odds.py:\n{extract_res.stderr}")
        sys.exit(1)
    log(extract_res.stdout.strip())

    # Step 2: Run dbt models and data quality tests
    log("Step 2: Running dbt build...")
    dbt_res = subprocess.run([str(VENV_DBT), "build"], cwd=str(DBT_PROJECT_DIR), capture_output=True, text=True)
    if dbt_res.returncode != 0:
        log(f"ERROR in dbt build:\n{dbt_res.stdout}\n{dbt_res.stderr}")
        sys.exit(1)
    
    log("SUCCESS: dbt models built and all accuracy tests passed.")
    log("=== Pipeline Run Complete ===\n")

if __name__ == "__main__":
    run_pipeline()
