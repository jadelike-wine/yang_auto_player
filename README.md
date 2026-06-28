# 羊了个羊 — Windows 桌面自动化

这是一个 Windows 桌面自动化实验项目，用于后续识别和操控微信小程序「羊了个羊」的游戏画面。

## 项目结构

```
yang_auto_player/
├── main.py              # 命令行入口
├── config.py            # 全局配置
├── state.py             # 数据模型
├── capture.py           # 窗口查找与截图
├── controller.py        # 鼠标控制
├── logger.py            # 日志初始化
├── calibration_io.py    # 校准数据读写
├── calibrate.py         # 交互式校准工具
├── template_utils.py    # 模板裁剪、标注、统计工具
├── template_capture.py  # 交互式模板采集工具
├── state_builder.py     # 游戏状态构建器
├── state_debug.py       # 状态 debug 标注图
├── vision/              # OpenCV 识别包
│   ├── template_loader.py
│   ├── nms.py
│   ├── opencv_vision.py
│   └── debug_draw.py
├── planner/             # 基础决策器包
│   ├── basic_planner.py
│   ├── tray_simulator.py
│   └── plan_debug.py
├── requirements.txt
├── README.md
├── templates/
└── debug/
```

## 安装依赖

```bash
pip install -r requirements.txt
```

依赖列表：`pyautogui`、`pygetwindow`、`pillow`、`pydantic`、`matplotlib`、`opencv-python`、`numpy`。

---

## 第 1 步：基础 smoke test

```bash
python main.py find-window
python main.py screenshot
python main.py move-test --x 250 --y 400
python main.py click-test --x 250 --y 400
```

## 第 2 步：手动校准

```bash
python calibrate.py
python main.py show-calibration
python main.py screenshot-calibrated
```

## 第 3 步：采集模板

```bash
python template_capture.py
python main.py list-templates
```

## 第 4 步：OpenCV 模板识别

```bash
python main.py recognize
python main.py recognize-image --path debug/screenshots/recognize_source_xxx.png
```

调参：`MATCH_THRESHOLD`（0.78）、`TRAY_MATCH_THRESHOLD`（0.75）、`NMS_DISTANCE_PX`（18）。

---

## 第 5 步：构建游戏状态

从识别结果构建更高层的游戏状态，包括可点击判断和槽位分析。

### 实时截图并构建状态

```bash
python main.py state
```

### 对已有截图构建状态

```bash
python main.py state-image --path debug/screenshots/state_source_xxx.png
```

### 输出内容

- `board_tiles`：识别到的牌区牌，每张包含 kind、confidence、坐标、clickable 标记。
- `clickable_tiles`：基础几何判断为可点击的牌（board_tiles 的子集）。
- `tray`：底部槽位从左到右的 kind 列表。
- `empty_slots`：剩余槽位数 = `TRAY_CAPACITY(7)` - `len(tray)`。
- `status`：`playing`（有空位）或 `maybe_lost`（槽位已满）。

### 可点击判断规则

当前为基础版几何遮挡判断：

1. 置信度低于 `CLICKABLE_MIN_CONFIDENCE`（0.70）的牌不可点击（`low_confidence`）。
2. 如果牌 A 被牌 B 的矩形重叠面积足够大（`overlap_ratio >= COVER_OVERLAP_RATIO`），且 B 的置信度不低于 A，则 A 不可点击（`covered_by:<B.id>`）。
3. 其余牌标记为可点击。

### debug 标注图

`debug/annotated/state_*.png`：绿色粗框=可点击、红色细框=被遮挡、橙色框=tray、红/蓝大框=区域边界。

### 调参建议

- 很多可点击牌被误判不可点：降低 `COVER_OVERLAP_RATIO`（默认 0.18）。
- 底层牌被误判可点击：提高 `COVER_OVERLAP_RATIO`。
- 本阶段 clickable 判断只是基础版，后续会迭代。

---

## 第 6 步：基础 Planner

从游戏状态出发，为每个可点击牌打分，推荐最优的下一步操作。本阶段只输出建议，不自动点击。

### 实时截图并规划

```bash
python main.py plan
```

### 对已有截图规划

```bash
python main.py plan-image --path debug/screenshots/plan_source_xxx.png
```

### 输出内容

