"""Business logic. The AI recommends through playbooks; this module enforces the rules.

- Status changes follow a fixed state machine, and decisions need a human reviewer or committee member.
- Every change by a human or the AI is written to the audit trail.
- Status changes post mock Slack/Teams notifications.
"""
from contextlib import contextmanager

from . import similarity
from .agent import run_playbook
from .config import SIMILAR_TOP_K, WEIGHTS
from .db import (AuditEvent, Comment, Evaluation, Idea, IdeaLink, ImpactMetric, MergeProposal, Milestone,
                 Notification, ScoreOverride, SessionLocal, StatusUpdate)
from .schemas import CRITERIA, LINK_RELATIONS
from .tools import all_ideas, idea_dict


class WorkflowError(ValueError):
    """The request breaks a workflow rule (HTTP 400)."""


@contextmanager
def session():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _get(db, idea_id: str) -> Idea:
    idea = db.get(Idea, idea_id)
    if not idea:
        raise LookupError(f"{idea_id} not found")
    return idea


def audit(db, idea_id, actor, action, **detail):
    db.add(AuditEvent(idea_id=idea_id, actor=actor, action=action, detail=detail))


def notify(db, idea_id, message):
    """Mock Slack + Teams notification (stored, printed; no real integration)."""
    for channel in ("slack", "teams"):
        db.add(Notification(channel=channel, idea_id=idea_id, message=message))
    print(f"[notify] {message}")


def _require_role(role, allowed, what):
    if role not in allowed:
        raise PermissionError(f"Only {' or '.join(sorted(allowed))} can {what} (you are '{role}').")


def _payload(i: Idea) -> dict:
    return {"id": i.id, "title": i.title, "department": i.department,
            "description": i.description, "expected_impact": i.expected_impact}


# ---------------------------------------------------------------- 1. submit, evaluate, refine, override

def next_id(db, prefix="IDEA") -> str:
    ids = [i.id for i in db.query(Idea.id).filter(Idea.id.like(f"{prefix}-%"))]
    n = max((int(x.split("-")[1]) for x in ids), default=0) + 1
    return f"{prefix}-{n:03d}"


def similar_while_typing(db, text: str, k: int = SIMILAR_TOP_K) -> list[dict]:
    """Stage 1 only (fast, no LLM): powers the '3 similar ideas exist' hint while the user types."""
    open_ideas = [i for i in all_ideas(db) if i["status"] != "Merged"]
    hits = similarity.rank(text, open_ideas, k=k, min_score=0.15)
    return [{"id": h["id"], "title": h["title"], "status": h["status"], "similarity": h["similarity"]} for h in hits]


def submit_idea(db, data: dict, submitter: str, run_ai: bool = True, idea_id: str | None = None) -> dict:
    idea = Idea(id=idea_id or next_id(db), title=data["title"], department=data.get("department"),
                description=data["description"], expected_impact=data.get("expected_impact"),
                submitter=submitter, contributors=[submitter], status="Submitted")
    db.add(idea)
    db.flush()
    audit(db, idea.id, submitter, "submitted")
    notify(db, idea.id, f"New idea {idea.id} '{idea.title}' submitted by {submitter}.")
    out = {"idea": idea_dict(idea)}
    if run_ai:
        out["evaluation"] = evaluation_view(evaluate_and_save(db, idea.id, trigger="submitted", actor="ai"))
        out["overlaps"] = detect_and_save(db, idea.id, actor="ai")
    return out


def weighted_overall(scores: dict) -> float:
    return round(sum(WEIGHTS[c] * scores[c]["score"] for c in CRITERIA) / sum(WEIGHTS.values()), 2)


def latest_evaluation(db, idea_id) -> Evaluation | None:
    return db.query(Evaluation).filter_by(idea_id=idea_id).order_by(Evaluation.version.desc()).first()


