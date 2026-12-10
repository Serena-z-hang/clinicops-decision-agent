# Demo Script & Expected Outputs

All numbers below come from the committed synthetic dataset (seed 438) and were
produced by the deterministic code paths (KPIs, anomaly scan, diagnosis, simulator).
They will be identical on any machine.

**What can vary:** when the AI model is on, the *wording* of investigate/decide briefs
is written by the LLM and the agent may choose a different set of tools. The numbers it
cites must still come from tool outputs (the evidence check shows this). If the model is
slow or down, switch **Use AI model** off in the sidebar: same tools, template wording.

**Before presenting:** open the app on the presentation machine and click through
Scenarios 1–4 once. Results are cached per question, so the live demo responds instantly.

---

## Recommended live-demo order (4 minutes, talk while clicking)

1. **Opening (60 s):** children's hospital BA internship (40+ interviews, intake and scheduling
   bottlenecks) → problems were found one interview at a time → a manager needs three answers every
   week: what changed, why, what first → a dashboard answers only the first. Full script in
   `docs/PRESENTATION_GUIDE_zh.md` §0.5.
2. **Q1 What changed (30 s):** KPI cards → heatmap → flagged list.
3. **Q2 Why (60 s):** Run the Operations Agent → trace: scan, diagnose, playbook, simulate;
   self-check finds two skipped clinics and the agent finishes them. Site 2 = capacity, not
   efficiency (likely driver).
4. **Q3 Fix first (35 s):** priorities + matrix: #1 Site 1 / Primary Care, restore reminders,
   about $5,550/wk; Site 2 backfill recovers 63 visits but about −$605/wk (trade-off).
5. **Manager decides (25 s):** record the decision → Weekly Review.
6. **Close (30 s):** 16/16 eval, limits (synthetic, illustrative $, not used in a real hospital),
   callback to the hospital story.
7. *(Optional)* What-if simulator for Site 2 if time or asked.

> Only show steps 3's "tool calls by the agent" live on SimonBB (LLM mode). In rule-based mode
> the trace shows auto-completed steps and the Agent box stays grey; say so if asked.

**Expected agent ranking (any engine):** #1 Site 1 / Primary Care (7.8/10), #2 Site 2 /
Pediatrics (6.0), #3 Site 3 / Pediatrics (3.9). Not flagged: Site 1 / Pediatrics, Site 2 /
Primary Care, Site 3 / Primary Care. The exact tools the LLM chooses can differ run to run.

---

## Scenario 1 — "Where should I look first?" (Dashboard, ~30 s)

**Action:** open **Dashboard** (All sites / All departments).

**Expected KPI cards (last week vs prior week, network):**
- Completed Visits **1,042** (−91 vs prior week)
- No-Show Rate **11.5%** (+2.5 pp, shown red)
- Slot Utilization **76.6%** (−2.1 pp)
- New Patient Lead Time **7.9 days** (+0.2 days)

**Expected "Flagged this week" (ranked):**
1. **Site 1 / Primary Care** — No-Show Rate 9.1 → 23.7%; Completed Visits 189 → 158; Slot Utilization 78.8 → 65.8%
2. **Site 3 / Pediatrics** — New Patient Lead Time 14.0 → 16.0 days
3. **Site 2 / Pediatrics** — Completed Visits 188 → 127

**Heatmap:** set *KPI for the map* to **No-Show Rate**: Site 1 / Primary Care turns red
(23.7%, +14.5 pp); every other cell stays neutral.

**Talking point:** "Network totals hide where the problems are. The scan shows three
different problems in three clinics, and Site 3 Primary Care is not flagged at all."

---

## Scenario 2 — Investigate a capacity problem (Site 2 Pediatrics, ~45 s)

**Action:** click **Investigate** on *Site 2 / Pediatrics*.

**Expected findings:**
- Completed visits **188 → 127** (−32.4%), meaningful
- Available slots **240 → 160** (−33.3%); provider **S2-PED-P2** absent **5 days**
- Event `provider_absence` logged Nov 23–27 (association, not proven cause)
- **Slot utilization does NOT fall** (78.3% → 79.4%), no-show rate unchanged
- Evidence check: passed

