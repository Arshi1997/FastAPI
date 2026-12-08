"""Eval adapter: runs the real IdeaLoop playbooks (no database) for run_evals.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from idealoop import similarity  # noqa: E402
from idealoop.agent import run_playbook  # noqa: E402
from idealoop.config import SIMILAR_TOP_K  # noqa: E402

FIELDS = ("id", "title", "department", "description", "expected_impact")


def evaluate(idea: dict) -> dict:
    payload = {k: idea[k] for k in FIELDS}
    ev, _ = run_playbook("evaluate-idea", {"idea": payload})
    sug, _ = run_playbook("improve-idea", {"idea": payload, "evaluation": ev.model_dump()})
    return {**ev.model_dump(), "suggestions": sug.model_dump()}


def find_overlaps(idea: dict, corpus: list[dict]) -> list[dict]:
    cands = similarity.rank(similarity.idea_text(idea), corpus, k=SIMILAR_TOP_K, exclude_id=idea["id"])
    report, _ = run_playbook("detect-overlaps", {"idea": {k: idea[k] for k in FIELDS},
                                                 "candidates": [{k: c[k] for k in FIELDS} for c in cands]})
    ids = {c["id"] for c in cands}
    return [{"id": p.id, "relation": p.relation, "explanation": p.explanation} for p in report.pairs if p.id in ids]
