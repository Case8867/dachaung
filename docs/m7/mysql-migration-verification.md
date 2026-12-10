# MySQL 迁移验证报告（M7.2）

日期：2026-12-10
结论：**SQLite 上完成了空库、存量升级、重复执行、完整性、备份恢复的真实演练；MySQL 8.x 未能在本机执行**（环境原因见 §5），但静态兼容性检查已从"1 个硬错误"降为 0，并提供了可直接在 CI 运行的 MySQL 测试。

---

## 1. 修复前后的静态检查

工具：`tools/mysql-compat-check.py`（MySQL 方言编译 52 张表的 DDL + 扫描 9 个迁移）。

| 时间点 | 结果 |
|---|---|
| M7.1 审查时 | `v0004_order_trade.py:72` 使用 `CAST(... AS INTEGER)` → **1 个硬错误** |
| M7.2 修复后 | `未发现硬错误`（exit 0），仅保留 DROP TABLE 提示（已确认新策略不删表） |

修复后的 `v0004` 不再使用数据库方言函数：预算回填改为 Python 整数运算（`(budget_min + budget_max) * 50`），SQLite 与 MySQL 结果一致，并有单测 `test_migration_compat.py::test_amount_backfill_matches_expected_cents`。

## 2. SQLite 真实演练（已执行）

演练库：把仓库里的旧库 `backend/app.db`（旧目录结构，`hospitals.departments` JSON）复制到
`.tmp/m7/legacy.db`，并插入一条旧医院（含 2 个科室）、一条医生、一条旧订单（`status=accepted`，预算 100–300 元）。

### 2.1 迁移前状态

```powershell
$env:DATABASE_URL='sqlite:///D:/Projects/dachuang/.tmp/m7/legacy.db'
python scripts/db_migrate.py status
```

```json
{"applied": [], "pending": ["0001_catalog_reset", "…", "0009_refund_payout_states"], "unknown": [], "failures": []}
```

### 2.2 执行升级（带备份）

```powershell
python scripts/db_migrate.py upgrade --backup --backup-dir D:\Projects\dachuang\.tmp\m7\backups
```

```text
已备份到：…\legacy-20261210-153257-pre-migrate.db
{"applied": ["0001_catalog_reset", "0002_guide_service_status", "0003_patient_profiles_backfill",
"0004_order_trade", "0005_fulfillment", "0006_health_records", "0007_staff_and_audit",
"0008_admin_console_tables", "0009_refund_payout_states"]}
```

### 2.3 升级后核对

| 检查 | 结果 |
|---|---|
| `schema_migrations` 条数 / `migration_failures` | 9 / 0 |
| 旧医院是否保留 | `h_legacy` 存在，`status=active`、`source=legacy` |
| 院区/科室是否生成 | `h_legacy:main`，科室 `内科`、`外科`（JSON 去重后） |
| 旧医生数据 | `d_legacy` 保留 |
| 旧订单状态映射 | `accepted` → `WAIT_PAYMENT` |
| 旧订单金额回填 | `amount_cents = 20000`（(100+300)×50 分） |
| 就诊人档案回填 | 8 条（来自旧库 users） |
| 表数量 | 56 |

### 2.4 重复执行

```text
{"applied": []}
pending: []   failures: []
```

### 2.5 数据完整性

```powershell
python tools/check-data-integrity.py --url sqlite:///D:/Projects/dachuang/.tmp/m7/legacy.db
```

```json
{"problems": {}, "warnings": {"orders.paid_without_payment": ["order_5b5a…"]}}
```

- 0 个硬问题；
- 1 条警告：旧库历史订单被迁移标记为 `PAID` 但没有 `payment_orders` 记录（旧数据线下收款，属已知豁免，规则见 `app/core/integrity.py`）。

## 3. 迁移机制验证（已执行）

