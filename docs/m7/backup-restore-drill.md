# 备份恢复演练报告（M7.2）

日期：2026-12-10
环境：Windows + 本地 SQLite（演练库为旧结构库副本）；MySQL 客户端/服务端不可用，MySQL 备份分支只做了代码与失败路径验证。

---

## 1. 工具

| 脚本 | 作用 |
|---|---|
| `backend/scripts/db_backup.py` | SQLite 复制文件；MySQL 调用 `mysqldump --single-transaction --routines --triggers` |
| `backend/scripts/db_restore.py` | 恢复，必须 `--yes` 显式确认 |
| `backend/app/core/backup.py` | 公共实现；MySQL 密码通过 `MYSQL_PWD` 传递，不出现在命令行 |
| `backend/scripts/db_migrate.py upgrade --backup` | 迁移前自动备份 |

## 2. 演练步骤（真实执行）

演练库：`.tmp/m7/legacy.db`（由 `backend/app.db` 复制并插入旧医院/医生/订单）。

### 2.1 迁移前自动备份

```powershell
$env:DATABASE_URL='sqlite:///D:/Projects/dachuang/.tmp/m7/legacy.db'
python scripts/db_migrate.py upgrade --backup --backup-dir D:\Projects\dachuang\.tmp\m7\backups
```

输出：

```text
已备份到：…\legacy-20261210-153257-pre-migrate.db
{"applied": ["0001_catalog_reset", …]}
```

### 2.2 人为破坏

```sql
DELETE FROM hospital_branches WHERE hospital_id='h_legacy';
DELETE FROM hospitals WHERE id='h_legacy';
```

### 2.3 从备份恢复

```powershell
python scripts/db_restore.py --file "…\legacy-20261210-153316-pre-migrate.db" --yes
```

### 2.4 恢复后核对

| 表 | 恢复后 |
|---|---|
| `hospitals` | 1 条（`h_legacy` 回来） |
| `hospital_branches` | 1 条（`h_legacy:main` 回来） |
| `orders` | 4 条（未被破坏） |

`python tools/check-data-integrity.py --url sqlite:///…/legacy.db`：0 个硬问题、1 条历史订单警告。

## 3. 自动化测试

`backend/tests/test_backup.py`：

- SQLite 备份 → 删表 → 恢复 → 表与行数一致；
- 内存数据库拒绝备份（避免"恢复了空库"）；
- 无 `mysqldump` 时 MySQL 备份抛出明确错误（本机命中该分支）。

## 4. MySQL 备份/恢复：未执行

- 本机无 `mysqldump`/`mysql` 客户端，也没有可启动的 MySQL 服务（详见 MySQL 验证报告 §5）；
- 代码路径已实现，但**未在真实 MySQL 上验证**；
- 上线前必须在目标 MySQL 8.4 上执行一次：

```bash
mysqldump --single-transaction --routines --triggers --default-character-set=utf8mb4 \
  -h HOST -u USER -p DB > backup.sql
mysql -h HOST -u USER -p DB < backup.sql
```

并核对：表数量、关键表行数、`schema_migrations`、金额汇总（`SUM(amount_cents)`）。

## 5. 恢复流程建议（生产）

1. 停止 API 与 jobs；
2. 记录当前 `schema_migrations` 与关键表行数；
3. `db_restore.py` 恢复（或 DBA 用备份实例）；
4. 启动前跑 `db_migrate.py status` 确认版本；
5. 跑 `tools/check-data-integrity.py`；
6. 抽查订单/支付/结算金额；
7. 启动服务并观察错误率与支付回调。