- `recommendation.status`：`ok`（有推荐）、`no_clickable_tiles`（无牌可点）、`maybe_lost`（槽位已满）、`no_safe_move`（无安全操作）。
- 推荐 tile 的 kind、中心坐标、score。
- `reasons`：打分理由列表，方便调试和调参。
- `tray_before` / `tray_after_preview`：操作前后槽位预览。
- `would_clear`：本步是否触发三消。

### 打分规则

优先策略（加分）：

1. 槽位已有 2 个同类 → `SCORE_IMMEDIATE_MATCH`（120），点击即可三消。
2. 槽位已有 1 个同类 → `SCORE_SINGLE_IN_TRAY`（35）。
3. 可点击区同类牌多 → 每张 `SCORE_VISIBLE_SAME_KIND`（8）。
4. 高置信度 → `SCORE_HIGH_CONFIDENCE_BONUS`（10）。

惩罚策略（减分）：

1. 引入新图案 → `PENALTY_NEW_KIND`（25）。
2. 槽位快满且不能三消 → `PENALTY_LOW_EMPTY_SLOTS`（80）。
3. 操作后槽位多样性高 → `PENALTY_TRAY_DIVERSITY`（12 × diversity）。
4. 操作导致溢出 → `PENALTY_MAYBE_LOST`（9999）。

### 调试建议

- 先看 terminal 输出的 `reasons`，理解为什么推荐这张牌。
- 再看 `debug/annotated/plan_*.png` 中金色 BEST 框是否合理。
- planner 太保守：降低 `PENALTY_LOW_EMPTY_SLOTS`。
- 总是引入新图案：提高 `PENALTY_NEW_KIND`。
- 三消优先级不够：提高 `SCORE_IMMEDIATE_MATCH`。
- 本阶段不会自动点击，只是建议下一步。

---

## 第 7 步：安全单步执行

从实时截图到点击再到状态验证的完整单步流程，默认需要用户确认，只执行一步。

### 默认模式（需要确认）

```bash
python main.py step-once
```

流程：
1. 实时截图 → 识别 → 构建 GameState
2. Planner 给出推荐
3. 打印推荐摘要（kind、坐标、score、would_clear、reasons）
4. **等待用户输入 `y` 确认**，否则取消
5. 点击后等待 `STEP_AFTER_CLICK_SLEEP_SECONDS`（0.45s）
6. 再次截图 → 识别 → 构建 after 状态
7. 对比前后状态变化，输出验证结果

### dry-run 模式（只看推荐，不点击）

```bash
python main.py step-once --dry-run
```

只执行截图、识别、状态构建、planner 推荐、保存 plan debug 图，不点击鼠标。
返回 `executed=False, validation_message="dry run"`。

### 跳过确认模式（谨慎使用）

```bash
python main.py step-once --yes
```

跳过确认，直接点击 planner 推荐。**仍然只执行一步。**
适合在调试稳定后临时使用，请勿在无人看管时运行。

### 输出摘要字段

| 字段 | 说明 |
|---|---|
| `executed` | 是否实际执行了点击 |
| `confirmed` | 是否经过用户确认 |
| `clicked_tile_kind` | 点击的牌种类 |
| `clicked_image_point` | game_region 内坐标 |
| `clicked_screen_point` | 屏幕绝对坐标 |
| `before_tray` / `after_tray` | 点击前后槽位 |
| `state_changed` | 状态是否明显变化 |
| `validation_message` | 验证结论或取消原因 |
| `before_screenshot_path` | before 截图路径 |
| `after_screenshot_path` | after 截图路径 |
| `plan_debug_path` | plan debug 标注图 |
| `after_state_debug_path` | after 状态标注图 |

### 调试建议

如果 `state_changed=False`，可能原因：

- **可点击判断误判**：牌实际被遮挡但被判为可点
- **坐标偏移**：calibration 不准，重新运行 `python calibrate.py`
- **微信窗口移动**：窗口位置变了，重新校准
- **游戏动画还没结束**：增大 `STEP_AFTER_CLICK_SLEEP_SECONDS`
- **模板识别不稳定**：重新采集模板或调整 `MATCH_THRESHOLD`

---

## 第 8 步：自动多步循环

基于 `step-once` 的自动多步循环，连续执行截图 → 识别 → 规划 → 点击 → 验证，直到达到 `max_steps` 或遇到停止条件。

### 默认模式（每步确认）

```bash
python main.py auto-play
```

