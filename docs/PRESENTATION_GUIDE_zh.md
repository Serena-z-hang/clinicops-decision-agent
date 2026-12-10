# ClinicOps Decision Agent：逐页功能讲解 + 展示指南

> 用法：先通读一遍"逐页讲解"，弄懂每个功能在做什么；再用最后的"4 分钟展示"和"提示卡"练习。
> 每个功能都有三部分：**作用**（中文解释）、**English line**（展示时可以说的一句英文）、**可能被问到**。
> 线上网址：`https://simonbb.com/app/clinicops/`

---

## 0. 开场（Motivation & Value，0:00–1:00）

### 0.1 一句话讲清楚这个产品
**中文：** 门诊运营经理每周都要回答三个问题：**哪里变了、为什么变、先解决哪个**。Dashboard 只能回答第一个。ClinicOps 让 AI Agent 用 Python 工具调查数据、检查自己有没有遗漏、按紧迫度和影响给行动排序，最后由经理拍板。

**English:** "Every week a clinic manager needs to know what changed, why, and what to fix first. A dashboard only answers the first question. ClinicOps uses an AI agent that investigates with tools, checks its own work, and ranks actions, and the manager makes the final decision."

### 0.2 故事框架：真实经历 → 发现的差距 → 我做了什么 → 谁受益 → 边界
1. **真实经历（我做过的）**：本科时在济南天使儿童医院做 BA 实习。参与 40 多次医护人员和患儿家庭的访谈，梳理从接诊、筛查到康复治疗的流程，找出接诊和治疗排班环节的瓶颈，把这些痛点转化成数字化患者管理和追踪系统的需求，并在管理者和技术团队之间做沟通。
2. **差距（我的反思）**：当时找问题主要靠访谈和流程分析，一次访谈一次访谈地做。但运营管理者需要的是**每周**都能回答这三个问题。
3. **我做了什么（现在的项目）**：ClinicOps 把"找问题 → 查原因 → 评估影响 → 排优先级"的一部分分析工作交给 AI Agent。
4. **谁受益**：门诊运营经理（每周运营会要拿出行动方案的人）。
5. **边界**：Agent 给出的是"可能原因"和有证据的建议，不是确定结论；最终决定由经理做；全部是合成数据，没有在真实医院部署过。

**区分真实与假设（一定守住）：**
- 真实的：实习经历本身（访谈、流程梳理、识别接诊和排班瓶颈、写系统需求、沟通）。
- 假设的：ClinicOps 里的 3 个诊所、所有数字、经理每周复盘的场景、playbook 里的干预方案，都是为这个原型设计的，**不是那家医院的数据或流程**。
- 不要说：医院用过这个系统、医院的问题和 app 里的场景一模一样、能节省多少时间。

### 0.3 实习经历和功能的对应关系（被问"how does your background connect"时用）
- 访谈里识别出**接诊和排班**的瓶颈 → app 里的产能问题（Site 2 医生缺席）和新病人可及性问题（Site 3 排班模板变化 → 新病人等待变长）
- 一次次访谈"找原因" → Agent 的 diagnose 工具 + 自我检查（不漏掉任何一个异常诊所）
- 把痛点转化成结构化需求 → 先定义 4 个 KPI 和"明显变差"的规则，再让工具去计算
- 在管理者和技术团队之间沟通 → 简报用平实语言写，每个数字带证据编号，经理不用看代码就能核对
- 注意：Site 1 的提醒系统故障导致爽约率上升，**不是**来自实习经历，是为了覆盖常见运营问题加入的假设场景。

### 0.4 为什么需要 Agent，而不是 Dashboard 或 Chatbot
- **Dashboard**：只回答"哪里变了"，而且容易误读。比如 Site 2 就诊量掉了 32%，利用率却没降，只看图会以为是效率问题，其实是产能问题。
- **普通 Chatbot**：拿不到数据，只能凭通用知识给建议，数字没法核对。
- **Agent**：每个问题的调查步骤不一样（哪个诊所、查哪个指标、试哪些方案），需要根据上一步的结果决定下一步。Agent 自己规划步骤、调用工具、读结果、发现遗漏后补完。数字全部来自 Python 工具。
- **为什么人做最终决定**：方案涉及医生排班、员工和病人，Agent 看不到所有情况（比如员工意愿、病人反馈），给出的是可能原因而不是确定原因，金额也是示意的。决定和责任应该在经理手里。

