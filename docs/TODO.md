# Trading Noobs 当前任务清单

2026-12-19 · `dev` 工作树 · `PERSONAL_JOURNAL_ACTIVE / NOT_READY_FOR_PRODUCTION`

## 当前执行批次

**现有功能现在就开始非正式使用，同时交付决策日志第一刀，让冲动和零成交的一周也能进入复盘。** 本人交易以美股为主、频次低，现有 USD 范围已覆盖大部分成交。正式两周试用在第一刀上线、导出和恢复验证通过后开始，PJ-007 在正式试用反馈之后。顺序与理由见[产品方向](./project-summary-and-roadmap.md)和[个人版计划](./superpowers/plans/2026-11-11-personal-trading-journal-plan.md#3-实施顺序)。线上部署于 `tn.101465.xyz`，变更上线前先备份并经本人批准。

| 状态 | 任务 | 结果或需要解决的问题 |
|---|---|---|
| `COMPLETE` | PJ-006 决策日志 · 第一刀 | 已在本地 `dev` 工作树完成全部 5 块（D1 能力契约、A 决策后端与 `h4c5d6e7f8a9` 9 表只追加迁移、B 默认关闭的 `DECISION_PRICE_EVIDENCE` 窄能力、C 决策前端与手机底部导航替换、D2 个人版部署/SPA/e2e/文档）；**尚未部署至 `tn.101465.xyz`**（上线前须备份线上库并经本人批准）。包含逆向一问、24 小时冷静期（单条可调）、只读镜像、冷静期复核与成交关联、手动填价兜底、零成交周检（唯一活跃改进项、断更不给上周宽限）与 `decision-journal.v1` JSON 导出，不写交易账本/净资产快照/时间线；`DECISION_PRICE_EVIDENCE` 在 JOURNAL Beta 默认关闭且不开 `MARKET`，个人版仅在 allowlist 包含该 token 时于启动 `prepare()` 幂等打开。PWA 仍待 iPhone 实测 Cloudflare Access 登录保持。 |
| `QUEUED` | PJ-006 决策日志 · 第二刀 | 看法（含行动预案价、证伪条件、到期日）、改进项完整状态、冲动转看法。周检列出活跃预案，是否到价按日线证据标记，日线不完整时显示未知，本人确认作为修订追加。不作为正式试用的前提。 |
| `QUEUED` | PJ-007 芒格式检查 | 正式试用反馈后开始：不打断提交的买入前清单、偏离记录（需新增数值型计划退出价）。失误标签和芒格视角 AI 复盘为可选项，需行为验证后推进。 |
| `COMPLETE` | PJ-000 个人版范围 | 以本人记录、资产核对和复盘为目标。 |
| `COMPLETE` | PJ-001 快速记录 | 首页“记一笔”，理由可补，未填信心度保留空值。 |
| `COMPLETE` | PJ-002 账户净资产快照 | 手动分币种记录、追加修订、资产页及快照 JSON 导出。 |
| `PARTIAL` | PJ-003 真实资产记账 | 已补齐 [USD 手工成交手续费](./trading-metrics.md#佣金与费用)。港股/HKD、BTC 现货与 USDT、期权排在 PJ-006 之后，按实际成交出现逐批验证；漏记影响真实平仓或对账时可插队。在此之前这类成交可在决策记录中记为“已执行、待关联”，不写账本。 |
| `QUEUED` | PJ-004 期初持仓 | 期初成本按资产核验。原每周复盘并入 PJ-006 周检。 |
| `PARTIAL` | PJ-005 受控个人试用 | 本机启动、日志刷新与数据库备份已有验证，现有功能已可非正式使用。可携带导出清单已纳入 `GET /api/decisions/export`（`decision-journal.v1`）与 `GET /api/account-valuations/export`（`account-valuations.v1`），仍需核对完整交易、笔记和决策记录的导出与恢复。正式两周试用在 PJ-006 第一刀上线、导出和恢复验证通过后开始。价格证据滞后不阻塞正式试用，试用期间先用手动填价兜底，价格证据单独验收。 |
| `COMPLETE` | Finhub 阶段一 · 时间线读研究 | 见[整合计划](./superpowers/plans/2026-12-14-finhub-integration-plan.md)。Finhub（本人的研究仓库，不是 TN 旧行情商 Finnhub）构建输出只读 `finhub.feed.v1` 索引与按需详情；TN 后端提供无状态代理（ETag 短缓存、CF Access Service Token 或本地目录）；时间线顶部展示最新研究卡片，`/research` 与 `/research/[id]` 支持筛选、表格渲染与降级回退。已上线至 `tn.101465.xyz`。 |
| `COMPLETE` | Finhub 阶段二 · 持仓关联、盘后核对与交叉复盘 | 新增 Alembic 迁移 `g3b4c5d6e7f8`（`position_research_links` 与 `research_execution_checks`）、诚实时序判定（`AVAILABLE_BEFORE_TRADE / RETROACTIVE / UNKNOWN_TIMING`）、零成交盘后核对及脱敏交叉复盘预览；前端接入持仓页研究关联与报告页盘后核对，并在个人版部署中桥接 `/api/personal/ai/compare` 支持 GPT × Gemini 一键并发复盘与实测 Token 统计（边界见[开发指南](./DEVELOPER_GUIDE.md#54-个人版-ai-比较入口)）。工作树完成，未提交；是否已上线 `tn.101465.xyz` 未确认。关联与核对目前支持原地修改和硬删除，已记为已知技术债。 |

## 暂不做

- 延后对外邀请测试、在线同步、通用行情（`MARKET` 总开关）、自动 AI、PDF、风险卡、开放注册、量化及无直接使用需求的平台改造。暴涨由本人触发记录；决策记录所需的日线价格证据按[已决事项](./superpowers/plans/2026-11-11-personal-trading-journal-plan.md#已决事项价格来源)作为独立窄能力随 PJ-006 第一刀交付，不提供实时报价，也不为此开放 `MARKET`。旧阶段的排期不阻塞独立修复或个人版验证。
- IBKR 文件导入缺少真实来源证据，继续关闭。它只影响对应导入流程，手工记录与复盘可以独立推进。恢复此项时参考[来源评审](./superpowers/plans/2026-07-26-jrn-013-progress-review.md)。
- [旧任务承接表](./superpowers/plans/2026-11-11-personal-trading-journal-plan.md#4-旧计划承接)区分已完成、延期与部分承接。原始验证记录见[计划与证据索引](./superpowers/plans/README.md)。

## 本轮验证

**2026-12-19 PJ-006 第一刀本地 `dev` / 工作树验证。** 未部署至 `tn.101465.xyz`，未操作线上库。

- 后端与契约：全量 `pytest backend/tests deployment/personal/test_services.py` 通过 800 项（18 项 PostgreSQL 专属测试跳过；A 块合入前已在隔离 PostgreSQL 16 验证 18/18 迁移、trigger、并发与 `pg_dump`/`pg_restore` 导出 `sha256` 一致），含 `deployment/personal/test_services.py` 44 项（覆盖 `serve.py` `prepare()` allowlist 门控与幂等审计、无 `actor_key` 生效校验、`refresh_once()` 懒加载与队列消费、Finnhub key provider 异常降级）、`test_release_docs_boundaries.py` 与 `test_observability.py`；`backend/scripts/generate_openapi_snapshot.py --check` 通过（baseline OpenAPI 含 23 个 `/api/decisions/*` 端点、不含 `/api/decision-price-evidence/*`）。
- 前端与双视口 e2e：`check:release-contract`、192 项单元测试、`tsc --noEmit`、`eslint .`（0 错误 0 警告）及 48 项双视口（1440×900 与 390×844）Playwright 浏览器测试（含新增 6 项 `frontend/e2e/pj-006-decisions.spec.ts`，覆盖逆向一问、冲动保存与镜像、手动填价、冷静期复核、baseline 价格证据门控、零成交周检拒一键/归档/替换改进项、手机底部导航“决策”替换“日历”与 `/daily` 直链）全部通过。
- 个人版 SPA：`deployment/personal/web/build.sh` 成功打包；`navigation.test.cjs`（1440 / 390px）、`services.test.cjs`（1440 / 390 / 320px）与新增 `decisions.test.cjs`（1366×768 与 390×844，覆盖 `DECISION_PRICE_EVIDENCE` 关/开两态、“依据第 N 版”与修订后提示、横向无溢出、sticky 按钮不遮挡与语义色计算样式）全部通过。

**2026-12-14 Finhub 阶段二工作树验证。** 未提交 `dev` 分支。

- 后端：全量 `pytest backend/tests deployment/personal/test_services.py`（739 通过、17 条 PostgreSQL 专属跳过，含新增 `test_finhub_research_stage2.py`、`OwnerBoundaryProbe` 两用户隔离矩阵扩展与 `g3b4c5d6e7f8` Alembic 头修订验证）；OpenAPI 基线快照已同步。
- 前端：`check:release-contract`、全量单元测试（含 `research-feed.test.mts` 阶段二适配器测试与产品边界检查）、`tsc --noEmit`、`eslint .`（0 错误 0 警告）、`next build` 及双视口（1440×900 与 390×844）32 项 Playwright 浏览器测试（含新增 4 项 `finhub-phase2-review.spec.ts`）全部通过。
- 个人版 SPA：`deployment/personal/web/build.sh` 成功打包，`services.test.cjs`（1440 / 390 / 320px）与 `navigation.test.cjs`（1440 / 390px）全部通过。

**2026-12-14 Finhub 阶段一工作树验证。** 未提交 `dev` 分支。

- Finhub 侧：`npm --prefix web test`（10/10，含 `finhub.feed.v1` 45 份报告 / 28 份带判断 / 5 份待核对 / 17 份仅阅读及隐私边界校验）与 `npm --prefix web run test:publish`（6/6）通过。
- Trading Noobs 后端：全量 `pytest backend/tests`（704 通过、17 条 PostgreSQL 专属跳过，含新增 `test_finhub_research_feed.py`）、`deployment/personal/test_services.py`（22 通过）、OpenAPI 基线快照已同步；并直接通过 TN 后端代理实测读取本地 Finhub 构建出的全部 45 份真实报告（`fcad11f`）。
- Trading Noobs 前端：`check:release-contract`、170 项单元测试（含 `research-feed.test.mts`）、`tsc --noEmit`、`eslint .`（0 错误 0 警告）、`next build` 及双视口（1440×900 与 390×844）28 项 Playwright 浏览器测试（含新增 4 项 `finhub-phase1-research.spec.ts`）全部通过。

**2026-12-14 本机使用流程。** 本人原有买入价已含手续费。新增费用栏仅用于单列费用，旧记录无需补录。统一检查通过 715 项后端测试、168 项前端测试、契约、类型检查、lint 和构建。双视口通过 24 项模拟 API 浏览器测试。另用独立 PostgreSQL 16 库和真实前后端，通过浏览器验证登录、添加账户、快照保存与导出、开仓、补理由、加减仓、平仓、撤销、重载及时间线刷新。

- 买入 10 股单价 100，全部卖出单价 102，费用各 1，页面净利为 18。撤销后账本净变动为 −1。[回归测试](../backend/tests/test_jrn012_generic_import_confirm.py)对照相同成交的手工录入、通用 CSV、重复确认及撤销。
- 用 `pg_dump` 备份测试库，恢复到另一空库，核对交易事件、账本、持仓、快照与时间线。测试账户和成交只存在于隔离环境。

**2026-11-11 个人版工作树验证。** 以下结果不覆盖后续改动，也没有验证真实账户的连续使用。

- PJ-001 通过前端契约、165 项测试、类型、lint、构建和 12 项模拟 API 浏览器用例。覆盖桌面与 390px 的字段保存、折叠值、空值、重载和布局。
- PJ-002 通过统一检查（714 项后端、167 项前端、OpenAPI、发布契约、类型、lint、构建）。PostgreSQL 16.14 验证了迁移、并发、用户隔离、只追加约束与备份恢复。另通过 6 项新增及 12 项原有双视口模拟 API 用例。未迁移真实用户数据库。
- 本机证据目录为 `.artifacts/personal-journal/2026-11-11/` 和其下的 `pj002/`。模拟 API 未验证端到端持久化，快照导出只覆盖账户和估值历史。