def evaluate_and_save(db, idea_id: str, trigger: str, actor: str) -> Evaluation:
    """evaluate-idea playbook, then improve-idea on its result; stored as a new evaluation version."""
    idea = _get(db, idea_id)
    payload = _payload(idea)
    ev, ver = run_playbook("evaluate-idea", {"idea": payload})
    sug, _ = run_playbook("improve-idea", {"idea": payload, "evaluation": ev.model_dump()})
    scores = ev.scores.model_dump()
    prev = latest_evaluation(db, idea_id)
    row = Evaluation(idea_id=idea_id, version=(prev.version + 1 if prev else 1), trigger=trigger,
                     idea_snapshot=payload, scores=scores, effective_scores=scores,
                     overall=weighted_overall(scores), recommendation=ev.recommendation,
                     risk_flags=list(ev.risk_flags), suggestions=sug.model_dump(), playbook_version=ver)
    db.add(row)
    db.flush()
    audit(db, idea_id, actor, "ai_evaluated", version=row.version, overall=row.overall,
          recommendation=row.recommendation, playbooks=["evaluate-idea", "improve-idea"])
    return row


def evaluation_view(ev: Evaluation) -> dict:
    return {"evaluation_id": ev.id, "version": ev.version, "trigger": ev.trigger, "overall": ev.overall,
            "scores": ev.effective_scores, "ai_scores": ev.scores, "recommendation": ev.recommendation,
            "risk_flags": ev.risk_flags, "suggestions": ev.suggestions, "weights": WEIGHTS}


def refine_idea(db, idea_id: str, revision: dict, author: str) -> dict:
    """Author applies a revision (their own or the AI's suggested_revision); the idea is rescored."""
    idea = _get(db, idea_id)
    if author not in (idea.contributors or []):
        raise PermissionError("Only a contributor to this idea can revise it.")
    if idea.status not in ("Submitted", "Needs Revision"):
        raise WorkflowError(f"Ideas can be revised only while Submitted or Needs Revision (now {idea.status}).")
    before = latest_evaluation(db, idea_id)
    for f in ("title", "description", "expected_impact"):
        if revision.get(f):
            setattr(idea, f, revision[f])
    audit(db, idea_id, author, "revised", fields=[f for f in revision if revision.get(f)])
    if idea.status == "Needs Revision":
        _move(db, idea, "Submitted", author, "resubmitted after revision")
    after = evaluate_and_save(db, idea_id, trigger="refined", actor="ai")
    return {"before": before.overall if before else None, "after": after.overall,
            "delta": round(after.overall - before.overall, 2) if before else None,
            "evaluation": evaluation_view(after)}


def override_score(db, idea_id: str, criterion: str, new_score: int, reason: str, reviewer: str, role: str) -> dict:
    _require_role(role, {"reviewer", "committee"}, "override an AI score")
    if criterion not in CRITERIA or not 1 <= new_score <= 5:
        raise WorkflowError(f"criterion must be one of {CRITERIA} and score 1-5")
    if not reason.strip():
        raise WorkflowError("An override needs a reason.")
    ev = latest_evaluation(db, idea_id)
    if not ev:
        raise WorkflowError("Idea has no evaluation to override.")
    eff = {c: dict(v) for c, v in ev.effective_scores.items()}
    old = eff[criterion]["score"]
    eff[criterion].update(score=new_score, rationale=f"[override by {reviewer}] {reason}", confidence="high")
    ev.effective_scores, old_overall = eff, ev.overall
    ev.overall = weighted_overall(eff)
    db.add(ScoreOverride(evaluation_id=ev.id, criterion=criterion, old_score=old, new_score=new_score,
                         reason=reason, reviewer=reviewer))
    audit(db, idea_id, reviewer, "score_overridden", criterion=criterion, old=old, new=new_score, reason=reason,
          overall_before=old_overall, overall_after=ev.overall)
    return evaluation_view(ev)


# ---------------------------------------------------------------- 2. duplicates and merges