流程：
1. 校验 `max_steps`（必须 > 0，超过 300 自动截断）
2. 每步调用 `StepExecutor.run_once(confirm=True)`
3. 每步打印执行结果摘要
4. 遇到以下条件自动停止：
   - 用户取消 (`user_cancelled`)
   - 无推荐 (`no_recommendation`)
   - 槽位已满 (`maybe_lost`)
   - 状态无变化 (`no_state_change`)
   - 发生异常 (`exception`)
   - 跑满 `max_steps` (`completed_max_steps`)
5. 最终保存一份 `AutoPlaySummary` JSON 到 `debug/logs/`

### 跳过确认模式（谨慎使用）

```bash
python main.py auto-play --yes
```

跳过每一步确认，自动执行。仍然受 `max_steps` 限制。

### 自定义步数和延迟

```bash
python main.py auto-play --max-steps 50
python main.py auto-play --delay 0.5
python main.py auto-play --yes --max-steps 100 --delay 0.2
```

### 停止原因 (`stop_reason`)

| stop_reason | 说明 |
|---|---|
| `completed_max_steps` | 正常跑满 max_steps |
| `user_cancelled` | 用户在某步取消了确认 |
| `no_recommendation` | Planner 无推荐（no_clickable_tiles / no_safe_move） |
| `maybe_lost` | 槽位已满 |
| `no_state_change` | 点击后状态无变化（自动停止防误点） |
| `exception` | 某步抛异常 |
| `invalid_max_steps` | max_steps <= 0，不执行任何步骤 |

### 输出摘要字段

| 字段 | 说明 |
|---|---|
| `started_at` / `ended_at` | 开始/结束时间 |
| `max_steps` | 设定的最大步数 |
| `total_steps_attempted` | 尝试执行的步数 |
| `total_steps_executed` | 实际点击的步数 |
| `stop_reason` | 停止原因 |
| `final_status` | 最终游戏状态 |
| `final_tray` | 最终槽位 |
| `summary_path` | 摘要 JSON 路径 |
| `results` | 每步的 `StepExecutionResult` 列表 |

### 安全说明

- auto-play **不是无限循环**，始终受 `max_steps` 限制。
- 默认每一步都要求确认。
- `--yes` 会跳过确认，**谨慎使用**。
- 鼠标移动到屏幕左上角可通过 pyautogui FAILSAFE 中断。
- 如果出现 `state_changed=False`，程序会自动停止，避免连续误点。
- 如果微信窗口移动，必须重新 `python calibrate.py`。
- 本阶段仍然只用 BasicPlanner，不是 Beam Search。

### 调试说明

- 每一步会保存 before/after 截图、plan debug、after state debug。
- 总结 JSON 保存在 `debug/logs/auto_play_*.json`。
- 如果 `stop_reason=no_state_change`，优先检查：
  - 校准是否失效
  - 推荐牌是否真的可点
  - 是否点击到了遮挡牌
  - 状态识别是否稳定
- 如果 `stop_reason=no_recommendation`，优先检查：
  - 模板是否足够
  - clickable 判断是否过保守
  - planner 惩罚是否过高

---

## 第 9 步：Beam Search Planner

在 BasicPlanner 基础上新增 Beam Search 规划器，模拟未来多步槽位变化，选择更稳的第一步。

### 使用方式

```bash
python main.py plan --planner beam
python main.py plan-image --path debug/screenshots/xxx.png --planner beam
python main.py step-once --planner beam
python main.py auto-play --planner beam --yes --max-steps 50
```

### Planner 类型

| 类型 | 说明 |
|---|---|
| `basic` | 默认，一步启发式打分（贪心） |
| `beam` | 模拟未来 depth 步槽位变化，用 Beam Search 选第一步 |

默认 planner 为 `basic`，不带 `--planner` 时行为不变。

### 工作原理

Beam Search Planner 会：
1. 从当前 `clickable_tiles` 出发，枚举候选点击
2. 模拟点击后的槽位变化（三消、对子、新图案等）
3. 递归展开 depth 步，保留得分最高的 beam_width 条路径
4. 选择最优路径的第一步作为推荐

**重要限制**：Beam Search 只模拟当前可见的 clickable tiles，不预测隐藏牌。每次实际点击后仍会重新截图识别再重新规划。

