# PJ-006 决策日志第一刀设计

2026-12-19 起草，经两轮评审，同日本人对 §11 拍板，状态为 `REVIEWED`，待实施，基于 `dev`（HEAD `bef0d03`）。范围以[个人版计划](../plans/2026-11-11-personal-trading-journal-plan.md#pj-006-决策日志)的 PJ-006 第一刀和 [2.5 决策记录](../plans/2026-11-11-personal-trading-journal-plan.md#25-决策记录)为准。本文只是实施设计。能力实现并验证之前，[开发指南](../../DEVELOPER_GUIDE.md#journal-beta-release-boundary)不得把它写成可用。

## 0. 范围

| 做 | 不做 |
|---|---|
| 冲动记录（逆向一问、触发类型、默认 24 小时冷静期，可按单条调整） | 看法、行动预案、冲动转看法（第二刀） |
| 冷静期后复核：放弃 / 已执行（关联真实成交）/ 已执行、待关联 | 改进项的守住 / 违反 / 未遇到、固化 / 放弃（第二刀） |
| 冲动当下的只读镜像 | 新的用户设置项、推送提醒 |
| 零成交周检、唯一活跃改进项、断更归档 | 改写 `JournalEntry`、`ResearchExecutionCheck`，或沿用它们的写法 |
| 手动填价兜底（核心，不受能力开关影响） | 打开 `MARKET`、提供实时报价 |
| 日线价格证据（独立能力，单独验收） | PWA（待本人用 iPhone 实测，见 §12） |

不变量：决策记录不写 `TradingPosition / PositionEvent / AccountLedgerEntry`，不改 `AccountValuationSnapshot`，不生成持仓或虚拟持仓，也不进入时间线的金额数字。§9 的测试逐条断言这些表在每个写接口前后行数和内容不变。

## 1. 数据模型

### 1.1 通用写法

决策记录统一采用“头行 + 版本行”，头行与版本行都只追加。

- **头行**保存身份和时间可信字段：`id`、`public_id`、`user_id`、`created_at`、`request_id`。头行建成后不再修改。
- **版本行**保存可修订的全部内容和当前状态。每次修改都追加一整行快照，`version_no` 从 1 开始连续递增，`UNIQUE(head_id, version_no)`。最新版本即当前状态。并发写入时，后到的请求在计算 `version_no` 时冲突，返回 `409 DECISION_VERSION_CONFLICT`。客户端必须带 `expected_version`，与当前版本不一致时同样返回 `409`。
- **owner 约束**：头行加 `UNIQUE(id, user_id)`；版本行和子表用复合外键 `(head_id, user_id) → head(id, user_id)`，数据库层即可防止版本挂到他人的头行上，做法与 `account_valuation_snapshots` 相同。
- **时间**：`created_at` 只由数据库 `server_default=now()` 写入。请求 schema 一律 `extra='forbid'`，携带 `created_at`、`recorded_at`、`version_no`、`user_id` 时返回 `422`。所有时间按 UTC `timestamptz` 存储。
- **补记**：冲动头行有 `entry_mode`，取值 `LIVE` 或 `BACKFILL`。客户端只有在补记时才能提交 `occurred_at`，而且必须写明补记原因。`LIVE` 插入时不给 `occurred_at` 赋值，由 `server_default=now()` 填写，与 `created_at` 在同一条 INSERT 中取同一个数据库时钟。写入头行后先 flush 并 refresh，再用数据库给出的 `occurred_at` 计算 `cooldown_until`。补记的 `occurred_at` 必须早于当前时间，且不早于 30 天前，否则返回 `422`。补记在列表、镜像和导出中都显示标识；镜像的“过往复核”可以按 `entry_mode` 分组。
- **撤回**：撤回就是追加一个 `status=WITHDRAWN` 的版本，`reason` 必填，数据库 `CHECK` 约束 `length(trim(reason)) > 0`。所有决策表都没有硬删除路径。
- **只追加的执行层**：迁移为每张新表建 `BEFORE UPDATE OR DELETE` trigger，PostgreSQL 用 plpgsql，SQLite 用 `RAISE(ABORT)`，写法同 `f2a3b4c5d6e7`。`models.py` 另加两道守卫，覆盖测试中用 `create_all` 建库的场景：`before_flush` 拦截单行修改，`do_orm_execute` 拦截针对决策表的 `update()` / `delete()` 批量语句。原生 SQL 由 trigger 兜底，§9 分别测试这三道防线。
- **request ID**：每个头行和版本行都保存 `request_id`，取自 `request.state.request_id`，经 `financial_request_id` 校验，空值时用 fallback。
- **幂等**：所有写接口都要求 `Idempotency-Key`，复用 `begin_financial_command` / `complete_financial_command`（`ttl_seconds=None`，永久有效）。唯一键是现有的 `(user_id, scope, key)`。按契约 `operation_scope_format=STABLE_VERSIONED_COMMAND_NAME`，每个端点使用独立的 scope；request hash 覆盖请求体和路径中的资源 public_id。scope 与处理顺序见 §3.1。

### 1.2 表

类型写法：`S(n)` 为 `String(n)`；`TS` 为 `DateTime(timezone=True)`；`Dec` 复用 `ValuationAmount`，即 PostgreSQL `NUMERIC(20,8)`、SQLite 规范化十进制文本。所有 `public_id` 均为 `S(36)`、唯一、默认 uuid4。所有 `user_id` 均为 `Integer FK users.id NOT NULL`。

**`decision_impulses`**（冲动头行）

| 列 | 类型 | 约束 / 说明 |
|---|---|---|
| id, public_id, user_id | | `UNIQUE(id,user_id)` |
| entry_mode | S(10) | `CHECK IN ('LIVE','BACKFILL')` |
| occurred_at | TS | 冲动发生时间；`server_default=now()`，`LIVE` 不由应用赋值 |
| backfill_reason | Text | 默认 `''`；`CHECK(entry_mode='LIVE' OR length(trim(backfill_reason))>0)` |
| contrarian_answer | S(16) | `CHECK IN ('WOULD_BUY','WOULD_NOT_BUY','UNSURE')`；逆向一问是事前回答，放在头行，不可修订 |
| request_id | S(100) | NOT NULL |
| created_at | TS | server_default |
| | | `INDEX(user_id, occurred_at)` |

**`decision_impulse_versions`**（冲动版本）

| 列 | 类型 | 约束 / 说明 |
|---|---|---|
| id, public_id | | |
| impulse_id, user_id | Integer | 复合 FK → `decision_impulses(id,user_id)`；`UNIQUE(id,user_id)`，供子表复合外键使用 |
| version_no | Integer | `UNIQUE(impulse_id, version_no)`，`CHECK(version_no>=1)` |
| change_kind | S(24) | `CREATE / REVISE / REVIEW / REVISE_REVIEW / ARCHIVE_UNREVIEWED / WITHDRAW` |
| reason | Text | 默认 `''`；`CHECK(change_kind='CREATE' OR change_kind='REVIEW' OR length(trim(reason))>0)` |
| symbol | S(32) | 大写，去首尾空格 |
| market | S(10) | `CHECK IN ('US','HK','CRYPTO','OTHER')` |
| intended_action | S(12) | `CHECK IN ('BUY','ADD','SELL','REDUCE','SHORT','OTHER')` |
| trigger_type | S(16) | `CHECK IN ('SURGE_CHASE','DIP_BUY','PANIC_STOP','SOCIAL_MEDIA','NEWS','OTHER')`，依次对应暴涨追入、暴跌抄底、恐慌止损、社交媒体、新闻、其他 |
| trigger_note | S(500) | 默认 `''` |
| intent_note | S(500) | 默认 `''` |
| seen_price | Dec | 可空 |
| seen_price_currency | S(8) | 可空；`CHECK IN ('USD','HKD','USDT')` |
| seen_price_source | S(120) | 默认 `''`；`CHECK(seen_price IS NULL OR (seen_price_currency IS NOT NULL AND length(trim(seen_price_source))>0))` |
| cooldown_until | TS | NOT NULL；`occurred_at` 在头行，跨表无法用 CHECK 约束，由服务层校验 `occurred_at < cooldown_until ≤ occurred_at + 720h`。修订时新值还不得早于服务器当前时间，见 §4.1 |
| status | S(24) | `CHECK IN ('OPEN','ABANDONED','EXECUTED','EXECUTED_PENDING_LINK','ARCHIVED_UNREVIEWED','WITHDRAWN')` |
| review_judgement | S(12) | 可空；`CHECK IN ('RIGHT','WRONG','UNCLEAR')`，由本人选择，系统不自动填写 |
| review_note | S(1000) | 默认 `''` |
| pending_link_note | S(300) | 默认 `''`；用于“已执行、待关联”时写明原因，例如“港股，记账未开放” |
| request_id, created_at | | |

**`decision_impulse_trade_links`**（复核版本关联的成交；按计划只保存公开 ID，没有指向交易表的外键）

| 列 | 类型 | 约束 / 说明 |
|---|---|---|
| id, public_id | | |
| impulse_version_id, user_id | Integer | 复合 FK → `decision_impulse_versions(id,user_id)` |
| position_event_public_id | S(36) | |
| trading_position_public_id | S(36) | 写入时从事件解析得到，不由客户端提供 |
| account_public_id | S(36) | 同上 |
| event_type_at_link | S(20) | `OPEN/ADD/REDUCE/CLOSE` |
| event_time_at_link | TS | |
| created_at | TS | `UNIQUE(impulse_version_id, position_event_public_id)` |

关联属于具体的版本，当前关联取最新版本的关联集合。具体规则：

- `REVIEW` / `REVISE_REVIEW` 且 `outcome=EXECUTED` 时，请求中的 `position_event_public_ids` 就是新版本完整的关联集合，必须非空。集合里新增的事件在写入时必须有效（§3.5）；从上一版沿用、但现在已经失效的关联可以保留为历史，读取时显示 `active=false`。
- `outcome` 不是 `EXECUTED` 时，`position_event_public_ids` 必须为空，新版本不带关联。旧关联仍留在旧版本里。
- `REVISE`、`WITHDRAW`、`ARCHIVE_UNREVIEWED` 版本原样复制上一版的关联（包括已失效的）。
- 解除关联就是追加一个不含该关联的版本，不影响账务。

**`decision_manual_prices`**（手动填价兜底，属于核心功能，不受价格能力开关影响）

| 列 | 类型 | 约束 / 说明 |
|---|---|---|
| id, public_id, user_id | | `UNIQUE(id,user_id)` |
| impulse_id | Integer | 复合 FK → `decision_impulses(id,user_id)` |
| kind | S(20) | `PRICE_OBSERVATION`（某日价格）或 `TOUCH_CONFIRMATION`（本人确认已触及或未触及） |
| observed_date | Date | 价格所属的交易日（市场日历日）；服务层校验不晚于用户时区的今天 |
| price | Dec | 可空 |
| currency | S(8) | `CHECK IN ('USD','HKD','USDT')` |
| touch_result | S(12) | 可空；`TOUCHED / NOT_TOUCHED` |
| evaluation_id | Integer | 可空；复合 FK → `decision_price_evaluations(id,user_id)`，指向确认时看到的系统判定（能力关闭时为空） |
| source_note | S(200) | NOT NULL 非空，用来注明来源 |
| revision_of_id | Integer | 可空；复合 FK 指向本表同一 owner、同一 impulse；`UNIQUE(revision_of_id)`，保证修订是线性链，并发修订撞上这条约束时映射为 `409 DECISION_VERSION_CONFLICT` |
| reason | Text | `CHECK(revision_of_id IS NULL OR length(trim(reason))>0)` |
| withdrawn | Boolean | 默认 false；撤回同样通过追加 `revision_of_id` 指向原行、`withdrawn=true` 的新行实现，必须写原因；撤回行复制原行内容 |
| request_id, created_at | | |
| | | `CHECK((kind='PRICE_OBSERVATION' AND price IS NOT NULL AND touch_result IS NULL) OR (kind='TOUCH_CONFIRMATION' AND touch_result IS NOT NULL))`；`CHECK(withdrawn = false OR revision_of_id IS NOT NULL)` |

**`decision_price_evaluations`**（系统价格判定，只追加；表由 A 的迁移建立，只由 B 的 job 写入）

| 列 | 类型 | 约束 / 说明 |
|---|---|---|
| id, public_id, user_id | | `UNIQUE(id,user_id)` |
| impulse_id | Integer | 复合 FK → `decision_impulses(id,user_id)` |
| impulse_version_no | Integer | 判定时依据的冲动版本 |
| kind | S(16) | `CHECK IN ('BETTER_PRICE','OUTCOME_7D','OUTCOME_30D')` |
| result | S(12) | `CHECK IN ('TOUCHED','NOT_TOUCHED','UP','DOWN','FLAT','UNKNOWN')` |
| reason_code | S(32) | 默认 `''`，例如 `INCOMPLETE / UNIT_MISMATCH / SPLIT_IN_WINDOW / SPLIT_STATUS_UNKNOWN / UNSUPPORTED_MARKET / NO_REFERENCE` |
| algorithm | S(16) | `touch.v1` / `outcome.v1` |
| evaluation_snapshot | JSON | NOT NULL；包括所用的日线、拆股事件、预期交易日和参数（§6.5） |
| inputs_hash | S(64) | 快照输入部分的 SHA-256；`UNIQUE(impulse_id, kind, inputs_hash)`，同一组输入重跑不会重复写入 |
| job_run_public_id | S(36) | 作为 request_id |
| created_at | TS | server_default |
| | | `INDEX(user_id, impulse_id, kind, id)`；当前结果取每个 `(impulse, kind)` 中 `id` 最大的一行 |

**`weekly_checks`**（周检头行，每用户每周一行）

| 列 | 类型 | 约束 / 说明 |
|---|---|---|
| id, public_id, user_id | | `UNIQUE(id,user_id)`；`UNIQUE(user_id, week_start)` |
| week_start | Date | 用户时区下的周一 |
| timezone | S(64) | 创建时的 IANA 时区快照 |
| starts_at, ends_at | TS | 该周 `[周一 00:00, 下周一 00:00)` 换算成的 UTC |
| request_id, created_at | | |

**`weekly_check_versions`**

| 列 | 类型 | 约束 / 说明 |
|---|---|---|
| id, public_id | | |
| weekly_check_id, user_id | | 复合 FK；`UNIQUE(weekly_check_id, version_no)` |
| version_no, change_kind | | `change_kind` 取 `CREATE / REVISE / WITHDRAW / RESTORE`；除 `CREATE` 外 `reason` 必填 |
| status | S(12) | `COMPLETED / WITHDRAWN` |
| completion_mode | S(16) | `FULL / QUICK_NO_CHANGE` |
| went_well | S(1000) | 做对的一件事，默认 `''` |
| recurring_issue | S(1000) | 重复出现的问题，默认 `''` |
| improvement_id | Integer | 可空；复合 FK → `improvement_items(id,user_id)`，记录保存当时的活跃改进项 |
| summary_snapshot | JSON | 冻结保存时看到的汇总数字（§5.2），按当时可见的内容评价。每次修订都按头行冻结的 `[starts_at, ends_at)` 重新计算 |
| request_id, created_at | | |

**`improvement_items` / `improvement_item_versions`**

- 头行：`id, public_id, user_id, origin_weekly_check_id`（复合 FK）、`request_id, created_at`。
- 版本行：`version_no, change_kind ∈ (CREATE, REVISE, SUPERSEDE, WITHDRAW)`（`REVISE` 端点见 §3.2）、`status ∈ (ACTIVE, SUPERSEDED, WITHDRAWN)`、`text S(300)`、`reason`、`superseded_by_id`（可空，复合 FK）、`request_id, created_at`。
- 第二刀在版本行上增加 `KEPT / VIOLATED / NOT_ENCOUNTERED / INTERNALIZED / DROPPED`，以及按周的观察子表。第一刀不建这些列。

**“只有一条活跃改进项”的保证**：所有改进项写入都在用户级锁内执行，锁的实现是 `lock_decision_owner(db, user_id)`，写法同 `lock_owned_account`：PostgreSQL 对 `users` 行执行 `SELECT … FOR UPDATE`，SQLite 用 no-op UPDATE。锁内先查当前 `ACTIVE`，再为旧项追加 `SUPERSEDE` 版本，然后创建新项。由于状态在版本行里，数据库层无法用 partial unique 表达这条约束，因此需要 PostgreSQL 并发测试覆盖（§9）。冲动、周检的所有写入也使用同一把锁，避免周检汇总与归档交错执行。

## 2. Alembic 迁移

- `h4c5d6e7f8a9_decision_journal.py`：`down_revision = 'g3b4c5d6e7f8'`。创建 §1.2 的 9 张表（含 `decision_price_evaluations`）、索引、复合外键、CHECK 约束和只追加 trigger（PostgreSQL 共用一个 `reject_decision_mutation()` 函数）。`downgrade` 删除这些表和函数。
- 价格证据的行情数据沿用 `asset_master / price_bars_daily / market_data_watermarks`，这些表已由 `9cad10111213` 建立。属于用户的判定表 `decision_price_evaluations` 随 A 的迁移一起建立（§6.3）。B 块因此不改动迁移链，可以单独合入、单独验收。
- 读取 Finhub 盘后核对的前提是目标库已执行 `g3b4c5d6e7f8`，迁移链本身保证了这一点。

备份与恢复验证（在隔离 PostgreSQL 上完成，不碰线上库）：

1. 用一份含现有交易、快照和研究核对的库 `pg_dump -Fc`，记下 `alembic current` 和各表行数。
2. 执行 `alembic upgrade head`。检查 `pg_trigger` 中每张新表都有 trigger，`UPDATE` / `DELETE` 都会报错，旧表行数不变。
3. 通过 API 写入样本：冲动（`LIVE`、`BACKFILL`）、复核（含关联成交）、撤回、周检、改进项替换、手动填价。记下 `GET /api/decisions/export` 的 `sha256`。
4. `pg_dump -Fc` 后 `pg_restore` 到新库。`alembic current` 应为 head，trigger 和函数仍在。导出的 `sha256` 和行数与第 3 步一致，trigger 仍然拒绝修改。
5. `downgrade` 会删除决策表，不是保留数据的回滚。真正的回滚是恢复第 1 步的备份。上线前按计划备份线上库，并经本人明确批准。
6. 价格证据单独验收时：开启能力，跑一次 job，然后备份、恢复。恢复后 `dpe_*` 日线、`DPE1:` 参照标的、水位和 `decision_price_evaluations` 都还在，导出 `sha256` 不变；`JRN1:` 交易标的解析不受影响。

## 3. API

### 3.1 约定

- 前缀为 `/api/decisions`。在 `backend/main.py` 中与 `account_valuations.router` 一起注册到依赖 `require_journal_write_timezone` 的组，因为周边界需要用户时区。路由进入 JOURNAL Baseline OpenAPI，不挂能力开关。
- 错误沿用统一 envelope：`{"error": {"code", "message", "request_id", "status_code"}}`，响应头带 `X-Request-ID`。路由内用 `HTTPException(detail={'code','message'})`，写法同 `account_valuations.py`。
- 资源不存在或不属于当前用户时，一律返回 `404 DECISION_NOT_FOUND`。关联的成交找不到或不属于本人时，返回 `404 DECISION_LINK_TARGET_NOT_FOUND`。
- 写接口的处理顺序固定如下：
  1. owner 读取：路径资源及请求中的成交归属链（§3.5 第 1–4 步）。失败就返回 404，这时还没有写幂等记录，也没有任何其他写入。
  2. `lock_decision_owner`。
  3. `begin_financial_command`。如果是重放，直接返回原响应。因此成功后的网络重试拿到的是原结果，而不是 `VERSION_CONFLICT`。
  4. 在锁内依次校验 `expected_version`、`week_start`、状态机，以及关联成交的有效性（§3.5 第 5–8 步）。失败时返回 409 或 422，并回滚整个事务，幂等记录也一并回滚。
  5. 写入，调用 `complete_financial_command`，提交。
- 每个端点使用独立的 scope。同一个 key 换成不同的请求体会返回 `409 IDEMPOTENCY_KEY_REUSED`；由于 scope 不同，同一个 key 在两个端点之间也不会互相重放：

| 写接口 | scope（hash 另包含路径中的 public_id） |
|---|---|
| `POST /impulses` | `decision.impulse.create.v1` |
| `POST /impulses/{id}/revisions` | `decision.impulse.revise.v1` |
| `POST /impulses/{id}/reviews` | `decision.impulse.review.v1` |
| `POST /impulses/{id}/withdraw` | `decision.impulse.withdraw.v1` |
| `POST /impulses/archive-overdue` | `decision.impulse.archive-overdue.v1`（请求体含 `week_start`） |
| `POST /impulses/{id}/manual-prices` | `decision.manual-price.create.v1` |
| `POST /manual-prices/{id}/revisions` | `decision.manual-price.revise.v1` |
| `POST /manual-prices/{id}/withdraw` | `decision.manual-price.withdraw.v1` |
| `POST /weekly` | `decision.weekly-check.create.v1`（请求体含 `week_start`） |
| `POST /weekly/{id}/revisions` | `decision.weekly-check.revise.v1` |
| `POST /weekly/{id}/withdraw` | `decision.weekly-check.withdraw.v1` |
| `POST /weekly/{id}/restore` | `decision.weekly-check.restore.v1` |
| `POST /improvements/{id}/revisions` | `decision.improvement.revise.v1` |
| `POST /improvements/{id}/withdraw` | `decision.improvement.withdraw.v1` |

### 3.2 端点

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/impulses` | 创建冲动，返回 201 `ImpulseDetail` |
| GET | `/impulses?status=&symbol=&market=&limit=&before=` | 列表，按 `occurred_at desc` 排序，返回当前版本摘要 |
| GET | `/impulses/{id}` | 详情，包括所有版本、当前关联、手动填价链和派生字段 |
| POST | `/impulses/{id}/revisions` | 修订内容，例如标的、触发或冷静期截止时间；`reason` 必填 |
| POST | `/impulses/{id}/reviews` | 复核或改判 |
| POST | `/impulses/{id}/withdraw` | 撤回，`reason` 必填 |
| POST | `/impulses/archive-overdue` | 请求体 `{week_start}`；把本周开始前已到期、仍未复核的冲动一键归档为“未复核” |
| GET | `/trade-candidates?symbol=&market=&since=&limit=` | 成交选择器的数据源：按 §5.3 口径列出本人的有效事件，按 `event_time desc` 排序，`limit` 默认 20、最大 50；只读 |
| POST | `/impulses/{id}/manual-prices` | 追加手动价格或触及确认 |
| POST | `/manual-prices/{id}/revisions` | 修订一条手动价格，`reason` 必填 |
| POST | `/manual-prices/{id}/withdraw` | 撤回一条手动价格，请求体只有 `{reason}` |
| GET | `/mirror?symbol=&market=` | 冲动当下的镜像（§5.1） |
| GET | `/weekly/current` | 本周汇总，以及本周周检当前版本（可为空） |
| GET | `/weekly?limit=` | 周检历史，包括缺失的周 |
| GET | `/weekly/{id}` | 周检详情和版本 |
| POST | `/weekly` | 创建周检。请求体必须带 `week_start`，它与服务器按当前时间和用户时区算出的当前周不一致时，返回 `409 WEEK_CLOSED` |
| POST | `/weekly/{id}/revisions` | 修订周检，允许修订以往的周 |
| POST | `/weekly/{id}/withdraw` | 撤回周检 |
| POST | `/weekly/{id}/restore` | 把已撤回的周检恢复为 `COMPLETED`（`reason` 必填）。由于 `UNIQUE(user_id, week_start)` 不允许同一周重建，恢复只能走这个端点 |
| GET | `/improvements` | 当前活跃项和历史 |
| POST | `/improvements/{id}/revisions` | 修改活跃项的文字（`reason` 必填） |
| POST | `/improvements/{id}/withdraw` | 撤回改进项 |
| GET | `/export` | `decision-journal.v1` 导出（§8） |

### 3.3 Schema 草案

以下为 Pydantic 草案，放在 `backend/decision_schemas.py`，全部 `extra='forbid'`。

```python
Market = Literal['US','HK','CRYPTO','OTHER']
PriceCcy = Literal['USD','HKD','USDT']

class SeenPrice(BaseModel):
    price: Decimal            # >0，有限，最多 12 位整数、8 位小数
    currency: PriceCcy
    source: constr(min_length=1, max_length=120)

class Backfill(BaseModel):
    occurred_at: datetime     # 不带偏移时按用户 IANA 时区解释；时间不存在或有歧义时 422
    reason: constr(min_length=1, max_length=300)

class ImpulseCreate(BaseModel):
    contrarian_answer: Literal['WOULD_BUY','WOULD_NOT_BUY','UNSURE']
    symbol: constr(min_length=1, max_length=32)
    market: Market
    intended_action: Literal['BUY','ADD','SELL','REDUCE','SHORT','OTHER']   # 必填，没有默认值
    trigger_type: Literal['SURGE_CHASE','DIP_BUY','PANIC_STOP','SOCIAL_MEDIA','NEWS','OTHER']
    trigger_note: constr(max_length=500) = ''
    intent_note: constr(max_length=500) = ''
    seen_price: SeenPrice | None = None
    cooldown_hours: conint(ge=1, le=720) = 24
    backfill: Backfill | None = None

class ImpulseRevision(BaseModel):
    expected_version: int
    reason: constr(min_length=1, max_length=300)
    symbol: str | None = None; market: Market | None = None
    intended_action: ... | None = None; trigger_type: ... | None = None
    trigger_note: str | None = None; intent_note: str | None = None
    seen_price: SeenPrice | None = None; clear_seen_price: bool = False
    cooldown_until: datetime | None = None   # 仅当前状态为 OPEN 时允许；新值须满足 max(occurred_at, 服务器当前时间) ≤ 新值 ≤ occurred_at + 720h

class ImpulseReview(BaseModel):
    expected_version: int
    outcome: Literal['ABANDONED','EXECUTED','EXECUTED_PENDING_LINK']
    position_event_public_ids: list[str] = []   # outcome=EXECUTED 时是新版本完整的关联集合，必须非空、最多 10 个、不得重复；其他 outcome 时必须为空（§1.2）
    pending_link_note: constr(max_length=300) = ''  # outcome=EXECUTED_PENDING_LINK 时必填
    judgement: Literal['RIGHT','WRONG','UNCLEAR'] | None = None
    review_note: constr(max_length=1000) = ''
    reason: str = ''        # 当前状态不是 OPEN（即改判）时必填

class Withdraw(BaseModel):
    expected_version: int
    reason: constr(min_length=1, max_length=300)

class ManualPriceCreate(BaseModel):
    kind: Literal['PRICE_OBSERVATION','TOUCH_CONFIRMATION']
    observed_date: date
    price: Decimal | None = None
    currency: PriceCcy
    touch_result: Literal['TOUCHED','NOT_TOUCHED'] | None = None
    source_note: constr(min_length=1, max_length=200)

class ManualPriceRevision(ManualPriceCreate):
    reason: constr(min_length=1, max_length=300)

class ManualPriceWithdraw(BaseModel):
    reason: constr(min_length=1, max_length=300)   # 撤回行复制原行内容，不要求重新提交 kind、price 等字段

class ArchiveOverdue(BaseModel):
    week_start: date

class WeeklyCheckCreate(BaseModel):
    week_start: date                         # 必须等于服务器算出的当前周，否则返回 409 WEEK_CLOSED
    mode: Literal['FULL','QUICK_NO_CHANGE']
    went_well: constr(max_length=1000) = ''
    recurring_issue: constr(max_length=1000) = ''
    improvement: ImprovementChoice           # {action: 'KEEP'|'REPLACE'|'NONE', text?: str(1..300), expected_active_public_id?: str}

class WeeklyCheckRevision(BaseModel):            # 不含 week_start，修订沿用头行冻结的周
    expected_version: int
    mode: Literal['FULL','QUICK_NO_CHANGE']
    went_well: constr(max_length=1000) = ''
    recurring_issue: constr(max_length=1000) = ''
    improvement: ImprovementChoice
    reason: constr(min_length=1, max_length=300)

class ImprovementRevision(BaseModel):
    expected_version: int
    text: constr(min_length=1, max_length=300)
    reason: constr(min_length=1, max_length=300)
```

响应（摘要）：

```python
class TradeCandidateOut(BaseModel):
    position_event_public_id: str; trading_position_public_id: str; account_public_id: str
    account_name: str; symbol: str; event_type: str; event_time: datetime
    quantity: Decimal; price: Decimal; currency: str   # 只供选择时辨认，决策表不保存这些字段

class PriceOutcomeSummary(BaseModel):   # 由 A 定义并进入 baseline OpenAPI；B 按这个定义产出数据
    days: Literal[7, 30]
    sample_count: int                  # 已放弃且有判定结果的冲动数（含 UNKNOWN）
    up: int; down: int; flat: int; unknown: int
    ratios: dict[str, float] | None    # 已知样本（up+down+flat）少于 10 时为 None
    manual_count: int                  # 其中按手动填价计算的数量，单独列出

class PriceEvaluationOut(BaseModel):    # 由 A 定义；价格端点和导出共用
    public_id: str; kind: str; result: str; reason_code: str; algorithm: str
    impulse_version_no: int; evaluation_snapshot: dict; evaluated_at: datetime
```

```python
class ImpulseVersionOut(BaseModel):
    public_id: str; version_no: int; change_kind: str; reason: str
    symbol: str; market: Market; intended_action: str; trigger_type: str
    trigger_note: str; intent_note: str
    seen_price: SeenPrice | None; cooldown_until: datetime
    status: str; judgement: str | None; review_note: str; pending_link_note: str
    links: list[TradeLinkOut]; recorded_at: datetime   # 即 created_at

class TradeLinkOut(BaseModel):
    position_event_public_id: str; trading_position_public_id: str; account_public_id: str
    event_type: str; event_time: datetime
    active: bool                        # 读取时重新计算，见 §5.3
    inactive_reason: Literal['REVERSED','POSITION_VOID','MISSING'] | None

class ImpulseDetail(BaseModel):
    public_id: str; entry_mode: Literal['LIVE','BACKFILL']; backfill_reason: str
    occurred_at: datetime; recorded_at: datetime; contrarian_answer: str
    current: ImpulseVersionOut; versions: list[ImpulseVersionOut]
    display_state: Literal['COOLING','AWAITING_REVIEW','ABANDONED','EXECUTED',
                           'EXECUTED_LINK_INACTIVE','EXECUTED_PENDING_LINK',
                           'ARCHIVED_UNREVIEWED','WITHDRAWN']
    reviewed_before_cooldown_end: bool | None
    manual_prices: list[ManualPriceOut]
```

### 3.4 错误码

| HTTP | code | 场景 |
|---|---|---|
| 404 | `DECISION_NOT_FOUND` | 资源不存在或不属于本人，适用于所有 `{id}` |
| 404 | `DECISION_LINK_TARGET_NOT_FOUND` | 成交事件、持仓或账户任一环节不属于本人 |
| 409 | `DECISION_VERSION_CONFLICT` | `expected_version` 过期，或并发写冲突 |
| 409 | `DECISION_INVALID_TRANSITION` | 违反 §4 状态机，例如对已撤回的记录复核 |
| 409 | `DECISION_LINK_TARGET_INACTIVE` | 本人的成交已被 `REVERSAL` 撤销或所在持仓已 `VOID`；资源属于本人，返回 409 不会泄漏信息 |
| 409 | `WEEK_CLOSED` | 请求中的 `week_start` 不是服务器算出的当前周，例如周日打开页面、周一才提交 |
| 409 | `WEEKLY_CHECK_EXISTS` | 本周已有周检，应改用修订 |
| 409 | `WEEKLY_CHECK_QUICK_NOT_ALLOWED` | 不满足一键完成的条件（§4.2） |
| 409 | `IMPROVEMENT_ACTIVE_CONFLICT` | `KEEP` 时没有活跃项，或活跃项已变化 |
| 409 | `IDEMPOTENCY_KEY_REUSED` / `IDEMPOTENCY_REQUEST_IN_PROGRESS` | 沿用现有幂等错误 |
| 422 | `IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_KEY_INVALID` / `REQUEST_ID_INVALID` | 沿用现有错误 |
| 422 | `DECISION_VALIDATION_FAILED` | 字段校验失败，包括 `extra` 字段、原因为空、补记时间超出范围、关联成交早于冲动发生时间 |
| 422 | `LOCAL_DATETIME_*` | 沿用 `normalize_user_datetime_to_utc` 对夏令时不存在或重复时间的错误 |

### 3.5 关联成交的归属链

对 `position_event_public_ids` 中的每个 ID 依次校验（服务函数 `resolve_owned_trade_event`），任一条不满足就整体失败，不写入任何内容：

1. 用 `PositionEvent.public_id` 和 `PositionEvent.user_id == me` 查到事件。
2. 用 `TradingPosition.id == event.position_id` 查持仓，要求 `position.user_id == me`、`position.account_id == event.account_id`、`position.instrument_id == event.instrument_id`。
3. 用 `TradingAccount.id == event.account_id` 查账户，要求 `account.user_id == me`。
4. 以上任一步失败，返回 `404 DECISION_LINK_TARGET_NOT_FOUND`。这一步在幂等记录之前执行。
5. `event.event_type` 必须属于 `trading_position_write_service.TRADE_EVENT_TYPES`（约 35 行，即 `OPEN / ADD / REDUCE / CLOSE`），否则返回 `422`。
6. 如果 `position.status == VOID`、`position.deleted_at` 非空，或该事件不在 `_active_trade_events(db, position)`（约 158 行）的结果中（即已被 `REVERSAL` 撤销），返回 `409 DECISION_LINK_TARGET_INACTIVE`。有效性判断复用这个函数，不另写一套定义。
7. 要求 `event.event_time >= impulse.occurred_at - 5 分钟`（容差覆盖手机录入的延迟），否则返回 `422`。
8. 标的不一致时允许关联，但在响应中加 `symbol_matches=false` 提示，不阻止。

冲动头行本身也要先通过 owner 校验。校验顺序为：冲动 owner（404）→ 成交链 owner（404）→ 幂等重放 → 版本与状态（409）→ 成交有效性（409 / 422）。

## 4. 状态机与时区

### 4.1 冲动

```mermaid
stateDiagram-v2
    [*] --> OPEN: CREATE（冷静期 = occurred_at + cooldown_hours）
    OPEN --> OPEN: REVISE（reason；可改冷静期）
    ABANDONED --> ABANDONED: REVISE（reason；只改内容）
    EXECUTED --> EXECUTED: REVISE（reason；只改内容）
    EXECUTED_PENDING_LINK --> EXECUTED_PENDING_LINK: REVISE（reason；只改内容）
    ARCHIVED_UNREVIEWED --> ARCHIVED_UNREVIEWED: REVISE（reason；只改内容）
    OPEN --> ABANDONED: REVIEW
    OPEN --> EXECUTED: REVIEW（关联至少 1 笔有效成交）
    OPEN --> EXECUTED_PENDING_LINK: REVIEW（pending_link_note）
    OPEN --> ARCHIVED_UNREVIEWED: archive-overdue
    EXECUTED_PENDING_LINK --> EXECUTED: REVISE_REVIEW（补关联）
    ABANDONED --> EXECUTED: REVISE_REVIEW（reason）
    ABANDONED --> EXECUTED_PENDING_LINK: REVISE_REVIEW（reason）
    EXECUTED --> ABANDONED: REVISE_REVIEW（reason，例如关联错误）
    ARCHIVED_UNREVIEWED --> ABANDONED: REVISE_REVIEW（reason，迟到复核）
    ARCHIVED_UNREVIEWED --> EXECUTED: REVISE_REVIEW（reason）
    ARCHIVED_UNREVIEWED --> EXECUTED_PENDING_LINK: REVISE_REVIEW（reason）
    OPEN --> WITHDRAWN
    ABANDONED --> WITHDRAWN
    EXECUTED --> WITHDRAWN
    EXECUTED_PENDING_LINK --> WITHDRAWN
    ARCHIVED_UNREVIEWED --> WITHDRAWN
    WITHDRAWN --> [*]
```

- 冷静期只是提醒。`OPEN` 状态在冷静期内也可以直接复核为 `EXECUTED`，以便记录已经发生的成交。
- **冷静期内执行**（守纪统计）只按首次 `REVIEW` 之前那一版的 `cooldown_until` 判断，此后对冷静期的任何修订都不能改变它。有有效关联时，任一关联事件的 `event_time` 早于该值即计为冷静期内执行；待关联时，按首次复核的 `recorded_at` 判断。读模型字段为 `reviewed_before_cooldown_end`。
- `cooldown_until` 是绝对 UTC 时间，等于 `occurred_at + N 小时`，不受夏令时影响。只有 `OPEN` 状态可以通过 `REVISE` 修改它，新值须在 `[max(occurred_at, 服务器当前时间), occurred_at+720h]` 范围内，即只能延长或从现在起结束，不能改到过去。原值保留在旧版本中。其他内容字段（标的、意图、触发、看到的价格、备注）在除 `WITHDRAWN` 外的状态都可以修订，状态保持不变。修订不会改写已有的价格判定：判定行记录了它依据的 `impulse_version_no`。
- 派生的展示状态：`OPEN` 且当前时间早于 `cooldown_until` 时为 `COOLING`，否则为 `AWAITING_REVIEW`。`EXECUTED` 但所有关联都已失效时为 `EXECUTED_LINK_INACTIVE`。
- `archive-overdue` 请求体带 `week_start`，与服务器当前周不一致时返回 `409 WEEK_CLOSED`。它只归档同时满足以下条件的冲动：`status=OPEN`，且 `cooldown_until < 本周 starts_at`。归档原因由系统固定写为“断更归档：周检时冷静期已过，未复核”。冷静期在本周内到期的冲动留在本周正常复核，不追补以前的周。
- 迟到复核（从 `ARCHIVED_UNREVIEWED` 改判）在统计中单独显示为“迟到复核”，不混进按时复核的样本。

### 4.2 周检

- 状态只有 `COMPLETED` 和 `WITHDRAWN`。`WITHDRAWN` 可以经 `restore`（必须写原因）恢复为 `COMPLETED`，因为同一周不能重建。“缺失”不建行，读模型按周推算出没有周检的周。
- 只能为“当前周”创建周检。客户端提交它看到的 `week_start`，服务器按当前时间和用户时区重新计算。两者不一致时返回 `409 WEEK_CLOSED`，前端提示“这一周已结束”并刷新到新的一周，不会悄悄写进新周。同一个 key 下周重放时，因为请求体未变，仍然返回原响应。不提供补建以往周检的接口，上周也没有宽限期（2026-12-19 本人拍板，§11 已决 1）。断更回来时只处理当周，以往缺失的周在历史中显示为“未周检”。
- 已有周检可以修订、撤回、恢复，包括以往的周，`reason` 必填。每次追加新版本时，按头行冻结的 `[starts_at, ends_at)` 重新计算并冻结 `summary_snapshot`，旧版本保留原来的快照。
- `QUICK_NO_CHANGE` 的前提，在锁内复核：本周有效成交 = 0，本周新建冲动 = 0，待复核冲动（`AWAITING_REVIEW`）= 0，`improvement.action ∈ {KEEP, NONE}`。不满足时返回 `409 WEEKLY_CHECK_QUICK_NOT_ALLOWED`，并返回不满足的项。
- 撤回周检不会撤回它所创建的改进项；改进项需要单独撤回。

### 4.3 改进项（第一刀）

`ACTIVE → SUPERSEDED`：周检选择 `REPLACE` 时，锁内为旧项追加 `SUPERSEDE` 版本，`superseded_by_id` 指向新项。`ACTIVE → WITHDRAWN`：需要原因。`REVISE`（`POST /improvements/{id}/revisions`）只改文字，必须写原因，状态保持 `ACTIVE`。`KEEP` 可以带 `expected_active_public_id`，与当前活跃项不一致时返回 `409 IMPROVEMENT_ACTIVE_CONFLICT`。任一时刻每个用户最多只有一条 `ACTIVE`。

### 4.4 周边界

- 周的范围是 `[周一 00:00, 下周一 00:00)`，按用户 `User.timezone`（IANA）计算，用 `zoneinfo` 把本地午夜换算成 UTC。夏令时切换所在的周可能是 167 或 169 小时，以换算结果为准，不按固定 168 小时计算。
- `week_start = (now 的本地日期) - weekday` 天。周检头行把 `timezone`、`starts_at`、`ends_at` 冻结下来，之后修改时区不会改写旧周的范围。改时区后的新周如果与旧周的本地日期重叠，以 `UNIQUE(user_id, week_start)` 为准。
- 成交按 `PositionEvent.event_time` 是否落在 `[starts_at, ends_at)` 归周。冲动按 `occurred_at`，Finhub 盘后核对按 `ResearchExecutionCheck.checked_at`，冷静期到期按 `cooldown_until`。随笔 `JournalEntry` 只有本地 `date` 列，按 `week_start ≤ date ≤ week_start+6` 归周。
- 前端只展示后端返回的周边界，不在设备时区下自行计算。

## 5. 读模型

实现放在 `backend/services/decision_read_service.py`。所有读取都是纯查询，不 flush，不 commit，不加锁，不触发 backfill。

### 5.1 冲动镜像 `GET /mirror?symbol=&market=`

```python
class MirrorOut(BaseModel):
    symbol: str; market: Market; generated_at: datetime
    past_impulses: list[ImpulseSummary]     # 同标的，排除 WITHDRAWN，按 occurred_at desc，最多 20 条
    review_counts: ReviewCounts             # 只统计已复核的样本，见下
    related_trades: list[TradeRef]          # 同标的的有效成交，最多 10 笔
    active_improvement: ImprovementOut | None
    price_outcomes: list[PriceOutcomeSummary] | None   # 纯查库。能力开启时读系统判定行，并合入手动填价（manual_count 单列）；能力关闭时只按手动填价计算，不展示系统判定；两者都没有时为 None
    min_sample_for_ratio: int               # = 10
```

- `ReviewCounts` 包含 `abandoned`、`executed`（至少有一条有效关联）、`executed_link_inactive`、`executed_pending_link`、`unreviewed`（`ARCHIVED_UNREVIEWED` 加当前待复核）、`late_reviewed`、`executed_during_cooldown`，以及 `reviewed_total = abandoned + executed + executed_pending_link`。
- **样本过少规则**：`reviewed_total < 10` 时，`ratios` 字段为 `null`，前端只显示数量。达到 10 时才返回各结果占比，并始终同时显示样本数。`unreviewed` 总是单列，不进分母。“放弃”不标注为成功。
- `related_trades` 的标的匹配规则：`TradeInstrument.asset.display_symbol` 大写后等于 `symbol`。市场映射为：`US` 对应 `STOCK/FUND + US`，`CRYPTO` 对应 `CRYPTO`。`HK` / `OTHER` 目前没有可入账的成交，返回空列表并标明“尚未入账”。
- 没有数据时返回空数组和全零计数，前端不显示任何占位结论。

### 5.2 周检汇总 `GET /weekly/current`

返回 `week{week_start, timezone, starts_at, ends_at}`、`check: WeeklyCheckDetail | None`，以及：

| 区块 | 查询 |
|---|---|
| `trades` | 本人 `PositionEvent`，类型为 `OPEN/ADD/REDUCE/CLOSE`，`event_time` 落在本周，并满足有效条件（§5.3） |
| `pending_reasons` | 上一行的事件中，`reason`、`invalidation_rule`、`planned_exit_rule` 三项都为空的部分（即 PJ-001 的三个问题） |
| `impulses_due` | `status=OPEN` 且 `cooldown_until < now`；其中 `cooldown_until < starts_at` 的单列为 `overdue`，供一键归档 |
| `impulses_this_week` | 本周 `occurred_at` 的冲动，按展示状态计数 |
| `finhub_checks` | 本人 `ResearchExecutionCheck` 中 `checked_at` 落在本周的记录（只读，不修改）；`next_improvement` 非空的一并列出 |
| `journal_entries` | 本人 `JournalEntry` 中 `date` 在 `[week_start, week_start+6]` 的随笔（只读，只列数量和前 80 字） |
| `open_positions` | 本人 `TradingPosition`：`status=OPEN`、`financially_open`、`deleted_at IS NULL`、账户属于本人 |
| `latest_snapshots` | 复用 `account_valuations.overview` 的逻辑，抽出为服务函数（见 §10 共享文件） |
| `unbooked` | 状态为 `EXECUTED_PENDING_LINK` 的冲动数；外加固定提示“港股、期权、USDT 成交尚未入账” |
| `active_improvement` | 当前唯一的 `ACTIVE` 项 |
| `quick_eligible` | §4.2 条件的计算结果，以及不满足的项 |

保存周检时，把上述各区块的计数和 `generated_at` 写入 `summary_snapshot`。只存计数和 public_id，不存金额。

`GET /weekly` 返回最近 N 周（默认 12）。每一周都列出，没有周检的周 `check=null`，用于显示“断更”。

### 5.3 有效成交（统计口径）

```sql
event.user_id = :me AND position.user_id = :me AND account.user_id = :me
AND event.position_id = position.id AND event.account_id = position.account_id
AND event.instrument_id = position.instrument_id AND account.id = event.account_id
AND event.event_type IN (:TRADE_EVENT_TYPES)          -- OPEN / ADD / REDUCE / CLOSE
AND position.status <> 'VOID' AND position.deleted_at IS NULL
AND NOT EXISTS (SELECT 1 FROM position_events r
                WHERE r.position_id = event.position_id
                  AND r.event_type = 'REVERSAL' AND r.reverses_event_id = event.id)
```

这是 `trading_position_write_service._active_trade_events` 加上 owner 条件后的批量 SQL 版本。§9 用同一批数据断言两者得到的事件集合相同，避免出现两套口径。关联的 `active` 也在读取时按这一条件重新计算。关联失效的冲动不计入“已执行”，计入 `executed_link_inactive`。`/trade-candidates` 同样使用这个口径。

## 6. 价格证据

集成点依据 price-scout 的调研（看板 #41，行号表见其 `price-evidence-integration-points.md`）。下文引用的行号以 `bef0d03` 为准。

### 6.1 能力与双重开关

- 能力名为 `DECISION_PRICE_EVIDENCE`。runtime flag key 由 `capability_service.CAPABILITY_ROLLOUT_FLAG_KEYS` 自动生成，为 `capability.decision_price_evidence.v1`。
- 生效公式沿用 `DEPLOYMENT_ALLOWLIST_AND_RUNTIME_ROLLOUT`：部署环境变量 `DEPLOYMENT_CAPABILITY_ALLOWLIST` 含该 token，并且数据库 `FeatureFlag` 已开启，两者都满足才生效。缺失、过期或格式错误一律视为关闭。新能力加入 `journal_beta_v1.json` 的 `default_disabled` 和 `runtime_flag_keys`（约 352–367 行），`release_contract.py` 的 `require_exact`（约 446–468 行）同步更新。
- 能力关闭时：
  - **API**：路由参照 `main.py` 约 200–296 行的 `include_allowlisted_lazy_routes` 或 disabled router 挂载，并带 `require_runtime_capability`。关闭时返回 `404 FEATURE_DISABLED`，不进入 baseline OpenAPI。
  - **job**：新增队列 `decision_price`，登记到 `job_service._QUEUE_CAPABILITIES`（约 19 行），关闭时 worker 不认领。producer 先检查能力，不满足就不写 `JobRun`。handler 参照 `derived_refresh_handlers.py` 约 84–98 行懒加载，执行前再检查一次能力。
  - **前端**：按 effective capabilities 隐藏价格区块。手动填价（§1.2 `decision_manual_prices`）不受开关影响。
- 不打开 `MARKET`，不挂载 `/api/market` 和 `position_market_analysis`。不 import `services.providers`，因为它的 `__init__` 会加载 akshare 并把全局 `NO_PROXY` 改成 `*`；也不 import `market_data_service` 或 `market_data_orchestrator`。`test_journal_baseline_profile.py` 约 248–293 行的禁止导入断言要加入新能力的场景。

### 6.2 数据源、凭据与隐私

- 新模块 `backend/services/decision_price/` 只依赖 `httpx`，不复用 `MarketDataService`。个人版镜像没有安装 finnhub、yfinance、binance、pandas，api 容器内存上限为 230m（`compose.yaml`）。
  - **美股**：有 Finnhub key 时调用 Finnhub REST 日线；没有 key、权限不足或返回空数据时，回退到 Yahoo chart REST（`query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&events=split`，即 yfinance 底层使用的接口，用 httpx 直连）。这里与计划的“回退 yfinance”同源但不安装 yfinance 包，实施时在 ADR 中注明。
  - **加密货币**：调用 Binance 公共 `GET /api/v3/klines`（`interval=1d`），按 UTC 日解析，单位为 `USDT`。不复用 `binance_provider.get_klines`，因为它吞掉所有异常并返回 `[]`，还按本地时区计算日期（约 123、132 行）。
  - 每个请求区分 `OK / EMPTY / HTTP_ERROR / PARSE_ERROR`。只有 `OK` 写入日线，其余结果写入水位的 `last_error`。
- **Finnhub key**：只从受管来源读取，不进入用户设置。B 块提供 `set_finnhub_key_provider(callable)`，默认实现读取 `FINNHUB_API_KEY` 环境变量。个人版的 `serve.py` 注册另一个实现：读取加密的 `IntegrationCredential(provider_key='personal_market')`，并且只在 `is_active` 且 `source == 'finnhub'` 时使用（解密复用 `personal_admin.read`）。不改 `platform_config_service.get_finnhub_api_key`。
- **隐私**：查询只发送代码，不发送账户信息，不写入 Finhub。HK 和 OTHER 市场第一刀不抓取，判定为 `UNKNOWN(UNSUPPORTED_MARKET)`。

### 6.3 存储（行情沿用现有表；判定表随 A 的迁移建立；B 不新增迁移）

price-scout 结论：现有表能承载来源、计价单位、复权口径和抓取时间，表已由 `9cad10111213` 迁移建立。属于用户的判定结果存入 A 迁移建立的 `decision_price_evaluations`（§1.2）。B 不新增迁移。

| 用途 | 表 | 写法 |
|---|---|---|
| 参照标的 | `asset_master` | 每个 `(market, provider_symbol)` 一行，`canonical_code = 'DPE1:{market}:{provider_symbol}'`，`asset_type='PRICE_REFERENCE'`，`quote_currency` 为计价单位，`metadata_json={'decision_price_reference': {...}}`。这种 canonical_code 不会与 `JRN1:` 哈希码或旧数据中“canonical_code 就是代码”的写法冲突，也不会通过 `_asset_matches`，因此不影响交易标的解析。不创建 `TradeInstrument`。 |
| 日线 | `price_bars_daily` | `provider` 用专属值，实际存储为小写的 `dpe_finnhub / dpe_yahoo / dpe_binance`，因为 `_provider_key` 会转小写（`market_data_repository.py` 约 40 行），文档和测试断言都按小写写。专属值与旧 MARKET 的 provider 键分开，避免互相覆盖。`adjustment_mode`：美股暂定为 `SPLIT_ADJ`（假设 Finnhub 和 Yahoo 返回的都是拆股调整后的 OHLC；不能沿用旧代码把 `auto_adjust=False` 标成 `RAW` 的做法），Binance 为 `RAW`。离线 fixture 只能验证解析逻辑；复权口径本身要以数据源文档或脱敏的真实响应为依据，写入 B 的验收记录。`currency` 为数据源实际计价单位（`USD` / `USDT`），`received_at` 为抓取时间，`raw_payload` 只保存数据源的原始 OHLC 和时间戳。 |
| 抓取状态 | `market_data_watermarks` | `data_type='DECISION_DAILY_BAR'`，`provider` 同上。`last_success_at`、`last_error`、`covered_from / covered_to` 用于显示“最近一次成功时间”。 |
| 拆股事件 | 不单独建表 | 由 job 在拉日线时从 Yahoo chart 的 `events=split` 一并取得（美股的每次判定都会拉一次，包括日线来自 Finnhub 的情况），只写入判定行的 `evaluation_snapshot.split_events`。读取路径不发任何网络请求。 |
| 判定结果 | `decision_price_evaluations`（A 建表） | 只由 job 追加写入。输入不变时，依靠 `UNIQUE(impulse_id, kind, inputs_hash)` 不重复写；结果为 `TOUCHED`，或窗口完整的 `NOT_TOUCHED / UP / DOWN / FLAT` 后，该 `(impulse, kind)` 不再重算；`UNKNOWN` 每天重算，直到窗口结束 10 天后停止。 |

- 写入日线复用 `market_data_repository.upsert_daily_bars`（约 462 行），但只传入缺失的日期，已有日期不重新抓取、不覆盖。这个 repository 只依赖 `models`，不会把 providers 带进来。
- 日线可能被 upsert 覆盖，所以判定所用的每根日线（`provider, trading_date, high, low, close, currency, adjustment_mode, received_at`）都写进 `decision_price_evaluations.evaluation_snapshot`。本人确认（通过 `evaluation_id`）、镜像统计和导出引用的都是这个已经持久化的快照。
- 行情表不带 `user_id`，只能通过本人冲动间接读取。API 只接受本人冲动的 public_id，不提供按任意代码查询的接口，因此不会暴露别人关注过的标的。

### 6.4 回填 job

- job key 为 `decision_price_evidence.daily_backfill`，队列为 `decision_price`，走现有 DB job worker。`JobDefinition` 由 `jobs.ensure_backfill_definition(db)` 幂等创建（参照 `market_data_job_service._ensure_definition`），`queue_name='decision_price'`，`retry_policy={'max_attempts': 1}`，调用前先检查能力。handler 登记在 `derived_refresh_handlers.build_default_job_handlers`（约 84 行），写法与 MARKET 分支相同：能力生效时才懒加载并登记，执行前再检查一次能力。
- **producer** 是函数 `maybe_enqueue_daily_backfill(db, now)`。条件：能力生效，且当前时间晚于 `America/New_York` 18:30。去重用 system-owned `IdempotencyKey`：`user_id=NULL`、`scope='decision-price.daily-backfill.v1'`、`key=<纽约日期>`、`ttl=None`，由现有部分唯一索引 `uq_idempotency_keys_system_scope_key` 保证唯一。只要该记录存在，不论 `JobRun` 是排队、完成还是失败，都不再入队。新建的 `JobRun` 通过 `IdempotencyKey.job_run_id` 关联。这样可以避开 `JobRun.idempotency_key` 只有索引、没有唯一约束的问题（`models.py` 约 2266 行）。旧的 `market.daily_backfill` 没有定时调度且受 MARKET 守卫，不复用。
- **调度入口**：个人版 `serve.py` 的 `refresh()` 循环目前只消费 `derived` 队列（约 95–102 行）。D2 块在循环中追加两步：`maybe_enqueue_daily_backfill`，以及 `run_worker_batch(queue_name='decision_price', limit=1)`。两步都在能力关闭时立即返回，不写入任何内容。Mac 个人版（`scripts/personal_journal.py`）第一刀不开启价格能力。
- **标的范围**：所有冲动中，当前状态不是 `WITHDRAWN`、`occurred_at` 在最近 60 天内、市场为 US 或 CRYPTO 的 `(market, symbol)`，去重。
- **时间窗口**：从 `occurred_at` 所在交易日的前 1 个交易日，到 `min(最后一个已收盘交易日, max(occurred_at + 35 天, “更好价格”窗口的 d1))`，只补缺失的日期。这样冷静期长达 720h 的冲动也能覆盖完整窗口。标的范围里的“60 天内”也按同样的上限放宽。
- **失败**：不自动重试付费请求（Finnhub）。错误写入水位，下一个纽约日再试。Yahoo 和 Binance 同样不在本次运行内重试。Finnhub `/stock/candle` 对免费 key 很可能返回 403：一旦收到 401 或 403，当天不再请求 Finnhub，剩余标的改走 Yahoo，并把实际表现写入验收记录。密钥 provider 抛出异常时（例如 `personal_admin.read` 抛出 `HTTPException(503)`），job 捕获后按“没有 key”处理，并把错误码写入水位。
- **结果写入**：同一个 job 在补完日线后，对范围内每个冲动的每个 `kind` 运行 §6.5 的判定，把结果追加到 `decision_price_evaluations`。`user_id` 取自冲动头行，`request_id` 用 `job_run_public_id`。
- **资源**：逐个标的串行处理，每次请求不超过 40 根日线，不缓存全量数据。在 1 GB VPS 和 230m 容器上记录峰值 RSS 与耗时，作为验收数据。

### 6.5 判定算法

输入为参考价 `P`（计价单位 `u`，方向 `dir`）、窗口 `[d0, d1]`（交易日）、日线集合 `B`，以及拆股事件 `S`。输出为 `TOUCHED / NOT_TOUCHED / UNKNOWN(reason)`，加上判定快照。

1. **窗口起点**：冲动当天的日线可能包含冲动之前的价格，所以 `d0` 取 `occurred_at` 之后的下一个交易日。美股按纽约日期判断；加密货币取下一个 UTC 日。
2. **预期交易日**：美股用 `market_session_calendar.expected_daily_sessions('US', d0, d1)`，它对其他市场返回 `None`；加密货币取 `[d0, d1]` 内的每个 UTC 日。只计算到最后一个已收盘的交易日。本地假日表不含临时休市（例如国丧日），这类日子会导致相关窗口长期显示“未知”。这是安全方向的失败，可以接受。
3. **可比性**：
   - `u` 不等于日线的 `currency` 时，判定为 `UNKNOWN(UNIT_MISMATCH)`。例如看到价是 USD、BTC 日线按 USDT 计价，不按 1:1 换算。
   - 美股：如果 `S` 中有除权日落在 `(occurred_at 日期, 所用日线中最晚的 received_at 日期]`，判定为 `UNKNOWN(SPLIT_IN_WINDOW)`；拆股事件拉取失败时，判定为 `UNKNOWN(SPLIT_STATUS_UNKNOWN)`。原因是本人记录的是当时的名义价格，而日线是抓取时按拆股调整后的价格，中间发生过拆股就不可比。
4. **已触及**：存在 `b ∈ B`、`b.trading_date ∈ [d0, d1]`，满足 `dir=BELOW` 时 `b.low ≤ P`，或 `dir=ABOVE` 时 `b.high ≥ P`，即判定为 `TOUCHED`，附最早的日期和 provider。不要求窗口完整。
5. **未触及**：只有窗口内每个预期交易日都有日线，并且 `d1` 不晚于最后一个已收盘交易日时，才能判定为 `NOT_TOUCHED`。
6. 其余情况为 `UNKNOWN(INCOMPLETE)`，附缺失天数和水位的 `last_success_at`。抓取失败时显示最近一次成功的时间和“未知”。

判定快照 `evaluation_snapshot` 包含：`algorithm='touch.v1'`、`impulse_version_no`、`P / u / dir / d0 / d1`、`expected_sessions`、`used_bars[]`（见 §6.3）、`split_events[]`、`split_status`、`result`、`reason_code`。快照由 job 写入 `decision_price_evaluations`，`inputs_hash` 对除结果以外的输入部分计算。判定进入终态后，即使本人再修订 `seen_price` 也不重算，前端标出“依据第 N 版”（§7.1）。

第一刀的用途：

- **等待后是否出现过更好的价格**：`P = seen_price`。买入类（`BUY / ADD`）用 `dir=BELOW`，卖出类（`SELL / REDUCE / SHORT`）用 `dir=ABOVE`，`OTHER` 不判定。窗口为 `[d0, cooldown_until 之后第 5 个交易日]`。
- **放弃后 N 天**：N 取 7 天和 30 天（日历日）。取 `occurred_at + N` 之前最后一个交易日的收盘价，与参考价比较，得出“上涨 / 下跌 / 持平（±0.5% 以内）/ 未知”。参考价优先用可比的 `seen_price`，否则用 `d0` 前一个交易日的收盘价。镜像只统计 `ABANDONED`，显示样本数，样本不足 10 个时只显示数量（§5.1）。可比性规则同第 3 步。
- **本人确认作为修订追加**：在 `decision_manual_prices` 中追加 `TOUCH_CONFIRMATION`，`evaluation_id` 指向确认时最新的系统判定行（能力关闭或尚无判定时为 `null`）。读模型同时返回最新的系统判定和本人确认，两者都保留，本人确认不覆盖系统结果。
- **手动填价兜底**：能力关闭，或系统判定为 `UNKNOWN` 时，本人可以用 `PRICE_OBSERVATION` 填某日价格。N 天结果按手动价计算，标注“手动 · 来源 · 记录时间”，与系统结果并列显示，不合并。

### 6.6 价格端点（受能力开关控制）

- `GET /api/decision-price-evidence/impulses/{impulse_public_id}`：先做 owner 校验，不属于本人时返回 `404 DECISION_NOT_FOUND`。这是纯数据库读取，返回每个 `kind` 的最新 `PriceEvaluationOut`、每个 `kind` 的判定历史，以及水位的 `last_success_at / last_error`。
- 不开放管理员状态端点：个人版 `serve.py` 拦截了 `/api/admin/*`（`/api/admin/jobs` 除外）。job 运行结果通过现有 `/admin/jobs` 页面查看。
- 镜像的 `price_outcomes` 由 A 的 `decision_read_service` 直接查 `decision_price_evaluations` 和 `decision_manual_prices` 得到，不 import B 的任何模块。能力开关只决定是否展示系统判定（§5.1）。
- 导出（§8）始终包含已存的判定行，因为它们是本人记录的一部分，导出时不发任何网络请求。
- 价格证据不写入 position、event、ledger、snapshot，也不进入时间线读模型。测试断言 `/api/timeline/home` 的响应中不含价格字段，相关表的行数不变。

### 6.7 开启方式

- **部署 allowlist**：`deployment/personal/compose.yaml` 约 39 行目前是 `DEPLOYMENT_CAPABILITY_ALLOWLIST: ""`，改为 `"DECISION_PRICE_EVIDENCE"`。该变量只在启动时读取一次。Mac 个人版 `scripts/personal_journal.py` 约 43 行保持为空。
- **runtime flag**（§11 已决 4）：个人版启动时自动、幂等地打开。D2 在 `deployment/personal/serve.py` 的 `prepare()` 中实现，这也是个人版现有的 bootstrap 惯例：owner 的创建和晋升也在这里完成并留审计。不放进后端的通用 lifespan，避免影响其他部署。规则如下：
  - 只有当进程的部署 allowlist（由现有解析函数读取 `DEPLOYMENT_CAPABILITY_ALLOWLIST`）包含 `DECISION_PRICE_EVIDENCE` 时才执行；不包含时不读也不写 `FeatureFlag`。
  - 执行时，检查 `FeatureFlag(key='capability.decision_price_evidence.v1')` 是否已处于无范围限制的全量开启状态（即四项同时满足：`enabled=True`、`expires_at=None`、`rollout_percentage=None`、`actor_targets=[]`；注意 `platform_config_service.py` 约 121–127 行中，当 `rollout_percentage` 非空（哪怕是 `100`）或 `actor_targets` 非空时，后台 job 等无 `actor_key` 的调用会直接返回 `False`）。若行不存在或四项中任一项不满足，就写成 `enabled=True`、`expires_at=None`、`rollout_percentage=None`、`actor_targets=[]`，并在同一事务内追加 `SecurityAuditEvent(event_type='PERSONAL_CAPABILITY_FLAG_ENABLED', actor=owner)`。四项都已满足时不写入，也不留审计，重启多少次都一样。
  - ceiling 仍由 allowlist 决定，数据库不能扩大它。从 allowlist 去掉这个 token 并重启后，能力立即关闭；flag 行保留原样，启动代码不会去关闭它。
  - Mac 个人版的 allowlist 为空，所以不会写入。
  - 不提供 CLI，也不开放管理端点。

## 7. 前端

### 7.1 路由与页面

| 路由 | 文件 | 内容 |
|---|---|---|
| `/decisions` | `app/(product)/decisions/page.tsx` | 决策首页：“记冲动”按钮、待复核和冷静中的冲动、活跃改进项、本周周检入口、最近冲动 |
| `/decisions/new` | `app/(product)/decisions/new/page.tsx` | 逆向一问，然后表单，然后镜像 |
| `/decisions/weekly` | `app/(product)/decisions/weekly/page.tsx` | 本周周检、历史周、一键归档 |
| `/decisions/[id]` | `app/(product)/decisions/[id]/page.tsx` | 冲动详情：版本历史、复核、关联成交、手动填价、价格证据 |

组件放在 `components/decisions/`：`ContrarianPrompt`、`ImpulseForm`、`ImpulseMirror`、`ImpulseReviewDialog`（使用 `components/ui/Dialog` 或 `Drawer`）、`TradeEventPicker`（数据来自 `GET /api/decisions/trade-candidates`，只列出 §5.3 口径下本人的有效事件，默认按冲动的标的和 `occurred_at - 5 分钟` 过滤，可以取消标的过滤）、`VersionHistory`、`ManualPriceForm`、`PriceEvidencePanel`（能力开关控制）、`WeeklySummary`、`WeeklyCheckForm`、`ImprovementCard`。

交互要点：

- `/decisions/new` 第一屏只有逆向问题“如果今天没涨，我还会买吗？”和三个按钮：会 / 不会 / 说不准。第二屏在同一屏内要求填写标的、市场，以及两组必选 chip：“想做什么”（买入 / 加仓 / 卖出 / 减仓 / 做空 / 其他）和触发类型。两组都不预选，因为“想做什么”决定价格判定的方向，系统不替本人填。“先等待”是主按钮，使用默认的 24 小时冷静期；看到的价格、冷静时长和备注都折叠起来。保存后在同一页展示镜像。目标是 30 秒内完成。
- 冲动的提交按钮在发起请求前生成 `Idempotency-Key`（`crypto.randomUUID()`），并在本次表单生命周期内复用。网络重试时沿用同一个 key。周检和归档请求带上页面加载时得到的 `week_start`；收到 `409 WEEK_CLOSED` 时，提示“这一周已结束”并重新加载。
- 复核对话框在选择“已执行”时打开成交选择器；没有可选成交时，提示改选“已执行、待关联”。
- 所有原因输入框都必填，例如“修改原因”“撤回原因”，没有默认文案。
- 价格判定旁边始终标出“依据第 N 版”（`impulse_version_no`）。判定进入终态后不再重算，所以当前版本号大于 N 时（例如之后修订过看到的价格），要提示“此后的修订未参与判定”。adapter 提供 `evaluationBasisLabel(evaluation, currentVersionNo)`。
- 时间显示使用 `journal-time.ts` 和用户时区。补记时用 `DateTimePicker` 选择用户时区下的本地时间。
- 数字使用 `.tn-nums` 或 `font-mono`，颜色只用 `globals.css` 中的语义变量。涨跌只描述方向，不使用盈亏配色。

### 7.2 读模型适配器

- `frontend/lib/api/decisions.ts`：请求类型、响应类型和 `decisionsAPI`，与 `api/account-valuations.ts` 同构，类型写在这个文件里，不改动 `read-models.ts`。
- `frontend/lib/adapters/decisions.ts`：展示状态文案、样本数规则（`ratios == null` 时只渲染数量）、周范围文案、关联失效文案、价格判定文案（已触及 / 未触及 / 未知及原因）。
- 不引入 legacy DTO，`legacy-ui-boundaries.test.mts` 的 allowlist 保持不变。

### 7.3 390px 布局

单列布局。逆向一问的三个按钮宽度占满、高度至少 44px。“先等待”在 `MobileBottomNav` 上方以 sticky 方式固定，不能被底部导航遮挡。触发类型和“想做什么”都用两列网格的 chip，不用下拉框，390px 下两组加上标的输入框要在同一屏内显示完。镜像默认折叠为一行摘要，例如“这个标的有 3 次冲动，2 次已复核”，点击后展开。版本历史用 `Drawer` 展示。页面不允许出现横向滚动，断言 `scrollWidth <= innerWidth`。

### 7.4 导航、白名单与 SPA 映射

- `frontend/lib/navigation.ts`（C）：在 `productItems` 中 `/timeline` 之后加入 `{ href: '/decisions', label: '决策', icon: 'decisions', section: 'product' }`，并扩展 `icon` 联合类型。`getMobileBottomNavigationItems` 排除 `/daily`，让手机底部导航用“决策”替换“日历”，仍为 5 个标签（§11 已决 2）。日历保留在桌面侧栏、命令面板和 `/daily` 直链中。`frontend/tests/navigation.test.mts` 断言：手机底部导航含 `/decisions`、不含 `/daily`；桌面侧栏两者都有。
- `CommandPalette.tsx`：增加 `nav-decisions` 和快捷动作 `act-impulse`（记冲动，指向 `/decisions/new`）。
- 时间线首页在“记一笔”旁边增加“记冲动”入口，链接到 `/decisions/new`。只改动入口组件，不改时间线读模型。
- `deployment/personal/cloudflare.config.ts`：在 `triggers` 中加入 `"decisions*"`。
- `deployment/personal/web/index.tsx`：增加 4 个 import。`routes` 中加入 `'/decisions'`、`'/decisions/new'`、`'/decisions/weekly'`，正则分支加入 `/^\/decisions\/[^/]+$/ → DecisionDetail`。精确匹配优先，因此 `new` 和 `weekly` 不会被当成 ID。
- `deployment/personal/web/navigation.ts`：`isProductPage` 正则加入 `decisions`，`useParams` 的正则加入 `decisions`。
- `deployment/personal/web/navigation.test.cjs`：增加 `/decisions` 的导航用例和 mock 数据，覆盖 390px 和桌面两个视口。现有用例在手机宽度下会点击 `a[href="/daily"]:visible`，底部导航替换后会找不到这个链接。改为：手机宽度下先点击 `a[href="/decisions"]`，再用直链或命令面板进入 `/daily` 完成日历断言；桌面宽度仍从侧栏点击 `/daily`。

## 8. 导出与恢复

- `GET /api/decisions/export` 返回 `format='decision-journal.v1'`、`exported_at`、`timezone`，以及 `impulses`（头行和全部版本，每个版本带关联）、`manual_prices`（完整修订链）、`price_evaluations`（全部判定行，含 `evaluation_snapshot`）、`weekly_checks`（头行和全部版本，含 `summary_snapshot`）、`improvements`（头行和全部版本），还有各类计数和 `sha256`。
- 导出包括撤回的记录、归档的记录和全部历史版本。金额用十进制字符串，时间用 UTC ISO。
- `sha256` 的算法与 `account-valuations.v1` 相同：对除 `exported_at` 和 `sha256` 以外的载荷，用 UTF-8 JSON、key 排序、无分隔空格、保留非 ASCII 的方式计算。
- 系统日线不进入个人导出，因为它是可以重新抓取的公共数据。每条判定的 `evaluation_snapshot` 已经包含所用日线的 `provider / trading_date / high / low / close / currency / adjustment_mode / received_at` 以及拆股事件，导出中有完整的证据。
- 恢复方式是 PostgreSQL 备份（`deployment/personal/backup.sh` 及其解密流程），不提供 JSON 回灌。恢复验证见 §2。PJ-005 的可携带导出清单中要加入这个端点；更新清单属于 D 块的文档工作。

## 9. 测试计划

后端（`backend/tests/`）：

| 文件 | 覆盖 |
|---|---|
| `test_decision_journal_api.py` | 创建（LIVE / BACKFILL）；LIVE 的 `occurred_at` 与 `created_at` 来自同一个数据库时钟；拒绝客户端提交 `created_at` / `recorded_at` / `version_no`；`intended_action` 缺失时 422；补记必须写原因，`occurred_at` 不能是未来时间也不能超过 30 天；冷静期默认值和范围；非 `OPEN` 状态修订冷静期、把冷静期改到过去都被拒绝；首次复核之后再修订，`reviewed_before_cooldown_end` 不变；状态机的每条合法和非法迁移；原因为空时 422；撤回；对象不存在时 404；`expected_version` 冲突；手动填价的 CHECK 约束、并发修订返回 409、撤回时只需提交原因；`/trade-candidates` 的口径 |
| `test_decision_journal_idempotency.py` | 每个 scope 的重放返回相同响应且不产生新行；成功后以相同 key 重试，得到的是原响应而不是 `VERSION_CONFLICT`；同一个 key 换请求体返回 409；同一个 key 与同样的请求体先后发到 `revisions` 和 `withdraw`，不会互相重放；不同用户使用同一个 key 互不影响；缺少 key 时 422；404 不留下幂等记录；PostgreSQL 上并发首次请求被串行化 |
| `test_decision_journal_append_only.py` | ORM 的 `before_flush` 守卫拒绝单行 UPDATE / DELETE；`do_orm_execute` 守卫拒绝 `query.update()` / `delete()` 批量操作；迁移建出的 trigger 在 SQLite 和 PostgreSQL 上都拒绝原生 SQL；修订后旧版本保持原样 |
| `test_decision_journal_links.py` | 完整归属链：他人的事件、自己的事件但挂在他人持仓下、事件与持仓的 instrument 不一致（都用构造的不一致数据）、他人的账户，都返回 404 且没有写入；`REVERSAL` 和 `VOID` 返回 409；关联之后再撤销或作废成交，读模型变为 `active=false`，且不计入“已执行”；`REVISE` / `WITHDRAW` 复制关联；§5.3 的 SQL 与 `_active_trade_events` 在同一批数据上得到相同的事件集合 |
| `test_decision_journal_weekly.py` | 周边界：`Asia/Shanghai`、`America/New_York` 夏令时切换周（167 和 169 小时）、周日 23:59 和周一 00:00 的边界、空周、断更 3 周后回来、修改时区；带上周 `week_start` 提交时返回 `WEEK_CLOSED` 且没有写入；同一个 key 隔周重放得到原响应；撤回后恢复；修订以往的周时按冻结的时间范围重算；一键完成的条件；归档只处理本周开始前已到期的冲动；随笔按本地日期归周；改进项只有一条活跃，PostgreSQL 并发两次 `REPLACE` 后仍只有一条 |
| `test_decision_journal_no_financial_side_effects.py` | 对每个写接口，比较调用前后 `trading_positions / position_events / account_ledger_entries / account_valuation_snapshots / research_execution_checks / journal_entries` 的行数和内容哈希，必须一致 |
| `test_decision_journal_export.py` | 导出包含撤回记录、全部版本和价格判定行；`sha256` 稳定；不包含他人的数据；导出时不发网络请求 |
| `test_decision_price_evidence.py` | 数据源用离线 httpx mock：已触及、未触及（窗口完整）、缺一个交易日时为未知、窗口未收盘时为未知、计价单位不一致、拆股落在窗口内、拆股状态未知、加密货币按 UTC 日、720h 冷静期的完整窗口；Binance 和 Yahoo 的 HTTP 错误与空数据要能区分；Finnhub 403 后当天不再请求并改走 Yahoo；密钥 provider 抛出 503 时按“没有 key”处理；判定行只追加，相同输入不重复写；本人确认指向判定行，系统结果保留；读取路径不发网络请求；同一纽约日只入队一次，覆盖 `JobRun` 已完成和已失败两种情况；失败后不重试；只补缺失日期，已有日线不覆盖，provider 按小写断言；`DPE1:` 参照标的存在时，`get_or_create_journal_instrument` 对同一代码的解析结果不变，也不新建 `TradeInstrument`；价格不出现在时间线响应中，position、event、ledger、snapshot 各表行数不变 |
| `test_journal_baseline_profile.py` | 新增用例：`DEPLOYMENT_CAPABILITY_ALLOWLIST=DECISION_PRICE_EVIDENCE` 且 flag 关闭时，`services.providers.*`、`market_data_service`、`routers.market` 都没有被加载；价格路由返回 `404 FEATURE_DISABLED`；`decision_price` 队列不被认领 |
| `test_capability_ceiling.py` / `test_disabled_capability_routes.py` / `test_release_contract_schema.py` | 加入 `DECISION_PRICE_EVIDENCE`：缺少 allowlist、flag 关闭、flag 过期时，价格路由返回 404 `FEATURE_DISABLED`，不在 OpenAPI 中，job 不入队；`require_exact` 校验新 key |
| `test_openapi_contracts.py` | 重新生成 baseline 快照：包含 `/api/decisions/*`，不包含 `/api/decision-price-evidence/*` |
| `test_jrn004_owner_boundaries.py` | 新增 `test_decision_records_enforce_owner_boundaries`（见下） |

`OwnerBoundaryProbe` 的扩展：在 foreign 用户下用 ORM 构造冲动（含版本和关联）、手动价格、价格判定行、周检、改进项，然后用 owner 身份逐一探测：`GET /impulses/{f}`、`POST /impulses/{f}/revisions | reviews | withdraw | manual-prices`、`POST /manual-prices/{f}/revisions | withdraw`、`GET /weekly/{f}`、`POST /weekly/{f}/revisions | withdraw | restore`、`POST /improvements/{f}/revisions | withdraw`；在自己的冲动上提交 `reviews`，但 `position_event_public_ids` 填 foreign 事件；`GET /api/decision-price-evidence/impulses/{f}`（能力开启时）。每个探测都断言返回 404，响应中不出现 foreign 文本和 foreign public_id，所有决策表的行数和 `idempotency_keys` 的行数不变。另外断言列表、镜像、`/trade-candidates` 和导出中不出现 foreign 的行。

前端：

- `frontend/tests/decisions-adapter.test.mts`：展示状态；样本数少于 10 时不输出比率；周范围文案；价格判定文案；“依据第 N 版”的提示。
- `navigation.test.mts`：`/decisions` 的可见性和激活状态；手机底部导航含 `/decisions`、不含 `/daily`，桌面侧栏两者都有。
- `release-contract.test.mts` / `effective-capabilities.test.mts`：生成的能力列表包含新能力，且默认为 false。
- 双视口 e2e：扩展 `deployment/personal/web/navigation.test.cjs`，或新建 `decisions.test.cjs`，在 390×844 和 1366×768 下走完以下流程：逆向一问 → 先等待保存 → 镜像出现 → 详情页复核为“已执行、待关联” → 周检页一键完成被拒，并显示原因 → 正常保存周检并替换改进项。每一步断言没有横向滚动、sticky 按钮没有被遮挡，并检查颜色的计算样式。

统一检查：`backend/venv/bin/python scripts/run_journal_baseline_gate.py`，以及隔离 PostgreSQL 上的迁移和恢复（§2）。

## 10. 实施拆分

| 块 | 负责 | 拥有的文件（只有该块可以改） |
|---|---|---|
| **D1 能力契约** | 新能力的机器契约（只以 `DISABLED` 状态登记） | `backend/release_profile.py`（`RuntimeCapability`，约 21 行）、`backend/app_config/journal_beta_v1.json`（约 352–367 行）、`backend/app_config/release_contract.py`（约 446–468 行）、`frontend/lib/generated/release-contract.ts`（用 `generate-release-contract.mjs` 生成）、ADR 0001（约 44 行）、`docs/DEVELOPER_GUIDE.md` 第 17 行的禁用能力列表、`test_release_contract_schema.py`、`test_capability_ceiling.py`（约 41 行）、`test_release_docs_boundaries.py`（约 91 行）、`frontend/tests/release-contract.test.mts`、`effective-capabilities.test.mts`（约 34 行） |
| **A 决策记录后端** | §1–§5、§8，以及§6 的判定表和共享 schema | `backend/decision_schemas.py`（含 `PriceOutcomeSummary`、`PriceEvaluationOut`）、`backend/services/decision_journal_service.py`、`backend/services/decision_read_service.py`、`backend/services/account_valuation_read_service.py`（新增，从 overview 抽出）、`backend/routers/decisions.py`、`backend/alembic/versions/h4c5d6e7f8a9_decision_journal.py`、`backend/tests/test_decision_journal_*.py`；共享：`backend/routers/account_valuations.py`（只移动代码，改为调用新 service）、`models.py` 的“Decision journal”段（含 `DecisionPriceEvaluation` 和只追加守卫）、`main.py` 的一行注册、owner 测试的新方法、OpenAPI 快照 |
| **B 价格证据后端** | §6.1–§6.6 | `backend/decision_price_schemas.py`（只放价格端点自己的响应包装，复用 A 的 `PriceEvaluationOut`）、`backend/services/decision_price/`（`clients.py`：Finnhub、Yahoo、Binance 的 httpx 客户端；`evaluate.py`；`jobs.py`：`ensure_backfill_definition`、producer、handler；`credentials.py`）、`backend/routers/decision_price_evidence.py`、`backend/tests/test_decision_price_evidence.py`、`backend/tests/fixtures/decision_price/`；共享：`services/job_service.py` 的 `_QUEUE_CAPABILITIES` 一行、`services/derived_refresh_handlers.py` 的 `build_default_job_handlers` 分支、`routers/disabled_capabilities.py` 新增的 `DECISION_PRICE_EVIDENCE_LAZY_ROUTES / _DISABLED_ROUTES` 元组、`main.py` 的能力挂载、`test_disabled_capability_routes.py`、`test_journal_baseline_profile.py` 的新用例、OpenAPI 快照。不改 `models.py`，没有迁移；写入 A 定义的 `decision_price_evaluations` |
| **C 前端** | §7.1–§7.3 | `frontend/lib/api/decisions.ts`、`frontend/lib/adapters/decisions.ts`、`frontend/app/(product)/decisions/**`、`frontend/components/decisions/**`、`frontend/tests/decisions-*.test.mts`、`frontend/lib/navigation.ts`、`frontend/tests/navigation.test.mts`、`CommandPalette.tsx`、时间线“记冲动”入口所在组件 |
| **D2 部署与文档** | §7.4 中部署相关部分、§6.4 的调度入口、§6.7 的开启方式、文档 | `deployment/personal/cloudflare.config.ts`、`web/index.tsx`、`web/navigation.ts`、`web/navigation.test.cjs`（或新的 `decisions.test.cjs`）、`deployment/personal/serve.py`（`prepare()` 中幂等打开 runtime flag 并留审计；`refresh()` 中的 producer 和 worker；Finnhub key provider 的注册）、`deployment/personal/compose.yaml`（allowlist）、`deployment/personal/test_services.py`（覆盖 allowlist 含或不含 token 时 flag 和审计的写入、重复启动幂等，以及写入后 `is_effective_capability_enabled(db, DECISION_PRICE_EVIDENCE)` 在无 `actor_key` 时也返回 `True`）、`docs/DEVELOPER_GUIDE.md`（能力边界与 5.x 小节）、`backend/tests/test_release_docs_boundaries.py`（若指南变更触及其断言）、`docs/TODO.md`、`README` 中的验证说明 |

接口约定：

- A 提供给 C 的接口：§3.2 的路径（包括 `/trade-candidates`），以及 §3.3 的 `ImpulseDetail`、`TradeCandidateOut`、`MirrorOut`、`PriceOutcomeSummary`、`WeeklyCurrentOut`、`DecisionExport`。字段名以本文为准。C 先用 mock 开发，A 合入后用生成的 OpenAPI 快照逐字段核对。如需改字段名，必须先改本文。
- A 提供给 B 的接口：B 只读 `decision_impulses` 和 `decision_impulse_versions`（`market`、`symbol`、`seen_price*`、`occurred_at`、`cooldown_until`、`intended_action`、`status`、`version_no`），只追加写入 `decision_price_evaluations`（模型 `DecisionPriceEvaluation` 和 `PriceEvaluationOut` 由 A 定义），不写其他决策表。本人确认通过 A 的 `/manual-prices` 端点写入。
- A 不依赖 B：镜像的价格统计由 A 直接查表得到（§6.6）。B 合入之前，判定表为空，镜像只显示手动填价。
- D1 提供给 B 的接口：`RuntimeCapability.DECISION_PRICE_EVIDENCE` 和 flag key。D1 提供给 C 的接口：生成的 `OPTIONAL_CAPABILITY_IDS` 中包含新能力。
- B 提供给 D2 的接口：`decision_price.jobs.maybe_enqueue_daily_backfill(db, now) -> JobRun | None`、队列名 `decision_price`、`decision_price.credentials.set_finnhub_key_provider(fn: Callable[[Session], str | None])`。三者在能力关闭时都不产生写入。D2 在 `serve.py` 中懒加载这些模块，注册的 key provider 要捕获 `personal_admin.read` 的异常并返回 `None`。
- 价格端点（C 的 `PriceEvidencePanel` 使用）：§6.6 的形状，元素类型是 A 的 `PriceEvaluationOut`。

共享文件与合入顺序：

1. **D1** 先合入。它只改契约，不加路由，开发指南中只把新能力登记为 `DISABLED`。合入时 gate 通过，baseline OpenAPI 不变。
2. **A** 合入。A 负责 `models.py` 的追加段、`main.py` 的注册、迁移 `h4c5…`（含判定表）、owner 测试新方法，并重新生成 OpenAPI 快照。A 把 `account_valuations.overview` 抽到 `account_valuation_read_service.py` 时，只能移动代码，不改行为，现有快照和估值测试必须照常通过。
3. **B** 在 A 之后 rebase 再合入。B 不改 `models.py`，也不建迁移。它在 `main.py` 的能力挂载区追加 `include_allowlisted_lazy_routes(...)`，在 `disabled_capabilities.py` 中加入路由元组，在 `job_service` 中登记队列，在 `derived_refresh_handlers` 中登记 handler，然后重新生成 OpenAPI 快照，baseline 预期不变。B 的纯函数部分（`evaluate.py`、`clients.py` 及其测试）不依赖 A，可以从第一天开始做。
4. **C** 可以和 A、B 并行开发，在 A 合入后对接，在 B 合入后接入价格面板。
5. **D2** 最后合入：部署白名单、SPA 映射、e2e，以及文档能力边界。只有 B 验收通过后，开发指南才写明价格证据已可用。

规则：`models.py`、`main.py`、`backend/openapi/journal-baseline.openapi.json`、`docs/DEVELOPER_GUIDE.md` 在同一时刻只允许一个块修改，按上面的顺序串行进行（指南先由 D1 改第 17 行，最后由 D2 改能力边界和小节）。快照文件每次都由脚本重新生成，不手工编辑。owner 测试文件只允许追加新方法。

## 11. 已决事项（2026-12-19 本人拍板）

1. **上周宽限**：不给。断更后只处理当周，上周显示“未周检”（§4.2）。
2. **底部导航**：不新增第 6 个标签，在手机底部导航里用“决策”替换“日历”（`/daily`）。日历保留在桌面侧栏、命令面板和直链中，仍可访问。`frontend/lib/navigation.ts` 和 `navigation.test.mts` 的改动归 C；个人版 `web/navigation.ts` 和 `navigation.test.cjs` 的改动归 D2（§7.4）。
3. **样本门槛和 N 天**：满 10 个样本才显示比率；N 取 7 天和 30 天（日历日）（§5.1、§6.5）。
4. **个人版 runtime flag**：启动时自动幂等打开，前提是部署 allowlist 包含 `DECISION_PRICE_EVIDENCE`；写入时留审计事件，allowlist 不包含时不写入。ceiling 仍由 allowlist 决定，数据库不能扩大它。不提供 CLI，改动归 D2（§6.7、§10）。BTC 计价单位不一致时一律显示“未知”，由手动填价兜底。
5. **冲动的标的**：必填，“先等待”也不例外（§3.3 `symbol` 与 §7.1）。

## 12. 待办（不在本设计范围）

- **PWA**：先在 iPhone 上实测 Cloudflare Access 下登录能否保持，再决定放进第一刀还是第二刀。manifest 必须进入 `deployment/personal/web/build.sh` 的打包，并加入 `cloudflare.config.ts` 白名单。
- 上线 `tn.101465.xyz` 前备份线上数据库，并经本人明确批准。
- 第二刀：看法、预案价（复用 §6.5 的 `evaluate_touch`）、冲动转看法、改进项的完整状态、周检扩展。
