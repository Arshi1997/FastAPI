---
name: detect-overlaps
description: Stage 2 of duplicate detection. Given one idea and its most similar candidates from the similarity search, classify each pair as duplicate, subset, complementary, related_distinct or unrelated, explain the overlap, and propose a merged parent initiative when ideas belong together.
allowed-tools: []
metadata:
  version: "1.0"
  output_schema: OverlapReport
  human_checkpoint: A merge only happens when a reviewer accepts the proposal; every child idea's submitter stays credited.
---
# Playbook: Detect overlaps

## Purpose
Stop the committee funding the same thing twice, and turn three half-ideas into one strong initiative without losing anyone's credit.

## Input
- `idea`: the idea being checked.
- `candidates`: up to k ideas returned by stage 1 (text similarity). Similar wording is not proof of overlap; that is why you are here.

## Steps
1. For each candidate, compare the **problem** first, then the **solution**, then the **users**.
2. Classify the pair:
   - `duplicate`: same problem and essentially the same solution. A different tool (Slack vs Teams) or wording does not make it different.
   - `subset`: one idea's solution is contained inside the other's broader solution.
   - `complementary`: same problem area; the ideas would combine well into one initiative.
   - `related_distinct`: same team, data or technology, but a different problem. Keep separate.
   - `unrelated`: no meaningful overlap.
3. Explain each pair in one or two sentences: what is shared, what differs.
4. If at least one pair is `duplicate`, `subset` or `complementary`, write a `merge_proposal`:
   - `parent_title`: a neutral title for the combined initiative.
   - `parent_summary`: two or three sentences covering the union of the good parts.
   - `child_ids`: the idea plus every linked candidate.
   - `why`: one sentence on what the merged version gains (for example "booking UX from 001/002 plus CI enforcement and cost savings from 003").
   Otherwise set `merge_proposal` to null.

## Guardrails
- Sharing a department or the words "QA", "staging" or "database" is not overlap. Two DBA ideas that solve different problems are `related_distinct`.
- Do not rank the people; credit every contributor in the proposal.
- Do not merge anything yourself. A reviewer accepts or rejects the proposal.
