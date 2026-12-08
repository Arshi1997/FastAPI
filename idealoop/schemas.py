"""Structured outputs, one per playbook. A playbook's `metadata.output_schema` names its class here."""
from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel

Confidence = Literal["low", "medium", "high"]
RiskFlag = Literal[
    "privacy_pii", "security", "vague_scope", "unmeasurable_impact",
    "low_strategic_fit", "technical_complexity", "adoption_risk", "cost_overrun",
]
Recommendation = Literal["approve", "needs_revision", "park", "merge"]
Relation = Literal["duplicate", "subset", "complementary", "related_distinct", "unrelated"]
LINK_RELATIONS = {"duplicate", "subset", "complementary"}
CRITERIA = ["feasibility", "impact", "cost_effort", "strategic_alignment"]


# evaluate-idea
class Criterion(BaseModel):
    score: int
    rationale: str
    confidence: Confidence


class Scores(BaseModel):
    feasibility: Criterion
    impact: Criterion
    cost_effort: Criterion
    strategic_alignment: Criterion


class Evaluation(BaseModel):
    scores: Scores
    recommendation: Recommendation
    risk_flags: List[RiskFlag]


# detect-overlaps
class PairJudgement(BaseModel):
    id: str
    relation: Relation
    explanation: str


class MergeProposal(BaseModel):
    parent_title: str
    parent_summary: str
    child_ids: List[str]
    why: str


class OverlapReport(BaseModel):
    pairs: List[PairJudgement]
    merge_proposal: Optional[MergeProposal]


# improve-idea
class Revision(BaseModel):
    title: str
    description: str
    expected_impact: str


class Suggestions(BaseModel):
    mvp_scope: str
    edge_cases: List[str]
    risks: List[str]
    success_metrics: List[str]
    suggested_revision: Revision


# review-discussion
class Position(BaseModel):
    who: str
    stance: Literal["for", "against", "neutral"]
    reason: str


class DiscussionSummary(BaseModel):
    tldr: str
    positions: List[Position]
    consensus: List[str]
    open_questions: List[str]
    concerns: List[str]
    overrides_note: str
    suggested_decision: Literal["approve", "needs_revision", "park"]
    decision_rationale: str


# plan-execution
class MilestonePlan(BaseModel):
    title: str
    due_in_weeks: int
    done_when: str


class ImpactMetricPlan(BaseModel):
    metric: Literal["hours_saved_per_month", "cost_saved_per_month", "incidents_avoided_per_quarter"]
    planned: float
    baseline: str
    measurement: str


class ExecutionPlan(BaseModel):
    milestones: List[MilestonePlan]
    impact_metrics: List[ImpactMetricPlan]
    assumptions: List[str]
    first_status_update: str


SCHEMAS = {c.__name__: c for c in (Evaluation, OverlapReport, Suggestions, DiscussionSummary, ExecutionPlan)}
