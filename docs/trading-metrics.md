# 交易日志指标与历史公式

## 当前交易统计

按 2026-12-14 工作树中的 [Dashboard 路由](../backend/routers/dashboard.py)核对。最容易混淆的是胜率的分母、持仓数量和账户金额。

| 字段 | 实际计算口径 |
|---|---|
| `realized_pnl` | 累加有效减仓和平仓事件的净盈亏，排除已撤销事件。未关联正式持仓的旧退出批次使用 `TradeBatch.pnl`，已有映射的批次不再重复计入。 |
| `win_rate` | 正盈亏退出次数除以全部退出次数，再乘 100。零盈亏计入分母，无退出时接口返回 0。 |
| `avg_pnl_ratio` | 正盈亏总额除以负盈亏总额的绝对值，无亏损时接口返回 0。字段名容易让人误以为按平均值计算。 |
| `total_trades`、`closed_trades`、`open_positions` | 按持仓计数，排除已作废的持仓。日期过滤使用开仓时间，退出统计使用退出时间。 |
| `journal_balance` | 合计启用且账务可信的 USD 账户日志余额，异常账户另有警告。口径见[记账 ADR](./adr/0002-journal-accounting-posting-contract.md)。 |
| `/api/dashboard/pnl-history` | 按退出日期累计区间内的已实现盈亏。`pnl_percent` 使用启用 USD 账户的初始余额之和作分母，分母为零时返回 0。它不能表示包含入出金和未平仓资产的投资收益率。 |

