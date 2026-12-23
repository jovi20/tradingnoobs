# Trading Noobs

Trading Noobs 是个人交易日志。用它记录成交和当时的判断，核对多账户资产，回看计划与实际执行的差距。

[任务清单](./docs/TODO.md)记录个人试用与发布状态。[开发指南](./docs/DEVELOPER_GUIDE.md#journal-beta-release-boundary)列出当前支持的成交、估值和导入范围。

## 快速入口

| 入口 | 说明 |
|------|------|
| [docs/README.md](./docs/README.md) | 文档索引、推荐阅读顺序和文档分工规则。 |
| [docs/DEVELOPER_GUIDE.md](./docs/DEVELOPER_GUIDE.md) | 当前真实实现、release boundary、模块边界和开发注意事项。 |
| [docs/project-summary-and-roadmap.md](./docs/project-summary-and-roadmap.md) | 产品目标、优先级和历史决策。 |
| [docs/TODO.md](./docs/TODO.md) | 当前阶段状态、执行清单和暂不做事项。 |
| [backend/README.md](./backend/README.md) | 后端手动启动、环境变量、迁移和聚焦测试。 |
| [frontend/README.md](./frontend/README.md) | 前端手动启动、目录结构和维护边界。 |
| [AGENTS.md](./AGENTS.md) | 面向编码 agent 的仓库速查。 |

## 项目结构

```text
.
├── backend/          # FastAPI 后端、SQLAlchemy 模型、Alembic 迁移、服务和测试
├── frontend/         # Next.js 前端、页面、组件、adapter、图表 renderer 和测试
├── docs/             # 当前指南、计划、规格、runbook 和发布记录
├── scripts/          # 统一验证 gate 与安全扫描入口
├── .github/          # GitHub Actions 配置
├── docker-compose.yml
├── Caddyfile
└── start.sh          # macOS/Linux 本地启动
```

## 前置要求

- Python 3.13.5（`.python-version`），后端 venv 位于 `backend/venv/`
- Node.js 24.18.0 与 npm 11.16.0（`.node-version`、`frontend/package.json`）
- PostgreSQL 16：完整 gate 未提供 `JRN002_POSTGRES_URL` 时需要本机 `initdb` / `pg_ctl`
- 可选：Docker / Docker Compose

## 本地运行

### Mac 个人日志

在已装好项目依赖和 PostgreSQL 16 的 Mac 上，双击[启动交易日志.command](./scripts/启动交易日志.command)，也可以在项目根目录运行 `./start.sh --personal`。

1. 首次在终端设置登录邮箱、时区和密码。邮箱只作本机登录名，密码输入时不显示。用同一组信息在[登录页](http://127.0.0.1:3016/login)登录，无需网页注册。重启后需重新登录。
2. 在[设置](http://127.0.0.1:3016/settings)点「添加账户」，填写自定义名称和平台名称即可，不需要券商账号或密钥。
3. 在[资产](http://127.0.0.1:3016/assets)抄录各账户的净资产，或从[记一笔](http://127.0.0.1:3016/positions/new)录入支持的 USD 成交。买入价已含手续费时留空，只填另收的费用。需要[首次批量导入](./docs/import-template.md)的账户先做导入，手工写入成交后该账户会失去首次导入资格。

个人模式只监听本机，前端端口 3016，API 端口 8016。启动窗口保持打开，重复打开可再次进入。停止用 Ctrl+C 或 `./start.sh --personal --stop`。运行统一检查或另一套 Next.js 开发服务前先停止个人模式，它们共用前端构建目录。

**数据与备份**位于 `~/Library/Application Support/TradingNoobs/`。独立数据库使用 `pg16/`，启动时已有用户表会先备份再升级。运行中执行 `./start.sh --personal --backup` 生成 `backups/*.dump`。备份含私人交易和登录信息的哈希，妥善保管。设置页 CSV、资产页 JSON（`/api/account-valuations/export`）和决策页 JSON（`/api/decisions/export`）各有范围，完整数据库恢复使用 dump。可在独立的空 PostgreSQL 16 测试库中用 `pg_restore --exit-on-error --no-owner --no-privileges --dbname=目标空库 备份文件路径` 核对，勿覆盖现用库。数据库备份不包含单独上传的文件。

### 常规开发

`start.sh` 会安装缺失的依赖，并在启动后端前执行 Alembic 升级。先确认指向本地开发库。已按下方手动步骤安装锁定依赖时可加 `--skip-install`，该选项仍会执行迁移。

```bash
./start.sh
```

常用脚本参数：

```bash
./start.sh --skip-install
./start.sh --backend-only --backend-port 8001
```

手动分别启动见 [backend/README.md](./backend/README.md#本地开发) 和 [frontend/README.md](./frontend/README.md#本地开发)。

默认地址：

| 服务 | 地址 |
|------|------|
| 前端 | `http://localhost:3000` |
| 后端 | `http://localhost:8000` |
| OpenAPI | `http://localhost:8000/docs` |
| Health check | `http://localhost:8000/api/health` |

## 验证命令

本节是全仓库验证命令的唯一维护处；其他文档只链接到这里。

### 统一 gate

完整本地检查与 CI 使用同一入口。检查会清理 `frontend/.next` 并重新构建。未提供 `JRN002_POSTGRES_URL` 时会启动临时 PostgreSQL 16。

```bash
backend/venv/bin/python scripts/run_journal_baseline_gate.py
```

结果摘要写入忽略目录 `.artifacts/jrn002/gate-summary.json`，包含 commit、工作树状态、Python/Node/npm/PostgreSQL 版本及逐项结果。本地默认扫描 `HEAD^..HEAD` 的新增 secret；需要更长范围时设置 `JRN002_SECRET_SCAN_BASE` 和 `JRN002_SECRET_SCAN_HEAD`。CI 按 PR base/head 或 push before/head 传入 exact-SHA 范围。

### 只跑后端

```bash
PYTHONPATH=backend backend/venv/bin/python -m pytest backend/tests -q
```

### 只跑前端

```bash
cd frontend
npm run check:release-contract
npm run check:openapi-types
npm test
npm run typecheck
npm run lint
npm run build
```

浏览器门禁 `npm run test:browser`（首次先 `npx playwright install chromium`）。

### 个人版 SPA 与服务验证

```bash
PYTHONPATH=backend backend/venv/bin/python -m pytest deployment/personal/test_services.py -q
dist=$(mktemp -d)
bash deployment/personal/web/build.sh "$dist"
NODE_PATH="$PWD/frontend/node_modules" node deployment/personal/web/navigation.test.cjs "$dist"
NODE_PATH="$PWD/frontend/node_modules" node deployment/personal/web/services.test.cjs "$dist"
NODE_PATH="$PWD/frontend/node_modules" node deployment/personal/web/decisions.test.cjs "$dist"
rm -rf "$dist"
```

### 快速静态检查

```bash
git diff --check
bash -n start.sh
```

### OpenAPI 有意变更时

重新生成并审阅基线快照与前端生成类型：

```bash
backend/venv/bin/python backend/scripts/generate_openapi_snapshot.py
cd frontend && npm run generate:openapi-types
```

## 维护约定

- 新 schema 变更以 Alembic 为主路径。
- 新前端功能优先走 read-model adapter，不继续扩大 legacy DTO 边界。
- 文档分工（哪个文件负责什么）见 [docs/README.md](./docs/README.md#维护规则)。
