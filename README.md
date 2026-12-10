# ClinicOps Decision Agent

**An agentic AI decision-support app for outpatient operations. It finds which clinic
KPIs changed, investigates likely drivers with analytical tools, simulates operational
interventions, and drafts an evidence-cited Decision Brief. A human manager makes the
final call.**

> CIS 438 Agentic AI Applications capstone · Simon Business School, University of Rochester

> ⚠️ **Data disclaimer:** all data is 100% synthetic and fictional. No real patient
> records, no PHI, no employer information. This is an operations analytics demo; it
> gives no clinical, diagnostic or treatment advice.

![Dashboard: network KPIs, where things changed, and flagged clinics](docs/images/dashboard.png)

## At a glance

Every week, an outpatient operations manager needs three answers: **what changed, why,
and what to fix first.** A dashboard answers the first. ClinicOps answers all three, with
evidence, and leaves the decision to the manager.

**1. Give the agent a goal, not steps.** The Operations Agent (Qwen3-32B in a LangGraph
loop) chooses its own analysis tools. In the run below it made 14 tool calls, Python had to
fill in 0 steps, and every number in the brief passed the evidence check.

![Operations Agent: goal, tool calls, evidence check](docs/images/operations-agent.png)

**2. Get a ranked action list.** Priority = urgency (0–5) + financial impact (0–5). Site 1
Primary Care ranks first: restoring automated reminders is estimated to bring back about
30 visits a week (illustrative dollars).

![What to fix first: ranked segments and urgency vs revenue at risk](docs/images/what-to-fix-first.png)

**3. Ask why.** The AI Operations Analyst investigates one question with Python tools and
cites evidence. It reports the reminder outage as a *likely driver*, not a proven cause.

![AI Operations Analyst: Site 1 no-show investigation with evidence check](docs/images/analyst-site1.png)

**4. Compare options and decide.** The weekly review lists simulated options side by side;
the manager records the decision.

![Weekly Review: simulated options for Site 1](docs/images/weekly-review-options.png)

**5. Check it.** A known-answer evaluation with the real model: 16/16 questions passed.

![Evaluation results on the About page](docs/images/evaluation.png)

*Screenshots from the live app on SimonBB, December 2026. All data is synthetic.*

---

## Why I built this

Before graduate school I was a Business Analyst intern at a children's hospital. I took
part in more than forty interviews with clinicians and patients' families, mapped the
intake, screening and rehabilitation workflows, identified bottlenecks in intake and
treatment scheduling, and turned them into requirements for a digital patient management
and tracking system. I also worked on a healthcare product innovation project.

In that work, operational problems were found one interview at a time. This prototype
explores how an AI agent could take on part of that analysis on a weekly basis: find
*what changed*, investigate *why*, and rank *what to fix first*, while the manager keeps
the final decision. It combines that operations experience with the analytics and
agentic AI skills from my MS in Business Analytics. It is a prototype on synthetic data,
not a deployed hospital system, and its scenarios are not taken from that hospital.

## 1. Business problem and value

Outpatient operations managers run a weekly review. When visits drop, no-shows rise, or
new patients wait longer, they must answer three questions quickly:

1. **What changed, and where?** Network totals hide clinic-level problems.
2. **Why?** Capacity loss, no-shows and access bottlenecks look similar on a dashboard
   but need different fixes.
3. **What should we do first?** Every option costs provider time or return-visit capacity.

Today this takes manual data pulls and judgment calls. ClinicOps Decision Agent:

- **Shortens the path from KPI change to decision:** anomaly scan → investigation →
  simulated options → recorded decision, in one workflow.
- **Prevents common analytical mistakes:** e.g., it shows that when a provider is absent,
  utilization stays flat. The issue is capacity, not efficiency.
- **Speaks the language of the business:** options are compared on operational effect *and*
  estimated net weekly impact in dollars (illustrative, adjustable assumptions). Example: fully
  backfilling an absent provider recovers 63 visits but costs more than it earns that week.
- **Fits the weekly rhythm:** a one-click Weekly Operations Review for the ops meeting.
- **Keeps humans accountable:** the AI explains trade-offs; the manager decides, and the
  decision is saved into the brief and the weekly review.
