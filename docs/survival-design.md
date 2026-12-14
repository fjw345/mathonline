# 生存模式 v1 落地设计方案

> 文档状态（2026-12-12）：**v1 落地设计方案（规划定稿，尚未编码实现与上线）。**
>
> 本方案基于仓库已实现的 AI 判题底座（见 [模型专题](ai-model-options.md) 与 [AI 判分算法](ai-grading.md)），替代 2026-11-09 的早期讨论稿：首版确定为**选择 + 填空先行、计榜挑战锁定公共模型、同步判题、结算后解锁答案**，并移除异步判题队列与任何阻塞式申诉/暂停流程。实际开发前仍须以当前代码与数据库实时状态为准。

## 原始构想

以下保留 `fjw-survival` 分支（2026-11-06）记录的初始产品想法，具体题型范围、血量数值与执行规则按下文 v1 正式方案收敛：

- 设计血槽（初始值 8/10），持续做题（允许按标签筛选后再开始），在游戏中尽可能坚持更多题目。
- 早期试想数值：选择填空题正确 `+0.5`、错误或「不会」`-1`；大题正确 `+1.5`、错误 `-0.5`（后续在试玩中调整）。
- 排行榜：统计所有用户在特定时间内的最大通关记录，做成周榜、月榜和总榜。

---

## 一、模式定位与核心规则（`rule_version = "v1-cb"`）

生存模式是一轮连续闯关练习：登录用户在限定题库范围内持续作答，从初始生命出发，答对回血、答错或「不会」扣血，生命归零、题库全部做完或主动结束时完成本轮，记录本轮通过题数。

- **不设答题倒计时**：避免读题、公式输入影响成绩；支持离开页面或断网后断点续玩，退出页面不等于结束挑战。
- **不提供自评改判入口**：与普通练习的“先看答案再自检/AI 判题”不同，生存模式所有结算均由确定性规则或服务端判题引擎直接给出。

### 1.1 v1 题型范围与拓展预留

- **v1 开放题型**：仅覆盖数学题库中的**选择题 + 填空题**。按 `data/text-bank-manifest.json` 盘点，当前共有 **1,171 道**可判分文字选填题（选择题 670 道、填空题 501 道；线上实时数量以数据库为准）。
- **暂不纳入 v1 的内容**：英语四六级（答题组结构）与数学解答题暂不进入 v1 生存模式。
- **抽题准入过滤**：开局抽题必须在数据库层过滤 `status = 'published'` 且具备有效题干与可判分答案的题目：
  - 选择题：要求 `question_text` 非空且 `choice_options` / `correct_options` 非空；
  - 填空题：要求 `question_text` 非空且 `problem_answers.text` 非空。
- **二期解答题预留**：数据表与结算字段预留 `score`、`max_score` 与 `outcome = 'partial'`。二期接入解答题时将启用独立规则版本（如 `v2-all`），不再沿用早期讨论稿中“胜率 25% 即可永动”的 `+1.5 / -0.5` 数值，而是采用更平衡的口径（例如：得分点全部命中 `+1.0` 计通过；部分命中 ≥60% 记 `0` 保血不计通过；低于阈值或「不会」`-1.0`），确保老版本榜单与新版本彻底隔离。

### 1.2 血量与结算数值

服务端统一采用**整数半血** `hp_half`（范围 `0..20`，对应页面展示 `0.0..10.0`）存储，消除浮点运算精度偏差。

| 题目类型 | 判分方式 | 答对 | 答错 | 点击「不会」 |
| --- | --- | --- | --- | --- |
| 选择题 | 显式选项比对 | `+0.5`（`+1`） | `-1.0`（`-2`） | `-1.0`（`-2`） |
| 填空题 | 数值/归一化算法优先，未定交模型 | `+0.5`（`+1`） | `-1.0`（`-2`） | `-1.0`（`-2`） |