### 0.5 英文开场稿（约 125 词，55–60 秒）
> Before my master's, I was a business analyst intern at a children's hospital in China. I joined more than forty interviews with doctors, nurses, and families, and mapped how patients move from intake to treatment. We found bottlenecks in intake and treatment scheduling, and I turned them into requirements for a patient tracking system.
>
> But we found those problems one interview at a time. A clinic manager needs answers every week: What changed? Why did it change? What should we fix first?
>
> A dashboard answers only the first question. So I built ClinicOps: an AI agent that investigates the data with tools, checks its own work, and ranks actions by urgency and impact. The manager still makes the final decision.
>
> All data here is synthetic. Let me show you.

### 0.6 中英对照背诵版
1. Before my master's, I was a business analyst intern at a children's hospital in China.
   读研之前，我在国内一家儿童医院做业务分析实习生。
2. I joined more than forty interviews with doctors, nurses, and families.
   我参与了 40 多次和医护人员、患儿家庭的访谈。
3. I mapped how patients move from intake to treatment.
   我梳理了病人从接诊到治疗的整个流程。
4. We found bottlenecks in intake and treatment scheduling.
   我们在接诊和治疗排班环节发现了瓶颈。
5. I turned them into requirements for a patient tracking system.
   我把这些问题转化成患者追踪系统的需求。
6. But we found those problems one interview at a time.
   但那时候，问题是靠一次一次访谈找出来的。
7. A clinic manager needs answers every week: What changed? Why did it change? What should we fix first?
   而门诊经理每周都需要答案：哪里变了？为什么变？先解决哪个？
8. A dashboard answers only the first question.
   Dashboard 只能回答第一个问题。
9. So I built ClinicOps: an AI agent that investigates the data with tools, checks its own work, and ranks actions by urgency and impact.
   所以我做了 ClinicOps：一个用工具调查数据、检查自己的工作、按紧迫度和影响排序行动的 AI Agent。
10. The manager still makes the final decision.
    最终决定仍然由经理来做。
11. All data here is synthetic. Let me show you.
    这里全部是合成数据。我来演示一下。

### 0.7 脱稿关键词（只记这几行）
- **Then**：children's hospital · BA intern · 40+ interviews · intake → treatment · bottlenecks · requirements
- **Gap**：one interview at a time ↔ every week
- **3 questions**：What changed? · Why? · Fix first?
- **Dashboard** → only Q1
- **ClinicOps**：investigates with tools · checks own work · ranks by urgency + impact
- **Human**：manager decides
- **Synthetic** → let me show you

### 0.8 开场承诺 vs 实际功能（已核对代码）
- "investigates the data with tools" → ✅ Operations Agent 有 11 个工具，由 Qwen3-32B 自己选择调用（12/5 运行：14 次，Python 补全 0 步）。如果模型失败，会由 Python 补全并标注 auto-completed，被问到要如实说。
- "checks its own work" → ✅ 两层：自我检查（有没有漏掉异常诊所）+ 证据校验（简报里的数字是否都来自工具输出）。**注意：它检查的是覆盖面和数字来源，不能保证结论一定正确**，不要说成"保证准确"。
- "ranks actions by urgency and impact" → ✅ 优先级 = 紧迫度（0–5）+ 影响（0–5），影响用的是示意金额。
- "Why did it change?" → ✅ 但 app 只说 "likely driver"（可能原因），演示时也要这样说，不说 "the cause"。
- "The manager makes the final decision" → ✅ Manager decision 只记录决定、写进周报，Agent 不会自动执行任何操作。
- "All data here is synthetic" → ✅ 3 个诊所 × 2 个科室 × 13 周，无患者信息。

**数据说明（被问到时补充）：** 3 个诊所 × 2 个科室（儿科、全科）× 13 周，没有任何真实患者信息，也不提供任何临床建议。
> "Three clinics, two departments, thirteen weeks. No patient data, and no clinical advice."

---

## 1. 左侧边栏（Sidebar）

| 元素 | 作用 |
|---|---|
| 6 个页面选项 | 切换页面 |
| **Last week: Nov 23 – Nov 29, 2026** | "上周"是哪一周。数据是固定的，所以"上周"始终指这一周，不随今天的日期变化 |
| **Engine: LLM available (simonbb)** | AI 模型已连接。显示 "rule-based mode" 就表示没连上模型，系统改用规则模式 |
| **Model: Qwen/Qwen3-32B** | 实际使用的底层模型（课程在 SimonBB 上提供的开源模型） |
| **Use AI model 开关** | 关掉后改用规则模式：工具和数据完全一样，只是不调用 AI。**演示时模型如果太慢，这是备用方案** |
| **AI questions used: x / 20** | 每个浏览器会话最多提问 20 次，防止把学校共用的模型刷爆 |

