# MySQL 8.4 真实验证报告（M7.2.1）

日期：2026-12-10
环境：**MySQL 8.4.3**（官方 winx64 zip，端口 3307，`utf8mb4_0900_ai_ci`，InnoDB）
驱动：SQLAlchemy 2 + PyMySQL 2.2.8 + cryptography 49.0.0

> 本报告的所有结果都来自实际执行，命令与输出见下。没有用"SQL 编译通过"替代运行。

---

## 0. 环境获取方式（说明为什么这次能跑）

M7.1 时 `mysqld` 5.7 因缺 VC++ 2013 运行库无法启动，Docker 守护进程不可用。本阶段改用官方 MySQL 8.4.3 Windows 包：

- Windows 自带的 PowerShell/.NET TLS 访问 `dev.mysql.com` 失败（`curl` exit 35、`Invoke-WebRequest` 连接被关闭）；
- Node.js 的 fetch 可以访问，于是用 Node 下载官方 zip（259,751,071 字节）：
  `https://dev.mysql.com/get/Downloads/MySQL-8.4/mysql-8.4.3-winx64.zip`；
- 解压后 `mysqld --initialize-insecure` 成功（MySQL 8.4 依赖 VC++ 2019 运行库，本机已有 `vcruntime140/vcruntime140_1/msvcp140`）。

启动命令（无服务、无管理员权限，直接用数据目录）：

```powershell
mysqld --basedir=...\mysql-8.4.3-winx64 --datadir=...\data `
       --port=3307 --bind-address=127.0.0.1 --mysqlx=0 --skip-log-bin --console
```

```text
mysql> SELECT VERSION();  -> 8.4.3
character_set_server      -> utf8mb4
```

## 1. 验证结果总表

| # | 验证项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 空库完整迁移 | ✅ | `db_migrate.py upgrade` → 9 个迁移全部 applied |
| 2 | SQLite 存量 → MySQL 业务数据一致 | ✅ | 13 张核心表行数一致；金额汇总一致 |
| 3 | v0001–v0009 全部迁移 | ✅ | 列表见 §2；`schema_migrations` 9 条 |
| 4 | 重复执行迁移 | ✅ | 第二次 `{"applied": []}`；`pending: []` |
| 5 | 外键约束 | ✅ | 52 个外键；关键关联断言通过 |
| 6 | 唯一索引 | ✅ | 26 个唯一索引；一单一结算、支付单号唯一 |
| 7 | 金额整数分 | ✅ | `orders.amount_cents` 类型 `int`；测试断言四张表金额列均为整型 |
| 8 | utf8mb4 | ✅ | 库/表 `utf8mb4_0900_ai_ci`；中文数据回读正常 |
| 9 | 并发迁移互斥 | ✅ | 两线程同时迁移：无重复执行，`schema_migrations` = 9 |
| 10 | 迁移中断及恢复 | ✅ | 失败迁移写入 `migration_failures`，修复后只补失败项 |
| 11 | mysqldump 真实备份 | ✅ | 81,763 字节 dump 文件 |
| 12 | 备份恢复到另一数据库 | ✅ | `ancheng_restore` 数据一致 |
| 13 | 恢复后核心数据完整性 | ✅ | 完整性检查 0 硬问题（1 条历史警告） |

## 2. 空库迁移

```powershell
$env:DATABASE_URL='mysql+pymysql://root:@127.0.0.1:3307/ancheng_verify?charset=utf8mb4'
python scripts/db_migrate.py upgrade --backup --backup-dir ...\backups
```

```text
已备份到：…\ancheng_verify-20261210-162301-pre-migrate.sql
{"applied": ["0001_catalog_reset", "0002_guide_service_status", "0003_patient_profiles_backfill",
"0004_order_trade", "0005_fulfillment", "0006_health_records", "0007_staff_and_audit",
"0008_admin_console_tables", "0009_refund_payout_states"]}
```

重复执行：

```text
{"applied": []}
pending: []   failures: []
```

## 3. 结构核对（information_schema）

```text
version        8.4.3
db charset     utf8mb4
tables         54（52 张业务/支撑表 + schema_migrations + migration_failures）
fks            52
unique indexes 26
engines        [('InnoDB', 54)]
migrations     9
money type     int（orders.amount_cents）
collation      utf8mb4_0900_ai_ci
```

自动化测试（`tests/test_mysql_integrity.py`，6 项全通过）：

- 空库全量迁移 + 重复执行幂等；
- `refunds.payment_id → payment_orders`、`provider_settlements.order_id → orders`、
  `record_images.batch_id → upload_batches`、`medication_tasks.plan_id → medication_plans` 等外键存在；
- 一单一条结算的唯一约束；
- 金额列均为整数类型；
- 并发迁移互斥；
- 迁移中断记录 + 修复续跑。

## 4. SQLite 存量数据迁移

步骤：

1. 复制旧库 `backend/app.db` → `.tmp/m7.2.1/legacy.db`；
2. 在 SQLite 上执行 `db_migrate.py upgrade`（9 个迁移，含病人档案回填）；
3. 新建 MySQL 库 `ancheng_legacy` 并迁移到最新结构；
4. `tools/sqlite_to_mysql.py` 逐表复制（外键导入期间关闭，按模型默认值补缺列，JSON/时间做类型转换）；
5. 对比行数与金额。

核心表行数（SQLite → MySQL）：

| 表 | SQLite | MySQL | 结果 |
|---|---|---|---|
| users | 8 | 8 | ✅ |
| patient_profiles | 8 | 8 | ✅ |
| family_authorizations | 1 | 1 | ✅ |
| orders | 3 | 3 | ✅ |
| order_events | 8 | 8 | ✅ |
| payment_orders | 0 | 0 | ✅ |
| refunds | 0 | 0 | ✅ |
| provider_settlements | 0 | 0 | ✅ |
| medical_records | 3 | 3 | ✅ |
| record_images | 0 | 0 | ✅ |
| medication_plans | 0 | 0 | ✅ |
| medication_tasks | 0 | 0 | ✅ |
| audit_logs | 0 | 0 | ✅ |

金额汇总：`orders.amount_cents` 源与目标均 **75,000 分**；其余金额表均为 0。

完整性检查（MySQL 目标库）：

```json
{"problems": {}, "warnings": {"orders.paid_without_payment": ["order_5b5a…"]}}
```

> 该警告来自旧库历史订单：迁移时按业务状态补了 `payment_status=PAID`，但没有对应支付流水（线下收款）。规则定义在 `app/core/integrity.py`，属已知豁免。

## 5. 备份与恢复（MySQL）

```powershell
python scripts/db_backup.py --out ...\backups --label before-restore
# -> ancheng_legacy-20261210-162753-before-restore.sql（81,763 字节）