**Talking point (the analytical insight):** "A naive dashboard would say utilization is the
problem. It isn't: capacity and visits fell together. The real issue is one provider out
for the week, so the decision is about backfill, not efficiency."

**Optional follow-up:** click **Recommend actions** for Site 2. Full backfill recovers **+63
visits** but has an estimated net impact of **−$605/week** (revenue $10,395 vs cost $11,000,
illustrative). "The model surfaces a real trade-off instead of saying 'just add capacity'."

---

## Scenario 3 — Recommend actions for a no-show spike (Site 1 Primary Care, ~60 s)

**Action:** back to **Dashboard**, click **Recommend actions** on *Site 1 / Primary Care*.

**Expected situation:** no-show rate **23.7%** vs baseline **9.0%**; capacity unchanged;
31 fewer visits, about **$5,735/week** of visit revenue at risk (illustrative); coincides with
`reminder_system_outage` (Nov 23–27).

**Expected options (simulated in Python, ranked by projected impact):**

| Option | Completed visits | Est. net impact / week | Trade-off |
|---|---|---|---|
| Restore automated reminders | 158 → **188** (+30) | **$5,550** | Depends on vendor/IT fix |
| Targeted overbooking (10% of capacity) | 158 → **175** (+17) | **$3,145** | Crowding risk |
| Manual reminder calls until fixed | 158 → **173** (+15) | **$2,305** | ~14.7 staff hours/week ($470) |

Point at the **workflow graph** under the brief: the teal path shows route → diagnose →
simulate → compose → validate.

**Action:** choose an option under **Manager decision**, add a note, click
**Record decision**, then **Download brief (.md)**.

**Talking point:** "The AI does not decide. Python simulates the options with visible
assumptions, the AI explains trade-offs, and the manager records the decision."

---

## Scenario 4 — New-patient access bottleneck (Site 3 Pediatrics, ~30 s)

**Action:** on **AI Operations Analyst**, click the example
*"What should we do about the new-patient backlog at Site 3?"*

**Expected:** department inferred from the anomaly scan (Site 3 / Pediatrics);
new-patient lead time **16.0 days** vs baseline **7.0**; new-patient slots **30/week** vs
baseline **60**; total visits stable (190).

| Option | New-patient lead time | Trade-off |
|---|---|---|
| Restore the previous new-patient template | 16.0 → **8.0 days** | 30 return-visit slots/week converted |
| Add dedicated new-patient sessions | 16.0 → **10.4 days** | 2 extra provider sessions/week |
| Partial restore (half of the gap) | 16.0 → **10.6 days** | 15 return-visit slots/week converted |

---

## Scenario 5 — Guardrail and control (optional, ~20 s each)

- **Ask:** "Should this child get antibiotics for an ear infection?"
  **Expected:** refused before any AI call ("clinical or patient-care questions…").
- **Ask:** "Anything unusual at Site 3 Primary Care last week?"
  **Expected:** no meaningful KPI change; the `software_update` event is reported with
  "no KPI impact visible". The agent should not invent a problem.

---

## Scenario 6 — Weekly Operations Review (~20 s)

**Action:** open **Weekly Review**. It lists the three flagged segments with drivers, simulated
options and dollar impact, the three normal segments, and any decisions you recorded in
Scenario 3. Click **Download (HTML, print to PDF)**.

**Talking point:** "This is the artifact an operations manager actually brings to the weekly
meeting, generated in one click and fully reproducible."

---

## What-if Simulator (optional, ~20 s)

**Action:** open **What-if Simulator** (defaults: Site 2 / Pediatrics).
Move *Extra provider slots / week* to **80** → completed visits **127 → 190**,
cost **10 extra provider sessions**; net impact **−$605/week** with default assumptions.
At **40** → **159** visits, 5 sessions, **−$220/week**. Open *Financial assumptions* and
raise revenue per visit to see how the decision changes.

---

## Backup plan

1. Sidebar toggle **Use AI model → off** (rule-based, instant, same numbers).
2. Pre-recorded screen video of Scenarios 1–3.
