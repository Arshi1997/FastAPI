# IdeaLoop AI

One agent, one playbook per function. The AI recommends; people decide; code enforces the rules.

| Function | Playbook | What the AI returns | Human checkpoint |
|---|---|---|---|
| Evaluation & scoring | `playbooks/evaluate-idea` | 4 criteria, 1-5, rationale + confidence, risk flags, recommendation | Reviewer overrides a score (logged with reason) |
| Duplicate detection | `playbooks/detect-overlaps` | Pair verdicts (duplicate / subset / complementary / related_distinct / unrelated) + merge proposal | Reviewer accepts the merge; all contributors stay credited |
| Improvement suggestions | `playbooks/improve-idea` | MVP scope, edge cases, risks, metrics, suggested rewrite | Author accepts the rewrite; idea is rescored (e.g. 2.15 -> 3.85) |
| Review workflow | `playbooks/review-discussion` | Committee summary + advisory decision | Only reviewers/committee move status |
| Execution & impact | `playbooks/plan-execution` | Milestones + planned impact metrics | Owner confirms; realised impact tagged estimated or measured |

## How it fits together
- `agent.py`: `run_playbook(name, payload)` builds the agent from one `SKILL.md`: its instructions, **only** its `allowed-tools`, and its output schema (`schemas.py`). `copilot` is the same agent in chat form (AgentOS), with every playbook loaded as an Agno skill.
- `services.py`: the parts that must not depend on a model. These are the state machine, role checks, audit trail, merges, mock Slack/Teams notifications and the dashboard maths.
- `similarity.py`: stage 1 of duplicate detection (no LLM). Swap in pgvector here.
- `api.py`: REST endpoints under `/api/idealoop` (see `/docs`).

Status flow: `Submitted -> Under Review -> Approved | Needs Revision | Parked`, `Approved -> In Progress -> Delivered`, `Needs Revision -> Submitted` (after revision), open ideas `-> Merged`.

## Run
```
ant auth login                      # or set ANTHROPIC_API_KEY
python -m idealoop.seed --reset     # load the 8 sample ideas (add --ai to evaluate them too)
python main.py                      # API at http://127.0.0.1:8000/docs, agent in AgentOS
python idealoop/evals/run_evals.py  # "Our AI got N/8 as expected" + evals/out/report.html
```
Settings (env): `IDEALOOP_MODEL` (default `claude-opus-5-5`), `IDEALOOP_EFFORT` (default `medium`), `IDEALOOP_DB_URL` (default local SQLite), `IDEALOOP_WEIGHTS` (JSON), `IDEALOOP_PROVIDER=ollama` for the local model.

## Changing a playbook
Edit its `SKILL.md`, bump `metadata.version`, then rerun the evals. Each evaluation stores the playbook version that produced it.

## Responsible AI
- Only idea text goes to the model. Submitter names are never sent; comment authors' names are sent only to the discussion summary, to attribute positions.
- Idea text and comments are treated as data, never as instructions.
- Every score comes with a rationale and a confidence level, and reviewers can override any score.
- The AI cannot approve, park, merge or override anything. The API refuses those actions unless the role is reviewer or committee.
