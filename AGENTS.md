# AGENTS.md — Project rules for AI coding assistants (Codex, etc.)

Read this file before changing anything in this repository.

## What this project is

**ClinicOps Decision Agent** — a CIS 438 (Agentic AI Applications) capstone.
An agentic decision-support app for a fictional, tech-enabled outpatient clinic
network. It diagnoses week-over-week operational KPI changes, simulates
operational interventions, and drafts an evidence-backed Decision Brief.
A human manager makes the final decision.

All data is **100% synthetic**. No real patients, no PHI, no employer data.

## Runtime environment (must stay compatible)

- Deployment: SimonBB JupyterLab, **Python 3.12**. Do not use syntax or stdlib
  features newer than Python 3.12.
- Pinned versions (match SimonBB): see `requirements.txt`.
  - `pandas` is **3.x**: no chained assignment (`df[a][b] = x`); use `.loc` or `.assign`.
- LLM: course-provided OpenAI-compatible endpoint.
  ```python
  ChatOpenAI(model="simonbb", temperature=0,
             extra_body={"chat_template_kwargs": {"enable_thinking": False}})
  ```
  Credentials come from environment variables / `.env`
  (`OPENAI_API_KEY`, `OPENAI_BASE_URL`). **Never hard-code, print, log, or commit them.**

## Architecture rules (do not change without being asked)

1. **Python computes, the LLM explains.** All KPI values, comparisons and
   simulations are computed in Python (`src/kpis.py`, tools, simulator).
   The LLM must never produce or recalculate a number on its own.
2. **Operations Agent decides its own steps.** In `graph.build_review_graph` the LLM chooses tools
   from a goal; `review.finalize_node` only fills gaps and marks them `auto`. Do not script the
   tool order in the prompt, and keep the gap-filling honest in the trace.
3. **Routing of free-text questions is deterministic.** Intent comes from UI buttons or a rule-based
   router in Python. Smoke tests showed the course model is unreliable at intent
   classification but reliable at tool calling. Do not replace routing with an LLM.
3. **Clinical guardrail.** Any clinical / patient-care question (diagnosis,
   treatment, medication, dosing, symptoms) is refused by a keyword check in
   Python *before* any LLM call.
4. **Every tool returns structured JSON with an `evidence_id`.** Final answers
   cite evidence IDs; a validator checks that numbers in the answer appear in
   tool outputs.
5. **Language discipline.** Findings are labeled `Observed` (data fact) or
   `Likely driver` (supported by co-occurring evidence). Never claim a confirmed
   causal relationship.
6. **Dollar figures are illustrative.** They come from `config.FINANCE` and must always be
   labeled as illustrative assumptions, never as real financial results.
7. **No unnecessary complexity.** No multi-agent / supervisor patterns, no RAG,
   no MCP unless explicitly requested.

## KPI definitions (single source of truth: `src/config.py`)

- **Completed Visits** = count of `completed` appointments in the period.
- **No-Show Rate** = no_show / (completed + no_show). Cancelled excluded.
- **Slot Utilization** = completed / available provider slots.
- **New Patient Lead Time** = mean days from request_date to appointment_date for
  new-patient appointments that occurred (completed or no_show), grouped by the
  week of appointment_date.
- Meaningful change: counts/days |relative change| >= 10%; rates >= 3 percentage points.
- "Last week" = 2026-11-23 to 2026-11-29 (relative to the dataset end, not today).

## Planted scenarios (see `data/answer_key.json`)

- **A** Site 2 Pediatrics, last week — provider absence; visits down, utilization flat.
- **B** Site 1 Primary Care, last week — reminder outage; no-show rate ~2.5x.
- **C** Site 3 Pediatrics, last 3 weeks — new-patient slots cut; lead time ~2x.
- **CONTROL** Site 3 Primary Care, last week — nothing changed; a distractor event exists.

## Folder structure

```
app.py                    Streamlit UI (Dashboard, AI Analyst, What-if, About)
src/config.py             definitions, thresholds, scenarios
src/data_generator.py     synthetic data logic
src/kpis.py               KPI calculations (the only place KPIs are computed)
src/tools.py              analytical tools + EvidenceStore + anomaly scan
src/simulator.py          deterministic what-if simulator
src/decision.py           rule-based diagnosis + intervention playbook
src/router.py             clinical guardrail + rule-based intent routing
src/brief.py              LLM prompts + deterministic answer templates
src/validate.py           evidence validator (numbers and evidence IDs)
src/report.py             Weekly Operations Review (deterministic, Markdown + HTML)
src/review.py             Operations Agent (goal-driven review): tools, rank_actions, finalize
src/pipeline.py           node logic (LangGraph-independent, unit-tested)
src/graph.py              LangGraph wiring + LLM tool-calling loop
scripts/generate_data.py  writes data/*.csv and data/answer_key.json
eval/questions.json       evaluation questions with expected answers
eval/run_eval.py          evaluation harness (--mode rules | llm)
tests/                    pytest suite (no LLM needed)
data/                     generated CSVs + answer key (committed)
```

## Working rules

- Build incrementally. Do not rewrite modules that already pass tests.
- After changing `src/` or `scripts/`, run: `python scripts/generate_data.py`
  then `python -m pytest`. All tests must pass before committing.
- Put new logic in `src/pipeline.py` or other pure-Python modules so it can be
  tested without an LLM; keep `src/graph.py` limited to wiring and the LLM loop.
- The app must keep working without an LLM (rule-based mode). Do not remove the
  fallbacks in `pipeline.ensure_evidence_node` and `pipeline.compose_node`.
- `eval/run_eval.py --mode rules` passing is only a sanity check (the templates
  and the answer key share the same rules). Report `--mode llm` results.
- Changing `RANDOM_SEED` or noise parameters can break the scenario guarantees;
  re-run the tests if you do.
- Never fabricate test results or performance metrics.
- Keep commits small, with clear messages describing what changed.
