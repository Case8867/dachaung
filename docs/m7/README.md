# M7 上线准备（阶段一：审查）

本目录是 M7 第一阶段的全部产出。**本阶段没有修改支付核心代码**，也没有接入真实微信支付（等待经营主体与资金模式确认）。

| 文档 | 内容 |
|---|---|
| [上线风险报告](2026-12-09-launch-risk-report.md) | 支付、资金、迁移、任务、文件与仓库的逐项风险，标注已验证/未验证 |
| [微信支付资金模式选择说明](wechat-pay-fund-flow-decision.md) | 三本账、真实资金流、四种模式对比、待业务确认的 6 个问题 |
| [MySQL 迁移风险报告](mysql-migration-risk.md) | M7.1 的静态检查与风险（部分问题已在 M7.2 修复，见下） |
| [MySQL 迁移验证报告](mysql-migration-verification.md) | M7.2：修复后静态检查通过、SQLite 真实演练、MySQL 未执行的原因与 CI 方案 |
| [MySQL 8.4 真实验证报告](mysql-8.4-verification.md) | M7.2.1：MySQL 8.4.3 上 13 项验证的执行命令与结果 |
| [并发与交易一致性报告](concurrency-consistency-report.md) | M7.2.1：7 个并发场景、发现的退款竞态与修复 |
| [数据库修复记录](database-fix-record.md) | v0001/v0002/v0004/0009、迁移 CLI、退款与结算状态、任务进程的改动与回滚 |
| [备份恢复演练报告](backup-restore-drill.md) | SQLite 与 MySQL 8.4 的备份→破坏→恢复过程 |
| [生产基础设施差距报告](production-infrastructure-gap.md) | 文件存储、日志、监控、安全，按 P0/P1/P2 分类 |
| [监控与告警设计方案](monitoring-alerting-design.md) | 指标、告警阈值、心跳表与落地顺序 |
| [对象存储接入建议](object-storage-proposal.md) | S3/COS/OSS 选型、Key 规划、迁移步骤 |
| [Playwright 自动化测试方案](playwright-plan.md) | 管理端 E2E 范围、工程结构、与小程序测试的边界 |
| [医院与地图模块审查](hospital-map-review.md) | 医院/院区/科室现状、数据差距、AmapProvider 设计 |
| [AI 助手技术架构](ai-assistant-architecture.md) | LLMProvider、5 个工具、权限与草稿约束 |
| [数据迁移与兼容性](data-migration-compatibility.md) | 0010/0011 迁移、下载方式变更、存量文件迁移工具 |
| [生产条件差距表](production-gap-matrix.md) | 功能可用 vs 生产可用的逐项差距 |
| [分阶段实施计划](phased-plan.md) | M7.1–M7.5 的依赖、任务、验收与门禁 |

## M7.2.2 已实现（生产基础设施）

- 文件存储适配器 `app/core/storage.py`（local / S3 兼容，私有 ACL）；
- 下载令牌 `services/downloads.py`：签发时校验、下载时二次校验（资料归属/家庭授权/单据参与人），撤销即时生效；
- `/metrics`（请求计数/时延/业务异常 gauge）与 `/health/ready`（DB + 迁移）；
- 任务心跳 `job_heartbeats`、异常巡检（退款挂起/完成未结算/支付卡住/争议超时）、每日备份任务与失败记录；
- 存量文件迁移 `tools/migrate_records_storage.py`（校验、重试、结果表，不删除源文件）。

## 可复现的检查工具

```powershell
# MySQL 方言编译全部模型 + 迁移语法扫描（当前 0 个硬错误）
backend\.venv\Scripts\python.exe tools\mysql-compat-check.py

# 跨表关联与金额口径完整性（硬问题退出码 1）
backend\.venv\Scripts\python.exe tools\check-data-integrity.py --url sqlite:///…

# 跟踪文件中的运行产物与密钥扫描（当前 414+ 个文件通过）
python tools\check-repo-hygiene.py
```

## 一句话结论

- 收款：mock 可用，微信适配器全是 503，**不能真实收款**（M7.2 未改支付通道）。
- 结算：内部账本与出款已拆开，**未登记出款凭证不能标记已结算**；仍无自动出款。
- 迁移：`CAST(... AS INTEGER)` 已修复，v0001 改为无损；SQLite 空库/存量/重复执行/备份恢复已实测，**MySQL 仍未实测**。
- 运维：迁移 CLI + 启动策略 + 任务锁/失败日志 + 备份脚本已就位；监控告警仍未做。