### 打分参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `BEAM_SEARCH_DEPTH` | 4 | 搜索深度 |
| `BEAM_SEARCH_WIDTH` | 20 | 每层保留路径数 |
| `BEAM_SEARCH_MAX_BRANCHES` | 40 | 每层最大候选数 |
| `BEAM_SCORE_CLEAR` | 160 | 三消奖励 |
| `BEAM_PENALTY_OVERFLOW` | 10000 | 溢出惩罚 |
| `BEAM_PENALTY_DEAD_END` | 500 | 死路惩罚 |
| `BEAM_MIN_ACCEPTABLE_SCORE` | -500 | 最低可接受分数 |

### 输出字段

Beam Search 会在 `MoveRecommendation` 中输出额外字段：
- `planner_type`: `"beam"`
- `beam_path`: 完整路径（每步的 kind、score_delta、tray_after）
- `candidate_count`: 搜索的总候选数
- `searched_depth`: 实际搜索深度

### 调试建议

- 如果 beam 太慢，调低 `BEAM_SEARCH_DEPTH`、`BEAM_SEARCH_WIDTH` 或 `BEAM_SEARCH_MAX_BRANCHES`
- 如果 beam 太保守，调整 `BEAM_MIN_ACCEPTABLE_SCORE` 或惩罚项
- `plan debug` 图会显示 `planner=beam` 和路径预览

---

## 第 10 步：失败诊断与报告

auto-play 结束后，可以运行诊断命令自动分析运行结果，找出失败原因。

### 诊断最近一次运行

```bash
python main.py diagnose-latest
```

自动查找 `debug/logs/` 下最新的 `auto_play_*.json` 并分析。

### 诊断指定运行

```bash
python main.py diagnose-run --path debug/logs/auto_play_xxx.json
```

### 报告内容

报告保存到 `debug/logs/diagnosis_*.md`，包含：

| 部分 | 说明 |
|---|---|
| Summary | 基本信息：停止原因、步数、最终状态 |
| Key Findings | 按 severity 分组的问题列表 |
| Step Timeline | 每步的表格摘要 |
| Debug Files To Inspect | 需要查看的截图和标注图路径 |
| Tuning Suggestions | 根据发现自动给出的调参建议 |

### 诊断能力

诊断会检测以下问题：

- **无推荐** — planner 无法生成建议
- **无状态变化** — 点击后状态未改变
- **槽位已满** — tray 达到容量上限
- **识别波动** — tile/clickable 数量剧烈变化
- **槽位溢出** — tray 长度超过 7
- **用户取消** — 用户中断了操作
- **异常** — 运行中抛出了异常

### 说明

- 诊断只分析已有 JSON，不会点击鼠标或截图
- 诊断不依赖 cv2，在没有 OpenCV 的环境中也可以运行

---

## 第 11 步：道具按钮策略

通过已校准的屏幕坐标点击游戏界面上的道具按钮（撤销、洗牌、移除），在卡住时尝试恢复。

### 使用前提

使用道具前，`calibrate.py` 必须设置 `undo_button`、`shuffle_button`、`remove_button`。
运行 `python calibrate.py` 并按提示点击对应按钮。

### 使用方式

```bash
python main.py step-once --tools
python main.py step-once --tools --tool-dry-run
python main.py auto-play --planner beam --yes --max-steps 50 --tools
python main.py auto-play --planner beam --yes --max-steps 50 --tools --tool-dry-run
```

### 默认行为

- **默认不开启道具**：不带 `--tools` 时行为与第 10 步一致。
- **开启后**：卡住时自动选择道具，但受次数限制。
- **道具点击无需额外确认**：由策略自动决定。

### 道具选择策略

| 触发条件 | 优先选择 | 其次 | 最后 |
|---|---|---|---|
| `maybe_lost` | remove | shuffle | undo |
| `no_recommendation` | shuffle | remove | undo |
| `no_state_change` | undo | shuffle | — |
| tray 长度 >= 6 | remove | — | — |

### 次数限制

| 参数 | 默认值 | 说明 |
|---|---|---|
| `TOOL_MAX_UNDO_PER_RUN` | 2 | 每轮最多撤销 2 次 |
| `TOOL_MAX_SHUFFLE_PER_RUN` | 1 | 每轮最多洗牌 1 次 |
| `TOOL_MAX_REMOVE_PER_RUN` | 1 | 每轮最多移除 1 次 |
| `TOOL_MAX_TOTAL_PER_RUN` | 3 | 每轮道具总次数 |

