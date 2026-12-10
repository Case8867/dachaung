# 数据库修复记录（M7.2）

日期：2026-12-10
分支：`m7.2-db-compat`（基线提交 `56ec5e4`，tag `m7.1-baseline`）
范围：迁移兼容性、迁移执行机制、备份恢复、退款/结算状态分离、任务失败可见性。
**未改订单九态、未改历史金额快照、未接真实支付。**

---

## 1. 迁移改动

### 1.1 `v0004_order_trade.py`：去掉 `CAST(... AS INTEGER)`

- 原实现：`UPDATE orders SET amount_cents = CAST((budget_min + budget_max) * 50 AS INTEGER)`
- 问题：MySQL 的 `CAST` 只接受 `SIGNED/UNSIGNED/DECIMAL/...`，`INTEGER` 直接语法错误；新库也会执行到这条语句，所以空库初始化同样失败。
- 修复：抽出 `backfill_legacy_amounts(conn)`，SELECT 后在 Python 里做整数运算逐行 UPDATE。
- 一致性：SQLite 与 MySQL 结果相同（同一份 Python 计算），保留原过滤条件 `amount_cents = 0 AND budget_max > 0`。
- 回归：`test_amount_backfill_matches_expected_cents`（20000 分、已有金额不动、无预算不动）。

### 1.2 `v0001_catalog_reset.py`：从 `DROP TABLE` 改为无损兼容

原实现删除 `hospitals/doctors/guide_hospitals` 三张旧表，由 `create_all` 重建。问题：

1. **数据丢失**：没有备份、没有提示，直接删；
2. **外键悬空**：`init_db` 先 `create_all` 建出新子表（引用 `hospitals`），再 `DROP` 父表，MySQL 下子表外键指向不存在的表；
3. **不可回滚**。

新策略：

1. 只处理"旧结构"（`hospitals` 存在 `departments` 列）；
2. 补列 `status/source/last_verified_at`（已存在则跳过）；
3. 用旧 `verified` 回填 `status`（1→active，0→pending），`source='legacy'`；
4. 旧 `departments` JSON 解析后落成 `hospital_branches` + `hospital_departments`（固定 id，幂等）；
5. **不删表、不删列**：旧列 `departments/verified/distance_text` 保留作为审计痕迹；
6. 若执行时新表还没建（生产只跑迁移的场景），`0008` 建表后会再调用 `backfill_departments` 补一次。

旧表里的 `doctors`、`guide_hospitals` 与新模型列兼容，直接保留。

迁移语义变化说明：旧版 0001 的效果是"删空表重建"，新版是"保留并转换"。已经执行过旧版 0001 的库（例如开发库 `backend/data/app.db`）不会重跑，不受影响；从未执行过 0001 的旧库会走无损路径。

### 1.3 `v0002_guide_service_status.py`：补 `has_table` 守卫

生产只跑迁移且是空库时 `guides` 不存在，原代码会执行 `ALTER TABLE guides` 失败。现在直接跳过，等 0008 建表。

### 1.4 新增 `v0009_refund_payout_states.py`

| 表 | 新列 | 用途 |
|---|---|---|
| `refunds` | `channel_refund_id`、`confirmed_at`、`failure_reason` | 区分"已提交/处理中/已确认/失败" |
| `provider_settlements` | `payout_status`、`payout_ref`、`payout_channel`、`paid_out_at` | 内部应付账本 vs 实际出款 |

全部 `add_column`（存在则跳过），SQLite/MySQL 通用。

### 1.5 `schema_migrations` 状态确认

- 迁移登记表 `schema_migrations`（id/description/applied_at）在 M0 就有；
- 本次新增 `migration_failures`（id/migration_id/error/attempted_at），失败时单独写一条，**不会随业务事务回滚**；
- 复核过开发库 `backend/data/app.db`：已有 8 条记录（0001–0008），本次 0009 会在下次启动/升级时补上；
- 旧库演练确认：9 条全部登记、0 条失败。

## 2. 迁移执行机制

### 2.1 新增 CLI

```powershell
python scripts/db_migrate.py status
python scripts/db_migrate.py upgrade --backup [--backup-dir backups] [--no-create-tables]
```

行为：

