"""IdeaLoop tables. Everything a human or the AI changes leaves an AuditEvent."""
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import DB_URL

engine = create_engine(DB_URL, connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base = declarative_base()


def now():
    return datetime.now(timezone.utc)


class Idea(Base):
    __tablename__ = "il_idea"
    id = Column(String, primary_key=True)
    title = Column(String, nullable=False)
    department = Column(String)
    description = Column(Text, nullable=False)
    expected_impact = Column(Text)
    submitter = Column(String)
    status = Column(String, default="Submitted", index=True)
    is_initiative = Column(Boolean, default=False)          # parent created by a merge
    parent_id = Column(String, ForeignKey("il_idea.id"))     # set on children of a merge
    contributors = Column(JSON, default=list)                # everyone credited (merges keep all)
    owner = Column(String)
    reviewer = Column(String)
    created_at = Column(DateTime(timezone=True), default=now)


class Evaluation(Base):
    __tablename__ = "il_evaluation"
    id = Column(Integer, primary_key=True)
    idea_id = Column(String, ForeignKey("il_idea.id"), index=True)
    version = Column(Integer)
    trigger = Column(String)                 # submitted | refined | manual
    idea_snapshot = Column(JSON)             # the text that was scored
    scores = Column(JSON)                    # AI scores as returned by the playbook
    effective_scores = Column(JSON)          # after human overrides
    overall = Column(Float)                  # weighted, from effective scores
    recommendation = Column(String)
    risk_flags = Column(JSON)
    suggestions = Column(JSON)
    playbook_version = Column(String)
    created_at = Column(DateTime(timezone=True), default=now)


class ScoreOverride(Base):
    __tablename__ = "il_score_override"
    id = Column(Integer, primary_key=True)
    evaluation_id = Column(Integer, ForeignKey("il_evaluation.id"))
    criterion = Column(String)
    old_score = Column(Integer)
    new_score = Column(Integer)
    reason = Column(Text)
    reviewer = Column(String)
    created_at = Column(DateTime(timezone=True), default=now)


class IdeaLink(Base):
    __tablename__ = "il_link"
    id = Column(Integer, primary_key=True)
    idea_a = Column(String, ForeignKey("il_idea.id"), index=True)
    idea_b = Column(String, ForeignKey("il_idea.id"), index=True)
    relation = Column(String)
    explanation = Column(Text)
    source = Column(String, default="ai")    # ai | reviewer


class MergeProposal(Base):
    __tablename__ = "il_merge_proposal"
    id = Column(Integer, primary_key=True)
    child_ids = Column(JSON)
    parent_title = Column(String)
    parent_summary = Column(Text)
    why = Column(Text)
    status = Column(String, default="proposed")   # proposed | accepted | rejected | superseded
    parent_id = Column(String)
    decided_by = Column(String)
    created_at = Column(DateTime(timezone=True), default=now)


class Comment(Base):
    __tablename__ = "il_comment"
    id = Column(Integer, primary_key=True)
    idea_id = Column(String, ForeignKey("il_idea.id"), index=True)
    parent_comment_id = Column(Integer, ForeignKey("il_comment.id"))
    author = Column(String)
    role = Column(String)
    body = Column(Text)
    created_at = Column(DateTime(timezone=True), default=now)


class Milestone(Base):
    __tablename__ = "il_milestone"
    id = Column(Integer, primary_key=True)
    idea_id = Column(String, ForeignKey("il_idea.id"), index=True)
    title = Column(String)
    due_in_weeks = Column(Integer)
    done_when = Column(Text)
    done = Column(Boolean, default=False)


class StatusUpdate(Base):
    __tablename__ = "il_status_update"
    id = Column(Integer, primary_key=True)
    idea_id = Column(String, ForeignKey("il_idea.id"), index=True)
    author = Column(String)
    body = Column(Text)
    created_at = Column(DateTime(timezone=True), default=now)


class ImpactMetric(Base):
    __tablename__ = "il_impact"
    id = Column(Integer, primary_key=True)
    idea_id = Column(String, ForeignKey("il_idea.id"), index=True)
    metric = Column(String)
    planned = Column(Float)
    realised = Column(Float)
    basis = Column(String, default="estimated")   # estimated | measured
    baseline = Column(Text)
    measurement = Column(Text)


class AuditEvent(Base):
    __tablename__ = "il_audit"
    id = Column(Integer, primary_key=True)
    idea_id = Column(String, index=True)
    actor = Column(String)
    action = Column(String)
    detail = Column(JSON)
    created_at = Column(DateTime(timezone=True), default=now)


class Notification(Base):
    __tablename__ = "il_notification"
    id = Column(Integer, primary_key=True)
    channel = Column(String)        # mock: slack | teams
    message = Column(Text)
    idea_id = Column(String)
    created_at = Column(DateTime(timezone=True), default=now)


def init_db():
    Base.metadata.create_all(engine)