def detect_and_save(db, idea_id: str, actor: str) -> dict:
    """Stage 1 similarity -> stage 2 detect-overlaps playbook. Saves links and any merge proposal."""
    idea = _get(db, idea_id)
    pool = [i for i in all_ideas(db) if i["status"] != "Merged" and i["id"] != idea.parent_id]
    cands = similarity.rank(similarity.idea_text(idea_dict(idea)), pool, k=SIMILAR_TOP_K, exclude_id=idea_id)
    if not cands:
        return {"candidates": [], "pairs": [], "merge_proposal": None}
    report, _ = run_playbook("detect-overlaps", {
        "idea": _payload(idea),
        "candidates": [{k: c[k] for k in ("id", "title", "department", "description", "expected_impact")}
                       for c in cands]})
    cand_ids = {c["id"] for c in cands}
    pairs = [p for p in report.pairs if p.id in cand_ids]
    for p in pairs:
        a, b = sorted([idea_id, p.id])
        db.query(IdeaLink).filter_by(idea_a=a, idea_b=b, source="ai").delete()
        db.add(IdeaLink(idea_a=a, idea_b=b, relation=p.relation, explanation=p.explanation, source="ai"))
    linked = [p.id for p in pairs if p.relation in LINK_RELATIONS]
    proposal_out = None
    if report.merge_proposal and linked:
        children = {idea_id, *[c for c in report.merge_proposal.child_ids if c in cand_ids]}
        # One open proposal per cluster: fold any open proposal that shares an idea into this one,
        # so ideas checked at different times (001+002, later 003) end up in a single merge.
        overlapping = [m for m in db.query(MergeProposal).filter_by(status="proposed").order_by(MergeProposal.id)
                       if children & set(m.child_ids)]
        for m in overlapping:
            children |= set(m.child_ids)
        mp = overlapping[0] if overlapping else MergeProposal()
        for m in overlapping[1:]:
            m.status = "superseded"
        mp.child_ids = sorted(children)
        mp.parent_title = report.merge_proposal.parent_title
        mp.parent_summary = report.merge_proposal.parent_summary
        mp.why = report.merge_proposal.why
        if not overlapping:
            db.add(mp)
        db.flush()
        audit(db, idea_id, actor, "merge_proposed", proposal_id=mp.id, children=mp.child_ids)
        proposal_out = {"proposal_id": mp.id, "children": mp.child_ids, "parent_title": mp.parent_title,
                        "parent_summary": mp.parent_summary, "why": mp.why}
    audit(db, idea_id, actor, "ai_overlap_check", candidates=sorted(cand_ids), linked=linked)
    return {"candidates": [{"id": c["id"], "title": c["title"], "similarity": c["similarity"]} for c in cands],
            "pairs": [p.model_dump() for p in pairs], "merge_proposal": proposal_out}


def decide_merge(db, proposal_id: int, accept: bool, reviewer: str, role: str, run_ai: bool = True) -> dict:
    _require_role(role, {"reviewer", "committee"}, "accept or reject a merge")
    mp = db.get(MergeProposal, proposal_id)
    if not mp or mp.status != "proposed":
        raise WorkflowError("No open merge proposal with that id.")
    mp.decided_by = reviewer
    if not accept:
        mp.status = "rejected"
        for c in mp.child_ids:
            audit(db, c, reviewer, "merge_rejected", proposal_id=mp.id)
        return {"proposal_id": mp.id, "status": "rejected"}
    children = [_get(db, c) for c in mp.child_ids]
    closed = [c.id for c in children if c.status not in MERGEABLE]
    if closed:
        raise WorkflowError(f"Cannot merge ideas that are already decided or merged: {closed}")
    contributors = sorted({p for c in children for p in (c.contributors or [])})
    parent = Idea(id=next_id(db, "INIT"), title=mp.parent_title, description=mp.parent_summary,
                  department=", ".join(sorted({c.department for c in children if c.department})),
                  expected_impact="; ".join(f"{c.id}: {c.expected_impact}" for c in children if c.expected_impact),
                  submitter=reviewer, contributors=contributors, is_initiative=True, status="Submitted")
    db.add(parent)
    db.flush()
    for c in children:
        c.parent_id = parent.id
        _move(db, c, "Merged", reviewer, f"merged into {parent.id}")
    mp.status, mp.parent_id = "accepted", parent.id
    audit(db, parent.id, reviewer, "initiative_created", proposal_id=mp.id, children=mp.child_ids,
          contributors=contributors)
    notify(db, parent.id, f"{', '.join(mp.child_ids)} merged into {parent.id} '{parent.title}'. "
                          f"Credited: {', '.join(contributors)}.")
    out = {"proposal_id": mp.id, "status": "accepted", "initiative": idea_dict(parent), "contributors": contributors}
    if run_ai:
        out["evaluation"] = evaluation_view(evaluate_and_save(db, parent.id, trigger="merged", actor="ai"))
    return out


