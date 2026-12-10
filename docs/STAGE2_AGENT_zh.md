# 第二阶段讲解：Operations Agent（给你自己看，用来准备 Q&A）

## 1. 我们做了什么

一个**按目标自主工作的 AI Agent**。经理给它一个目标，比如"Review last week's clinic operations and recommend what the operations manager should do first"，Agent 会：

1. 自己决定先做什么（通常先扫描全网络，看哪里有异常）
2. 自己挑选要调查的诊所，并选择合适的工具去查证据
3. 判断可能的原因，然后查阅运营 playbook，看看有哪些标准做法
4. 自己决定模拟哪些方案
5. 调用排序工具，排出"先解决什么"
6. 写一份简报，由校验器核对每个数字

## 2. 和之前的版本有什么不同

| | 之前 | 现在 |
|---|---|---|
| 谁决定步骤 | Python 写死的流程 | **LLM 根据目标自己决定** |
| 工具数量 | 6 个，只用于单个诊所 | **11 个**，覆盖全网络扫描、诊断、playbook、模拟、排序 |
| 能不能看到过程 | 只能看到最后的结果 | **实时显示每一步**，还有交互日志 |
| 结论 | 单个诊所的方案 | **跨诊所的行动优先级** |

## 3. 11 个工具（Agent 可以调用的）

- `scan_anomalies`：扫描全网络，找出指标明显变差的诊所
- `compare_periods`：比较上周和前一周（或和正常基线）的 KPI
- `capacity_check`：查医生的可用时段和缺勤情况
- `no_show_breakdown`：按日期和病人类型拆分爽约率
- `new_patient_access`：新病人的时段和等待天数趋势
- `event_lookup`：查运营事件，比如系统故障或医生请假
- `get_kpi_summary`：某一周的 4 个 KPI
- `diagnose_segment`：判断可能的原因（产能减少 / 爽约上升 / 新病人看诊瓶颈）
- `lookup_playbook`：**运营知识库**，查某个原因对应的标准干预方案
- `simulate_intervention`：模拟某个方案，估算效果和成本
- `rank_actions`：按"紧迫度 + 业务影响"给诊所排优先级

所有工具都是 Python 写的，**数字全部由代码计算**。

## 4. 优先级怎么算（被问到时要能讲清楚）

优先级分数（0–10）= 紧迫度（0–5）+ 业务影响（0–5）

- **紧迫度：** 这个诊所的指标相对基线变化有多大，和变化最大的那个诊所相比。
- **业务影响：** 每周有多少就诊收入面临损失，和损失最多的那个诊所相比（金额是示意数字）。

结果：#1 Site 1 全科（7.8）、#2 Site 2 儿科（6.0）、#3 Site 3 儿科（3.9）。

**局限要主动说：** Site 3 是新病人等待时间问题，眼下没有收入损失，所以业务影响得分是 0。但患者等待本身也很重要。真实场景中，应该把"患者可及性"作为第三个维度加进来。这是下一步可以改进的地方。

## 4.5 自我检查（Self-check）

Agent 说 DONE 之后，系统先检查评估是否完整：有没有扫描全网络、每个被标记的诊所有没有诊断、有没有模拟方案、模拟之后有没有重新排序。如果有遗漏，就把**遗漏清单发回给 Agent**，让它自己继续调用工具补上（最多一次）。之后仍然漏掉的，才由 Python 补全。

**为什么这么设计：** 第一次用真实模型（Qwen3-32B）评估时，Agent 自己调用了 7 次工具，Python 补全了 11 步。自我检查让 AI 有机会自己发现并纠正遗漏，这是 "plan → act → check → act again" 的 agentic 模式，而且每一步都记录在执行过程里。

**Q&A：** *"I added a self-check step. When the agent says it's done, the system checks whether every flagged clinic was diagnosed, simulated and ranked, and sends the list of gaps back to the agent once so it can finish the job itself. Anything still missing is completed by Python and labeled as auto-completed."*

## 5. 安全网（为什么不会演示翻车）

- **参数有限制：** 站点、科室、方案编号都只能从固定列表里选，模型编不出不存在的诊所。
- **出错不会崩溃：** 工具出错时，错误信息会返回给 Agent，让它自己修正。
- **调用次数上限：** 最多 24 次，防止陷入死循环。
- **Finalize 节点：** 如果 Agent 漏掉了某个诊所，Python 会补上，并在执行过程里**标注为 auto-completed**。界面上会分别显示"Agent 调用了几次工具"和"自动补全了几步"，如实呈现 AI 实际做了多少。
- **模型挂了：** 整个流程自动切换到规则模式，结果一样完整。

## 6. 什么是"Agentic"（最核心的问题）

普通 chatbot：你问一句，它根据训练知识答一句。

我们的 Agent：
- **有目标**，而不是只回答一个问题
- **自己规划步骤**，决定下一步调用什么工具
- **看到工具结果后再决定下一步**（ReAct 循环）
- **会行动**：调用工具、模拟方案，而不只是生成文字
- **结论有依据**：每个数字都能追溯到某次工具调用

## 7. 课堂 Q&A 英文回答

**"What makes it agentic?"**
> "The manager gives the agent a goal, not a script. The LLM decides which of eleven tools to call, reads each result, and decides the next step: it scans the network, investigates the flagged clinics, looks up the playbook, simulates options, and ranks the actions. You can watch each decision live in the execution trace."

**"What tools can the agent call?"**
> "Ten Python tools: a network anomaly scan, period comparisons, capacity, no-show and access breakdowns, an event log, driver diagnosis, an operations playbook lookup, an intervention simulator, and an action-ranking tool. The model never calculates numbers itself."

**"What knowledge does the agent use?"**
> "Synthetic operational data through the tools, an operations playbook of standard interventions that it looks up through a tool, and KPI definitions. The LLM's own knowledge is used only for planning and explanation."

**"What if the model makes a mistake or skips a step?"**
> "Tool arguments are restricted to valid values, errors go back to the agent as data, and there is a budget on tool calls. If the agent skips a clinic, a finalize step completes it and labels it 'auto-completed' in the trace, so I can show exactly what the AI did and what the safety net did."

**"How do you prioritize?"**
> "Priority is urgency plus business impact, each on a 0-to-5 scale: how big the change is versus baseline, and how much weekly visit revenue is at risk, using illustrative assumptions. One limitation: an access problem with no immediate revenue loss scores low on impact, so a real version should add patient access as a third dimension."

**"Why not multi-agent?"**
> "One agent with good tools covers this workflow. Splitting it across several agents would add latency and failure points without a business benefit. I'd add a second agent only if there were a truly separate role, for example a reviewer that challenges the recommendations."