**可能被问到："What model are you using?"**
> "Qwen3-32B, an open-weight model hosted by the course on SimonBB through an OpenAI-compatible API. I call it through LangChain and LangGraph, and I confirmed the exact model by querying the endpoint."

---

## 2. Dashboard（仪表盘）：哪里出了问题？

### 2.1 顶部横幅 + "Run the Operations Agent" 按钮
- **作用：** 产品名称和定位；绿色按钮直接启动 Operations Agent（第 3 节），是整个演示的主线入口。

### 2.2 四个 KPI 卡片（KPI = Key Performance Indicator，关键运营指标）

| KPI | 中文 | 怎么算 | 截图里的数字（全网络） |
|---|---|---|---|
| Completed Visits | 完成就诊量 | 实际看完的病人数 | 1,133 → **1,042**（−91） |
| No-Show Rate | 爽约率 | 爽约 ÷（完成 + 爽约）；提前取消的不算 | 9.0% → **11.5%**（+2.5 个百分点） |
| Slot Utilization | 时段利用率 | 完成就诊 ÷ 医生可用时段 | 78.7% → **76.6%** |
| New Patient Lead Time | 新病人等待天数 | 新病人从预约申请到看诊的平均天数 | 7.7 → **7.9 天** |

- 小字的变化值是和**前一周**比较。红色表示变差（比如爽约率上升、就诊量下降），绿色表示变好。
- 可以用上方的 Site / Department 下拉框筛选某个诊所或科室。

> "These four KPIs are what an outpatient operations manager reviews every week. At the network level, visits are down 91 and no-shows are up, but the totals don't tell you where the problem is."

### 2.3 热力图（Where things changed）
- **作用：** 3 行（诊所）× 2 列（科室）的格子，每格显示上周的数值和变化幅度。**越红表示越差，越绿表示越好**，正常的格子接近白色。上方下拉框可以切换 KPI。
- **重点：** 就诊量这张图里，**Site 2 儿科**（−32.4%）和 **Site 1 全科**（−16.4%）是红色，其他格子接近白色。

> "The heatmap shows exactly where things got worse. Instead of one network number, you can see it's two specific clinics."

### 2.4 Flagged this week（本周异常）
- **作用：** 系统**用规则自动扫描**所有诊所和科室，找出明显变差的地方，按严重程度排序，标上 HIGH / MEDIUM。
- "明显变差"的标准：数量类指标变化 ≥ 10%，比率类指标变化 ≥ 3 个百分点。
- 三个异常：
  1. **Site 1 / Primary Care**：爽约率 9.1% → 23.7%，就诊量下降，利用率下降
  2. **Site 3 / Pediatrics**：新病人等待 14.0 → 16.0 天（基线只有 7.0 天）
  3. **Site 2 / Pediatrics**：就诊量 188 → 127
- 每个异常下有两个按钮：**Investigate**（调查原因）和 **Recommend actions**（给出行动建议），都会跳转到 AI Operations Analyst 页面（第 4 节）。

> "The system flags three problems in three different clinics, ranked by severity. Each one has a button to investigate or get recommendations."

### 2.5 Weekly trend（趋势图）
- **作用：** 13 周的走势。**浅绿色阴影 = 正常波动范围**（前 10 周的平均值 ± 2 个标准差），**红点 = 上周**。红点掉出阴影，就说明是真正的异常，而不是正常波动。
- 下面的 Weekly KPI table 是每周的完整数字。

> "The shaded band is the normal range from the first ten weeks. Last week's red dot falls outside it, so this is a real change, not noise."

**可能被问到："How do you decide something is an anomaly?"**
> "It's rule-based and transparent: a change of at least 10% for counts, or 3 percentage points for rates, in the unfavorable direction. Python does this, not the AI."

---

## 3. Operations Agent：AI 自己完成整周复盘（展示核心）

### 3.1 目标框 + Run the agent
- **作用：** 你给 Agent 一个**目标**，而不是一连串指令。默认目标是 "Review last week's clinic operations and recommend what the operations manager should do first."
- Agent 会**自己决定**调用哪些工具、按什么顺序。

### 3.2 实时执行过程（"Agent is working on the goal…"）
每一行前面的图标代表一种步骤：