- **初始生命**：`8.0`（`hp_half = 16`）；**生命上限**：`10.0`（`max_hp_half = 20`）。
- **边界钳制**：回血不超过 `10.0`，扣血不低于 `0.0`；`hp_half == 0` 时立即结束本轮。
- **平衡性**：选填 `+0.5 / -1.0` 对应的生命盈亏平衡点为 **66.7% 正确率**，高正确率用户可稳步续航，偶发失误有容错但无法靠低正确率长期永动。

### 1.3 预设榜单赛道与自由练习

个人挑战分为**预设上榜赛道（`mode = 'ranked'`）**和**自由练习（`mode = 'custom'`）**两类。不同赛道、题型范围和规则版本之间**不混排**。

#### 预设上榜赛道（v1 共 8 条）

| `track_id` | 赛道展示名 | 标签范围（选填） | 参考可用题数（选择 + 填空） | 判题口径 |
| --- | --- | --- | --- | --- |
| `all-math` | 综合数学·选填 | 全部数学题 | 1,171（670 选 + 501 填） | 选项 + 算法/公共 AI |
| `kaoyan-1` | 考研数学一·选填 | `考研数学一` | 220（130 选 + 90 填） | 选项 + 算法/公共 AI |
| `kaoyan-2` | 考研数学二·选填 | `考研数学二` | 244（142 选 + 102 填） | 选项 + 算法/公共 AI |
| `kaoyan-3` | 考研数学三·选填 | `考研数学三` | 246（144 选 + 102 填） | 选项 + 算法/公共 AI |
| `cmc-nonmath` | 数学竞赛非数·填空 | `全国大学生数学竞赛·非数` | 107（0 选 + 107 填） | 算法/公共 AI |
| `bjtu-calc-1` | 北交期末·微积分上 | `北交期末·微积分上` | 90（45 选 + 45 填） | 选项 + 算法/公共 AI |
| `bjtu-linear` | 北交期末·线性代数 | `北交期末·线性代数` | 105（85 选 + 20 填） | 选项 + 算法/公共 AI |
| `bjtu-prob` | 北交期末·概率论 | `北交期末·概率论` | 89（89 选 + 0 填） | 仅显式选项（无需 AI） |

> 注：北交期末题库中，**当前仅开放「微积分上」「线性代数」「概率论」3 条赛道，暂不开放「微积分下」**。各赛道开局实时从数据库统计符合准入条件的题数，至少 **10 道**才允许开局。

#### 自由练习（不计榜）

- 用户可按现有公开筛选条件（**标签、年份、题型（仅限选择/填空）、知识点**）自由组合开局；不新增难度、来源、组别或科目筛选。
- 自由练习候选题不足 **10 道**时提示扩大筛选范围，暂不开局；不通过重复抽题凑足题量。
- 自由练习结果保存为个人历史记录并统计个人最佳，**不进入任何公共排行榜**。

### 1.4 模型口径锁定

- **计榜挑战（`mode = 'ranked'`）强制使用服务端公共模型**：
  - 在 `backend/ai.py` 中新增请求级上下文管理器 `use_public_model()`，计榜判题期间临时屏蔽用户个人密钥与个人端点，确保全站所有上榜玩家使用完全一致的模型口径。
  - 若服务端未配置公共模型，仅包含选择题的赛道（如 `bjtu-prob`）仍可正常开局与判分；包含填空题的计榜赛道在概览页与开局前提示公共 AI 状态（若公共 AI 不可用则禁止新开依赖 AI 的计榜局，或在算法无法判定时拒绝结算并保留重试）。
- **自由练习（`mode = 'custom'`）沿用账号 AI 设置**：已配置个人 OpenAI/DeepSeek 模型时使用个人模型，未配置时回退公共模型。
- **算法优先，按需调用**：填空题一律优先执行 `backend/grading.py` 中的 `algorithmic_verdict()`（全角转半角、去 `$` / `\dfrac` 等格式装饰、分数与小数容差 `1e-9` 比对），只有算法无法判定（`None`）时才发起模型调用，显著降低延迟与费用。

---

## 二、作答流程、异常处理与系统边界