例如，同一笔持仓分两次减仓后平仓，三次退出中两盈一亏，胜率约为 66.67%，平仓持仓数为 1。手动抄录的[账户净资产快照](./DEVELOPER_GUIDE.md#52-手动账户净资产快照pj-002)不参与这组计算。

[持仓接口](../backend/routers/positions.py)的 `drift_analysis.stop_loss_risk_pct` 衡量成交入场价与计划止损价的相对距离。多头用入场价减止损价，空头相反，除以入场价再乘 100。该值保留方向，不能直接当作账户风险比例。

## 佣金与费用

原有记录的买入价已含手续费，继续按含费价录入时，**手续费栏留空**。价格中已包含的成本随买卖价差计入盈亏，不再另扣，也不计入「单列手续费合计」。旧记录无需补填。

手工开仓、加仓、减仓和平仓只填写本笔价格之外另收的 USD 费用合计。单列费用留空按零计，[表单适配器](../frontend/lib/adapters/trading.ts)将非负金额以十进制字符串提交，最多保留八位小数。

单列的非零费用在成交时进入账本。持仓详情的单列手续费合计包含未平仓部分。[已实现净盈亏](../backend/services/trading_accounting_service.py)按 FIFO 扣除已退出数量分摊的开仓费用和本次退出费用。另记账户费用不会把费用分摊回原成交。

- `GENERIC_BOOTSTRAP` 的 JRN-011/012 upload、preview 与 confirm 已实现。每笔成交的 `commission` 规范为非负金额，非零费用在确认时写入 `TRADE_FEE` posting。
- 未注册 legacy parser 的 `commission` 分支仍只是一项 historical reference，不参与当前 Import 路径。

## 1. 历史公式与使用场景

> 下文保留旧版本的计算思路和原章节编号，供追溯。当前日志看板不提供实时估值、风险调整收益或 AI 分组统计。历史公式不构成新功能的验收条件。

### 1.1 未实现盈亏（Unrealized P&L）

当时用途：
- 首页看板
- 持仓列表 / 详情
- 账户净值估算

基础公式：

\[
Unrealized\ PnL = (P_{current} - P_{entry}) \times Q \times side\_multiplier
\]

其中：
- 多头 `side_multiplier = 1`
- 空头 `side_multiplier = -1`

实现说明：
- 实时价格来自 `MarketDataService`
- 聚合逻辑主要位于 Dashboard 与账户路由

### 1.3 日收益序列（Daily Returns）

基础公式：

\[
R_t = \frac{E_t - E_{t-1}}{E_{t-1}}
\]

其中：
- \(E_t\) 为 `DailySnapshot.total_equity`

实现说明：
- `MetricsService.calculate_daily_returns`
- 作为 Sharpe / Sortino / Calmar / Max Drawdown 的前置数据

### 1.4 最大回撤（Max Drawdown）

基础公式：

\[
Peak_t = \max(E_1, \dots, E_t)
\]

\[
DD_t = \frac{E_t - Peak_t}{Peak_t}
\]

\[
MaxDrawdown = \min(DD_t)
\]

实现说明：
- `MetricsService.calculate_max_drawdown`
- Dashboard 已返回 `max_drawdown`

### 1.5 夏普比率（Sharpe Ratio）

基础公式：

\[
Sharpe = \frac{\bar{R} - R_f}{\sigma_R}
\]

当时实现约束：
- 当时实现使用日收益序列
- 风险自由利率简化处理
- 返回值按年化口径输出

实现入口：
- `backend/services/metrics_service.py`
- `backend/routers/dashboard.py`

### 1.6 索提诺比率（Sortino Ratio）

基础公式：

\[
Sortino = \frac{\bar{R} - R_f}{\sigma_{downside}}
\]

实现说明：
- 仅使用下行波动率
- 已在 Dashboard 返回

### 1.7 Calmar Ratio

基础公式：

\[
Calmar = \frac{Annualized\ Return}{MaxDrawdown}
\]

实现说明：
- 当时通过 CAGR 与 Max Drawdown 组合计算
- 已在 Dashboard 返回

### 1.8 MAE / MFE

定义：
- `MAE`：持仓期间最大不利波动
- `MFE`：持仓期间最大有利波动

基础百分比公式：

\[
MAE\% = \frac{P_{min/max} - P_{entry}}{P_{entry}} \times 100
\]

\[
MFE\% = \frac{P_{max/min} - P_{entry}}{P_{entry}} \times 100
\]

说明：
- 多空方向会影响 `max_price_during_hold` 与 `min_price_during_hold` 的解释
- 当时支持持仓详情展示和 Dashboard 散点图

### 1.9 持仓时间分组绩效

当时用途：
- AI 分析助手 `holding_period`

分桶逻辑：
- 日内 `<1d`
- `1-3d`
- `3-7d`
- `1-2w`
- `2w+`

分组统计输出：
- `count`
- `avg_pnl`
- `total_pnl`
- `win_rate`

---

## 2. 历史部分实现

### 2.1 账户净值（NAV / Total Equity）

基础公式：

\[
NAV = Cash + Market\ Value
\]

说明：
- 当时账户页会根据开放持仓和实时价格估算 `market_value` 与 `total_equity`
- 但没有独立完整的账户级风险表

### 2.2 净敞口（Net Exposure）

基础公式：

\[
NetExposure = \sum s_i \times Q_i \times P_i
\]

说明：
- 当时账户与看板内部已存在市场价值和多空处理逻辑
- 但没有作为独立指标稳定暴露给前端，也没有形成快照表

### 2.5 AI 分析助手中的策略/情绪/检查清单分组指标

当时输出：
- `count`
- `avg_pnl`
- `win_rate`

说明：
- 已用于 `strategy_health`、`emotion_pnl`、`checklist_effect`
- 还没有形成更完整的稳定性指标，如 profit factor、R-multiple 分布

---

## 3. 早期设想

### 3.1 单笔风险（Risk per Trade）

目标公式：

\[
Risk_{money} = |P_{entry} - P_{stop}| \times Q \times M
\]

\[
Risk_{\%} = \frac{Risk_{money}}{Equity}
\]

当时缺口：
- 没有统一持久化字段
- 没有在所有持仓上稳定计算和展示

### 3.2 组合风险 / 账户热度（Portfolio Risk / Heat）

目标公式：

\[
PortfolioRisk = \sum Risk_{money, i}
\]

\[
PortfolioRisk\% = \frac{PortfolioRisk}{Equity}
\]

### 3.3 VaR（Value at Risk）

目标思路：
- 基于历史收益分布或历史模拟法

当时缺口：
- 没有风险时间序列模型
- 没有单独风险快照持久化

### 3.4 相关性矩阵（Correlation Matrix）

目标公式：

\[
Corr(A, B) = \frac{Cov(A, B)}{\sigma_A \sigma_B}
\]

当时缺口：
- 没有相关性持久化表
- 没有稳定的历史价格窗口管理

### 3.5 利润因子（Profit Factor）

目标公式：

\[
ProfitFactor = \frac{Gross\ Profit}{|Gross\ Loss|}
\]

### 3.6 佣金占收益比

目标公式：

\[
CommissionToProfit = \frac{Commission}{Realized\ Profit}
\]

### 3.7 保证金相关指标

包括：
- `margin_used`
- `margin_available`
- `margin_level_pct`

说明：
- 当时账户模型里没有形成完整的保证金交易计算链路
