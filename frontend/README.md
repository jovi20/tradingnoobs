# Trading Noobs Frontend

Next.js 前端，负责交易工作台、Timeline、Dashboard、仓位生命周期、设置和管理员操作界面。

更新时间：2026-12-14

## JOURNAL Beta 边界

完整的 release boundary 唯一维护在 [docs/DEVELOPER_GUIDE.md](../docs/DEVELOPER_GUIDE.md#journal-beta-release-boundary)，本文不复述。

对前端代码的直接含义：optional capability 对应的页面或组件即使仍在源码中，也必须从导航和普通设置中移除，直接访问时 fail-closed；不得展示 Broker Token/Query ID 配置、网络同步按钮或"已连接"状态；不要把代码存在描述为用户可用能力。`/register` 仅提供一次性、限时邀请码 onboarding，不是开放注册。技术栈见 [DEVELOPER_GUIDE §2](../docs/DEVELOPER_GUIDE.md#2-当前技术栈)。

## 目录结构

| 路径 | 说明 |
|------|------|
| `app/` | Next.js App Router 页面入口。 |
| `components/` | 页面组件、领域组件和共享 UI。 |
| `components/charts/` | 图表框架和内部 SVG renderer。 |
| `components/*/domain/` | 领域展示组件。 |
| `components/*/workbench/` | 工作台页面组合组件。 |
| `contexts/` | React context，例如认证状态。 |
| `hooks/` | 页面数据和 UI 逻辑 hooks。 |
| `lib/api/`、`lib/api.ts` | 请求封装、按领域组织的接口及兼容导出。 |
| `lib/adapters/` | API DTO 到 read model / UI model 的 adapter 层。 |
| `lib/generated/` | 生成契约输出边界。 |
| `public/` | 静态资源。 |
| `tests/` | 前端 adapter、契约、图表和边界测试。 |

## 本地开发

```bash
cd frontend
npm ci
npm run dev
```

默认地址：`http://localhost:3000`

如需连接本地后端，后端默认地址为 `http://localhost:8000`。

## 常用命令

完整前端门禁顺序（含 `check:release-contract`）和统一 gate 见根 [README.md](../README.md#验证命令)。

```bash
npm run dev
npm run build
npm run start
npm test
npm run test:browser
npm run lint
npm run typecheck
```

首次运行浏览器门禁前执行 `npx playwright install chromium`。`test:browser` 固定覆盖 `1440x900` 与 `390x844` 两个 viewport。

## 维护注意

- 新页面优先通过 `lib/adapters/` 使用 read model，不直接扩大 legacy DTO import。
- `lib/api.ts` 是当前 API client，不应继续演变成长期 DTO 契约层。
- 新图表优先接入 `components/charts/ChartFrame.tsx` 和 `lib/chartSchemas.ts`。
- Optional capability UI 必须同时服从 deployment ceiling 与 runtime rollout；隐藏入口之外，服务端仍必须独立拒绝。
- 不要为 hard-off capability 新增 Beta 导航、设置说明或可用性文案；invite-only onboarding 不属于 open registration。
- `tsconfig.tsbuildinfo` 是 TypeScript 增量编译缓存，不应作为源文件维护。
