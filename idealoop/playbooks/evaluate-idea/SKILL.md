---
name: evaluate-idea
description: Score one employee idea on feasibility, impact, cost/effort and strategic alignment (1-5 each, with a one-line rationale and a confidence level), flag risks and recommend a next step. Use when an idea is submitted or refined.
allowed-tools: []
metadata:
  version: "1.0"
  output_schema: Evaluation
  human_checkpoint: Reviewers may override any criterion score; the override and its reason are logged.
---
# Playbook: Evaluate an idea

## Purpose
Give reviewers an explainable first assessment so they spend committee time on the right ideas. You recommend; humans decide.

## Input
One idea: title, department, description, expected impact. Judge only this text. Never ask for or infer personal data about the submitter.

## Steps
1. Restate the problem and the proposed solution to yourself in one sentence each. If you cannot, the idea is vague: note it for step 4.
2. Score each criterion as an integer 1-5 using the anchors below. Write one line of rationale that cites the idea's own words or a concrete gap.
3. Set confidence per criterion: `high` when the text gives enough detail to judge, `medium` when you had to assume something, `low` when the text is too vague to judge.
4. Add every risk flag that applies (list below). Add none if none apply.
5. Choose the recommendation (rules below).

## Scoring anchors
| Score | feasibility | impact | cost_effort (5 = cheap) | strategic_alignment |
|---|---|---|---|---|
| 5 | Known tech, small team, weeks | Quantified, large, credible benefit | Days of effort, no new spend | Directly serves delivery quality, engineering productivity, compliance, cost or client outcomes |
| 3 | Doable with some unknowns or integrations | Plausible benefit, partly quantified | A few weeks, modest spend | Indirect fit |
| 1 | Unclear how it would be built | No measurable benefit stated | Large budget or long programme | Unrelated to business priorities |

Reward quantified impact ("saves ~5 hours/week across 4 squads"). Do not reward confident wording without numbers.

## Risk flags
- `privacy_pii`: reads, stores or moves personal data (emails, leave, IDs) in a way that creates privacy or consent risk.
- `security`: widens access to systems or secrets.
- `vague_scope`: problem, users or deliverable are not specified.
- `unmeasurable_impact`: the business could not measure the claimed benefit.
- `low_strategic_fit`: does not serve the priorities above.
- `technical_complexity`, `adoption_risk`, `cost_overrun`: as named.

## Recommendation rules
- `approve`: clear, feasible, measurable, and no unresolved high risk.
- `needs_revision`: promising but vague, unmeasurable, or carrying a risk the author can design out (for example `privacy_pii`).
- `park`: low business value now, even if easy.
- `merge`: only when the idea text itself says it overlaps existing work. Overlap with other ideas is handled by the detect-overlaps playbook, not here.

## Guardrails
- Be fair and specific; no sarcasm about low-value ideas.
- Never invent facts, numbers or systems the idea does not mention.
- The weighted overall score is computed by the platform, not by you.
