# 开发交接报告：ClinicOps Decision Agent MVP

> **v3（第二阶段：Operations Agent）：** 新增按目标自主工作的 Agent（`src/review.py`，以及 `graph.build_review_graph`），配有 10 个工具、跨诊所的行动优先级、实时执行过程、交互日志和经理审批。Dashboard 新增"Run the Operations Agent"按钮。讲解见 `docs/STAGE2_AGENT_zh.md`。
> **验证状态：** 我这边 56 passed（另有 3 个测试文件因缺少 langgraph 或 streamlit 被跳过）；用模拟版 LangGraph 和脚本化的假 LLM 跑集成测试，14 passed。**学校模型能否按目标自主规划，还没有用真实模型验证**，需要在 SimonBB 上运行，并看 `eval/run_eval.py --mode llm` 里的 `agent_review_*` 几项。
>
> **v2.2：** 部署自检脚本 `scripts/check_env.py`、后台启动脚本 `scripts/run_app.sh`、模型名查询 `src/model_info.py`、部署指南 `docs/DEPLOY_SIMONBB.md`。
>
> **v2.1 修复（根据本地截图）：** 美元金额被 Streamlit 当成数学公式显示的 bug；热力图出现粉紫色和偏蓝的问题（改成 RGB 插值）；周报预览的标题重复且过大；Weekly KPI table 改成易读格式；隐藏右上角的 Deploy 按钮。新增一项界面测试，专门检查美元符号是否转义正确。
>
> **v2 更新（2026-12-03 下午）**
> - 新增**财务影响层**：每个方案显示预计挽回收入、成本、净影响（美元），所用假设均标明为示意，可在 What-if 页调整。
> - 新增 **Weekly Review 页面**：一键生成网络级周报，可下载 HTML（打印成 PDF）或 Markdown。
> - **界面升级**：顶部标题横幅、站点 × 科室热力图、按严重程度着色的异常卡片、带正常区间的趋势图、方案对比图表、What-if 前后对比图、**实时工作流图**（高亮本次实际执行的步骤）。
> - 新增测试 `test_report_finance.py`；`test_app.py` 已加入新页面。
> - **验证状态**：我这边 44 passed、2 skipped（缺 streamlit 和 langgraph）。工作流图的 DOT 语法已经用 graphviz 渲染验证；周报 HTML 已经用浏览器截图检查过。
> - **还没验证的**：Altair 图表在真实 Streamlit 里的渲染效果，我这边没有装 altair。**你本地运行 `python -m pytest` 时，`test_app.py` 会检查到**，如果有报错，截图发我。

日期：2026-12-03 · 截止：2026-12-08 13:00 ET（SimonBB 上线）

---

## 1. 结论

**代码已全部完成，在我的环境里不依赖 LLM 的部分全部测试通过。** 还没有验证的是：在真实的 LangGraph、Streamlit 和学校 `simonbb` 模型上运行的效果。这些必须在 SimonBB 上由你完成（见第 5 节，大约 1.5–2 小时）。

---

## 2. 已完成的功能

| 模块 | 内容 | 验证状态 |
|---|---|---|
| 合成数据 | 3 站点 × 2 科室 × 13 周，约 1.7 万条预约；场景 A/B/C + 对照组 + 干扰事件；answer key | ✅ 已测试 |
| KPI 层 | 4 个 KPI、周对比、"有意义变化"阈值 | ✅ 已测试 |
| 分析工具 | 7 个工具 + 证据编号 + 异常扫描 + 跨科室对比表 | ✅ 已测试 |
| 路由与护栏 | 临床问题拦截、无关问题拦截、不存在站点的提示、5 种意图、实体提取、缺科室时用异常扫描推断 | ✅ 已测试 |
| 诊断 + playbook | 3 类驱动因素，每类 3 个干预方案 | ✅ 已测试 |
| 模拟器 | 5 个杠杆，所有假设透明显示 | ✅ 已测试 |
| 校验器 | 数字溯源、证据编号校验、必须有引用 | ✅ 已测试 |
| 规则版完整流程 | 所有意图端到端，模板答案全部通过校验 | ✅ 已测试 |
| LangGraph 流程 | 路由 → agent⇄tools 循环 → 证据兜底 → compose → validate（失败重写 1 次） | ⚠️ 只在**模拟版 LangGraph + 假 LLM** 下验证 |
| Streamlit 界面 | 4 个页面、异常按钮、人工决策记录、下载简报、AI 开关、结果缓存 | ⚠️ 只在**模拟版 Streamlit** 下验证页面能跑通 |
| 真实 LLM 效果 | 学校模型能否正确选工具、写出能通过校验的简报 | ❌ 未验证，需要在 SimonBB 上跑 |
| 评估 | 16 道题 + 评分脚本 + 结果展示在 About 页 | ✅ 规则模式能跑通；LLM 模式未运行 |