### 2.1 单题操作流程与答案解锁时机

每道题采用**同步判题、单向推进**：

**作答 → 提交 → 规则判分 / 同步 AI 判题 → 生命结算 → 解锁并展示参考答案 → 点击「下一题」**

1. **提交前禁止偷看答案**：即使该题此前已在普通练习中解锁过，生存模式页面默认隐藏答案区；且前端不会在未到达下一题时收到任何后续题目与参考答案。
2. **结算后解锁**：选择题立即结算并解锁答案；填空题在服务端完成算法或 AI 判题、写入血量变化后，才在本次响应中一并解锁并展示参考答案与解析。
3. **点击「不会」**：不调用 AI，直接按 `-1.0` 扣血结算，并解锁参考答案供复盘。
4. **常驻结算反馈**：结算后在页面顶部及解析区上方同时以文字和数值常驻提示（例如：`判定正确 · 生命 +0.5 → 当前 8.5 / 10` 或 `AI 判定未通过 · 生命 -1.0 → 当前 7.0 / 10`），不依赖短暂弹窗或纯颜色区分。
5. **每题仅结算一次**：结算完成后本题即锁定，不可撤回或在本轮重做；需二刷时可从复盘页跳转普通练习。

### 2.2 异常处理与防刷约束

本方案**彻底取消阻塞式申诉、暂停与待裁决队列设计**，所有异常均由服务端实时兜底处理：

- **AI 不可用 / 超时 / 限流 / 输出不可解析**：
  - 服务端返回 `200` 及 `{ "available": false, "reason": "..." }`，**不扣血、不计入错误、不解锁参考答案**，保留当前题序号与用户作答内容。
  - 用户可直接点击重试提交，或补充/修改输入格式后重新提交；由于未解锁答案，不存在“偷看答案后重交刷分”的空间。
- **题目下架或版本变更**：
  - 开局时锁定每题的 `problem_version`；提交或切换下一题时服务端核对题目当前状态与版本号。
  - 若题目已下架、被改版（`problems.version` 变化）或被清空有效答案，服务端自动将该题标记为 `voided`（作废），**不扣血、不加血、不计入已结算题数**，并自动推进到下一道有效题目。
- **题目或答案有误的反馈**：
  - 若用户认为题面或参考答案本身有误，直接复用站内既有的题目反馈入口（`problem_feedback`）提交记录，**不暂停或阻塞当前挑战**。
- **防多开与幂等校验**：
  - 每个账号同一时间最多保留 **1 轮** `status = 'active'` 的挑战；存在未完成挑战时，入口优先引导「继续挑战」或先「结束本轮」。
  - 只有 `item.status == 'current'` 且 `seq == run.current_index` 的提交才会执行结算；多标签页并发点击、网络抖动重发均由服务端状态机与数据库事务拦截，绝不重复扣回血。
  - 所有血量、通过数、正确率均在服务端计算，禁止客户端上报分数。
  - 提交接口复用现有 `rate_limits` 限流机制（例如每用户 20 次/分钟）。

### 2.3 与现有学习功能的联动边界

- **错题本**：本轮中判错或点击「不会」的题目，同步写入 `user_mistakes`；答对不自动移出原有错题（维持用户手动标记「已掌握」的既有规则）。
- **答案权限与题解资格**：本轮判题结算后或点击「不会」后写入 `answer_access` 解锁答案；按当前题目版本判定为正确时，授予该题在论坛发布题解的资格（`user_problem_progress` 同步记录，判题来源标注为生存模式）。
- **每日打卡隔离**：生存模式**不替代每日一题，不产生每日打卡**。
- **双向隔离**：用户在普通练习中修改作答、自检改判或移出错题，**不会回写已结算的生存成绩**。

---

## 三、成绩口径与排行榜规则

### 3.1 成绩指标定义