| 图标 | 含义 |
|---|---|
| 🎯 Goal received | 收到经理的目标 |
| 🧠 Agent: decided to call … | **AI 自己决定**下一步调用哪个工具、填什么参数 |
| 🔧 tool(...) → E1 … | Python 工具执行，返回结果和**证据编号**（E1、E2…） |
| 🪞 Self-check | **自我检查**：AI 说完成后，系统检查有没有遗漏，有就把清单发回给 AI |
| 🧩 Finalize | 收尾。"agent covered all steps" 表示 AI 全部自己完成；否则会显示 Python 补了几步 |
| 📝 Compose | AI 根据证据写简报 |
| 🔎 Evidence check | 校验简报里的每个数字都来自工具输出 |

**你实际运行出来的过程（可以照着讲）：**
1. AI 先调用 `scan_anomalies`，找到 3 个异常诊所
2. 诊断 Site 1 → 查 playbook → 模拟 3 个方案 → 排序，然后说完成了
3. **自我检查发现漏了 Site 2 和 Site 3**，把清单发回给 AI
4. **AI 自己继续**：诊断这两个诊所、查 playbook、模拟方案、重新排序
5. Finalize 显示 **agent covered all steps**：AI 一共调用了 14 次工具，Python 一步都没有补

> "I give the agent a goal, not a script. It decides on its own to scan the network, diagnose Site 1, look up the playbook, simulate three options, and rank them. Then a self-check finds it skipped two clinics, sends that back, and the agent finishes them itself. Fourteen tool calls, all chosen by the model."

### 3.3 四个指标卡
- **Tool calls by the agent：** AI 自己调用工具的次数
- **Steps auto-completed：** Python 安全网补了几步（0 最好）
- **Evidence items：** 一共收集了几条证据
- **Evidence check：** 数字校验是否通过

### 3.4 What to fix first（优先级卡片）
- **优先级分数（0–10）= 紧迫度（0–5）+ 业务影响（0–5）**
  - 紧迫度：这个诊所相对基线变化有多大
  - 业务影响：每周有多少就诊收入面临损失（**示意金额**，不是真实财务数据）
- 结果：
  1. **Site 1 全科（7.8 分）**：每周约 $5,735 收入面临风险，最佳方案是**恢复短信提醒**，预计每周净增 $5,550
  2. **Site 2 儿科（6.0 分）**：风险最大（$10,065/周），但**完全补足医生空缺能多看 63 位病人，却每周净亏 $605**（成本高于收入），所以净影响最好的方案反而是"暂不行动、观察积压"
  3. **Site 3 儿科（3.9 分）**：恢复原来的排班模板，新病人等待可以从 16 天降到 8 天

> "Priority is urgency plus business impact. Site 1 comes first: restoring the reminder system recovers about thirty visits a week. Site 2 shows a real trade-off: backfilling the absent provider recovers sixty-three visits but costs more than it earns, so the system surfaces the trade-off instead of just saying 'add capacity'."

**主动说出局限：** Site 3 是等待时间问题，眼下没有收入损失，所以影响分是 0。但患者等待本身很重要，真实场景应该把"患者可及性"作为第三个维度。

### 3.5 Priority matrix（优先级矩阵气泡图）
- 横轴：紧迫度；纵轴：每周收入风险；气泡大小：优先级分数。**越靠右上越需要优先处理。**

### 3.6 How the agent loop ran（Agent 循环图）
- 绿色的格子是这次实际运行的部分：经理目标 → Agent 规划 ⇄ 工具 → 自我检查 → 收尾 → 写简报 → 校验。
- 规则模式下，Agent 和 Tools 两格是灰色的。

### 3.7 Agent brief（简报）
- AI 写的完整简报：执行摘要、优先行动、未标记的诊所、简报如何生成、证据清单。每条结论后面的 [E3] 这类编号，对应下面 Evidence 里的工具输出。

### 3.8 Manager decision（经理决策，human-in-the-loop）
- 经理在这里选择批准哪个行动，写备注（负责人、时间），点 Record decision。决定会写进 Weekly Review。
> "The agent recommends; the manager decides. That's important in healthcare operations."

### 3.9 三个展开区
- **Agent execution trace：** 完整的步骤记录
- **Interaction log：** 每一次"用户 → Agent"、"Agent → 工具"的交互，带时间戳，可以下载成 JSON。**对应老师课上讲的 interaction tracking。**
- **Evidence：** 每个工具返回的原始数据，点 ▶ 展开

**可能被问到："What makes it agentic?" / "Isn't this just a dashboard?"**
> "The dashboard is rule-based. The agentic part is here: the model plans its own steps toward a goal, calls tools, reads the results, decides what to do next, and a self-check makes it close its own gaps. Every number comes from a tool, and every step is logged."

---

## 4. AI Operations Analyst：针对某个问题提问