# ---------------------------------------------------------------- 3. review workflow

TRANSITIONS = {
    "Submitted": {"Under Review", "Merged"},
    "Under Review": {"Approved", "Needs Revision", "Parked", "Merged"},
    "Needs Revision": {"Submitted", "Parked", "Merged"},
    "Parked": {"Under Review"},
    "Approved": {"In Progress"},
    "In Progress": {"Delivered"},
    "Delivered": set(),
    "Merged": set(),
}
MERGEABLE = {"Submitted", "Under Review", "Needs Revision"}
DECISIONS = {"Approved", "Needs Revision", "Parked"}
# Moves that have their own endpoint with extra steps, so the generic transition refuses them.
SPECIAL = {"Merged": "accept a merge proposal", "In Progress": "start execution with an owner",
           "Submitted": "revise the idea"}


def _move(db, idea: Idea, to: str, actor: str, reason: str = ""):
    if to not in TRANSITIONS.get(idea.status, set()):
        allowed = sorted(TRANSITIONS.get(idea.status, set()))
        raise WorkflowError(f"{idea.id}: cannot go from {idea.status} to {to}. Allowed: {allowed or 'none'}")
    frm, idea.status = idea.status, to
    audit(db, idea.id, actor, "status_changed", frm=frm, to=to, reason=reason)
    notify(db, idea.id, f"{idea.id} '{idea.title}': {frm} -> {to} by {actor}" + (f" ({reason})" if reason else ""))


def transition(db, idea_id: str, to: str, actor: str, role: str, reason: str = "") -> dict:
    idea = _get(db, idea_id)
    if to in SPECIAL:
        raise WorkflowError(f"To move to {to}, {SPECIAL[to]}.")
    if to in DECISIONS:
        _require_role(role, {"reviewer", "committee"}, f"decide '{to}'")
        if not reason.strip():
            raise WorkflowError("A decision needs a reason; it is shown to the author.")
    elif to == "Under Review":
        _require_role(role, {"reviewer", "committee"}, "start a review")
    elif to == "Delivered":
        _require_role(role, {"owner", "committee"}, "mark an idea delivered")
    _move(db, idea, to, actor, reason)
    return idea_dict(idea)


def assign_reviewer(db, idea_id: str, reviewer: str, actor: str, role: str) -> dict:
    _require_role(role, {"committee", "reviewer"}, "assign reviewers")
    idea = _get(db, idea_id)
    idea.reviewer = reviewer
    audit(db, idea_id, actor, "reviewer_assigned", reviewer=reviewer)
    if idea.status == "Submitted":
        _move(db, idea, "Under Review", actor, f"assigned to {reviewer}")
    return idea_dict(idea)


def add_comment(db, idea_id: str, author: str, role: str, body: str, parent_comment_id: int | None = None) -> dict:
    _get(db, idea_id)
    if parent_comment_id and not db.get(Comment, parent_comment_id):
        raise WorkflowError("Parent comment not found.")
    c = Comment(idea_id=idea_id, author=author, role=role, body=body, parent_comment_id=parent_comment_id)
    db.add(c)
    db.flush()
    audit(db, idea_id, author, "commented", comment_id=c.id)
    return {"id": c.id, "author": author, "role": role, "body": body, "parent_comment_id": parent_comment_id}


def discussion_summary(db, idea_id: str) -> dict:
    idea = _get(db, idea_id)
    ev = latest_evaluation(db, idea_id)
    overrides = db.query(ScoreOverride).filter_by(evaluation_id=ev.id).all() if ev else []
    thread = db.query(Comment).filter_by(idea_id=idea_id).order_by(Comment.created_at).all()
    out, _ = run_playbook("review-discussion", {
        "idea": _payload(idea), "status": idea.status,
        "evaluation": evaluation_view(ev) if ev else None,
        "overrides": [{"criterion": o.criterion, "old": o.old_score, "new": o.new_score, "reason": o.reason,
                       "reviewer": o.reviewer} for o in overrides],
        "comments": [{"id": c.id, "reply_to": c.parent_comment_id, "author": c.author, "role": c.role,
                      "body": c.body} for c in thread]})
    audit(db, idea_id, "ai", "discussion_summarised", comments=len(thread))
    return {**out.model_dump(), "advisory": True}