| 指标 | 计算口径 |
| --- | --- |
| 通过题数 | 本轮判为正确的题数（主要成绩） |
| 已结算题数 | 正确 + 错误 + 「不会」的总数（不含 `voided` 作废题） |
| 正确率 | `通过题数 ÷ 已结算题数`（用于同分排序时按原始精确浮点数比较；已结算题数为 `0` 时展示 `—`） |
| 结束生命 | 本轮结束时的剩余生命（`0.0..10.0`） |
| 结束原因 | `hp_zero`（生命归零）/ `exhausted`（本轮候选题全部完成）/ `abandoned`（主动结束） |
| 结算时间 | 服务端确认本轮结束的 UTC 时间（按 `Asia/Shanghai` 换算周期） |

### 3.2 周榜、月榜与总榜规则

- **入榜前置条件**：必须同时满足 `mode = 'ranked'`、`status = 'finished'`、`settled_count >= 1`（一题未做主动放弃不入榜）、`rule_version = 'v1-cb'`。进行中的挑战不提前上榜。
- **统计周期（按 `finished_at` 换算为北京时间 `Asia/Shanghai`）**：
  - **周榜**：本周一 `00:00:00` 至下周一 `00:00:00` 前；
  - **月榜**：本月 1 日 `00:00:00` 至下月 1 日 `00:00:00` 前；
  - **总榜**：当前 `rule_version` 在该赛道下的历史全周期成绩。
  - 跨周/跨月完成的挑战归入结束时间所在周期，不拆分到两个周期。
- **排序与去重**：
  1. `passed_count` 降序（通过题数越多越靠前）；
  2. `passed_count / settled_count` 精确值降序（正确率高者靠前）；
  3. `hp_half` 降序（剩余生命多者靠前）；
  4. `finished_at` 升序（先达成者靠前）。
  - 同一用户在同一个榜单（同赛道 + 同周期）中只保留并展示其最优的一轮成绩，不累加多轮分数。
- **隐私脱敏**：榜单仅返回名次、用户昵称、头像、赛道、成绩指标与结算时间，不暴露邮箱、账号内部状态或私人作答详情。

---

## 四、数据库设计（SQLite 与 Supabase 对齐）

遵循项目双端存储规范：同步更新 `backend/schema.sql`、新增云端迁移 `supabase/migrations/<timestamp>_survival_mode.sql`（开启 RLS，撤销 `public`/`anon`/`authenticated` 全部权限，仅授权 `service_role`，并执行 `notify pgrst`），并在 `backend/store.py` 的 `TABLES`、`JSON_FIELDS`、`BOOL_FIELDS` 中登记新表与字段。

### 4.1 `survival_runs`（挑战主表）

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | `TEXT` | 主键（UUID） |
| `user_id` | `TEXT` | `NOT NULL REFERENCES profiles(id)`，按账号隔离 |
| `mode` | `TEXT` | `NOT NULL CHECK(mode IN ('ranked','custom'))` |
| `track_id` | `TEXT` | `NOT NULL DEFAULT ''`（计榜填赛道 ID，自由练习为空） |
| `track_label` | `TEXT` | `NOT NULL`（开局固化的范围名称快照） |
| `filters` | `JSON / TEXT` | `NOT NULL`（开局筛选条件 JSON 快照） |
| `rule_version` | `TEXT` | `NOT NULL DEFAULT 'v1-cb'` |
| `grading_model` | `TEXT` | `NOT NULL DEFAULT ''`（计榜局记录所用公共模型名） |
| `status` | `TEXT` | `NOT NULL CHECK(status IN ('active','finished'))` |
| `end_reason` | `TEXT` | `NOT NULL DEFAULT ''`（`''` / `'hp_zero'` / `'exhausted'` / `'abandoned'`） |
| `hp_half` | `INTEGER` | `NOT NULL`（当前生命×2，初始 `16`，范围 `0..20`） |
| `max_hp_half` | `INTEGER` | `NOT NULL DEFAULT 20` |
| `current_index` | `INTEGER` | `NOT NULL DEFAULT 0`（当前题目在 `survival_run_items` 中的 `seq`） |
| `total_count` | `INTEGER` | `NOT NULL`（开局锁定的总题数） |
| `passed_count` | `INTEGER` | `NOT NULL DEFAULT 0`（通过题数） |
| `settled_count` | `INTEGER` | `NOT NULL DEFAULT 0`（已结算题数，不含作废） |
| `voided_count` | `INTEGER` | `NOT NULL DEFAULT 0`（作废题数） |
| `started_at` | `TEXT` | `NOT NULL`（ISO UTC） |
| `finished_at` | `TEXT` | 可为空，结束时写入 ISO UTC |
| `updated_at` | `TEXT` | `NOT NULL` |