1. `--backup` 先备份（SQLite 复制文件，MySQL `mysqldump --single-transaction`）；
2. 先 `create_all(checkfirst)` 补建缺失表（0001 已无损，先建表是安全的，也让 0003 回填有表可用）；
3. `apply_pending` 执行迁移，失败写 `migration_failures` 并返回非 0，同时打印备份路径；
4. 再 `create_all` 兜底；
5. `status` 输出 applied/pending/unknown/failures。

### 2.2 启动策略

- 新增 `RUN_MIGRATIONS_ON_STARTUP`（默认 true）；
- `app_env=production` 时**永不**在启动阶段建表/迁移，`should_migrate_on_startup()` 返回 False（有单测）；
- 生产发布流程固定为：备份 → `db_migrate.py upgrade` → 启动 API/jobs。

### 2.3 连接与事务

- MySQL 引擎增加 `pool_pre_ping=True`、`pool_recycle=1800`，URL 自动补 `charset=utf8mb4`；
- SQLite 保持原行为（测试不受影响）。

## 3. 退款状态机（不接真实支付）

`payment_channel.MockChannel.refund` 现在返回 `status=SUCCESS`、`refundNo`、`refundId`。

`payments.refund_order` 改为：

```
REQUESTED（已提交） → 渠道返回 SUCCESS → REFUNDED（confirmed_at）
                    → 渠道返回非 SUCCESS → REFUND_PENDING
                    → 渠道异常 → REFUND_FAILED（failure_reason），支付单保持 PAID，接口 502
```

- 可退余额 = `payment.amount_cents − Σ(已退 + 处理中 + 已提交)`，防止并发/重复退款；
- 迟到支付退款复用同一条路径；
- 回归：`tests/test_refund_state.py`（成功 / 失败 / 处理中 / 超额）。

## 4. 结算与出款分离

- `ProviderSettlement.status` 只表示账本：INITIATED / SETTLED / CANCELLED；
- `payout_status` 表示真实出款：UNPAID / PAID，必须记录凭证号、渠道、时间；
- 新增 `POST /admin/settlements/{id}/payout`（admin/finance），写审计 `settlement.payout`；
- `POST /admin/settlements/{id}/status`：
  - `SETTLED` 前必须 `payout_status=PAID`，否则 409；
  - 争议订单（`AFTERSALE` 或 `settlement_status` 以 `PAUSED` 开头）不能出款、不能结算，409；
  - 已出款的结算不能取消，409；
- 管理端财务页新增"登记出款"弹窗、出款状态列，未登记出款时"确认结算"按钮禁用（后端仍校验）。

## 5. 任务进程

- `tick(db, now, tasks=...)` 可注入任务，失败返回 `-1` 并 `logger.exception`（不再是静默）；
- 新增 `failed_tasks(result)`，runner 对失败打印 error 日志；
- MySQL 下用 `GET_LOCK('ancheng_jobs_tick', 0)` 做多实例互斥（`app/core/locks.py`），拿不到锁跳过本轮；
- 数据库异常退避重试（最长 300s），进程不退出；`--once` 供排查使用。

## 6. 完整性检查

- 新增 `app/core/integrity.py` + `tools/check-data-integrity.py`，17 条规则覆盖：
  orders↔patient_profiles/users、payment_orders、refunds、provider_settlements、medical_records、record_images、medication_tasks、family_authorizations、audit_logs；
- 硬问题退出码 1；`orders.paid_without_payment` 归为警告（旧库线下收款）；
- 回归：`tests/test_data_integrity.py`（干净库通过、坏数据被发现）。

## 7. 回滚方式

1. `git checkout m7.1-baseline -- backend/`（或切回 tag）恢复代码；
2. 数据回滚用迁移前备份：
   `python scripts/db_restore.py --file <备份> --yes`；
3. 注意：0009 只加列，不回滚代码也不会破坏旧代码（多出的列被忽略）；
4. 0001 改为无损后，不存在"旧目录被删"的回滚需求。

## 8. 兼容性说明

- 未改变任何历史订单的 `amount_cents` / `payment_status` / 九态含义；
- 未改变患者端接口与页面；
- 管理端只新增出款登记，不改既有结算列表字段语义（新增 `payoutStatus` 等）。
