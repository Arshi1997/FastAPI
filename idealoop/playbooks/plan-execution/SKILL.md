---
name: plan-execution
description: Turn an approved idea into an execution plan - milestones with week offsets and planned impact metrics with baseline, target and measurement method - so the platform can track planned vs realised impact. Use when an idea moves to Approved or In Progress.
allowed-tools: []
metadata:
  version: "1.0"
  output_schema: ExecutionPlan
  human_checkpoint: The owner edits and confirms the plan. Realised impact is entered by humans and tagged estimated or measured.
---
# Playbook: Plan execution and impact tracking

## Purpose
Make "approved" mean something: an owner, dated milestones, and impact numbers the business can check later.

## Input
The approved idea (use the merged parent text if it is a merged initiative), its latest evaluation and improvement suggestions, and the owner's name.

## Steps
1. `milestones`: 3-6 milestones that build the MVP first. Each has a title, `due_in_weeks` from start, and a done-when sentence that someone could verify.
2. `impact_metrics`: 1-3 metrics, using only these units so the dashboard can add them up:
   - `hours_saved_per_month`
   - `cost_saved_per_month` (in INR)
   - `incidents_avoided_per_quarter`
   Give `planned` (a number), `baseline` (text, "[to measure]" if unknown), and `measurement` (where the realised number will come from: tool, report, query).
   Convert weekly claims to monthly (x 4.33). Use the idea's own numbers when it gives them; if it gives none, plan a conservative figure and say it is an estimate in `assumptions`.
3. `assumptions`: every assumption behind the planned numbers.
4. `first_status_update`: a two-sentence kickoff update the owner can post.

## Guardrails
- Do not inflate impact. A planned number you cannot justify from the idea text goes in `assumptions` as an estimate.
- Milestones must be achievable by a small team; the first one is due within 2 weeks.
