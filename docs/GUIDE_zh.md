# ClinicOps Decision Agent：代码讲解与上线清单

这份文档用来帮你**读懂每个模块、在 SimonBB 上联调、准备展示和面试**。它不影响程序运行；如果不想公开，可以不提交到 GitHub。

---

## 一、一句话讲清楚这个项目

> 门诊运营经理每周都要回答：哪个指标变了、为什么、先做什么。这个应用用 Python 计算 KPI，让 AI Agent 选择分析工具、收集证据并写出简报，再用 Python 模拟几种干预方案，最后由经理做决定。所有数字都可以追溯到工具输出。

---

## 二、一个问题从输入到输出经过了什么

以"Why did pediatric visits drop at Site 2 last week?"为例：

1. **route（`router.py`）**：先检查是不是临床问题（护栏），再按规则判断意图，结果是 `investigate`，同时提取出 Site 2 / Pediatrics。
2. **agent ⇄ tools（`graph.py`）**：LLM 拿到 6 个工具的说明，自己决定调用哪些。比如先调用 `compare_periods`，发现就诊量下降，再调用 `capacity_check` 和 `event_lookup`。每次调用的结果都会编号，存成 E1、E2、E3。
3. **ensure_evidence（`pipeline.py`）**：如果 LLM 没有收集到必要的证据（出错或漏调），就自动运行一套固定的工具组合作为兜底。
4. **compose（`brief.py` + `pipeline.py`）**：LLM 根据证据写简报，每条结论都要标注 [E#]。LLM 失败时改用模板生成。
5. **validate（`validate.py`）**：检查简报里的每个数字是否出现在证据中、引用的编号是否存在。不通过就让 LLM 重写一次。

如果是 `decide`（推荐行动），第 2 步换成 **decide_plan**：先用规则诊断原因，再从 playbook 里选出 2–3 个方案，交给模拟器计算，最后由 LLM 解释各方案的取舍。

---

## 三、每个文件做什么

| 文件 | 作用 | 面试时可以怎么讲 |
|---|---|---|
| `config.py` | KPI 定义、阈值、场景参数，项目唯一的"业务字典" | 所有定义集中在一处，避免前后不一致 |
| `data_generator.py` | 生成合成数据，并埋入场景 | 用误差扩散取整控制噪音，保证正常周不会触发误报 |
| `kpis.py` | 4 个 KPI 的计算，全项目只有这里算 KPI | LLM 不碰计算 |
| `tools.py` | 7 个分析工具 + 证据编号 + 异常扫描 | 每个工具返回结构化 JSON 和 evidence_id |
| `router.py` | 临床护栏 + 规则路由 | 冒烟测试中模型路由 4 题只对 1 题，所以改用规则 |
| `decision.py` | 规则诊断 + 干预方案 playbook | 选方案属于分类问题，交给透明的规则 |
| `simulator.py` | What-if 模拟器 | 是规划估算，不是预测；所有假设都展示出来 |
| `brief.py` | LLM 提示词 + 模板答案 | 模型挂了也能出结果 |
| `report.py` | 一键生成 Weekly Operations Review | 对应医院真实的每周运营例会 |
| `validate.py` | 数字和证据编号的校验 | 防止模型编造数字 |
| `pipeline.py` | 各节点的逻辑（不依赖 LangGraph） | 方便单元测试 |
| `graph.py` | LangGraph 连线 + LLM 工具调用循环 | 用到 State、Nodes、条件边、ReAct 和校验重试循环 |
| `app.py` | Streamlit 界面，4 个页面 | 包含人工决策记录（human-in-the-loop） |
| `eval/` | 16 道评估题 + 评分脚本 | 用已知答案来衡量 Agent 的表现 |

---

## 四、在 SimonBB 上联调（按顺序做）

1. **把代码弄到 SimonBB 上。** 在 JupyterLab 终端里 `git clone` 你的仓库（私有仓库需要 fine-grained token），或者直接拖拽上传文件。
2. **运行测试：**
   ```bash
   cd clinicops-decision-agent
   python -m pytest
   ```
   SimonBB 上已经装了 langgraph 和 streamlit，所以集成测试和界面测试也会运行，应该**全部 passed、0 failed**。如果有失败，把输出截图发给我。
3. **测试 LLM 版本的完整流程**（在 notebook 里运行）：
   ```python
   import os, sys
   os.chdir("/home/jupyter-jzh276/clinicops-decision-agent")   # 改成你实际的路径
   sys.path.insert(0, os.getcwd())
   from src import kpis, graph as G
   data = kpis.load_data()
   llm = G.make_llm()
   print("LLM ready:", llm is not None)
   g = G.build_graph(data, llm)
   r = G.run(g, "Why did pediatric visits drop at Site 2 last week?")
   print(r["path"], r["answer_source"], r["validation"])
   for t in r["trace"]: print(t)
   print(r["answer"])
   ```
   **重点看三件事：**
   - `path` 是 `llm_agent` 还是 `fallback`：前者说明 LLM 自己完成了工具调用。
   - `answer_source` 是 `llm` 还是 `template`：前者说明简报是 LLM 写的。
   - `validation` 里的 `passed` 是不是 `True`。
4. **跑正式评估：**
   ```bash
   python eval/run_eval.py --mode llm
   ```
   生成的 `eval/results/summary.json` 就是**唯一可以写进简历和 slides 的数字**。
5. **启动应用：**
   ```bash
   streamlit run app.py --server.port <你的端口> --server.address 0.0.0.0
   ```
   Travel Agent 用的是 16642。如果两个应用要同时运行，需要第二个端口；不需要的话，先停掉 Travel Agent。

6. **演示前预热：** 在演示用的电脑上把 `docs/DEMO_SCRIPT.md` 里的场景完整点一遍。结果会被缓存，现场再点就是秒出。如果模型很慢，把侧边栏的 **Use AI model** 关掉，切换到规则模式。

**常见问题：**
- 如果 `path` 总是 `fallback`：查看 trace 里 agent 那一步的报错，把截图发给我。
- 如果 LLM 写的简报经常没通过校验：看 `unsupported_numbers` 里是哪些数字。可以调整 `brief.py` 里的 prompt，或者接受重试后仍然失败的情况，在界面上如实显示警告。

---

## 五、可以写进简历的内容（数字要等 LLM 模式的评估跑完）

**ClinicOps Decision Agent** | Python, LangGraph, Streamlit | Dec 2026
- Built and deployed an agentic decision-support app that diagnoses week-over-week KPI changes across a simulated multi-site outpatient network, simulates operational interventions, and drafts evidence-cited decision briefs for managers
- Designed a LangGraph workflow combining rule-based routing with a clinical guardrail, LLM tool calling across 6 analytical tools, deterministic plan-and-simulate for recommendations, and an evidence validator that triggers a rewrite when numbers cannot be traced to tool outputs
- Built a known-answer evaluation set of 16 questions across planted scenarios (capacity loss, no-show spike, new-patient access bottleneck, control with a distractor event); the agent passed [X/16] on route, segment, expected findings, forbidden claims and evidence checks
- Moved intent routing from the LLM to rules after smoke tests showed the course model was reliable at tool calling but not at classification
- Translated operational options into estimated weekly net impact using adjustable, clearly labeled financial assumptions, and generated a one-click Weekly Operations Review for managers

**注意：** `--mode rules` 全部通过只是自检，因为模板和答案用的是同一套规则，不能写成成果。只报告 `--mode llm` 的结果。

---

## 六、4 分钟展示的结构

| 时间 | 内容 |
|---|---|
| 0:00–0:30 | 业务问题：运营经理每周都要解释指标为什么变了，然后决定把有限的产能投到哪里 |
| 0:30–1:00 | 方案和设计原则：Python 计算，AI 选工具并解释，经理做决定 |
| 1:00–2:45 | 现场演示：Dashboard 上的 3 个异常 → 点 Site 2 的 **Investigate**（指出利用率**没有**下降）→ 点 Site 1 的 **Recommend actions**，比较 3 个方案 → 记录决定 → 在 What-if 页面拖动滑块 |
| 2:45–3:30 | 架构图 + 评估结果 + "测试后把路由从 LLM 改成规则"这个决策 |
| 3:30–4:00 | 局限（合成数据、模拟器只是估算）和下一步 |

**一定要提前录一段备份视频**，以防现场网络或模型出问题。

---

## 七、面试时可能被问到的问题

- **为什么不用 Multi-Agent？** 这个问题里没有需要多个 agent 分工的地方。加了只会增加延迟和出错点，没有业务价值。
- **怎么防止模型编造数字？** 三层：数字全部由 Python 计算；简报必须引用证据编号；validator 自动核对，不通过就重写。
- **为什么用合成数据？** 医疗数据涉及隐私。另外，合成数据可以埋入已知答案，这是能做严格评估的前提。
- **模拟器准吗？** 它是规划估算，基于上周的实际数据和透明的假设，用来比较方案的相对大小，不是用来预测未来的。
