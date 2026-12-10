# 并发与交易一致性测试报告（M7.2.1）

日期：2026-12-10
环境：MySQL 8.4.3（本地实例，端口 3307），4 线程并发，独立 Session。
用例：`backend/tests/test_mysql_concurrency.py`，结果 **7 passed**。

---

## 1. 场景与结果

| # | 场景 | 做法 | 结果 |
|---|---|---|---|
| 1 | 同一订单并发支付回调 | 4 线程用同一 `tradeNo` 调 `handle_callback` | ✅ 只有 1 条 `payment_callbacks`，支付单 PAID 一次，订单只迁移一次 |
| 2 | 重复/并发退款 | 4 线程在 19,900 分支付单上各退 12,000 | ✅ 只有 1 笔成功，累计退款 ≤ 支付金额，支付单变 `PARTIALLY_REFUNDED` |
| 3 | 多任务实例同时执行 | 两个线程同时 `job_lock()` | ✅ 只有一个拿到 MySQL `GET_LOCK`，另一个跳过 |
| 4 | 超时关单与支付回调同时发生 | 线程 A 关单、线程 B 回调 | ✅ 最终只会是"已关闭 + 自动退款"或"待服务 + 已支付"，不会两者并存 |
| 5 | 投诉期间执行结算 | 订单 `PAUSED_DISPUTE` 后调 `settle_on_completion` | ✅ 不生成结算账本，状态保持暂停/阻塞 |
| 6 | 陪诊师重复接单 | 两个陪诊师线程同时 `accept_order` | ✅ 只有一个成功，`provider_assignments` 只有 1 条 |
| 7 | 订单完成与自动完成并发 | 用户确认完成 + jobs 自动完成同时跑 | ✅ 订单只完成一次，`provider_settlements` 只有 1 条 |

## 2. 发现并修复的真实缺陷

### 2.1 并发退款全部成功（P0 资金风险）

首次执行时：

```text
AssertionError: 只能有一笔退款成功：
[('ok','refund_a427…'), ('ok','refund_8ee7…'), ('ok','refund_cfcd…'), ('ok','refund_bef4…')]
```

19,900 分的支付单被退了 4×12,000。原因有两层：

1. `refund_order` 只做了"查余额 → 插入退款"，没有锁支付单；
2. 补了 `SELECT … FOR UPDATE` 后仍然全部成功——因为 InnoDB 默认 **REPEATABLE READ**，事务第一次普通查询就建立了快照，后面再 `FOR UPDATE` 读支付单也不会让退款汇总查询看到其他事务已提交的退款。

修复（`backend/app/services/payments.py`）：

- 支付单查询加 `FOR UPDATE`；
- 余额汇总不再用 `SUM()` 普通读，而是 `SELECT … FOR UPDATE` 读出退款行后在 Python 求和（当前读）；
- 唯一约束/异常路径保持原样。

修复后 4 线程只有 1 笔成功；SQLite 测试（137 项）不受影响。

### 2.2 迁移无互斥

两个进程同时执行 `apply_pending` 会并发改结构。已在 MySQL 分支加 `GET_LOCK('ancheng_schema_migrations', 60)`，拿不到锁的进程报错退出；第二个进程拿到锁后重读 `schema_migrations`，不会重复执行。对应测试：

```text
test_concurrent_migration_only_runs_once  PASSED
test_interrupted_migration_records_failure_and_resumes  PASSED
```

### 2.3 其他并发防护（本次补齐）

| 位置 | 措施 |
|---|---|
| 支付回调 | 支付单 `FOR UPDATE`；`payment_callbacks` 唯一约束；`IntegrityError` 按重复回调返回 |
| 超时关单 | 条件 UPDATE，只有仍待支付且未付的订单会被关闭 |
| 自动完成 | 条件 UPDATE，与用户确认完成互斥 |
| 结算 | 争议订单拒绝生成；唯一约束 + SAVEPOINT 兜底 |
| 退款 | 支付单 + 退款行锁，余额按当前读计算 |

## 3. 未覆盖

- 压测级别并发（100+ 连接、连接池打满、锁等待超时）；
- 死锁检测与自动重试（当前并发退款是串行等待，极端情况下可能触发 `1213 deadlock`，未做重试）；
- 支付回调与关单在**不同进程**、网络延迟抖动下的顺序；
- MySQL 主从延迟下的读一致性。

## 4. 结论

交易一致性的主要竞态（重复支付、重复退款、重复结算、状态回退、超时与回调冲突）已在真实 MySQL 8.4 上验证；并发退款缺陷已修复并加入回归。
