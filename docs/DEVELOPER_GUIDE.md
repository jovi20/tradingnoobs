# Trading Noobs 当前代码库指南

2026-12-19 按 `dev` 工作树核对，包含 PJ-006 决策日志第一刀、默认关闭的日线价格证据窄能力、个人版与 Finhub 阶段一/二改动。

本指南维护当前实现与 JOURNAL Beta 可用范围。历史设计与当前文档的分工见[文档索引](./README.md#维护规则)。

## JOURNAL Beta release boundary

> 默认配置为 `JOURNAL_BASELINE`。核对[机器发布契约](../backend/app_config/journal_beta_v1.json)、[账务契约](../backend/app_config/journal_accounting_v1.json)、[路由注册](../backend/main.py)和[估值请求模型](../backend/valuation_schemas.py)。开发进度见[任务清单](./TODO.md)。

| 记录内容 | 当前支持范围 | 需要区分的口径 |
|---|---|---|
| 交易与资金 | `TRADING_JOURNAL_BETA_V1` 支持 USD 计价的美股、基金和加密现货，组合为 `STOCK/FUND + US + SPOT` 或 `CRYPTO + CRYPTO + SPOT`。 | 期初资金与期初持仓不同。期初持仓、港股/HKD、USDT 成交、期权和账户间转移尚未开放。 |
| 日志余额 | `journal_balance` 汇总账本分录，见[记账规则](./adr/0002-journal-accounting-posting-contract.md)。 | 成交本金不进入日志余额，不能据此推算券商现金或账户净资产。 |
| [手动账户快照](#52-手动账户净资产快照pj-002) | 允许 USD、HKD、USDT 估值，按原币汇总。 | 例如，能抄录以 USDT 显示的账户总额，仍不能用 USD 代替 USDT 记录成交。 |
| [决策日志与周检](#55-决策日志第一刀与日线价格证据pj-006) | 支持冲动记录（逆向一问、冷静期、只读镜像）、复核与成交关联、手动填价兜底、零成交周检、唯一活跃改进项与 JSON 导出（`/api/decisions`）。 | 决策表只追加修订，不写 `TradingPosition / PositionEvent / AccountLedgerEntry` 或 `AccountValuationSnapshot`，不进入时间线金额；港股/期权/USDT 成交仍记为“已执行、待关联”。 |

- `BROKER_SYNC`、`MARKET`、`AI_INSIGHTS`、`PDF_EXPORT`、`RISK_CARDS`、`OPEN_REGISTRATION` 和 `DECISION_PRICE_EVIDENCE` 当前均为 `DISABLED / DEFERRED`。对应 API、导航、设置、凭据写入和 job/outbox producer 不属于 JOURNAL Beta 可用面。
- 个人版部署另挂载了本人手动发起的 AI 比较入口 `/api/personal/ai/*`。它不在 JOURNAL Beta OpenAPI 中，也不打开 `AI_INSIGHTS`，见[个人版 AI 比较入口](#54-个人版-ai-比较入口)。
- 可选能力必须同时满足外部 deployment allowlist 和数据库 runtime rollout；缺失部署 allowlist 时 ceiling 为空。数据库配置不能扩大 ceiling。
- JOURNAL Beta 不执行 Broker 网络同步，不读取或要求 Broker、行情或 LLM 凭据。PJ-006 的日线价格证据（`DECISION_PRICE_EVIDENCE`）已作为默认关闭的独立窄能力实现：在 JOURNAL Beta 中默认关闭（`/api/decision-price-evidence/*` 返回 `404 FEATURE_DISABLED`，不进入 baseline OpenAPI，`decision_price` 队列不被认领），不属于 JOURNAL Beta 默认可用面；启用时也不打开 `MARKET`，价格不进入账本、盈亏、净资产快照或时间线，个人版开启条件见[5.5 决策日志第一刀与日线价格证据](#55-决策日志第一刀与日线价格证据pj-006)。
- `IBKR_FLEX_XML_V1` 是 `JRN-013` 至 `JRN-015` 的本地文件 adapter，不是在线 Broker Sync。JRN-013 的 source schema、安全 parser、preview、上传编排与 evidence-first API 已实现，但 evidence manifest 仍为 `UNVERIFIED`；`POST /api/positions/import/ibkr-flex/upload` 在 staging 前返回 `404 FEATURE_DISABLED`，前端不展示入口。canonical 增量确认和 correction replay 仍等待 JRN-014/015。
- `GENERIC_BOOTSTRAP` 已完成 JRN-011/012 upload、preview 和一次性 canonical confirm。永久 confirm 幂等与单事务 replay 已开放。Preview 不写 position/event/ledger。非空 confirm 只接受符合条件的 `CLEAN` 账户并原子转为 `MANUAL`。确认时提供 `Idempotency-Key`、会话和所选行 ID，详见[通用导入模板](./import-template.md)。
- `OPEN_REGISTRATION` 继续关闭；`/register` 与 `/api/auth/register` 只承担 invite-only onboarding。管理员创建一次性、限时、哈希存储且受审计的邀请码，注册必须提交有效 IANA 时区。两者不能被解释为开放注册。
- [Mac 个人日志](../README.md#mac-个人日志)在独立空库中通过本机终端创建首位普通用户，校验时区并记录审计事件。没有新增 HTTP 注册入口。数据库使用私有 Unix socket，启动器只消费 `derived` 队列。

---

## 1. 文档约定

文档索引、阅读顺序、各文档用途和归档说明统一维护在 [docs/README.md](./README.md)，此处不重复。

---

## 2. 当前技术栈

具体版本以 `frontend/package.json`、`backend/requirements-ci.lock.txt`、`.node-version`、`.python-version` 为准，本表不记录补丁版本号。

| 层级 | 当前实现 |
|------|----------|
| 前端 | Next.js 16, React 19, TypeScript 5, Tailwind CSS 3, React Query 5 |
| 图表 | 内部 SVG renderer；前端已建立 `chart.v1` schema、`ChartFrame`、freshness/trust 包装，`recharts` 依赖已移除 |
| 后端 | FastAPI, SQLAlchemy, Pydantic |
| 数据库 | 开发默认 SQLite，部署默认 PostgreSQL |
| 迁移 | Alembic revision chain 是主迁移路径；开发启动仍有受保护的 schema bootstrap |
| 异步与派生 | 本地 DB job worker、outbox relay、idempotency、business lock、derived timeline snapshot |
| 外部服务 | Provider/LLM adapter 代码仍存在，但 JOURNAL Beta 不调用外部 Broker、行情或 LLM 服务，也不要求其凭据。个人版部署的手动 AI 比较入口见 [5.4](#54-个人版-ai-比较入口) |
| 部署 | Docker Compose + Caddy；同机 main/dev 并行部署见 [vps-dev-parallel-deployment.md](./vps-dev-parallel-deployment.md) |
| 可观测性 | `X-Request-ID`、`X-Response-Time-Ms`、统一错误 `error.code/message/request_id/status_code` envelope、`tradingnoobs.*` 结构化日志 helper |

---

## 3. 关键目录

| 路径 | 职责 |
|------|------|
| `backend/main.py` | 后端入口，注册 FastAPI router，并在 lifespan 中执行受控 schema bootstrap |
| `backend/alembic/` | Alembic 配置与迁移链 |
| `backend/routers/` | API 路由层；部分 Broker/Market/Insights 等 optional router 代码为 `DISABLED / DEFERRED`，不能据此判断 Beta 可达性 |
| `backend/services/` | 业务逻辑层，包含 truth sync/accounting、job/outbox/idempotency、chart schema；provider、AI、risk、PDF 代码不属于当前 Beta 可用面 |
| `backend/models.py` | SQLAlchemy 模型集中定义处 |
| `backend/schemas.py`、`backend/valuation_schemas.py`、`backend/decision_schemas.py`、`backend/decision_price_schemas.py` | Pydantic 请求与响应模型，交易、账户估值、决策日志与价格证据分别校验 |
| `frontend/app/` | Next.js App Router 页面入口 |
| `frontend/components/` | 页面级与领域组件，包括 timeline/dashboard/lifecycle/admin/ui primitives |
| `frontend/lib/api/`、`frontend/lib/api.ts` | 请求基础设施、领域接口与兼容导出 |
| `frontend/lib/read-models.ts` | 手写读模型类型 |
| `frontend/lib/adapters/` | 前端 read-model/domain adapter 层 |
| `docs/superpowers/plans/` | 个人版计划和历史证据，见[计划索引](./superpowers/plans/README.md) |
| `docs/superpowers/specs/` | 早期架构和交互设计参考 |

---

## 4. 当前运行时结构

后端 JOURNAL Beta 核心 API 面：
- `/api/auth`
- `/api/accounts`
- `/api/account-valuations`：手动账户净资产观察、原币小计、修订历史与 JSON 导出；详见下文的账户快照边界。
- `/api/accounts/{account_id}/transactions`
- `/api/positions`：兼容持仓及批次读取。新建仓位调用 [`create_truth_native_open`](../backend/services/truth_native_open_service.py)，在同一事务写入正式交易与旧表投影，返回 `truth_position_public_id`。已有 legacy 行缺少 canonical truth 时，`GET /api/positions/{id}/truth-lifecycle` 只返回 not-found，不得在读取中触发 backfill、flush 或 commit；迁移必须由后续显式受审计流程执行。普通产品面上的 legacy review `PATCH /api/positions/{position_id}`、position hard delete `DELETE /api/positions/{position_id}`、batch create `POST /api/positions/{position_id}/batches` 以及 batch edit/delete `PATCH|DELETE /api/positions/batches/{batch_id}` 全部 fail-closed：对 owner 已验证且资源存在的请求稳定返回 `409`，不因 truth lifecycle 是否存在而改变。任何 `X-Migration-Fallback` header 或历史 token 都不能绕过；`X-Migration-Fallback` 不在 OpenAPI 中且不能授予迁移权限。受审计的 admin/CLI migration namespace 尚未实现，不能用隐藏 query/header 代替。
- `/api/trading-positions`：truth lifecycle、允许的 truth trade event write、同币种 dividend、latest active trade-event reversal 和 whole-position void；reversal/void 都要求永久 `Idempotency-Key`、reason，并保存 actor/request ID。whole-position void 逆序追加补偿事实、保留原事件和 ledger，canonical 状态变为 `VOID`，释放同方向 financially-open 槽位并从交易统计排除。`manual adjustment` 兼容路径在 Beta 稳定拒绝且不写事实。
- `/api/timeline/home`：Timeline 首页 read model，默认 `SNAPSHOT_ONLY`，由 `DerivedTimelineSnapshot` 驱动；optional AI artifact feed 不属于当前 Beta 可用面。
- `/api/decisions`：PJ-006 第一刀决策日志核心接口（冲动记录与版本修订、复核与有效成交关联、过期一键归档、成交候选 `/trade-candidates`、手动填价兜底、冲动只读镜像 `/mirror`、零成交周检与恢复、唯一活跃改进项以及 `decision-journal.v1` JSON 导出 `/export`）；依赖已确认的用户 IANA 时区，进入 JOURNAL Baseline OpenAPI，所有写接口要求永久 `Idempotency-Key` 并只追加写入，不修改 `TradingPosition / PositionEvent / AccountLedgerEntry / AccountValuationSnapshot`。详见 [5.5](#55-决策日志第一刀与日线价格证据pj-006)。
- `/api/research`：Finhub（本人的研究仓库，不是 TN 旧行情商 Finnhub）只读研究代理（`/api/research/index`、`/api/research/briefs/{brief_id}`，无状态内存 ETag 短缓存，凭据仅从受管环境变量读取；不可用或未配置时降级展示原站入口且不阻塞时间线与记账），以及阶段二本人归属的研究关联与盘后核对接口（`/api/research/positions/{id}/links`、`/api/research/links/{id}`、`/api/research/checks`、`/api/research/checks/{id}`、`/api/research/cross-review/preview`）；关联与核对数据仅保存在独立表中，绝不回写 `TradingPosition`、`PositionEvent` 金融字段、`AccountLedgerEntry` 或 `AccountValuationSnapshot`，交叉复盘预览自动剔除账户名、券商、资产余额与凭据。数据模型与已知技术债见 [5.3](#53-finhub-研究关联与盘后核对阶段二)。
- `/api/dashboard`
- `/api/admin/jobs`
- `/api/admin/ops/backups`
- `/api/admin/users/{user_public_id}/promote`
- `/api/admin/users/{user_public_id}/reset-password`
- `/api/strategies`
- `/api/daily`
- `/api/journal`
- `/api/settings`

源码中仍可见 Broker Sync、Market、Insights/AI、PDF export、risk cards、open registration、provider credential 以及默认关闭的 `/api/decision-price-evidence/*` 路径；它们都是 `DISABLED / DEFERRED` optional surfaces，不属于 JOURNAL Beta 默认可调用 API 清单，也不得出现在 JOURNAL Beta OpenAPI、默认导航或普通设置中。

普通用户设置仅保留主题、涨跌色和 USD 展示币种，不接受 Flex Query/Token、Broker API key、行情 key 或 LLM 配置。平台 secret 只能进入加密 `IntegrationCredential` 或受管环境，`SystemSetting`/`PlatformSetting` 的明文 secret key 写入稳定拒绝。

Owner/tenant 边界遵循同一合同：普通 API 对非当前用户的 public ID、内部 ID 和嵌套资源稳定返回 `404`，响应不得泄露资源内容且不得产生写入副作用。`Position / TradingPosition / PositionEvent / AccountLedgerEntry` 必须同时满足自身 `user_id`、账户 owner、可选策略 owner、父持仓和事件关联；任何不一致都 fail-closed，不能只信任子表自身的 `user_id`。`IdempotencyKey` 以 `(user_id, scope, key)` 唯一，system-owned key 由独立 partial unique index 约束；同一 client key 可由不同用户独立使用，同一用户的并发首次请求必须串行化。管理员当前没有隐式跨 owner journal CRUD 通道；未来若增加，必须使用独立路由并写安全审计。新建 Import/source/reconciliation 等 owner-scoped 模型时，必须扩展 `backend/tests/test_jrn004_owner_boundaries.py` 的 `OwnerBoundaryProbe` 两用户交换矩阵，不能把尚不存在的模型宣称已验证。

前端当前主要页面：
- `/`：默认重定向到 `/timeline`。
- `/timeline`：Timeline / Review Inbox 决策工作台（顶部含 Finhub 最新研究只读卡片与“记冲动”入口）。
- `/decisions`、`/decisions/new`、`/decisions/weekly`、`/decisions/[id]`：PJ-006 第一刀决策日志（逆向一问与冲动记录、只读镜像、冷静期复核与成交关联、手动填价兜底、按能力门控的系统日线价格证据、零成交周检与唯一活跃改进项）。手机底部导航用“决策”替换“日历”以维持 5 项，`/daily` 保留在桌面侧栏、命令面板与直链中。
- `/research`、`/research/[id]`：Finhub 研究归档列表、筛选、判断与独立核对详情、全文阅读及盘后执行核对（支持零成交核对与脱敏交叉复盘预览）。
- `/assets`：账户净资产快照、原币小计、历史修订与 JSON 导出。
- `/dashboard`：从资产页和快捷跳转进入的[交易统计](./trading-metrics.md)。
- `/positions`
- `/positions/new`
- `/positions/import`：JRN-011/012 持久 upload/preview 与一次性 canonical confirm。
- `/positions/[id]`
- `/positions/[id]/add-batch`
- `/admin/jobs`
- `/admin/ops`
- `/settings`
- `/settings/accounts/[id]`
- `/strategies`
- `/daily`
- `/login`
- `/register`：一次性邀请码注册，必须明确选择 IANA 时区。

`/insights`、风险卡和 PDF 导出代码可能仍留在仓库中，但当前必须隐藏或不可达。

前端 legacy DTO 边界：
- 新功能不应直接从 `frontend/lib/api.ts` 引入 legacy `Position` / `TradeBatch` / `BatchCreate` / `Transaction`。
- 当前允许的 raw legacy DTO 使用范围必须落在以下 allowlist 分组。
- `migration_ui`：`app/(product)/positions/[id]/add-batch/page.tsx`、`app/(product)/positions/page.tsx`。
- `create_sync_bridge`：`app/(product)/positions/new/page.tsx`。
- `legacy_analytics`：`components/dashboard/MaeMfeScatterPlot.tsx` 仍引用 `Position` 类型。
- `adapter_boundary`：`lib/adapters/trading.ts`。
- `frontend/tests/legacy-ui-boundaries.test.mts` 会阻止 raw legacy trading DTO import 继续扩散。
- 这些 allowlist 只限制 DTO import 位置，不为任何 public legacy mutation 提供 migration fallback 权限。

前后端写契约左移（Shift-Left）边界：
- `frontend/scripts/generate-openapi-types.mjs` 从 `backend/openapi/journal-baseline.openapi.json` 零依赖生成 `frontend/lib/generated/openapi-schema.ts`（含 `OpenAPISchemas`、`OpenAPIRequestBodies`、`OPENAPI_STRING_MAX_LENGTHS`）；`npm run check:openapi-types` 已纳入 `scripts/run_journal_baseline_gate.py`。
- `frontend/tests/openapi-type-sync.test.mts` 纳入 `tsc --noEmit`，将前端写请求输入类型强绑定到 OpenAPI schema（区分非空 `string` 与 `string | null` 并拦截多余字段）；`frontend/tests/openapi-max-length-sync.test.mts` 校验关键表单的 `maxLength` 与 `OPENAPI_STRING_MAX_LENGTHS` 一致。
- Playwright e2e（`frontend/e2e/openapi-mock-guard.ts`）与个人版 SPA `deployment/personal/web/decisions.test.cjs` 的 mock API 路由均通过 `frontend/lib/testing/openapi-request-validator.mjs` 校验 `POST`/`PATCH`/`PUT` 写请求，不符合 OpenAPI 契约时返回 `422` 并直接断言失败。
- 新增或改动写表单时，需覆盖「仅填必填、所有选填留空」回归用例，并禁止将后端非空字符串字段发送为 `null`。

---

## 5. 核心业务模块现状

| 模块 | 状态 | 当前说明 |
|------|------|----------|
| 认证与用户基础 | `invite-only 已落地` | 登录、JWT、session/token、public_id、一次性邀请码、IANA 时区 gate 和最小 IP/account 限流已落地；公开注册仍为 `DISABLED`。 |
| 平台配置 | `核心存在 / optional secret hard-off` | FeatureFlag 等基础代码存在；Broker、Market、LLM 的普通设置、凭据写入与测试入口在 JOURNAL Beta 关闭。 |
| 交易账户与资金记录 | `桥接完成 / 继续收敛` | `AccountLedgerEntry` 已落地，账户现金读模型已优先使用 ledger；legacy transaction 路径仍存在。 |
| Trading truth model | `桥接完成 / 硬切推进中` | `TradingPosition / PositionEvent / AccountLedgerEntry`、FIFO、truth lifecycle、truth-first add/reduce/close、truth narrative、latest active event reversal 和 whole-position void 已落地；新开仓先写正式交易，再生成兼容记录，已有仓位的普通加仓/减仓/平仓/复盘/叙事不再静默写 legacy 字段。 |
| 通用 Import | `JRN-011/012 complete` | [通用导入确认](../backend/services/generic_import_confirm_service.py)按账户加锁、复验资格和行顺序，复用正式交易写入服务。旧内存导入解析器未注册，通用导入不调用它。 |
| Legacy 持仓路径 | `迁移期保留 / public mutation hard-off` | `Position / TradeBatch / Transaction / AssetMetadata / DailySnapshot` 仍被部分读取、兼容投影、Dashboard 和 Timeline fallback 使用；未注册的历史 Import parser 也仍引用其中部分模型，但不是可达路径。public legacy review、position hard delete 与 batch create/edit/delete 对已有 owner 资源稳定返回 `409`，任何 migration fallback header 都不能解锁。 |
| Timeline 首页 | `truth/snapshot 默认` | Timeline / Review Inbox 已是产品中心，核心事件使用 `DerivedTimelineSnapshot`；AI artifact feed 代码当前 hard-off，legacy mixed feed 只作为 rollback。 |
| Lifecycle Detail | `truth-first 已落地` | 单笔详情展示 truth lifecycle、evidence 和 ledger cash effects；AI sidecar 代码在 JOURNAL Beta 隐藏。canonical review lives in `PositionEvent` narrative，legacy review 只作为 migration context 展示；latest active event reversal 会追加 `REVERSAL`，`OPEN` 只能通过整仓 void 逆序补偿。撤销旧 REDUCE/CLOSE 或 void 较早 lifecycle 时，任何更晚 same-side non-void lifecycle 都返回 `POSITION_LIFECYCLE_ORDER_CONFLICT`，必须从最新向前作废。 |
| Dashboard | `交易统计` | 按退出事件统计已实现盈亏，保留未关联正式持仓的旧记录。 |
| 决策日志（PJ-006 第一刀） | `已落地（价格证据默认关闭）` | `/api/decisions` 与 9 张只追加决策表已落地，含手动填价兜底、只读镜像与零成交周检，不写交易/账本/快照；`DECISION_PRICE_EVIDENCE` 窄能力在 JOURNAL Beta 默认关闭（不打开 `MARKET`），个人版按 allowlist 条件自动启用，见 [5.5](#55-决策日志第一刀与日线价格证据pj-006)。 |
| Insights / AI | `代码存在 / Beta hard-off` | 历史 artifact-first、LLM 和页面代码保留为 deferred implementation evidence；API、UI、凭据和 job producer 当前关闭，不能描述为 Beta 已落地能力。 |
| 异步任务 | `基础已落地` | Job model、outbox relay、worker CLI、business lock、owner-scoped idempotency、admin jobs UI/API 已落地。 |
| 管理员运维 | `P17 已落地` | `/api/admin/ops/backups`、管理员晋升、密码重置、stale/failed job recovery metadata、force-cancel typed confirmation 和 `/admin/ops` 控制台已完成；PostgreSQL backup provider 未配置时返回 `409 BACKUP_PROVIDER_NOT_CONFIGURED`。 |
| 市场数据 | `代码已 checkpoint / Beta hard-off` | JRN-000 已记录 optional-code disposition；类型化 provider registry、报价/日线、mapping、水位、job handlers 与前端 freshness 代码存在不表示已发布。交易日志 Beta 由 capability boundary 关闭 route/secret/job/UI。 |
| Broker 同步 | `Beta hard-off` | 在线同步、网络访问、Token/credential 保存和后台 sync job 均关闭。`IBKR_FLEX_XML_V1` 仅有 JRN-013 内部 preview 基础，因 provider evidence 未验证且 JRN-014/015 未完成而不可用。 |
| 风控预警 | `代码存在 / Beta hard-off` | 历史 P13 risk card 代码不属于 JOURNAL Beta 可用面；相关 API、Dashboard/Timeline 卡片和后台 producer 必须关闭。 |
| PDF 导出 | `代码存在 / Beta hard-off` | 历史 P14 renderer、接口、按钮和 runbook 仅作为 deferred evidence；JOURNAL Beta 不开放 PDF 下载。 |

个人版首页提供“记一笔”，新增交易的计划、策略和情绪默认折叠，详情通过三个问题补充理由。扩展字段随保存保留，未填写的信心度不自动补分。手工成交可录入[本笔手续费](./trading-metrics.md#佣金与费用)，持仓详情显示累计费用。对应验证范围见 [TODO](./TODO.md#本轮验证)。

### 5.1 Insights AI 历史代码契约（DISABLED）

> 本节只记录保留代码的历史契约，供未来重新评审；当前端点和页面不得注册、展示或作为可用功能宣传。

- `POST /api/insights/analyze` 的 `start_date` 与 `end_date` 必须同时提供或同时省略。
- 日期范围是 inclusive；`start_date > end_date` 或超过 366 天会返回 P12B 标准错误 envelope。
- 生成 artifact 时，`InsightRun.input_refs`、artifact evidence refs、trust source refs 和 payload `date_range` 都会包含同一个范围标记。
- `GET /api/insights/analyze/history?limit=5` 返回当前用户近期分析 artifact，前端 `/insights` 会展示为“近期分析记录”，并链接到 `/insights/{artifact_public_id}`。
- 前端日期默认范围由 `frontend/lib/adapters/analysis.ts` 计算，为当前日期向前 30 个 calendar day inclusive。

---

### 5.2 手动账户净资产快照（PJ-002）

`/assets` 展示当前用户启用账户的最新有效快照，支持手动记录和追加修订；主导航的“资产”取代“看板”，交易统计仍可由资产页和快捷跳转进入，默认首页保持 Timeline。账户继续在设置中维护，未自动创建或连接 IBKR、Binance、Kraken 账户。

- `AccountValuationSnapshot` 独立于 position/event/ledger。写入不生成资金流水、交易或 job，不使用旧 `cash_balance/current_balance` 作为券商净资产。每个账户只取一条最新有效观察，不再叠加持仓明细。
- 金额保留 Decimal 八位小数，允许零与负值，最多十二位整数。PostgreSQL 使用 `NUMERIC(20,8)`；SQLite 使用规范化十进制文本以避免浮点精度丢失。仅接受 USD/HKD/USDT 手动估值，平台口径保存在备注中；BTC 数量本身不是净资产金额。
- `as_of` 保存 UTC，未带偏移的输入按用户 IANA 时区解释；模糊或不存在的本地时间、未来时点均拒绝。来源固定为 `MANUAL`，另存记录时间、actor owner、request ID 与修订原因。
- 创建和修订都要求永久 `Idempotency-Key`，在账户锁内执行。同一时点的第二条有效观察需显式修订；修订指向同一 owner/账户下尚未修订的原记录，保留原值。ORM 与 migration 中的数据库 trigger 禁止更新/删除快照，复合外键约束账户与修订 owner。新增快照后账户只能归档，归档后不接受新写入，已成功命令仍可重放。
- 汇总按原币分别显示已覆盖小计、缺失账户和各币种最早/最晚截至时间；超过七天标为未更新。不提供跨币总额、汇率换算、净值变化收益率或投资收益。启用账户缺少快照时不会补零；零净资产是有效观察。
- `GET /api/account-valuations/export` 导出所有所属账户（含归档）与完整修订历史，金额为十进制字符串。`account-valuations.v1` 的 SHA-256 覆盖 `accounts` 和 `snapshots`：UTF-8 JSON、key 排序、无分隔空格、保留非 ASCII。JSON 是可携带记录，当前没有 JSON 回灌入口；数据库恢复使用 PostgreSQL 备份。
- 快照迁移 `f2a3b4c5d6e7` 从 `e1f2a3b4c5d6` 增加快照表与约束，当前 head 见[Schema 与迁移](#7-schema-与迁移)。升级应先备份；降级会移除快照表，不能作为保留新数据的回滚。迁移、并发、精度和真实 `pg_dump/pg_restore` 验证记录见 [TODO](./TODO.md#本轮验证)。

### 5.3 Finhub 研究关联与盘后核对（阶段二）

范围见 [Finhub 整合计划](./superpowers/plans/2026-12-14-finhub-integration-plan.md#阶段二--关联判断与成交)。实现在 [`research_review_service.py`](../backend/services/research_review_service.py)，路由见上文 `/api/research`。

- `PositionResearchLink`（`position_research_links`）保存报告 ID、源版本、原文片段与定位、个人计划、关联的 `TradingPosition` 及可选 `PositionEvent`，以及时序判定 `AVAILABLE_BEFORE_TRADE / RETROACTIVE / UNKNOWN_TIMING`。
- `ResearchExecutionCheck`（`research_execution_checks`）保存盘后核对：计划时点 `PRE_TRADE / POST_HOC`、执行状态、反思、`next_improvement` 和关联持仓公开 ID（JSON），可以没有任何成交。
- 两表按 `user_id` 隔离，创建时校验持仓和事件归属，不写 position/event/ledger/snapshot。
- 迁移 `g3b4c5d6e7f8` 从 `f2a3b4c5d6e7` 新增两表及索引；降级会删除两表。
- **已知技术债。** 两类资源都提供 `PATCH` 原地修改和 `DELETE` 硬删除，不保留修订历史，删除不要求原因。关联只按持仓、事件、报告和片段去重，核对没有幂等保护，两者都不使用永久 `Idempotency-Key`。PJ-006 决策记录不沿用这套写法，要求见[个人版计划 2.5](./superpowers/plans/2026-11-11-personal-trading-journal-plan.md#25-决策记录)。

### 5.4 个人版 AI 比较入口

`/api/personal/ai/compare` 及 `/api/personal/ai/profiles`、`/api/personal/ai/usage` 定义在 [`personal_admin.py`](../deployment/personal/personal_admin.py)，只由个人版入口 [`serve.py`](../deployment/personal/serve.py) 在 `backend/main.py` 的 app 上挂载。

- 路由 `include_in_schema=False`，不进入 JOURNAL Beta OpenAPI；请求须通过 Cloudflare Access 校验，并以个人版唯一的 admin 所有者身份调用。
- 模型凭据加密保存在 `IntegrationCredential`（`provider_key` 以 `personal_` 开头），不进入普通设置。
- `AI_INSIGHTS` 仍为 `DISABLED / DEFERRED`：`/api/insights`、AI artifact feed、相关 job producer 和页面仍关闭，这个入口不经过能力开关，也不代表 AI 能力已对 JOURNAL Beta 开放。
- 研究页的交叉复盘面板先调用 `/api/research/cross-review/preview` 生成脱敏提示词，再由本人手动发送到个人版比较入口。非个人版环境中 `/api/personal/ai/profiles` 返回 `404` 或 `403`，面板只提供复制提示词。

### 5.5 决策日志第一刀与日线价格证据（PJ-006）

设计与边界见 [PJ-006 决策日志第一刀设计](./superpowers/specs/2026-12-19-pj006-decision-journal-slice1-design.md)。核心路由在 [`backend/routers/decisions.py`](../backend/routers/decisions.py)（`/api/decisions`），读写服务在 [`decision_journal_service.py`](../backend/services/decision_journal_service.py) 与 [`decision_read_service.py`](../backend/services/decision_read_service.py)。

- **只追加 9 表与三层防线**：迁移 `h4c5d6e7f8a9` 新增 `decision_impulses`、`decision_impulse_versions`、`decision_impulse_trade_links`、`decision_manual_prices`、`decision_price_evaluations`、`weekly_checks`、`weekly_check_versions`、`improvement_items`、`improvement_item_versions`。所有表采用复合外键锁定 owner 归属，并由数据库 `BEFORE UPDATE OR DELETE` trigger（PostgreSQL 与 SQLite）+ ORM `before_flush` + ORM `do_orm_execute` 三层拦截修改和硬删除；撤回仅追加状态版本且必须提供原因。
- **幂等、锁与零账务副作用**：14 个写接口使用独立版本化 scope 与永久 `Idempotency-Key`，owner 校验（`404 DECISION_NOT_FOUND` / `404 DECISION_LINK_TARGET_NOT_FOUND`）先于幂等写入；用户级锁 `lock_decision_owner` 保证每用户任一时刻至多一条 `ACTIVE` 改进项。决策写入绝不修改 `TradingPosition`、`PositionEvent`、`AccountLedgerEntry`、`AccountValuationSnapshot`、`ResearchExecutionCheck` 或 `JournalEntry`，也不进入时间线金额数字。
- **冷静期、关联、手动填价与周检**：`LIVE` 冲动使用数据库时钟同时写 `occurred_at` 与 `created_at`，`BACKFILL` 要求 30 天内历史时间与补记原因；`reviewed_before_cooldown_end` 锚定首次复核前版本的冷静期截止时间。关联成交仅保存公开 ID，读取时按与 `_active_trade_events` 一致的口径重算 `active`。`decision_manual_prices` 属于核心兜底能力，不受价格能力开关影响。周边界按服务器时钟与用户 IANA 时区计算（夏令时周 167/169 小时，不给上周宽限，跨周提交返回 `409 WEEK_CLOSED`）。`GET /api/decisions/export` 产出 `decision-journal.v1` JSON 及稳定 SHA-256（纳入 PJ-005 可携带导出清单，数据库完整恢复仍使用 PostgreSQL 备份）。
- **日线价格证据窄能力（`DECISION_PRICE_EVIDENCE`）**：
  - 在 JOURNAL Beta 默认关闭（`capability.decision_price_evidence.v1` + `DEPLOYMENT_CAPABILITY_ALLOWLIST` 双重门控）：关闭时 `/api/decision-price-evidence/impulses/{id}` 返回 `404 FEATURE_DISABLED` 且不进入 baseline OpenAPI，`decision_price` 队列不被认领，前端 `PriceEvidencePanel` 返回 `null` 且不发请求。
  - **严格隔离**：开启 `DECISION_PRICE_EVIDENCE` 绝不打开 `MARKET`，不挂载 `/api/market`，不导入 `services.providers` / `market_data_service` / `routers.market`。仅用 `httpx` 拉取决策记录涉及的 US（Finnhub 优先、401/403 熔断后回退 Yahoo chart REST 并抓拆股事件）与 CRYPTO（Binance 公共日线）已收盘日线，复权与计价单位不符或窗口内拆股一律诚实判为 `UNKNOWN(...)`；行情写入 `asset_master`（`DPE1:` 参照标的，不建 `TradeInstrument`）、`price_bars_daily`（`dpe_finnhub`/`dpe_yahoo`/`dpe_binance`）与 `market_data_watermarks`（`DECISION_DAILY_BAR`），判定结果仅追加到 `decision_price_evaluations`；价格数据绝不进入账本、盈亏、净资产快照或 `/api/timeline/home`。
  - **个人版启动自动开启条件**：`deployment/personal/compose.yaml` 在 `DEPLOYMENT_CAPABILITY_ALLOWLIST` 中声明 `DECISION_PRICE_EVIDENCE`。[`serve.py`](../deployment/personal/serve.py) 的 `prepare()` 仅当进程部署 allowlist 包含 `DECISION_PRICE_EVIDENCE` 时，才幂等检查并将 `FeatureFlag(key='capability.decision_price_evidence.v1')` 置为无范围限制全量开启（`enabled=True, expires_at=None, rollout_percentage=None, actor_targets=[]`）并记录 `PERSONAL_CAPABILITY_FLAG_ENABLED` 审计事件；四项均已满足时不写库也不写审计；allowlist 不含该 token 时不读不写 `FeatureFlag`，去掉 token 重启后能力立即关闭。`serve.py` 另提供个人版专用只读 `/api/personal/capabilities`（`include_in_schema=False`）供个人版 SPA 门控 `PriceEvidencePanel`，并在 `refresh()` 中懒加载 `decision_price` 模块、注册加密库 Finnhub key provider（解密异常时安全返回 `None` 不泄漏密钥）、按纽约 18:30 后每天至多一次调用 `maybe_enqueue_daily_backfill` 并消费 `decision_price` 队列。Mac 个人日志（`scripts/personal_journal.py`）保持 `DEPLOYMENT_CAPABILITY_ALLOWLIST=""`，不开启该能力。

## 6. 数据模型边界

模型集中在 [`backend/models.py`](../backend/models.py)。如调整组织方式，保持 `from models import ...` 兼容，核对 Alembic 元数据和既有存储语义。

手工开仓、加仓、减仓和平仓按用户设置的 IANA 时区显示和编辑成交时间。直接确认原时间保留完整时间戳和原有精度。修改日期或分钟后，前端提交该时区的本地时间，由 API 转为 UTC，并拒绝夏令时切换中不存在或重复的时间。

### 6.1 Truth / 新主路径

| 实体 | 当前作用 |
|------|----------|
| `TradingPosition` | 新交易真相聚合，承载 position-level 状态、数量、PnL、费用。 |
| `PositionEvent` | 新交易事件流，承载 release contract 允许的 OPEN / ADD / REDUCE / CLOSE / REVERSAL / DIVIDEND 等事实；存量 `MANUAL_ADJUSTMENT` 只作历史兼容读取。 |
| `AccountLedgerEntry` | 账户 journal balance 的事实来源，承载 opening balance、realized PnL、dividend 及 release contract 允许的资金事件；存量 `CASH_ADJUSTMENT` 只作历史兼容读取，Beta 不提供新增入口。 |
| `AccountValuationSnapshot` | 手动估值观察；与财务事实分开，约束见上文账户快照边界。 |
| `PositionResearchLink` / `ResearchExecutionCheck` | Finhub 研究关联与盘后核对；不写财务事实，见 [5.3](#53-finhub-研究关联与盘后核对阶段二)。 |
| `DecisionImpulse` / `DecisionImpulseVersion` / `DecisionImpulseTradeLink` / `DecisionManualPrice` / `DecisionPriceEvaluation` / `WeeklyCheck` / `WeeklyCheckVersion` / `ImprovementItem` / `ImprovementItemVersion` | PJ-006 第一刀决策日志 9 张只追加表（冲动头/版本/成交关联、手动填价、系统日线价格判定、周检头/版本、改进项头/版本）；三层只追加保护，不写财务事实，见 [5.5](#55-决策日志第一刀与日线价格证据pj-006)。 |
| `AssetMaster` | 新资产主数据（亦承载 `DPE1:` 日线价格证据参照标的，与 `JRN1:` 交易标的隔离）。 |
| `TradeInstrument` | 新交易标的 / instrument 层。 |
| `DerivedTimelineSnapshot` | 派生 Timeline 事件快照。 |
| `InsightRun` / `InsightArtifact` | 保留的可审计 AI 产物模型；AI capability 当前 `DISABLED / DEFERRED`。 |
| `JobDefinition` / `JobRun` / `JobRunEvent` | 本地异步任务模型。 |
| `OutboxEvent` | 事务性 outbox 事件。 |
| `IdempotencyKey` | 请求与 outbox relay 幂等记录。 |
| `BusinessLock` | 后台任务互斥锁。 |
| `PlatformSetting` / `FeatureFlag` | 平台配置与功能开关。 |

### 6.2 Legacy / 迁移期路径

| 实体 | 当前作用 |
|------|----------|
| `Position` | 旧持仓汇总，仍供兼容读取、同事务投影、Dashboard 和 Timeline bridge 使用；未注册的历史 Import parser 也引用该模型。public `PATCH` 的 legacy review/position 字段与 hard delete 对已有 owner 资源稳定返回 `409`，没有 header bypass。 |
| `TradeBatch` | 旧建仓/加仓/减仓/平仓批次，仍作为部分只读 bridge 的数据源。public batch create/edit/delete 对已有 owner 资源稳定返回 `409`；未来迁移 mutation 必须进入尚未实现的受审计 admin/CLI namespace。 |
| `Transaction` | 旧账户流水，当前和 `AccountLedgerEntry` 并存。 |
| `AssetMetadata` | 旧资产元数据，仍被 legacy market/positions 逻辑使用。 |
| `DailySnapshot` | 旧每日权益快照。当前 Dashboard 按交易记录统计，资产页读取 `AccountValuationSnapshot`。 |

手工 OPEN、ADD、REDUCE、CLOSE 以 `PositionEvent` 为准，在同一事务维护 `Position` 汇总与 `TradeBatch` 兼容投影。迁移前逐一核对持仓、导入、统计、时间线及恢复流程的真实依赖。移除旧读写路径需单独验证替代路径、全量回填与对账、正常产品流量连续一个发布周期零调用，以及恢复和回滚演练。延期导入任务的编号不能替代这些证据。

---

## 7. Schema 与迁移

- Alembic revision chain 已存在，且是 schema 演进的主路径。
- 当前 head 为 `h4c5d6e7f8a9`（PJ-006 第一刀决策日志 9 张只追加表与 PG/SQLite trigger），其前序版本为 `g3b4c5d6e7f8`（Finhub 阶段二）和 `f2a3b4c5d6e7`（账户快照）；任一目标库的实际版本以 `alembic current` 为准。
- `backend/main.py` 通过 `bootstrap_schema_if_enabled(...)` 执行受控 schema bootstrap。
- `backend/app_bootstrap.py` 默认在非 production 环境允许自动 create_all，在 production 环境默认关闭，除非显式配置。
- `backend/tests/test_schema_bootstrap.py` 覆盖了 production/development 默认行为和显式开关。
- 老的 `backend/ops/migrate_db.py` 已删除；新增 schema 变更只走 Alembic revision。

---

## 8. 本地开发入口

### 8.1 前置要求与启动命令

前置版本要求、一键启动、默认地址和验证命令统一维护在根 [README.md](../README.md)；后端与前端各自的手动启动步骤见 [backend/README.md](../backend/README.md) 和 [frontend/README.md](../frontend/README.md)。

### 8.2 常用环境变量

后端配置入口是 `backend/config.py`；完整变量表和默认值维护在 [backend/README.md](../backend/README.md#环境变量)。此处只强调边界：

- `DEPLOYMENT_CAPABILITY_ALLOWLIST`：JOURNAL Beta 缺失或保持为空；它是部署 ceiling，不得写入业务数据库。
- Broker、Market 和 LLM provider 的历史环境变量仍可能被代码识别，但不属于 JOURNAL Beta 配置合同；不要为当前 profile 配置或分发这些凭据。

### 8.3 IBKR 真实 fixture 脱敏

先运行只读 provider evidence gate，取得当前缺失模板、官方语义、exact wire token
和真实 fixture 的机器可读清单。默认仓库 manifest 尚未验证，因此当前预期退出码
为 1 且 `gate_status` 为 `BLOCKED`：

```bash
backend/venv/bin/python backend/scripts/verify_ibkr_flex_evidence.py \
  --pretty
```

补充 evidence 时可用 `--manifest` 和 `--fixture-root` 指向待审目录。只有 manifest
显式为 `VERIFIED`，且模板、artifact/hash/quote/wire token、逐语义真实 fixture
全部通过时，命令才返回 0 和 `gate_status=PASS`。该命令只读，不修改 manifest。

只在受控本地环境中处理真实 Flex XML。先用拟冻结的 field contract 或包含
`field_contract` 的 draft manifest 生成候选 fixture；输出目录必须尚不存在，
source 和输出父目录不能是符号链接：

```bash
backend/venv/bin/python backend/scripts/redact_ibkr_flex_evidence.py \
  --field-contract /private/draft-provider-manifest.json \
  --output-dir /private/ibkr-redacted-review \
  /private/statement-1.xml /private/statement-2.xml
```

工具按同一批文件一致替换 account、execution/change/target ID、transaction ID、
conid 和 symbol；只输出合同消费的单个 statement 子树，删除注释、PI、文本、
未消费属性和未知子树。新目录权限固定为 `0700`，fixture/report 固定为 `0600`；
任何写入失败都会删除本次产生的部分输出。report 永远标记
`NOT_PROVIDER_VERIFICATION` 和 `human_review_required=true`，不能自行把 manifest
改为 `VERIFIED`。

提交 fixture 前必须逐文件人工复核：

- 搜索账户号、姓名、地址、原 symbol/conid、原 execution/transaction ID、
  Query ID、Token、源文件名及其他自由文本，确认均未泄漏。
- 确认跨 statement 的 execution/change/target alias 仍保持真实引用关系，
  transaction alias 保持数值顺序。
- 确认保留的日期、价格、数量、费用、币种和 provider 枚举确为证明所需；不需要的
  敏感事实应从最小 evidence set 中移除，而不是扩大 fixture。
- 将通过人工复核的 fixture 绑定到同一个已冻结 Query 模板 hash；另行补齐官方
  raw-wire artifact、quote、locator 和 SHA-256。脱敏成功本身不构成 provider
  contract 或 release evidence。

---

## 9. 常用验证命令

统一 gate、后端/前端门禁、快速静态检查和 OpenAPI 快照命令统一维护在根 [README.md](../README.md#验证命令)，此处不重复。

---

## 10. 当前后续开发重点

[任务清单](./TODO.md)记录进度并链接到个人版验收标准。

---

## 11. 维护原则

见 [docs/README.md](./README.md#维护规则)。