# ---------------------------------------------------------------- 4. execution tracking

def start_execution(db, idea_id: str, owner: str, actor: str, role: str) -> dict:
    """Approved -> In Progress: set the owner, run plan-execution, create milestones and planned impact."""
    _require_role(role, {"committee", "reviewer", "owner"}, "start execution")
    idea = _get(db, idea_id)
    if idea.status != "Approved":
        raise WorkflowError(f"Only Approved ideas can start (now {idea.status}).")
    ev = latest_evaluation(db, idea_id)
    plan, _ = run_playbook("plan-execution", {
        "idea": _payload(idea), "owner": owner,
        "evaluation": evaluation_view(ev) if ev else None})
    idea.owner = owner
    for m in plan.milestones:
        db.add(Milestone(idea_id=idea_id, title=m.title, due_in_weeks=m.due_in_weeks, done_when=m.done_when))
    for m in plan.impact_metrics:
        db.add(ImpactMetric(idea_id=idea_id, metric=m.metric, planned=m.planned, baseline=m.baseline,
                            measurement=m.measurement, basis="estimated"))
    db.add(StatusUpdate(idea_id=idea_id, author=owner, body=plan.first_status_update))
    _move(db, idea, "In Progress", actor, f"owner {owner}")
    audit(db, idea_id, "ai", "execution_planned", playbook="plan-execution", milestones=len(plan.milestones))
    return {"idea": idea_dict(idea), "plan": plan.model_dump()}


def complete_milestone(db, milestone_id: int, actor: str) -> dict:
    m = db.get(Milestone, milestone_id)
    if not m:
        raise LookupError("milestone not found")
    m.done = True
    audit(db, m.idea_id, actor, "milestone_done", milestone=m.title)
    notify(db, m.idea_id, f"{m.idea_id}: milestone '{m.title}' done ({actor}).")
    return {"id": m.id, "title": m.title, "done": True}


def post_update(db, idea_id: str, author: str, body: str) -> dict:
    _get(db, idea_id)
    db.add(StatusUpdate(idea_id=idea_id, author=author, body=body))
    audit(db, idea_id, author, "status_update")
    return {"idea_id": idea_id, "author": author, "body": body}


def record_impact(db, impact_id: int, realised: float, basis: str, actor: str) -> dict:
    if basis not in ("estimated", "measured"):
        raise WorkflowError("basis must be 'estimated' or 'measured'")
    m = db.get(ImpactMetric, impact_id)
    if not m:
        raise LookupError("impact metric not found")
    m.realised, m.basis = realised, basis
    audit(db, m.idea_id, actor, "impact_recorded", metric=m.metric, realised=realised, basis=basis)
    return _impact_row(m)


def _impact_row(m: ImpactMetric) -> dict:
    var = None if m.realised is None else round(m.realised - m.planned, 2)
    pct = None if var is None or not m.planned else round(100 * var / m.planned, 1)
    return {"id": m.id, "idea_id": m.idea_id, "metric": m.metric, "planned": m.planned, "realised": m.realised,
            "variance": var, "variance_pct": pct, "basis": m.basis, "baseline": m.baseline,
            "measurement": m.measurement}


# ---------------------------------------------------------------- 5. views and dashboard

STAGE = {"Submitted": 0, "Under Review": 1, "Needs Revision": 1, "Parked": 1, "Merged": 1,
         "Approved": 2, "In Progress": 2, "Delivered": 3}