- **Is auditable:** every number in a brief is traced to a tool output with an evidence ID.

## 2. Features

| Page | What the user gets |
|---|---|
| **Operations Agent** | Give the agent a goal ("review last week and recommend what to fix first"). It plans its own steps, calls 11 analytics tools, simulates playbook options and ranks actions by urgency + business impact. Live execution trace, priority matrix, interaction log (user↔agent, agent↔tool) and manager approval |
| **Dashboard** | KPI cards, a site × department heatmap of what got worse, severity-coded anomaly cards with **Investigate** / **Recommend actions** buttons, and a trend chart with the normal range shaded |
| **AI Operations Analyst** | Free-text questions or button actions; an agent selects analytical tools and writes a brief with evidence IDs; automatic evidence check; a **live workflow graph** highlighting the steps the agent took; option charts with illustrative dollar impact; manager decision; downloadable brief |
| **What-if Simulator** | Sliders for capacity, new-patient slots, slot conversion, no-show rate, overbooking and staff hours; adjustable financial assumptions; before/after charts |
| **Weekly Review** | One-click network-wide *Weekly Operations Review* (what changed, likely drivers, simulated options, decisions), downloadable as HTML (print to PDF) or Markdown |
| **About & Method** | Business problem, architecture, KPI definitions, latest evaluation results |

## 3. Architecture

### Operations Agent (goal-driven review)

```mermaid
flowchart LR
    G[Manager goal] --> A[Agent: LLM plans next step]
    A -- tool call --> T[11 tools: scan_anomalies, compare_periods, capacity_check,<br/>no_show_breakdown, new_patient_access, event_lookup, get_kpi_summary,<br/>diagnose_segment, lookup_playbook, simulate_intervention, rank_actions]
    T -- result + evidence ID --> A
    A -- DONE --> S{Self-check: gaps?}
    S -- gaps listed, once --> A
    S -- complete --> F[Finalize: auto-complete skipped steps]
    F --> C[Compose brief] --> V{Validate numbers}
    V -- failed LLM draft --> C
```

The LLM decides which tools to call and in what order; Python computes every number.
When the agent says DONE, a self-check lists any flagged clinic it did not diagnose, simulate or
rank and sends the gaps back to the agent once. Anything still missing is completed by `finalize`,
marked *auto-completed* in the trace,
so the review is always whole and the trace shows honestly what the AI did.

### Question answering and decide routes

```mermaid
flowchart TD
    Q[Question or UI action] --> R{route<br/>rules + clinical guardrail}
    R -->|out_of_scope| X[refuse]
    R -->|clarify| CL[ask for a valid site]
    R -->|lookup| L[KPI tools]
    R -->|triage| T[anomaly scan]
    R -->|investigate| A[agent: LLM selects tools]
    A <--> TL[tools: compare_periods, capacity_check,<br/>no_show_breakdown, new_patient_access,<br/>event_lookup, get_kpi_summary]
    A --> E[ensure_evidence<br/>fallback evidence pack if needed]
    R -->|decide| P[diagnose → playbook → simulate options<br/>all Python]
    E --> C[compose: LLM writes brief<br/>template fallback]
    P --> C
    L --> V
    T --> V
    C --> V{validate<br/>numbers + evidence IDs}
    V -->|LLM draft failed, 1 retry| C
    V -->|done| OUT[Decision Brief]
```

**Where the LLM is used:** choosing which tools to call (and with which arguments), and
writing the brief. **Everything else is Python:** routing, KPI math, anomaly detection,
diagnosis, simulation and validation.

### Key design decisions

- **Python computes, the LLM explains.** The model never produces numbers; the validator
  checks that each number in the answer appears in a tool output and requests one rewrite
  if not.
- **Tested before trusted.** Smoke tests on the course-provided model showed reliable tool
  calling but unreliable intent classification (1 of 4 sample questions routed correctly),
  so routing uses UI actions and transparent rules.
- **Clinical guardrail first.** Clinical or patient-care questions are refused before any
  LLM call.
- **Graceful degradation.** Without a model (or on errors), the same graph completes with a
  deterministic evidence pack and template answers. A sidebar toggle switches modes live.
- **No unnecessary agents.** One tool-calling agent plus deterministic plan-and-execute.
  No multi-agent supervisor, RAG or MCP, because the problem does not need them.

