# M7 上线准备（阶段一：审查）

本目录是 M7 第一阶段的全部产出。**本阶段没有修改支付核心代码**，也没有接入真实微信支付（等待经营主体与资金模式确认）。

| 文档 | 内容 |
|---|---|
| [上线风险报告](2026-12-09-launch-risk-report.md) | 支付、资金、迁移、任务、文件与仓库的逐项风险，标注已验证/未验证 |
| [微信支付资金模式选择说明](wechat-pay-fund-flow-decision.md) | 三本账、真实资金流、四种模式对比、待业务确认的 6 个问题 |
| [MySQL 迁移风险报告](mysql-migration-risk.md) | 静态检查结果、`CAST AS INTEGER` 与 `DROP` 顺序风险、本机无法运行 MySQL 的原因与验证清单 |
| [生产条件差距表](production-gap-matrix.md) | 功能可用 vs 生产可用的逐项差距 |
| [分阶段实施计划](phased-plan.md) | M7.1–M7.5 的依赖、任务、验收与门禁 |

## 可复现的检查工具

```powershell
# MySQL 方言编译全部模型 + 迁移语法扫描（当前报 1 个硬错误）
backend\.venv\Scripts\python.exe tools\mysql-compat-check.py

# 跟踪文件中的运行产物与密钥扫描（当前 414 个文件通过）
python tools\check-repo-hygiene.py
```

## 一句话结论

- 收款：mock 可用，微信适配器全是 503，**不能真实收款**。
- 结算：只有内部账本，**没有任何出款能力**；"抽成 12% 后自动到账"不成立。
- 迁移：`v0004` 的 `CAST(... AS INTEGER)` 在 MySQL 上必失败；存量升级还有 `v0001` 外键顺序风险。
- 运维：无备份、无对账、无任务锁、无监控告警。
- 仓库：未发现被跟踪的产物或密钥，但改动尚未形成可回滚的提交基线。