| 场景 | 结果 |
|---|---|
| 空库全量初始化 | `test_migration_compat.py::test_migrations_are_idempotent`（内存库 create_all → 9 个迁移全部执行） |
| 重复执行幂等 | 第二次 `apply_pending` 返回 `[]` |
| 迁移失败留痕 | 故意失败的迁移写入 `migration_failures`，`status.failures[0].error` 含异常类型 |
| 旧目录无损 | `test_legacy_catalog_migrates_without_data_loss` 断言医院/医生/院区/科室均保留且幂等 |
| 启动策略 | `app_env=production` 时 `should_migrate_on_startup()` 为 False（3 个单测） |

## 4. 备份 / 恢复验证（已执行）

见 [备份恢复演练报告](backup-restore-drill.md)：备份 → 人为删除医院与院区 → 恢复 → 数据回来。

## 5. MySQL 为什么没有实际执行

按任务要求，MySQL 版本应与生产一致、优先评估 8.4 LTS。本机事实：

| 尝试 | 结果 |
|---|---|
| 启动已安装的 MySQL 5.7 服务 | `无法打开计算机"."上的 MySQL57 服务`（无服务控制权限） |
| 直接运行 `mysqld.exe --version` | `-1073741515`（`STATUS_DLL_NOT_FOUND`） |
| 依赖检查 | 缺 `msvcr120.dll`、`msvcp120.dll`、`libeay32.dll`、`ssleay32.dll`（MySQL 5.7 需要 VC++ 2013 运行库） |
| Docker | CLI 存在但守护进程未运行（`dockerDesktopLinuxEngine` 管道不存在），无法启动容器 |
| 下载 MySQL 8.4 ZIP | `dev.mysql.com`、`downloads.mariadb.org`、`nuget.org` 均 TLS 连接失败（`curl` exit 35）；PyPI/npm 可用但无 MySQL 服务端包 |

因此**没有声称跑过 MySQL**。为了不把风险留到上线，已经提前做好两件事：

1. 所有 DDL 用 MySQL 方言编译通过（52 张表），迁移里不再有方言专属函数；
2. 新增 `backend/tests/test_mysql_integrity.py`，在设置 `MYSQL_TEST_URL` 后自动执行：
   - 空库全量迁移 + 重复执行幂等；
   - 外键数量、关键关联（refunds→payments、settlements→orders 等）；
   - `utf8mb4` 字符集、金额列必须是整数；
   - 唯一约束（一单一结算）。

CI 或具备 MySQL 8.4 的机器上运行：

```bash
export MYSQL_TEST_URL='mysql+pymysql://root:password@127.0.0.1:3306/ancheng_test?charset=utf8mb4'
cd backend && .venv/bin/python -m pytest tests/test_mysql_integrity.py -q
```

## 6. MySQL 8.4 LTS 评估（建议采用）

| 维度 | 结论 |
|---|---|
| 生命周期 | 8.4 是 LTS；5.7 已停止主流支持，不应作为新生产目标 |
| 本项目兼容性 | 只用到 InnoDB、utf8mb4、普通索引/唯一索引、JSON、DATETIME、事务；DDL 已通过 MySQL 方言编译 |
| 认证 | 8.x 默认 `caching_sha2_password`；`pymysql` 需要 `cryptography`，`requirements.txt` 已包含 `cryptography>=42,<50`，本机 49.0.0 可用 |
| 需实测 | `ALTER TABLE ... ADD COLUMN` 在 8.4 的行为、`JSON` 默认值、`utf8mb4_0900_ai_ci` 排序规则对唯一索引的影响 |
| 迁移顺序 | 已改为"先补建缺失表 → 再迁移 → 再补建"，避免旧库上 0003 回填拿不到 `patient_profiles` |

## 7. 仍未验证（明确声明）

- MySQL 8.4 上的空库初始化、存量升级、重复执行、外键/索引、并发一致性；
- 大表 `ALTER TABLE` 的锁表时长与在线变更方案；
- `mysqldump` 在真实 MySQL 上的备份/恢复（脚本已实现，本机无客户端/服务端）。

这些必须在具备 MySQL 的环境执行后，才能把 M7.3 标记为完成。