**索引建议**：
- `UNIQUE INDEX survival_one_active_per_user ON survival_runs(user_id) WHERE status='active'`（在数据库层兜底单账号同时仅一轮活跃）；
- `INDEX survival_leaderboard_idx ON survival_runs(mode, track_id, rule_version, status, finished_at DESC)`；
- `INDEX survival_user_history_idx ON survival_runs(user_id, finished_at DESC)`。

### 4.2 `survival_run_items`（有序题目与逐题结算表）

开局时一次性洗牌并落库本轮全部题目序列，既保证绝对不重复抽题、跨端断点恢复一致，也支撑结束页完整逐题复盘。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | `TEXT` | 主键 `{run_id}:{seq}` |
| `run_id` | `TEXT` | `NOT NULL REFERENCES survival_runs(id) ON DELETE CASCADE` |
| `seq` | `INTEGER` | `NOT NULL`（`0..total_count-1`，带 `UNIQUE(run_id, seq)`） |
| `problem_id` | `TEXT` | `NOT NULL REFERENCES problems(id)` |
| `problem_version` | `INTEGER` | `NOT NULL`（开局时锁定的题目版本号） |
| `problem_type` | `TEXT` | `NOT NULL`（`'choice'` / `'blank'`，预留 `'solution'`） |
| `status` | `TEXT` | `NOT NULL CHECK(status IN ('pending','current','settled','voided'))` |
| `outcome` | `TEXT` | `NOT NULL DEFAULT ''`（`''` / `'correct'` / `'incorrect'` / `'give_up'`，预留 `'partial'`） |
| `hp_delta_half` | `INTEGER` | `NOT NULL DEFAULT 0`（本题生命变化×2，如 `+1`、`-2`、`0`） |
| `hp_after_half` | `INTEGER` | `NOT NULL DEFAULT 0`（结算后剩余生命×2） |
| `submitted_text` | `TEXT` | `NOT NULL DEFAULT ''` |
| `submitted_options` | `JSON / TEXT` | `NOT NULL DEFAULT '[]'` |
| `grading_source` | `TEXT` | `NOT NULL DEFAULT ''`（`''` / `'choice'` / `'algorithm'` / `'ai'` / `'give_up'`） |
| `grading_model` | `TEXT` | `NOT NULL DEFAULT ''`（算法/选项/不会时为空） |
| `score` | `INTEGER` | `NOT NULL DEFAULT 0`（预留扩展：选填 `0/1`） |
| `max_score` | `INTEGER` | `NOT NULL DEFAULT 1`（预留扩展：选填 `1`） |
| `grading_detail` | `JSON / TEXT` | `NOT NULL DEFAULT '{}'`（预留判分依据与明细） |
| `settled_at` | `TEXT` | 可为空，结算或作废时间 |

---

## 五、后端模块与 API 契约（`/api/v1/survival`）

新增独立业务模块 `backend/survival.py`，在 `backend/main.py` 挂载以下 8 个需登录鉴权的接口，并在 `backend/ai.py` 补充 `use_public_model()` 上下文管理器。