---

## 3. 测试结果（在我的环境：Python 3.13、pandas 3.0.5，没有 langgraph 和 streamlit）

- `python -m pytest` → **39 passed, 2 skipped**。跳过的两个文件是 `test_integration_graph.py` 和 `test_app.py`，因为缺少对应的库。
- 用模拟版 langgraph/langchain_core 运行 `test_integration_graph.py` → **10 passed**。这只能证明测试本身和节点逻辑没问题，不代表真实库也一定通过。
- 场景稳定性：用 30 个不同的随机种子重跑场景测试，29 个通过。项目固定使用种子 438，是通过的。
- `eval/run_eval.py --mode rules` → 16/16。**这只是软件自检，不能当作成果。** 结果文件已经删掉，没有放进压缩包。
- 打包后在一个全新目录里重新解压：生成数据、跑测试、跑规则评估、四个页面的冒烟测试全部正常。

**`test_app.py` 和真实 LangGraph 下的集成测试，我这边都没法运行。** 它们会在 SimonBB 上自动执行，因为那里装了这些库。

---

## 4. 已知问题和风险

1. **学校模型的工具调用质量未知。** 如果它不按提示调用 `compare_periods`，系统会自动走 fallback，结果依然正确，但演示时要看清楚 `path` 显示的是哪一种。
2. **LLM 写的简报可能通不过校验**，比如它自己算了百分比。系统会重写一次，仍不通过就显示黄色警告。这是如实展示，不是 bug。
3. **速度。** 一次调查大约需要 4–6 次 LLM 调用，可能要 30–60 秒。**应对：** 演示前预热缓存；或者关掉 AI 开关。
4. **Streamlit 版本差异。** 代码按 1.57 的写法（`width="stretch"`、`st.metric(border=True)`、`st.toggle`）。如果 SimonBB 上报参数错误，把报错发给我，改起来很快。
5. **规则路由覆盖有限。** 措辞特别的问题可能路由错。演示时以按钮为主。
6. **端口。** Travel Agent 占用的是 16642，确认 Capstone 用哪个端口、能不能和 Travel Agent 同时运行。

---

## 5. 需要你亲自完成的操作（按顺序）

**A. 在你的电脑上（约 15 分钟）**
1. 解压到 `C:\Projects\clinicops-decision-agent`，覆盖同名文件，`.gitignore` 也一起覆盖（新版多了一行 `.pytest_cache/`）。
2. 运行 `python -m pip install -r requirements.txt`（装不上的话，先装 `pandas numpy pytest streamlit`）。
3. 运行 `python -m pytest`，结果应该是 0 failed。
4. 运行 `streamlit run app.py`，在浏览器里看一遍界面。本地没有 key，会显示规则模式，这是正常的。
5. 运行 `git add .`、`git commit -m "Complete MVP: agent, simulator, UI, tests, eval"`、`git push`。

**B. 在 SimonBB 上（约 1–1.5 小时）**
1. 获取代码：`git clone`（需要 fine-grained 只读 token）或者上传文件。
2. 运行 `python -m pytest`，结果应该全部通过，包括集成测试和界面测试。
3. 照 `docs/GUIDE_zh.md` 第四节第 3 步，在 notebook 里测一个问题，看 `path`、`answer_source`、`validation` 三项。
4. 运行 `python eval/run_eval.py --mode llm`，**把 `summary.json` 发给我**。我根据结果调整 prompt，再把真实数字填进 README 和简历。
5. 启动应用（端口见第 4 节第 6 条），确认侧边栏显示 **LLM available**。
6. **12/8 13:00 前**确认应用在线，可以通过课程平台访问。

**C. 展示准备**
1. 照 `docs/DEMO_SCRIPT.md` 彩排，控制在 4 分钟以内。
2. 录一段备份视频。
3. 截图或录 GIF 放进 README，作为 portfolio 的门面。
4. 如果课程要求，在 README 末尾注明 AI 编程工具的使用方式。
5. 成绩出来后，再决定要不要把仓库改成公开。

---

## 6. 涉及账号和密钥的事项

- **API key：** 不需要买，用学校 SimonBB 环境里已经配置好的。**不要把 key 复制到电脑上，也不要提交到 GitHub。**
- **GitHub token**（在 SimonBB 上 clone 私有仓库时才需要）：只授权这一个仓库、Contents 只读、有效期 30 天。
- **没有任何付费操作。**
