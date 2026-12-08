"""Reference IdeaLoop AI pipeline (Claude) used by the eval harness.

The harness only needs two functions, so the real app can swap this module out:
    evaluate(idea) -> dict           rubric scores, recommendation, risk flags, suggestions
    find_overlaps(idea, corpus) -> list[dict]   [{"id", "relation", "explanation"}]

Only the idea's title/department/description/impact text is sent to the model.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import List, Literal

import anthropic
from pydantic import BaseModel

MODEL = "claude-opus-5-5"
client = anthropic.Anthropic()

Confidence = Literal["low", "medium", "high"]
RiskFlag = Literal[
    "privacy_pii", "security", "vague_scope", "unmeasurable_impact",
    "low_strategic_fit", "technical_complexity", "adoption_risk", "cost_overrun",
]
Recommendation = Literal["approve", "needs_revision", "park", "merge"]
Relation = Literal["duplicate", "subset", "complementary", "related_distinct", "unrelated"]


class Criterion(BaseModel):
    score: int  # 1-5
    rationale: str  # one line
    confidence: Confidence


class Scores(BaseModel):
    feasibility: Criterion
    impact: Criterion
    cost_effort: Criterion  # 5 = cheap / low effort, 1 = very expensive
    strategic_alignment: Criterion


class Suggestions(BaseModel):
    mvp_scope: str
    risks: List[str]
    success_metrics: List[str]


class Evaluation(BaseModel):
    scores: Scores
    recommendation: Recommendation
    risk_flags: List[RiskFlag]
    suggestions: Suggestions


class PairJudgement(BaseModel):
    relation: Relation
    explanation: str


EVAL_SYSTEM = """You are the evaluation step of an internal innovation platform for a software services company.
Score the employee idea on four criteria, each an integer 1-5 with a one-line rationale and your confidence:
- feasibility: can a small team build it with known technology?
- impact: size of the business benefit; reward quantified, credible impact, penalise vague claims.
- cost_effort: 5 = cheap and quick, 1 = expensive or long.
- strategic_alignment: fit with engineering productivity, delivery quality, compliance, cost and client outcomes.
Use low confidence when the submission is too vague to judge.

recommendation: approve (ready for the committee), needs_revision (promising but under-specified or risky as written),
park (low business value now), merge (only if the text itself says it overlaps other work; otherwise do not use it).

risk_flags: include every flag that applies, or none.
- privacy_pii: the idea reads, stores or moves personal data in a way that creates privacy risk.
- vague_scope: the problem, users or deliverable are not specified.
- unmeasurable_impact: impact is not something the business could measure.
- low_strategic_fit: does not serve the business priorities above.

suggestions: a concrete MVP scope-down, the main edge cases and risks, and measurable success metrics.
Be fair and concise. Judge only the text given."""

PAIR_SYSTEM = """You compare two employee ideas for an innovation platform and classify their overlap:
- duplicate: same problem and essentially the same solution (different tool or wording does not matter).
- subset: one idea's solution is contained in the other's broader solution.
- complementary: same problem area; the ideas would combine well into one initiative.
- related_distinct: same team or technology but a different problem; keep separate.
- unrelated: no meaningful overlap.
Explain the overlap in one or two sentences, naming what is shared and what differs."""


def _idea_text(idea: dict) -> str:
    return (f"Title: {idea['title']}\nDepartment: {idea['department']}\n"
            f"Description: {idea['description']}\nExpected impact: {idea['expected_impact']}")


def _parse(system: str, user: str, schema):
    resp = client.messages.parse(
        model=MODEL,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_format=schema,
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"model refused: {resp.stop_details}")
    return resp.parsed_output


def evaluate(idea: dict) -> dict:
    return _parse(EVAL_SYSTEM, _idea_text(idea), Evaluation).model_dump()


# Stage 1 stand-in for pgvector: bag-of-words cosine, top-k candidates.
_STOP = set("a an and the to of in for if on by is are so be it its that this with as at or from before".split())


def _vec(idea: dict) -> Counter:
    words = re.findall(r"[a-z]+", f"{idea['title']} {idea['description']} {idea['expected_impact']}".lower())
    return Counter(w for w in words if w not in _STOP and len(w) > 2)


def _cos(a: Counter, b: Counter) -> float:
    dot = sum(a[k] * b[k] for k in a)
    return dot / (math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values())) or 1)


def candidates(idea: dict, corpus: list[dict], k: int = 3) -> list[dict]:
    v = _vec(idea)
    others = [o for o in corpus if o["id"] != idea["id"]]
    return sorted(others, key=lambda o: _cos(v, _vec(o)), reverse=True)[:k]


def judge_pair(a: dict, b: dict) -> dict:
    j = _parse(PAIR_SYSTEM, f"Idea A\n{_idea_text(a)}\n\nIdea B\n{_idea_text(b)}", PairJudgement)
    return j.model_dump()


def find_overlaps(idea: dict, corpus: list[dict], k: int = 3) -> list[dict]:
    return [{"id": c["id"], **judge_pair(idea, c)} for c in candidates(idea, corpus, k)]