### 4.1 怎么用
- 点上方的 5 个示例问题、自己输入问题，或者从 Dashboard 的按钮跳过来。

### 4.2 路由（Route）：系统先判断你在问什么
| 路由 | 意思 | 例子 |
|---|---|---|
| lookup | 查一个数字 | "Which clinic has the highest no-show rate?" |
| triage | 先看哪里 | "What should the operations manager investigate first?" |
| investigate | 为什么变了（**AI 自己选工具调查**） | "Why did pediatric visits drop at Site 2?" |
| decide | 该怎么办（规则诊断 + Python 模拟方案 + AI 解释取舍） | "What should we do about the new-patient backlog at Site 3?" |
| out_of_scope | **临床问题直接拒答**，不调用 AI | "Should this child get antibiotics?" |
| clarify | 问的诊所不存在 | "Why did visits drop at Site 9?" |

**为什么路由用规则而不用 AI：** 正式开发前我测试过 Qwen3-32B：工具调用很可靠，但判断意图 4 题只对 1 题。所以路由交给规则，AI 只做它擅长的事。
> "I smoke-tested the model first. It was reliable at tool calling but not at classifying intent, so routing uses rules and buttons, and the model does what it's good at."

### 4.3 回答区
- 左边是简报；右边 **At a glance** 显示路由、诊所、引擎、证据路径（`llm_agent` = AI 自己调用工具完成；`fallback` = Python 兜底）、谁写的简报（`llm` 或 `template`）。
- **绿色框 Evidence check passed：** 简报里的每个数字都能在工具输出里找到。

### 4.4 Recommend actions 时多出的部分
- **Options compared：** 每个方案的效果图和净影响图（美元），以及完整对比表。
- **Manager decision** 和 **Download brief (.md)**：下载这份简报。
- **How the agent worked on this question：** 流程图，绿色是这次走过的路径。

**重要洞察（Site 2 Investigate）：** 就诊量掉了 32%，但**利用率没有下降**（78.3% → 79.4%）。原因是一位医生（S2-PED-P2）请了整周假，时段减少了 1/3，剩下的医生照样约满。**问题在产能，不在效率。**
> "A naive dashboard would say utilization is the problem. It isn't: capacity and visits fell together. One provider was out all week, so the decision is about backfill, not efficiency."

---

## 5. What-if Simulator：如果这样做会怎样？

- **作用：** 不用 AI，纯 Python 计算。选一个诊所和科室，拖动滑块，看"如果上周这么做，结果会怎样"。
- **杠杆（Levers）：**
  - Extra provider slots / week：多开医生时段（8 个时段 = 半天门诊）
  - Extra new-patient slots / week：多开新病人专用时段
  - Convert return slots → new-patient slots：把复诊时段改成新病人时段
  - No-show rate after intervention：干预后的爽约率
  - Overbooking：超额预约比例
  - Extra staff hours / week：额外人工时数
- **Financial assumptions：** 每次就诊收入（$165/$185）、每个医生时段成本（$1,100）、每小时人工成本（$32），**都是示意数字，可以调整**。
- **结果：** 4 个 KPI 的变化、前后对比图、挽回收入 / 直接成本 / 净影响、取舍说明、所有假设。

**演示用的例子：** Site 2 儿科，把 Extra provider slots 拖到 **80** → 就诊量 127 → **190**，需要 10 个额外时段，**净影响每周 −$605**。再打开财务假设，把每次就诊收入调高，就能看到决策如何随之改变。

> "This is a transparent planning estimate, not a forecast. Every assumption is visible and adjustable."

---

## 6. Weekly Review：一键生成每周运营周报

- **作用：** 把全网络 KPI、所有异常诊所的原因和方案、正常的诊所、经理已记录的决定，汇总成一份周报。可以下载 HTML（再用浏览器打印成 PDF）或 Markdown。
- 不用 AI，所以是秒出，每次结果都一样。

> "This is the artifact a manager actually brings to the weekly ops meeting, generated in one click."

---

## 7. About & Method：方法说明

- 业务问题、**架构图**（LangGraph 流程）、设计原则、KPI 定义、**System status**（引擎和模型）、**Evaluation**（真实评估结果）。
- 被追问技术细节时，翻到这一页最方便。

**评估结果（2026-12-05，Qwen3-32B，真实运行）：**
- 16 道已知答案的测试题：**16/16 通过**，**0 次错误论断**
- 调查类问题：**7/7 由 AI 自己调用工具完成**，没有一次需要兜底
- 证据校验：**12/12 通过**
- Operations Agent：排序正确，**AI 自己调用 14 次工具、Python 补全 0 步**（经过 1 次自我检查）