| 方法与路径 | 用途 | 核心入参、校验与响应行为 |
| --- | --- | --- |
| `GET /api/v1/survival/overview` | 大厅概览 | 返回 8 条预设赛道配置与实时可判题数、公共 AI 可用状态、当前 `active` 挑战摘要、个人各赛道最佳成绩与最近记录 |
| `POST /api/v1/survival/runs` | 开始新一轮 | 入参 `{mode, track_id, filters}`；校验不存在 `active` 挑战、计榜赛道合法、候选题 `>= 10`；随机洗牌落库 `survival_runs` 与 `survival_run_items`（首题 `current`，其余 `pending`）；返回 `run` 与第 1 题题面（不含答案） |
| `GET /api/v1/survival/runs/active` | 恢复活跃挑战 | 返回当前用户的 `active` `run` 与 `current_index` 对应题目；若当前题已 `settled`（用户结算后尚未点下一题即刷新），附带结算结果与已解锁参考答案 |
| `POST /api/v1/survival/runs/{run_id}/submit` | 提交当前题或点「不会」 | 入参 `{seq, selected_options, text, give_up}`；校验归属、`status='active'`、`seq == current_index`、`item.status == 'current'`、触发限流；核对题目版本与有效答案（不符则作废不扣血）；计榜局切换 `use_public_model()`；同步判题，AI 异常返回 `200 {available:false, reason}` 且不扣血不解锁；结算成功原子更新血量/计数、`hp_half == 0` 自动置 `finished(hp_zero)`，同步错题/答案解锁/题解资格，返回结算详情与参考答案 |
| `POST /api/v1/survival/runs/{run_id}/next` | 进入下一题 | 校验归属、`status='active'`、`hp_half > 0` 且当前题为 `settled` 或 `voided`；顺序推进并自动跳过后续已下架或版本变更的题目（标 `voided`）；若无剩余有效题则结束本轮（`end_reason='exhausted'`），否则返回新 `current` 题面（不含答案） |
| `POST /api/v1/survival/runs/{run_id}/abandon` | 主动结束本轮 | 校验归属且 `status='active'`；置为 `finished`（`end_reason='abandoned'`）；`mode='ranked'` 且 `settled_count >= 1` 时可正常进入榜单统计，0 题放弃不入榜 |
| `GET /api/v1/survival/runs/{run_id}` | 结果页与逐题复盘 | 仅本人可见（他人访问返回 `403`/`404`）；展示结束原因、核心指标、是否入榜、逐题作答与结算详情（未到达的 `pending` 题不泄露答案） |
| `GET /api/v1/survival/leaderboard` | 排行榜查询 | 入参 `track_id`, `period=week\|month\|all`；按北京时间周/月界线筛选，仅统计 `mode='ranked' AND status='finished' AND settled_count >= 1 AND rule_version='v1-cb'`；每人取最优一轮排序，脱敏返回榜单列表及当前用户本榜排名 |

---

## 六、前端页面与交互规划

### 6.1 路由与导航入口

- `frontend/src/App.vue` 侧栏与移动端底栏新增「生存模式」入口（图标使用 `lucide-vue-next` 的 `Flame` 或 `HeartPulse`）。
- `frontend/src/main.ts` 新增路由：
  - `/survival` → `frontend/src/views/Survival.vue`（大厅与排行榜）
  - `/survival/runs/:id` → `frontend/src/views/SurvivalRun.vue`（闯关作答与结束复盘）

### 6.2 `Survival.vue`（大厅与榜单页）

- **活跃挑战横幅**：存在 `active` 挑战时顶部优先显示赛道名、当前血量、已通过题数，以及「继续挑战」「结束本轮」按钮（结束前弹 `ConfirmDialog.vue` 确认）。
- **开始挑战 Tab**：
  - 预设上榜赛道区：展示 8 张赛道卡片（赛道名称、含题型说明、实时可用题数、个人历史最佳、开始按钮）；明确标注“计榜赛道使用公共模型判题”。
  - 自由练习折叠区：复用现有筛选组件（限定标签、年份、题型仅提供选择/填空、知识点），实时展示候选题数，不足 10 题置灰禁用。
- **排行榜 Tab**：
  - 顶部支持切换 8 条预设赛道与「周榜 / 月榜 / 总榜」分段；
  - 展示榜单规则版本号（`v1-cb`）、Top 列表（名次、头像、昵称、通过题数、正确率、剩余生命、结算时间）及“我的排名”固定提示条。

