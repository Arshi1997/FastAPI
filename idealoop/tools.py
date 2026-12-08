"""Read-only tools the agent may call. A playbook can only use the tools its `allowed-tools` lists.

State changes (status moves, merges, overrides) are deliberately NOT agent tools: they go
through services.py, which enforces the workflow and records who did what.
"""
import json

from . import similarity
from .config import SIMILAR_TOP_K
from .db import Comment, Evaluation, Idea, SessionLocal


def idea_dict(i: Idea) -> dict:
    return {"id": i.id, "title": i.title, "department": i.department, "description": i.description,
            "expected_impact": i.expected_impact, "status": i.status, "parent_id": i.parent_id,
            "is_initiative": i.is_initiative}


def all_ideas(db) -> list[dict]:
    return [idea_dict(i) for i in db.query(Idea).order_by(Idea.id).all()]


def get_idea(idea_id: str) -> str:
    """Get one idea's full text, status, latest AI evaluation and comment count.

    Args:
        idea_id: The idea id, for example "IDEA-003".
    """
    with SessionLocal() as db:
        i = db.get(Idea, idea_id)
        if not i:
            return json.dumps({"error": f"{idea_id} not found"})
        ev = db.query(Evaluation).filter_by(idea_id=idea_id).order_by(Evaluation.version.desc()).first()
        out = idea_dict(i)
        out["comments"] = db.query(Comment).filter_by(idea_id=idea_id).count()
        if ev:
            out["latest_evaluation"] = {"overall": ev.overall, "recommendation": ev.recommendation,
                                        "risk_flags": ev.risk_flags, "scores": ev.effective_scores}
        return json.dumps(out)


def list_ideas(status: str = "") -> str:
    """List ideas with id, title, department and status, optionally filtered by status.

    Args:
        status: Optional status filter, e.g. "Submitted", "Under Review", "Approved", "In Progress".
    """
    with SessionLocal() as db:
        q = db.query(Idea)
        if status:
            q = q.filter(Idea.status == status)
        return json.dumps([{"id": i.id, "title": i.title, "department": i.department, "status": i.status}
                           for i in q.order_by(Idea.id).all()])


def find_similar_ideas(idea_id: str, top_k: int = SIMILAR_TOP_K) -> str:
    """Find the ideas most similar in wording to the given idea (stage 1 similarity, no judgement).
    Similar wording does not prove overlap.

    Args:
        idea_id: The idea to compare against all others.
        top_k: How many candidates to return.
    """
    with SessionLocal() as db:
        corpus = all_ideas(db)
    me = next((i for i in corpus if i["id"] == idea_id), None)
    if not me:
        return json.dumps({"error": f"{idea_id} not found"})
    hits = similarity.rank(similarity.idea_text(me), corpus, k=top_k, exclude_id=idea_id)
    return json.dumps([{"id": h["id"], "title": h["title"], "status": h["status"], "similarity": h["similarity"]}
                       for h in hits])


def get_dashboard() -> str:
    """Get the impact dashboard: funnel counts, merged clusters, and planned vs realised impact per idea."""
    from .services import dashboard
    with SessionLocal() as db:
        return json.dumps(dashboard(db), default=str)


TOOLS = {f.__name__: f for f in (get_idea, list_ideas, find_similar_ideas, get_dashboard)}
