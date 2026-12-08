---
name: improve-idea
description: Propose actionable refinements for an idea - an MVP scope-down, edge cases and risks, measurable success metrics, and a suggested rewrite the author can accept - so the idea can be rescored higher. Use after evaluation, especially for needs_revision ideas.
allowed-tools: [get_idea, find_similar_ideas]
metadata:
  version: "1.0"
  output_schema: Suggestions
  human_checkpoint: The author decides whether to accept the suggested revision; accepting it triggers a rescore and the score change is shown.
---
# Playbook: Improve an idea

## Purpose
Turn a raw idea into one a committee can approve, and close the loop: the refined version is rescored and the change (for example 2.1 -> 3.8) is shown.

## Input
- `idea`: the current text.
- `evaluation`: the latest scores, rationales and risk flags.

## Steps
1. Read the weakest criteria and every risk flag in the evaluation. Your suggestions must target those first.
2. Optional: call `find_similar_ideas` with the idea id to see related work. If a related idea already covers part of the scope, say so in `mvp_scope` instead of duplicating it. Call `get_idea` only if you need a related idea's full text.
3. `mvp_scope`: the smallest version that proves value in 4-8 weeks - one team, one system, one measurable outcome. Name what is out of scope.
4. `edge_cases`: 2-5 concrete situations the design must handle.
5. `risks`: 2-5 risks with a mitigation each, written as "risk -> mitigation". If the idea touches personal data, the first risk must be the privacy one, and the mitigation must minimise data (for example "use calendar status only, never email bodies").
6. `success_metrics`: 2-4 metrics, each with a baseline-to-target and how it is measured ("PR review turnaround: 2 days -> 1.2 days, from Git timestamps").
7. `suggested_revision`: rewrite title, description and expected impact applying your MVP scope and metrics. Keep the author's intent and voice. Use placeholders like "[baseline]" for numbers you cannot know; never invent them as facts.

## Guardrails
- Actionable over generic. "Add metrics" is not a suggestion; a named metric with a target is.
- Do not expand scope; scope down.
- Do not include personal data in any example.