### 安全说明

- 未校准的按钮绝不点击。
- 开启 `--tool-dry-run` 只选择道具，不点击。
- 鼠标 failsafe 继续保持开启。
- 如果按钮位置不准，重新运行 `python calibrate.py`。
- 道具次数用尽后，程序按原逻辑停止或继续。

---

## 第 12 步：TBox 视觉智能体兜底识别 dry-run

通过 TBox 对话型智能体分析游戏画面，与 OpenCV 结果对照，帮助调参。

### 安装依赖

```bash
pip install tboxsdk
```

### 设置环境变量

Windows PowerShell:
```powershell
$env:TBOX_AUTHORIZATION="你的百宝箱 token"
$env:TBOX_APP_ID="你的智能体 app_id"
$env:TBOX_USER_ID="yang_auto_player_local"
```

CMD:
```cmd
set TBOX_AUTHORIZATION=你的百宝箱 token
set TBOX_APP_ID=你的智能体 app_id
set TBOX_USER_ID=yang_auto_player_local
```

### 运行

```bash
python main.py tbox-check
python main.py tbox-check-image --path debug/screenshots/xxx.png
```

可选多轮会话：
```bash
python main.py tbox-check --conversation-id <conversation_id>
```

### 说明

* TBox 结果只用于对照，不参与点击。
* 如果 tray 不一致，优先检查 tray_region、模板、阈值。
* 如果 clickable 数量差异大，检查遮挡判断和模板识别。
* 如果 TBox parse_error，查看 `debug/logs/tbox_raw_response_*.txt`。
* 不要把 TBox token 写进代码或提交到仓库。
* 使用图片能力前，TBox 智能体需要配置可处理多模态图片的模型或插件。

---

## 第 13～15 步：增强功能

### A. TBox 兜底状态修正（第 13 步）

当 OpenCV 识别质量差时，自动调用 TBox 视觉智能体作为备用，构造 GameState 供 planner 使用。

```bash
python main.py plan --planner beam --vision tbox-fallback
python main.py step-once --planner beam --vision tbox-fallback
python main.py auto-play --planner beam --vision tbox-fallback --yes --max-steps 20
```

- **默认 vision=opencv**：不调用 TBox，与之前行为一致。
- **vision=tbox-fallback**：仅在 OpenCV 质量差时触发 TBox。
- 兜底报告保存到 `debug/logs/tbox_fallback_*.json`。

### B. 配置预设（第 14 步）

三档预设，影响识别、planner、beam、道具、fallback 等参数。

```bash
python main.py plan --planner beam --vision tbox-fallback --preset safe
python main.py step-once --planner beam --vision tbox-fallback --preset balanced
python main.py auto-play --planner beam --vision tbox-fallback --preset safe --yes --max-steps 30 --tools --replay
```

| 预设 | 特点 |
|---|---|
| `safe` | 高阈值、保守惩罚、少道具，适合调试初期 |
| `balanced` | 默认值，与不带 --preset 行为一致 |
| `aggressive` | 低阈值、激进策略、更多道具，适合模板稳定后 |

### C. HTML 回放报告（第 15 步）

读取 auto_play summary，生成 HTML 回放报告。

```bash
python main.py replay-latest
python main.py replay-run --path debug/logs/auto_play_xxx.json
python main.py auto-play --replay --yes --max-steps 20
```

报告保存到 `debug/logs/replay_*.html`，包含每一步截图、tray、点击信息。

### 组合示例

```bash
python main.py auto-play --planner beam --vision tbox-fallback --preset safe --yes --max-steps 30 --tools --replay
```

---

## 安全说明

- **pyautogui failsafe 已开启**：将鼠标移到屏幕左上角 (0, 0) 即可立即中断程序。
- `click-test` 命令需要用户手动确认。
- 第 5 步只做状态构建，不会自动点击或执行游戏策略。
- 第 6 步只做决策建议，不会自动点击。
- 第 7 步 `step-once` 默认需要确认，只执行一步。
- 第 8 步 `auto-play` 始终受 `max_steps` 限制，不是无限循环。
- 第 12 步 `tbox-check` 只截图和对比，不点击鼠标。
- 第 13 步 `vision=tbox-fallback` 只生成备用 GameState，不直接点击。

## 下一步计划

- 增加 MCTS（蒙特卡洛树搜索）规划器
- 增加深度学习模型辅助决策
