"""IdeaLoop REST API. Mounted in main.py under /api/idealoop (see /docs).

Auth is mocked: each write names its `actor` and `role` (employee | reviewer | committee | owner).
"""
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import services as s
from .agent import PLAYBOOKS
from .db import Idea, Notification, init_db
from .tools import idea_dict

Role = Literal["employee", "reviewer", "committee", "owner"]
router = APIRouter(prefix="/api/idealoop", tags=["IdeaLoop"])
init_db()


def call(fn, *args, **kw):
    try:
        with s.session() as db:
            return fn(db, *args, **kw)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except s.WorkflowError as e:
        raise HTTPException(400, str(e))


class Actor(BaseModel):
    actor: str
    role: Role = "employee"


class IdeaIn(BaseModel):
    title: str
    department: str = ""
    description: str
    expected_impact: str = ""
    submitter: str
    run_ai: bool = True


class RevisionIn(BaseModel):
    author: str
    title: str = ""
    description: str = ""
    expected_impact: str = ""


class OverrideIn(Actor):
    criterion: str
    score: int
    reason: str


class TransitionIn(Actor):
    to: str
    reason: str = ""


class CommentIn(Actor):
    body: str
    reply_to: Optional[int] = None


class AssignIn(Actor):
    reviewer: str


class StartIn(Actor):
    owner: str


class UpdateIn(BaseModel):
    author: str
    body: str


class ImpactIn(BaseModel):
    actor: str
    realised: float
    basis: Literal["estimated", "measured"]


# ---------- ideas
@router.post("/ideas", summary="Submit an idea (runs evaluate + overlap playbooks)")
def submit(body: IdeaIn):
    return call(s.submit_idea, body.model_dump(exclude={"submitter", "run_ai"}), body.submitter, body.run_ai)


@router.get("/ideas")
def list_ideas(status: str = ""):
    return call(lambda db: [idea_dict(i) for i in db.query(Idea).order_by(Idea.id)
                            if not status or i.status == status])


@router.get("/ideas/{idea_id}", summary="Everything about one idea, including the audit trail")
def get_idea(idea_id: str):
    return call(s.idea_detail, idea_id)


@router.get("/similar", summary="Live 'similar ideas exist' check while typing (no LLM)")
def similar(text: str):
    hits = call(s.similar_while_typing, text)
    return {"message": f"{len(hits)} similar idea(s) exist" if hits else "No similar ideas", "matches": hits}


# ---------- AI playbooks
@router.post("/ideas/{idea_id}/evaluate", summary="Re-run evaluate-idea + improve-idea")
def evaluate(idea_id: str):
    return call(lambda db: s.evaluation_view(s.evaluate_and_save(db, idea_id, "manual", "ai")))


@router.post("/ideas/{idea_id}/overlaps", summary="Run duplicate detection (similarity + detect-overlaps)")
def overlaps(idea_id: str):
    return call(s.detect_and_save, idea_id, "ai")


@router.post("/ideas/{idea_id}/refine", summary="Apply a revision and rescore; returns the score change")
def refine(idea_id: str, body: RevisionIn):
    return call(s.refine_idea, idea_id, body.model_dump(exclude={"author"}), body.author)


@router.get("/ideas/{idea_id}/discussion-summary", summary="AI committee summary (advisory)")
def summary(idea_id: str):
    return call(s.discussion_summary, idea_id)


# ---------- human decisions
@router.post("/ideas/{idea_id}/override", summary="Reviewer overrides an AI score (logged)")
def override(idea_id: str, body: OverrideIn):
    return call(s.override_score, idea_id, body.criterion, body.score, body.reason, body.actor, body.role)


@router.post("/merges/{proposal_id}/accept")
def accept_merge(proposal_id: int, body: Actor):
    return call(s.decide_merge, proposal_id, True, body.actor, body.role)


@router.post("/merges/{proposal_id}/reject")
def reject_merge(proposal_id: int, body: Actor):
    return call(s.decide_merge, proposal_id, False, body.actor, body.role)


@router.post("/ideas/{idea_id}/assign-reviewer")
def assign(idea_id: str, body: AssignIn):
    return call(s.assign_reviewer, idea_id, body.reviewer, body.actor, body.role)


@router.post("/ideas/{idea_id}/transition", summary="Move status (state machine enforced)")
def move(idea_id: str, body: TransitionIn):
    return call(s.transition, idea_id, body.to, body.actor, body.role, body.reason)


@router.post("/ideas/{idea_id}/comments")
def comment(idea_id: str, body: CommentIn):
    return call(s.add_comment, idea_id, body.actor, body.role, body.body, body.reply_to)


# ---------- execution
@router.post("/ideas/{idea_id}/start", summary="Approved -> In Progress; runs plan-execution")
def start(idea_id: str, body: StartIn):
    return call(s.start_execution, idea_id, body.owner, body.actor, body.role)


@router.post("/milestones/{milestone_id}/complete")
def milestone_done(milestone_id: int, body: Actor):
    return call(s.complete_milestone, milestone_id, body.actor)


@router.post("/ideas/{idea_id}/updates")
def status_update(idea_id: str, body: UpdateIn):
    return call(s.post_update, idea_id, body.author, body.body)


@router.post("/impact/{impact_id}", summary="Record realised impact, tagged estimated or measured")
def impact(impact_id: int, body: ImpactIn):
    return call(s.record_impact, impact_id, body.realised, body.basis, body.actor)


# ---------- dashboard, notifications, playbooks
@router.get("/dashboard")
def get_dashboard():
    return call(s.dashboard)


@router.get("/notifications", summary="Mock Slack/Teams messages")
def notifications(limit: int = 50):
    return call(lambda db: [{"channel": n.channel, "idea_id": n.idea_id, "message": n.message, "at": n.created_at}
                            for n in db.query(Notification).order_by(Notification.id.desc()).limit(limit)])


@router.get("/playbooks", summary="The playbook behind each AI function")
def playbooks():
    return [{"name": p.name, "description": p.description, "allowed_tools": p.allowed_tools or [],
             **{k: v for k, v in (p.metadata or {}).items()}} for p in PLAYBOOKS.get_all_skills()]


@router.get("/playbooks/{name}")
def playbook(name: str):
    p = PLAYBOOKS.get_skill(name)
    if not p:
        raise HTTPException(404, f"no playbook {name}")
    return {"name": p.name, "metadata": p.metadata, "allowed_tools": p.allowed_tools, "instructions": p.instructions}
