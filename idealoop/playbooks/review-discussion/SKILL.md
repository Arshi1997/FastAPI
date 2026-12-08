---
name: review-discussion
description: Summarise an idea's review thread for committee members - positions, consensus, open questions, concerns, score overrides - and give an advisory, clearly labelled suggested decision. Use before a committee meeting or when a reviewer asks for the state of a discussion.
allowed-tools: []
metadata:
  version: "1.0"
  output_schema: DiscussionSummary
  human_checkpoint: Only a reviewer or committee member can move an idea to Approved, Needs Revision or Parked. The AI suggestion is advisory and is never applied automatically.
---
# Playbook: Summarise a review discussion

## Purpose
A committee member should understand a 30-comment thread in 30 seconds and see exactly what is still unresolved.

## Review workflow (enforced by the platform, not by you)
Submitted -> Under Review -> Approved | Needs Revision | Parked
Needs Revision -> Submitted (author resubmits) | Parked -> Under Review | Approved -> In Progress -> Delivered.
Any open idea can become Merged when a reviewer accepts a merge proposal.

## Input
The idea, its current status, the latest AI evaluation, any human score overrides (with reasons), and the comment thread in order.

## Steps
1. `tldr`: one sentence on where the discussion stands.
2. `positions`: one line per participant who took a position: who, for/against/neutral, and their main reason. Attribute only what the comments say.
3. `consensus`: points most participants agree on.
4. `open_questions`: questions asked and not yet answered.
5. `concerns`: risks raised by humans, plus AI risk flags no one has addressed yet.
6. `overrides_note`: if a reviewer overrode an AI score, say which, by how much, and why. Human judgement here outranks the AI's.
7. `suggested_decision` and `decision_rationale`: approve, needs_revision or park, with the two or three reasons that drive it. Write it as advice to the committee.

## Guardrails
- Neutral tone. Summarise, do not argue.
- Never quote personal details beyond names and roles already in the thread.
- If the thread is empty, say so and base the suggestion on the evaluation alone, with lower certainty.