## 4. Data and KPI definitions

Synthetic network: 3 sites × 2 departments (Pediatrics, Primary Care) × 3 providers,
13 weeks (Aug 31 – Nov 29, 2026), about 17,000 appointments. Generated by
`scripts/generate_data.py` with controlled noise so only planted scenarios trigger alerts.

| KPI | Definition |
|---|---|
| Completed Visits | Appointments with status `completed` in the period |
| No-Show Rate | no_show ÷ (completed + no_show); advance cancellations excluded |
| Slot Utilization | completed ÷ available provider slots |
| New Patient Lead Time | Mean days from request to appointment for new-patient visits that occurred, by appointment week |

Meaningful change: counts/days ≥ 10% relative; rates ≥ 3 percentage points.
"Last week" = Nov 23–29, 2026 (relative to the dataset, not today's date).

### Planted scenarios (answer key: `data/answer_key.json`)

| ID | Segment | What happened | Trap for the analysis |
|---|---|---|---|
| A | Site 2 Pediatrics | Provider absent all week | Utilization does **not** fall |
| B | Site 1 Primary Care | Reminder outage; no-shows ~2.5× | Association, not proven cause |
| C | Site 3 Pediatrics | New-patient slots cut over 3 weeks | Visit volume is stable |
| Control | Site 3 Primary Care | Nothing changed | A distractor event exists |

## 5. Project structure

```
app.py                    Streamlit UI
src/config.py             definitions, thresholds, scenarios
src/data_generator.py     synthetic data logic
src/kpis.py               KPI calculations (only place KPIs are computed)
src/tools.py              analytical tools, evidence store, anomaly scan
src/simulator.py          deterministic what-if simulator
src/decision.py           rule-based diagnosis + intervention playbook
src/router.py             clinical guardrail + rule-based routing
src/brief.py              LLM prompts + deterministic templates
src/validate.py           evidence validator
src/report.py             Weekly Operations Review (Markdown + printable HTML)
src/review.py             Operations Agent: extra tools, ranking, finalize/compose nodes
src/pipeline.py           node logic (LangGraph-independent)
src/graph.py              LangGraph wiring + LLM tool-calling loop
scripts/generate_data.py  regenerates data/ and the answer key
eval/                     evaluation questions and harness
tests/                    pytest suites
docs/DEMO_SCRIPT.md       classroom demo scenarios with expected outputs
docs/DEPLOY_SIMONBB.md    deployment guide for the course server
scripts/check_env.py      preflight check (packages, data, model name, tool calling)
scripts/run_app.sh        start/stop/status of the app as a background process
src/model_info.py         reads the real model name from the endpoint
AGENTS.md                 rules for AI coding assistants working on this repo
```

## 6. Installation

Requires Python 3.12+ (deployment target: SimonBB, Python 3.12).

```bash
git clone https://github.com/<your-username>/clinicops-decision-agent.git
cd clinicops-decision-agent
python -m pip install -r requirements.txt
```

The data files are committed. To regenerate them: `python scripts/generate_data.py`.

## 7. Running the app

```bash
streamlit run app.py
```

- **With model credentials** (`OPENAI_API_KEY` and `OPENAI_BASE_URL` in the environment or
  `~/.env`), the agent uses the course-provided `simonbb` model.
- **Without credentials**, the app runs in rule-based mode with the same tools and data.
- Set `CLINICOPS_DISABLE_LLM=1` to force rule-based mode.

## 8. Testing

```bash
python -m pytest
```

| Suite | Covers | Needs |
|---|---|---|
| `tests/test_scenarios.py` | data integrity, KPI math, every planted scenario detectable, no unplanned anomalies | pandas |
| `tests/test_agent_logic.py` | router + guardrail, tools, diagnosis, simulator, validator, deterministic end-to-end flow | pandas |
| `tests/test_review.py` | Operations Agent tools, ranking, gap-filling, rule-based review | pandas |
| `tests/test_integration_review.py` | Operations Agent graph with a scripted **fake** LLM: tool loop, auto-completion, fallback, streaming | langgraph |
| `tests/test_report_finance.py` | dollar math, decide briefs with validated dollars, weekly review content | pandas |
| `tests/test_integration_graph.py` | LangGraph wiring with a **fake** LLM: tool loop, validation retry, fallbacks, every intent | langgraph, langchain-core |
| `tests/test_app.py` | headless Streamlit UI (AppTest): pages render, buttons, guardrail | streamlit |
| `tests/test_p1_fixes.py` | out-of-range dates get a clear message; failed LLM briefs fall back to the template | pandas |

Suites whose libraries are missing are skipped automatically.

## 9. Evaluation

`eval/questions.json` holds 16 questions: all scenarios with paraphrases, triage, lookup,
three guardrail cases and an unknown site. Each answer is scored on route, segment,
expected findings, forbidden claims (e.g., "utilization declined" for scenario A), and the
evidence check.

```bash
python eval/run_eval.py --mode llm     # real agent with the course model (on SimonBB)
python eval/run_eval.py --mode rules   # software self-check without an LLM
```

Results are written to `eval/results/` and shown on the About page.
`--mode rules` is only a self-check (templates and answer key share rules); report
`--mode llm` results.

**Latest LLM-mode run** (Qwen3-32B on SimonBB, 2026-12-05):

| Metric | Result |
|---|---|
| Questions passed (route, segment, expected findings, no forbidden claims, evidence check) | 16/16 |
| Investigations completed through LLM tool calling (no fallback) | 7/7 |
| Generated briefs passing the automated evidence check | 12/12 |
| Forbidden claims (e.g., "utilization declined" in scenario A, causal claims) | 0 |
| Operations Agent review: ranking correct | yes |
| Operations Agent review: tool calls by the agent / steps auto-completed by Python | 14 / 0 (after 1 self-check) |
| Average time per question | 14.3 s |

One run on 16 questions with synthetic data; results describe agreement with a known answer key,
not real-world impact. Routing is rule-based, so route accuracy reflects the rules, not the model.

## 10. Deployment on SimonBB

Step-by-step guide: [`docs/DEPLOY_SIMONBB.md`](docs/DEPLOY_SIMONBB.md). In short:

```bash
python scripts/check_env.py            # preflight: Python, packages, data, model, tool calling
python -m pytest
bash scripts/run_app.sh start <PORT>   # background process with logs in logs/streamlit.log
```

Model credentials are provided by the SimonBB environment and are never stored in this
repository.

## 11. Demo

See [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) for five classroom scenarios with the
exact expected numbers.

## 12. Limitations and next steps

- Synthetic data; a real deployment needs real scheduling data, data-quality checks and
  agreed KPI definitions.
- The simulator is a transparent planning estimate based on last week, not a forecast.
- Dollar figures use illustrative assumptions (revenue per visit, session and staff cost), not real
  financial data.
- Anomaly thresholds are fixed per KPI; a production version would use segment-specific
  control limits and seasonality.
- No action tracking after a decision (owner, due date, did it work?), and no equity review of
  interventions such as overbooking, which can burden patients with transportation barriers.
- The validator checks number traceability, not whether a number is used in the right
  context. It allows small rounding differences, so a number very close to a tool output
  (for example 99.9% vs 100%) also passes.
- The Operations Agent compares only the options it chose to simulate in that run, so the
  "best net impact" option can differ between runs.
- Priority weights urgency and financial impact equally; an access problem with no revenue
  loss (Site 3 Pediatrics) gets an impact score of 0.
- The rule-based router covers common phrasings; unusual wording may need the UI buttons.
- Next steps: connect a real scheduling source, model demand and backlog explicitly, and
  expose the tools through MCP for other agents.

## How this was built

I defined the business problem, KPIs, planted scenarios, agent workflow and evaluation,
and deployed and tested the app on SimonBB. Much of the code was written with AI coding
assistants and then reviewed and tested.

## Changelog

- **v3.5 (Dec 2026):** questions about periods outside the data (for example "January 2027"
  or "next week") now get a clear message instead of last week's numbers; an LLM brief that
  still fails the evidence check after one rewrite is replaced with the template built from
  tool outputs; tool-count label corrected (11 tools in the Operations Agent); README screenshots.

## Tech stack

Python · pandas · LangGraph · LangChain · Streamlit · pytest

## License

MIT. See [LICENSE](LICENSE).
