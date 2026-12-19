# 计划与证据索引

## 个人版

[个人交易日志实施计划](./2026-11-11-personal-trading-journal-plan.md)定义使用目标和验收标准。继续开发时从[当前任务清单](../../TODO.md)选择任务。取舍依据见[产品方向](../../project-summary-and-roadmap.md)。

[Finhub 研究与交易复盘整合计划](./2026-12-14-finhub-integration-plan.md)的阶段一、二已在 `dev` 工作树完成，阶段三、四待定，进度见[任务清单](../../TODO.md)。它不改变个人版任务顺序。

## 历史计划

- [P0–P19 归档](./archive/README.md)记录平台、前端重构和早期发布验证。
- [2026-07-16 邀请制 Beta 计划](./2026-07-16-dev-trading-journal-development-plan.md)保留任务定义、依赖和评审记录。其发布顺序在 11 月被个人版计划替代。
- [2026-07-26 IBKR 评审](./2026-07-26-jrn-013-progress-review.md)记录 JRN-013 的实现与证据缺口。实现 `4db098c`、评审 `5f7f02f`、当时的 CI run `30188490363`（job `89757262465`）仅覆盖已验证部分。JRN-013 至 015 仍延期，重启条件见评审。

## JRN-000 至 JRN-012 完成证据

按任务链接原始记录。提交、迁移版本、CI 和分支保护信息只反映各自检查点。首次工作树分类见[逐路径清单](./2026-07-17-jrn-000-wip-disposition-manifest.json)，会计扫描见[脱敏结果](./2026-07-25-jrn-005-accounting-scan.json)。

| 检查点 | 主题 | 实现提交 |
|---|---|---|
| [JRN-000](./2026-07-17-jrn-000-checkpoint-record.json) | 工作树与迁移基线 | `36bacc7` |
| [JRN-001](./2026-07-17-jrn-001-checkpoint-record.json) | 发布契约与可选功能边界 | `1c382ce` |
| [JRN-002](./2026-07-25-jrn-002-checkpoint-record.json) | 可复现环境与 PostgreSQL CI | `876cda7` |
| [JRN-003](./2026-07-25-jrn-003-checkpoint-record.json) | 邀请制注册与凭据保护 | `cacf8c0` |
| [JRN-004](./2026-07-25-jrn-004-checkpoint-record.json) | 用户隔离 | `575c67d` |
| [JRN-005](./2026-07-25-jrn-005-checkpoint-record.json) | 记账规则与计算样例 | `2c0e8d0` |
| [JRN-006](./2026-07-25-jrn-006-checkpoint-record.json) | 只追加账本与重放 | `4b350d9` |
| [JRN-007](./2026-07-25-jrn-007-checkpoint-record.json) | 原子开仓 | `22e59f6` |
| [JRN-008](./2026-07-25-jrn-008-checkpoint-record.json) | 持仓并发、幂等与兼容投影 | `61979cf` |
| [JRN-009](./2026-07-25-jrn-009-checkpoint-record.json) | 资金流水、分红与账户归档 | `d613028` |
| [JRN-010](./2026-07-25-jrn-010-checkpoint-record.json) | 撤销与整仓作废 | `5cdf55e` |
| [JRN-011](./2026-07-25-jrn-011-checkpoint-record.json) | 通用文件上传和预览 | `c235e03` |
| [JRN-012](./2026-07-26-jrn-012-checkpoint-record.json) | 一次性确认与交易重放 | `b7907b4` |