### 6.3 `SurvivalRun.vue`（作答与复盘页）

- **顶部状态栏**：血条进度条 + 精确数值（如 `8.0 / 10`）、已通过题数、当前正确率、计榜/自由标识、「结束本轮」按钮。
- **作答区**：复用 `MarkdownContent.vue`、选择题单行横排样式及填空题输入框；本地草稿按 `账号 + run_id + seq` 隔离暂存，刷新不丢失未提交输入。
- **判题与结算态**：
  - 点击提交后按钮禁用并显示「判题中…」；
  - AI 临时不可用时给出清晰提示（「判题服务暂不可用，未扣生命，请重试」），不扣血、不解锁答案、保留输入；
  - 结算成功后常驻显示文字 + 数值反馈banner，右栏展开参考答案与解析（手机端改为上下排列），显示「下一题」（生命归零时显示「查看本轮结算」）。
- **结束复盘态**：展示结束原因、核心成绩卡片、是否入榜提示、本轮已作答题目列表（支持跳转普通练习复习）以及「再来一轮」「查看排行榜」入口。

---

## 七、开发实施顺序与验收清单

### 7.1 实施顺序

1. **阶段一 · 数据层**：更新 `backend/schema.sql`，新增 `supabase/migrations/<timestamp>_survival_mode.sql` 并同步调整 `backend/store.py` 的表与字段定义。
2. **阶段二 · 后端与离线测试**：在 `backend/ai.py` 实现 `use_public_model()`，新增 `backend/survival.py` 并在 `backend/main.py` 挂载路由；补齐离线 `pytest` 用例（不连真实模型与云端）。
3. **阶段三 · 前端与联调**：完善 `frontend/src/types.ts`、`api.ts`、`App.vue`、`main.ts`，实现 `Survival.vue` 与 `SurvivalRun.vue`，通过 `build`、`format:check` 与 `test:markdown`。
4. **阶段四 · 文档与发布核对**：重新生成 `supabase/release/` 合并 SQL（若项目规范要求），核对生产环境变量 `AI_ALLOW_SERVER_KEY=on` 及公共模型配置后按授权执行迁移与部署。

### 7.2 验收清单

1. **血量与边界**：`8.0` 开局、`10.0` 封顶、`0.0` 立即结束；选择/填空正确 `+0.5`、错误或「不会」`-1.0`；半血整数存储无精度偏差。
2. **赛道与筛选**：8 条预设赛道可用（北交期末仅微积分上、线代、概率论 3 条，不含微积分下）；自由练习支持筛选且候选题 `< 10` 禁止开局；单轮题目不重复、做完全部题目可正常结算结束。
3. **模型口径**：计榜挑战强制走服务端公共模型，即使账号已配个人模型也不越权使用；自由练习按账号设置执行；纯选择赛道在无 AI 时可正常游玩与上榜。
4. **判题与答案权限**：结算成功前绝不解锁答案也不下发后续题目；AI 超时、报错或输出异常时不扣血、不计错、不解锁答案且允许直接重试；题目下架或版本变更自动作废且不扣血。
5. **幂等与防并发**：每账号最多 1 轮活跃挑战；刷新、断网重连、多标签页并发提交只允许同一题结算一次；禁止客户端传入分数或血量。
6. **学习联动隔离**：错题与「不会」正确加入错题本，答对授予题解资格、不自动移出错题；生存模式不触发每日打卡；普通练习重做不回写生存成绩。
7. **排行榜精度**：严格按 `Asia/Shanghai` 划定周/月界线；仅 `ranked` + `finished` + `settled_count >= 1` + `v1-cb` 入榜；同分按精确正确率 → 剩余生命 → 结算时间排序；每人每榜仅保留最好一轮；响应不泄露邮箱或私人作答。
8. **账号隔离与移动端**：跨账号访问活跃局或结果页被拒绝；移动端血条、长公式、选择题与上下对照答案展示不溢出。