> "I built a known-answer test set because the synthetic data has planted scenarios. On sixteen questions it passed all sixteen with zero forbidden claims, all seven investigations were completed by the model's own tool calls, and in the weekly review the agent covered every step itself after one self-check."

**注意：** 这是一次运行、16 道题、合成数据，不代表真实业务影响。路由准确率反映的是规则，不是模型。

---

## 8. 4 分钟完整逐字稿（照着点、照着说）

> Rubric：Live 15%、Value Proposition 10%、Functionality 10%、UI 5%、Presentation 5%、Peer Evaluation 5%。
> 主线：开场提出三个问题，后面每一段回答其中一个，结尾回到医院经历。
> 格式：👆 = 你要点哪里；🗣 = 你说的英文；💡 = 这句话是什么意思（只给你自己看）。
> 先背开场和结尾，中间部分照着屏幕讲，不用一字不差。

### 先懂这几个词
- **KPI**：每周要看的 4 个运营数字（看诊量、爽约率、时段利用率、新病人等待天数）
- **Agent**：能自己决定下一步做什么的 AI。给它一个目标，它自己选工具、看结果、再决定下一步
- **Tool**：Python 写的分析函数。数字全部由工具计算，AI 只负责决定调用哪个工具、怎么解释结果
- **Self-check**：AI 说"做完了"之后，系统检查有没有漏掉哪个诊所，有就让 AI 回去补
- **Evidence check**：检查简报里的每个数字是不是都能在工具输出里找到，防止 AI 编数字
- **Playbook**：常见运营问题的标准应对方案清单（为这个原型写的，不是真实医院的）
- **Likely driver**：可能原因。我们只说"可能"，不说"确定"
- **Trade-off**：取舍。做一件事有好处也有代价

### 0:00–1:00 开场（为什么做这个）
👆 停在 **Dashboard** 页面顶部，不要点任何东西。
🗣 （第 0.5 节的开场稿）
> Before my master's, I was a business analyst intern at a children's hospital in China. I joined more than forty interviews with doctors, nurses, and families, and mapped how patients move from intake to treatment. We found bottlenecks in intake and treatment scheduling, and I turned them into requirements for a patient tracking system.
> But we found those problems one interview at a time. A clinic manager needs answers every week: What changed? Why did it change? What should we fix first?
> A dashboard answers only the first question. So I built ClinicOps: an AI agent that investigates the data with tools, checks its own work, and ranks actions by urgency and impact. The manager still makes the final decision.
> All data here is synthetic. Let me show you.

### 1:00–1:30 第一个问题：What changed?
👆 手指（或鼠标）放在 **4 个 KPI 卡片**上。
🗣 "These are the four numbers a clinic manager checks every week. Visits are down and no-shows are up. But this doesn't tell me where."
💡 全网络的总数变差了，但看不出是哪个诊所出了问题。

👆 移到左边的 **Where things changed**（热力图）。
🗣 "The heatmap shows where. Red means worse. The problem is in specific clinics, not everywhere."
💡 3 行是 3 个诊所，2 列是 2 个科室。红色格子就是出问题的地方。

👆 移到右边的 **Flagged this week**。
🗣 "The system flags three clinics, and each one has a different problem."
🗣 （过渡句）"This is where a normal dashboard stops. It tells me what changed, but not why, or what to fix first."
💡 这句话把 Dashboard 和 Agent 分开：前面是普通仪表盘能做的，后面才是 Agent。

### 1:30–2:30 第二个问题：Why did it change?
👆 点页面顶部绿色按钮 **🤖 Run the Operations Agent**。
（提前跑过一次的话，右下角会弹出 "Replayed a finished run"，结果马上出来。）
🗣 "So I give the agent one goal: review last week and tell the manager what to fix first. I don't give it the steps."
💡 重点：我只给目标，不给步骤。这就是 Agent 和普通程序的区别。

👆 往下滚到页面下方，点开 **Agent execution trace**。
🗣 "These are the steps the agent chose by itself. It scanned the network, then for each clinic it ran a diagnosis, looked up the playbook, and simulated the options."
🗣 "When it said it was done, a self-check found two clinics it had skipped. So it went back and finished them."
💡 如果 trace 里没有出现 🪞 Self-check 这一行，就跳过这句，改说："A self-check confirmed it covered every flagged clinic."

👆 滚回页面上方，指 **4 个指标卡**。
🗣 "Here: fourteen tool calls by the agent, zero steps filled in by Python, and the evidence check passed."
💡 屏幕上显示几就说几，不一定是 14。"zero steps filled in" 的意思是所有步骤都是 AI 自己完成的。