def dashboard(db) -> dict:
    ideas = db.query(Idea).all()
    subs = [i for i in ideas if not i.is_initiative]
    tracked = [i for i in ideas if i.status != "Merged"]   # initiatives carry their children forward
    by_status = {}
    for i in ideas:
        by_status[i.status] = by_status.get(i.status, 0) + 1
    funnel = {
        "submitted": len(subs),
        "reviewed": sum(STAGE[i.status] >= 1 for i in subs),
        "approved": sum(STAGE[i.status] >= 2 for i in tracked),
        "delivered": sum(STAGE[i.status] >= 3 for i in tracked),
    }
    clusters = [{"initiative": p.id, "title": p.title, "status": p.status, "contributors": p.contributors,
                 "children": [c.id for c in ideas if c.parent_id == p.id]} for p in ideas if p.is_initiative]
    links = [{"a": l.idea_a, "b": l.idea_b, "relation": l.relation, "explanation": l.explanation}
             for l in db.query(IdeaLink).all() if l.relation in LINK_RELATIONS]
    proposals = [{"id": m.id, "children": m.child_ids, "parent_title": m.parent_title}
                 for m in db.query(MergeProposal).filter_by(status="proposed")]
    impact = [_impact_row(m) for m in db.query(ImpactMetric).all()]
    totals = {}
    for r in impact:
        t = totals.setdefault(r["metric"], {"planned": 0, "realised_measured": 0, "realised_estimated": 0})
        t["planned"] += r["planned"] or 0
        if r["realised"] is not None:
            t[f"realised_{r['basis']}"] += r["realised"]
    top = []
    for i in tracked:
        ev = latest_evaluation(db, i.id)
        if ev:
            top.append({"id": i.id, "title": i.title, "status": i.status, "overall": ev.overall})
    top.sort(key=lambda x: x["overall"], reverse=True)
    progress = []
    for i in ideas:
        ms = db.query(Milestone).filter_by(idea_id=i.id).all()
        if ms:
            progress.append({"id": i.id, "owner": i.owner, "done": sum(m.done for m in ms), "total": len(ms)})
    return {"funnel": funnel, "by_status": by_status, "top_ideas": top[:5],
            "clusters": clusters, "overlap_links": links, "open_merge_proposals": proposals,
            "impact": impact, "impact_totals": totals, "execution_progress": progress}


def idea_detail(db, idea_id: str) -> dict:
    idea = _get(db, idea_id)
    evs = db.query(Evaluation).filter_by(idea_id=idea_id).order_by(Evaluation.version).all()
    q = lambda model: db.query(model).filter_by(idea_id=idea_id)  # noqa: E731
    return {
        "idea": {**idea_dict(idea), "submitter": idea.submitter, "contributors": idea.contributors,
                 "owner": idea.owner, "reviewer": idea.reviewer,
                 "children": [c.id for c in db.query(Idea).filter_by(parent_id=idea_id)]},
        "evaluations": [{**evaluation_view(e), "overrides": [
            {"criterion": o.criterion, "old": o.old_score, "new": o.new_score, "reason": o.reason,
             "reviewer": o.reviewer} for o in db.query(ScoreOverride).filter_by(evaluation_id=e.id)]} for e in evs],
        "score_history": [{"version": e.version, "trigger": e.trigger, "overall": e.overall} for e in evs],
        "links": [{"other": l.idea_b if l.idea_a == idea_id else l.idea_a, "relation": l.relation,
                   "explanation": l.explanation, "source": l.source}
                  for l in db.query(IdeaLink).filter((IdeaLink.idea_a == idea_id) | (IdeaLink.idea_b == idea_id))],
        "merge_proposals": [{"id": m.id, "children": m.child_ids, "parent_title": m.parent_title, "why": m.why,
                             "status": m.status} for m in db.query(MergeProposal).all() if idea_id in m.child_ids],
        "comments": [{"id": c.id, "reply_to": c.parent_comment_id, "author": c.author, "role": c.role,
                      "body": c.body, "at": c.created_at} for c in q(Comment).order_by(Comment.created_at)],
        "milestones": [{"id": m.id, "title": m.title, "due_in_weeks": m.due_in_weeks, "done_when": m.done_when,
                        "done": m.done} for m in q(Milestone).order_by(Milestone.due_in_weeks)],
        "status_updates": [{"author": u.author, "body": u.body, "at": u.created_at}
                           for u in q(StatusUpdate).order_by(StatusUpdate.created_at)],
        "impact": [_impact_row(m) for m in q(ImpactMetric)],
        "audit_trail": [{"at": a.created_at, "actor": a.actor, "action": a.action, "detail": a.detail}
                        for a in db.query(AuditEvent).filter_by(idea_id=idea_id).order_by(AuditEvent.id)],
    }
