# Trading Noobs 文档索引

## 维护规则

按要解决的问题找入口。每个主题在对应位置更新，其他文档用链接指向它。

| 要确认什么 | 维护位置 |
|---|---|
| 为什么做、怎样判断优先级 | [产品方向](./project-summary-and-roadmap.md) |
| 进度、下一项、延期范围和个人版验证记录 | [当前任务清单](./TODO.md) |
| 个人版范围、依赖与验收标准 | [个人交易日志实施计划](./superpowers/plans/2026-11-11-personal-trading-journal-plan.md) |
| 怎样关联研究判断和真实交易（阶段一、二已完成，阶段三、四待定） | [Finhub 研究与交易复盘整合计划](./superpowers/plans/2026-12-14-finhub-integration-plan.md) |
| 实际实现、数据模型和哪些功能可用 | [开发指南](./DEVELOPER_GUIDE.md#journal-beta-release-boundary) |
| 环境与验证命令 | [根 README](../README.md#验证命令)、[后端启动](../backend/README.md)、[前端启动](../frontend/README.md) |
| 工作树、开发与 Git 约定 | [仓库指南](../AGENTS.md) |

当前请求决定任务，计划提供默认顺序。判断可用性时核对机器契约、实际路由、界面及验证结果。遇到冲突先保留数据与访问保护，再修正描述。历史文档中的“当前”“必须”和未勾选项只适用于当时的范围，不能据此清空数据、启用能力或恢复旧排期。

## 实现与运维

- [发布契约 ADR](./adr/0001-trading-journal-beta-release-contract.md)与[记账 ADR](./adr/0002-journal-accounting-posting-contract.md)解释现行版本的限制和计算口径。[指标说明](./trading-metrics.md)区分统计范围与历史公式。
- [通用导入模板](./import-template.md)说明 CSV/XLSX 上传、预览和一次性确认。[来源文件设计](./trade-record-sync-design.md)另含尚未开放的增量导入与纠错设计。
- [脚本清单](./script-inventory.md)、[管理员运维](./admin-operations-runbook.md)、[VPS 隔离部署](./vps-dev-parallel-deployment.md)按需查阅。执行前核对目标环境与对应版本。
- [回滚手册](./release-rollback-playbook.md)按版本记录保护措施。旧版本的降级步骤不能直接用于已经写入新数据的库。

## 历史与设计参考

- [计划与证据索引](./superpowers/plans/README.md)包含 P0–P19 归档、旧邀请制 Beta 计划、JRN 检查点和 IBKR 来源评审。[7 月差距审计](./design-implementation-gap-plan-2026-07-15.md)保留当时的风险和编号。
- [平台设计](./superpowers/specs/2026-04-06-platform-foundation-design.md)、[前端设计](./superpowers/specs/2026-04-07-frontend-experience-redesign-design.md)及其[平台修订稿](./superpowers/specs/platform-foundation-spec-v1.1-patched.md)、[前端修订稿](./superpowers/specs/frontend-experience-redesign-spec-v1.1-patched.md)解释早期架构选择。
- [数据可信度](./superpowers/specs/2026-04-13-user-trust-metadata-contract.md)、[时间线与待复盘](./superpowers/specs/2026-04-13-timeline-review-inbox-contract.md)、[单笔详情](./superpowers/specs/2026-04-13-lifecycle-detail-contract.md)保留原始交互设计。
- [4 月基线](./current-state-baseline.md)、[架构审阅](./architecture_review.md)、[旧模型字段](./trading-fields-design.md)、[7 月结构审查](./project-structure-review.md)、[前端回归](./frontend-refactor-qa-2026-07-15.md)、[P19 验证](./release-readiness-checklist.md)仅反映对应时间点。
- [行情实现](./market_data_sources.md)和 [PDF 导出](./report-export.md)保留历史代码说明。