🗣 （时间够就说，不够就跳过）"One example: at Site 2, visits fell thirty-two percent, but utilization didn't fall. The likely driver is one provider out all week. So it's a capacity problem, not an efficiency problem."
💡 只看仪表盘容易以为是效率问题，Agent 查出来其实是少了一个医生。

### 2:30–3:05 第三个问题：What should we fix first?
👆 指 **What to fix first** 下面的排名卡片和右边的气泡图。
🗣 "Here is the ranking. Priority is urgency plus business impact."
🗣 "Number one is Site 1 Primary Care. No-shows jumped, likely because the reminder system went down. Restoring it gives a net gain of about five thousand five hundred dollars a week. These dollar numbers are illustrative."
💡 优先级分数 = 紧迫度（变化有多大）+ 影响（每周损失多少钱）。金额是假设的，所以一定要说 illustrative。

🗣 "Site 2 shows a trade-off. Bringing back the missing provider recovers sixty-three visits, but it costs more than it earns. So the agent shows the trade-off instead of just saying 'add staff'."
💡 补一个医生能多看 63 个病人，但每周净亏约 $605。系统不会无脑建议加人。

### 3:05–3:30 经理做决定
👆 往下滚到 **Manager decision**，选第一个选项，在 **Note** 框里输入 `Owner: clinic manager, this week`，点 **Record decision**。
🗣 "The agent recommends, but the manager decides. I approve the first action and add an owner."

👆 点左侧边栏的 **Weekly Review**，往下滚到 **Decisions recorded**。
🗣 "And the decision goes straight into the weekly review, ready for the ops meeting."
💡 这一步说明 AI 不会自己执行任何操作，最后拍板的是人。

### 3:30–4:00 结尾
👆 点左侧边栏的 **About & Method**，往下滚到 **Evaluation**。
🗣 "I also tested it. On sixteen test questions with known answers, it passed all sixteen, with no wrong claims. The limits: the data is synthetic, the dollars are illustrative, and it hasn't been used in a real hospital."
🗣 （结尾，背下来）
> At the hospital, we found problems one interview at a time. ClinicOps doesn't replace those conversations. It gives the manager a starting point every week: what changed, the likely reason, and what to fix first, with evidence. The manager stays in control. Thank you.

### 时间不够时先删什么
1. 先删 Site 2 的 "One example…"（省 15 秒）
2. 再删 Weekly Review 那一步，只说 "It also goes into the weekly review."（省 10 秒）
3. 开场和结尾不要删

### 时间多出来时加什么（或者被问到时）
- **What-if Simulator**：选 Site 2 / Pediatrics，把 Extra provider slots 拖到 80 → 看诊量 127 → 190，净影响每周 −$605。🗣 "Every assumption is visible and adjustable."

### 现场运行 Agent 的小技巧
- **正式展示建议用"预热"方式（最稳）：** 展示当天开始前，从 Dashboard 点一次 **Run the Operations Agent**，等它跑完（约 1 分钟）。展示时再点同一个按钮，结果马上出来，再点开 Agent execution trace 讲过程。
- 缓存是服务器上的，**网站重启后会清空**。所以要在展示当天预热，不要只在前一天跑。
- **想现场展示逐行运行：** 在 Operations Agent 页面把目标改几个字，点 Run the agent，大约 50 秒跑完。风险是现场等待和模型变慢，不建议在正式展示时用。
- **模型完全没响应：** 关掉侧边栏的 Use AI model，改用规则模式，并说明："The model is slow right now, so I'm switching to rule-based mode. The tools and data are the same."

### 展示当天的检查清单
- [ ] 无痕窗口打开线上网址，侧边栏显示 LLM available
- [ ] 从 Dashboard 点一次 Run the Operations Agent（预热）
- [ ] 准备一段完整的备份视频（提前录好）
- [ ] 前一天计时练习 3 遍以上，控制在 4 分钟内

---

## 9. 提示卡（可以打印出来，展示时只看这个）

1. **Opening**：children's hospital BA · 40+ interviews · intake → treatment · bottlenecks · one interview at a time ↔ every week · synthetic
2. **Q1 What changed**：4 KPIs · heatmap = 2 clinics · 3 flagged · "a dashboard stops here"
3. **Q2 Why**：goal not script · scan → diagnose → playbook → simulate · **self-check → agent closes gaps** · 14 calls / 0 auto · Site 2 = capacity, not efficiency (likely driver)
4. **Q3 Fix first**：urgency + impact · #1 restore reminders +$5.5k · Site 2 backfill −$605 (trade-off)
5. **Human decides** → Weekly Review
6. **Results**：16/16 · 7/7 by the model · 0 forbidden claims · Qwen3-32B
7. **Limits**：synthetic · illustrative $ · estimate not forecast · not used in a real hospital
8. **Close**：one interview at a time → a starting point every week · manager in control
9. （备用）**What-if**：Site 2, 80 slots → 190 visits, −$605 · assumptions visible

