# Trading Noobs 仓库指南

先看这次改动怎样帮助本人记下真实交易、核对账户或改进下一次决策。常规记录允许先保存成交，复盘信息稍后补全。产品取舍见[路线图](./docs/project-summary-and-roadmap.md)。

## 确定范围

- 以用户当前请求为准。继续既定开发时从[任务清单](./docs/TODO.md)找到下一项及验收标准。独立修复、审阅和维护按实际依赖开展。
- 改动前核对工作树与[当前能力边界](./docs/DEVELOPER_GUIDE.md#journal-beta-release-boundary)。用机器契约、路由和测试核实行为。旧计划里的批次顺序、技术选型、评审流程与当时的数据假设仅供追溯。
- 已关闭的能力保持关闭，覆盖 API、导航、设置、凭据及后台任务。扩展资产范围需同步验证记账、迁移和展示。增量文件导入还要验证来源、去重和纠错。未验证的 IBKR adapter 保持关闭。

## 保护交易记录

- 成交走 `TradingPosition`、`PositionEvent`、`AccountLedgerEntry`。账本只追加，纠错保留原事实。复用事务、永久幂等和审计机制。撤销、作废需要原因。账户净资产快照独立于交易和资金流水，缺失成本、汇率或资金流时标明未知。
- 普通 API 校验资源、账户、策略、父持仓和关联事件的归属。不属于当前用户的资源返回 `404`，无写入副作用。新增用户资源时扩展 [OwnerBoundaryProbe](./backend/tests/test_jrn004_owner_boundaries.py) 双用户测试。
- 保持旧写接口的 `409` 保护，不增加绕过路径。表结构通过 Alembic 演进。移除兼容路径前验证迁移、对账和恢复。详见[数据模型边界](./docs/DEVELOPER_GUIDE.md#6-数据模型边界)。
- 凭据只进受管环境或加密的 `IntegrationCredential`，禁止明文写入普通设置。真实报表留在受控本地环境，按[脱敏流程](./docs/DEVELOPER_GUIDE.md#83-ibkr-真实-fixture-脱敏)处理。

## 实施与验证

- FastAPI 保持统一错误响应和请求 ID。前端通过 `frontend/lib/adapters/` 使用读模型，避免扩大[旧类型依赖](./frontend/tests/legacy-ui-boundaries.test.mts)。沿用时间线首页和 `components/ui/`。颜色使用 `app/globals.css` 的语义变量，避免硬编码色值和旧调色板。数字用 `.tn-nums` 或 `font-mono`。图表复用 `ChartFrame`、`chart.v1` 和现有 SVG 渲染器。
- 前后端写契约采用质量左移（Shift-Left）：前端写请求类型通过 `frontend/tests/openapi-type-sync.test.mts` 强绑定生成的 `frontend/lib/generated/openapi-schema.ts`（`npm run check:openapi-types` 纳入统一门禁）；Playwright e2e 与个人版 SPA mock 经 `frontend/lib/testing/openapi-request-validator.mjs` 校验写请求；新增或修改写表单时覆盖「仅填必填、所有选填留空」用例并保持 `maxLength` 与 `OPENAPI_STRING_MAX_LENGTHS` 一致。
- [根 README](./README.md#验证命令)列出环境和命令。依赖按后端哈希锁文件与前端 `npm ci` 安装。按风险选择验证，界面改动检查桌面和手机流程，颜色看计算样式。账务、API、迁移变更及提交前跑统一检查，数据库行为用隔离 PostgreSQL 验证。
- 按[文档分工](./docs/README.md#维护规则)更新对应位置，区分工作树验证和提交证据。保留已有修改及历史计划，未经明确要求不改动或提交 `docs/superpowers/demos/`。
- 默认在 `dev` 工作。未经明确要求不提交、推送、建 PR、合并、打标签、部署或操作真实用户数据库。
