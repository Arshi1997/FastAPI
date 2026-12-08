import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAYBOOK_DIR = HERE / "playbooks"

# Model: Claude by default; set IDEALOOP_PROVIDER=ollama to use the local model the repo already runs.
PROVIDER = os.getenv("IDEALOOP_PROVIDER", "anthropic")
MODEL_ID = os.getenv("IDEALOOP_MODEL", "claude-opus-5-5" if PROVIDER == "anthropic" else "llama3.1:8b")
EFFORT = os.getenv("IDEALOOP_EFFORT", "medium")

# SQLite file by default so the demo runs anywhere; point at Postgres with
# IDEALOOP_DB_URL=postgresql://user:pass@localhost:5432/postgres
DB_URL = os.getenv("IDEALOOP_DB_URL", f"sqlite:///{HERE / 'idealoop.db'}")

# Rubric weights (configurable). Keep in sync with evals/eval_set.json when you change them.
WEIGHTS = json.loads(os.getenv("IDEALOOP_WEIGHTS", "null")) or {
    "feasibility": 0.25,
    "impact": 0.35,
    "cost_effort": 0.15,
    "strategic_alignment": 0.25,
}

SIMILAR_TOP_K = 3