---

## 10. 常见问题（中英对照）

**Q: How does your hospital internship connect to this project?**
> In the internship, I found operational bottlenecks through interviews and process mapping, mostly in intake and scheduling. This app looks at similar kinds of problems, like capacity and new-patient access, but through weekly data instead of interviews. The data and scenarios here are synthetic, not from that hospital.
（实习时我通过访谈和流程梳理找到运营瓶颈，主要在接诊和排班。这个 app 看的是类似类型的问题，比如产能和新病人可及性，但用每周数据而不是访谈。这里的数据和场景都是合成的，不是那家医院的。）

**Q: Why an agent and not just a chatbot?**
> A chatbot can't see the data, so its numbers can't be checked. Here each problem needs different steps, and the agent decides the next step from the last result, using tools that compute every number.
（Chatbot 拿不到数据，数字没法核对。这里每个问题需要的步骤不同，Agent 根据上一步结果决定下一步，所有数字都由工具计算。）

**Q: Why not let the AI decide?**
> The options affect staff and patients, the agent can't see everything, its causes are likely drivers, not proven, and the dollar figures are illustrative. So the agent recommends and the manager decides.
（方案影响员工和病人，Agent 看不到全部情况，原因只是"可能"，金额是示意的。所以 Agent 建议，经理决定。）

**Q: Has a hospital used it?**
> No. It's a prototype on synthetic data. The next step would be testing it with real scheduling data and real managers.
（没有。这是基于合成数据的原型。下一步是用真实排班数据和真实经理测试。）

**Q: What model and framework?**
> Qwen3-32B on SimonBB through an OpenAI-compatible API, orchestrated with LangGraph and LangChain, with a Streamlit front end.
（课程提供的 Qwen3-32B，用 LangGraph 和 LangChain 编排，前端是 Streamlit。）

**Q: What knowledge does the agent use?**
> Synthetic operational data, accessed only through Python tools; an operations playbook of standard interventions that the agent looks up through a tool; and KPI definitions. The model's own knowledge is used only for planning and explanation.
（合成的运营数据，只能通过工具获取；一个运营干预 playbook，Agent 通过工具查询；以及 KPI 定义。模型本身的知识只用于规划和解释。）

**Q: How do you prevent hallucination?**
> Python computes every number. Every claim cites an evidence ID, and a validator checks that each number in the brief appears in a tool output; if not, the model rewrites once. Findings are labeled observed or likely driver, never confirmed cause.
（数字全部由 Python 计算；每条结论引用证据编号；校验器核对数字，不通过就重写一次；只说"观察到"或"可能原因"，不说"确定原因"。）

**Q: Why not multi-agent or RAG?**
> One agent with good tools covers this workflow; more agents would add latency and failure points without business value. The knowledge base is small, so a playbook tool is simpler and more reliable than a vector store.
（一个 Agent 加好的工具就够了，多 Agent 只会增加延迟和出错点。知识量很小，用工具查 playbook 比向量数据库更简单可靠。）

**Q: What if the model fails?**
> Tool arguments are restricted to valid values, errors go back to the agent as data, tool calls have a budget, and a self-check plus a finalize step complete anything missing and label it auto-completed. If the model is down, the same graph runs in rule-based mode.
（参数受限、错误会返回给 Agent、调用次数有上限；自我检查和收尾步骤会补全遗漏并标注；模型挂了就切换到规则模式。）

**Q: What's the business value?**
> It shortens the path from a KPI change to a decision, avoids misreads such as blaming utilization when capacity fell, and translates options into visits and dollars so the manager can weigh trade-offs.
（缩短从发现变化到做出决定的时间；避免误判，比如把产能问题当成效率问题；把方案换算成就诊量和金额，方便权衡取舍。）

**Q: Limitations?**
> Synthetic data; the simulator is a planning estimate, not a forecast; dollar figures are illustrative; access problems with no immediate revenue loss score low on impact. Next: real scheduling data and a patient-access dimension.
（合成数据；模拟器是估算不是预测；金额是示意的；没有即时收入损失的等待问题影响分偏低。下一步：接入真实排班数据，加入患者可及性维度。）