mysql -e "DROP DATABASE IF EXISTS ancheng_restore; CREATE DATABASE ancheng_restore ..."
cmd /c "mysql ... ancheng_restore < dump.sql"
```

恢复后对比：

| 检查 | 源库 | 恢复库 |
|---|---|---|
| 13 张核心表行数 | 8/8/1/3/8/0/0/0/3/… | 完全一致 |
| `SUM(orders.amount_cents)` | 75,000 | 75,000 |
| `schema_migrations` | 9 | 9 |
| 完整性检查 | 0 硬问题 | 0 硬问题 |

## 6. 验证过程中发现并修复的问题

| 问题 | 现象 | 修复 |
|---|---|---|
| 并发退款全部成功 | 4 个并发退款请求在 19,900 分支付单上全部成功（应只有 1 笔） | ① `refund_order` 对支付单 `SELECT … FOR UPDATE`；② MySQL REPEATABLE READ 下普通 SELECT 读旧快照，改为对退款行也加锁读取后再算余额。修复后并发用例 7/7 通过 |
| 完整性 SQL 在 MySQL 报错 | `HAVING SUM(...) > p.amount_cents` 在 `ONLY_FULL_GROUP_BY` 下报 1054 | 把 `p.amount_cents` 加入 `GROUP BY` |
| 迁移无互斥 | 两个发布进程可同时改结构 | `apply_pending` 在 MySQL 上加 `GET_LOCK('ancheng_schema_migrations')`，第二个进程拿锁后重读 registry |
| 结算与争议并发 | 任务 tick 可能为争议订单生成结算 | `settle_on_completion` 拒绝 `AFTERSALE` / `SETTLED_PAUSED*`；并发结算用唯一约束 + 保存点兜底 |
| 并发支付回调 | 两个回调可能同时插入 | 支付单 `FOR UPDATE` + `payment_callbacks` 唯一约束，捕获 `IntegrityError` 按重复处理 |
| 超时关单与回调 | 可能同时关闭/支付 | 关单改为条件 UPDATE（`status=WAIT_PAYMENT AND payment_status<>PAID`） |
| 完成与自动完成 | 可能重复结算 | 自动完成改为条件 UPDATE，只有一个事务能完成 |

对应回归测试：`tests/test_mysql_concurrency.py`（7 项，MySQL 实测）、`tests/test_mysql_integrity.py`（6 项）。

## 7. 局限与未覆盖

- 使用 MySQL 8.4.3 便携实例，**未覆盖** 8.4 最新小版本与云托管差异；
- 未做大数据量（百万级）DDL 锁表时长测试；
- 未做主从/只读实例、连接池打满、网络抖动场景；
- 并发测试是 4 线程级别，未做数百并发压测；
- GitHub Actions 工作流 `.github/workflows/mysql-verify.yml` 已提供，但本机未执行 GitHub 托管 runner（本地用同版本 MySQL 跑了等价命令）。

## 8. 结论

M7.2.1 的 13 项 MySQL 验证**全部实际执行并通过**；发现的并发退款 Bug 已修复并有回归测试。
下一阶段可把 `MYSQL_TEST_URL` 接入 CI，作为发布门禁。
