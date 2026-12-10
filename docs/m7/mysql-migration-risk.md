# MySQL 迁移风险报告

> **2026-12-10 更新（M7.2）**：本文 §1.1 的 `CAST(... AS INTEGER)` 与 §1.2 的 `DROP` 顺序问题已修复，
> 最新结论与实测记录见 [MySQL 迁移验证报告](mysql-migration-verification.md) 与
> [数据库修复记录](database-fix-record.md)。本文保留为 M7.1 审查时的原始证据。

日期：2026-12-09
结论：**当前 v0001–v0008 不能保证在 MySQL 上一次通过。** 已发现 1 个必然失败的语法与 1 个外键顺序风险；真实 MySQL 尚未执行（环境原因见 §4）。

---

## 1. 静态检查结果（可复现）

工具：`tools/mysql-compat-check.py`（用 MySQL 方言编译全部模型 DDL + 扫描迁移 SQL）。

```
模型表数：52；迁移文件数：8

警告：
  - v0001_catalog_reset.py:24: DROP TABLE 需要确认外键处理与生产数据影响
  - v0001_catalog_reset.py:27: DROP TABLE 需要确认外键处理与生产数据影响

错误：
  - v0004_order_trade.py:72: MySQL 的 CAST 不支持 AS INTEGER，应改 SIGNED

结论：发现 1 个硬错误，MySQL 迁移无法直接通过。
```

### 1.1 硬错误：`CAST(... AS INTEGER)`

`backend/app/migrations/v0004_order_trade.py:72`：

```sql
UPDATE orders SET amount_cents = CAST((budget_min + budget_max) * 50 AS INTEGER)
WHERE amount_cents = 0 AND budget_max > 0
```

- SQLite 接受 `CAST(x AS INTEGER)`；
- **MySQL 只接受 `SIGNED` / `UNSIGNED` / `DECIMAL` / `CHAR` 等**，`INTEGER` 会直接语法错误；
- 该语句在迁移中**无条件执行**，新库也会跑到，因此**空库初始化同样失败**，不只是存量升级。
- 影响面：只要生产是 MySQL，`init_db` 会在 0004 中断，后续 0005–0008 不会执行。

### 1.2 高风险：`v0001` 的 DROP 与建表顺序

`backend/app/core/database.py:init_db` 的顺序是：

```
create_all（补齐缺失表） → apply_pending（迁移） → create_all
```

在"老库升级"场景（`hospitals` 还有 `departments` 列）：

1. 第一次 `create_all` 会建出**新表** `hospital_branches`、`hospital_departments`、`hospital_booking_channels`，它们带指向 `hospitals.id` 的外键；
2. `v0001` 接着 `DROP TABLE hospitals`（先关 `FOREIGN_KEY_CHECKS`）；
3. MySQL 在 `FOREIGN_KEY_CHECKS=0` 时允许删除被引用的父表，但**子表的外键元数据会悬空**；
4. 第二次 `create_all` 重建 `hospitals`，但**不会重建子表已有的外键约束**。

后果：升级后的库可能出现 `hospital_branches` 插入报外键错误，或 `SHOW CREATE TABLE` 显示指向已删表的约束。SQLite 默认不强制外键，所以现有测试发现不了。

同类问题：`doctors`、`guide_hospitals` 被删后由 `create_all` 重建，若还有其他表引用它们，同样悬空。

### 1.3 其他已核对项（未发现问题）

| 项 | 结论 |
|---|---|
| 列类型（`DATETIME`、`BOOLEAN`、`JSON`、`TEXT`、`VARCHAR`） | 均可被 MySQL 5.7/8.0 接受 |
| 主键/唯一键长度 | 最长 `VARCHAR(64)` utf8mb4 = 256 字节，远低于 3072 |
| 索引长度 | 工具计算无超限 |
| `AUTOINCREMENT` / `PRAGMA` / `INSERT OR` | 迁移中不存在 |
| `schema_migrations` 建表 | 原生 DDL，MySQL 可用 |
| 迁移幂等 | 每个迁移先 `has_table`/`has_column`；registry 记录已执行 id |

### 1.4 其他风险（代码层面）

- `v0004` 依赖 `budget_min`/`budget_max` 列存在。当前模型仍有这两列（`models/business.py:100-101`），新库会被 `create_all` 建出，所以列存在；但**如果未来删掉这两列，0004 会在新库上报 unknown column**。建议迁移里的 SQL 不依赖"当前模型仍有某列"。
- `v0004` 把 `IN_SERVICE`/`PENDING_CONFIRM`/`COMPLETED` 的历史订单直接写成 `payment_status='PAID'`、`paid_at=accept_at`（第 84–90 行），这是**对历史数据的假设**：如果老库里存在"服务中但实际未收款"的订单，会被标记为已收款。
- `v0008` 用 `Base.metadata.create_all(bind=conn)`：MySQL DDL 隐式提交，包在 `engine.begin()` 里会产生隐式提交告警；功能上可用，但不满足"迁移整体事务"的假设（本来也不该假设）。
- `engine` 没有 `pool_pre_ping=True`（`core/database.py`），MySQL 长连接被服务端断开后，首个请求会报 `Lost connection`。
- 没有设置连接字符集（`charset=utf8mb4`），依赖驱动默认值。

## 2. 存量数据升级风险

| 场景 | 风险 |
|---|---|
| 老库有 `hospitals.departments` | 触发 0001 重建；见 1.2 外键悬空 |
| 老库订单状态是小写 5 态 | 0004 会映射；不可逆，回滚只能靠备份 |
| 老库 `budget_max` 有值 | 0004 用 `(min+max)*50` 回填金额，可能产生"看起来像价格"的数字 |
| 老库无 `payment_status` | 0004 补列并给部分状态置 `PAID` |
| 重复执行 | registry 阻止重复执行；但**如果迁移执行到一半失败**（如 0004 语法错），registry 未写入，下次会从头重跑该迁移——因为前面语句可能已生效，需保证单条迁移自身幂等（0004 的 UPDATE 是幂等的，CAST 修复后没问题） |

## 3. 建议的修复（阶段三执行，不在本阶段改代码）

1. `v0004`：`CAST(... AS INTEGER)` → `CAST(... AS SIGNED)`；或改成 Python 逐行计算（更可移植）。
2. `v0001`：在 MySQL 分支里**先删子表**（`hospital_booking_channels`、`hospital_departments`、`hospital_branches`）再删父表；或改为 `RENAME TABLE` 保留备份表；或把迁移拆成"检测旧结构 → 新建 → 数据搬运 → 删除旧表"。
3. `init_db`：生产模式（`AUTO_CREATE_TABLES=false`）只跑迁移，避免 create_all 先建子表。
4. `engine`：`pool_pre_ping=True`，URL 显式 `?charset=utf8mb4`。
5. 迁移前强制备份，迁移脚本打印每步耗时与行数。

## 4. 为什么本次没有真实执行

本机环境事实：

- 已安装 MySQL 5.7（`D:\Program Files\MySQL\MySQL Server 5.7`），但服务 `MySQL57` **无法启动**（无权限打开服务）；
- 直接用 `mysqld.exe --version` 返回 `-1073741515`（`STATUS_DLL_NOT_FOUND`）；
- 检查系统：`msvcr120.dll`、`msvcp120.dll`、`libeay32.dll`、`ssleay32.dll` **均缺失**（MySQL 5.7 依赖 VC++ 2013 运行库）；
- Docker CLI 存在但守护进程未运行（`npipe:////./pipe/dockerDesktopLinuxEngine` 不存在）；
- 因无管理员权限且无网络安装运行库，**无法在本机拉起 MySQL**。

因此本文的 MySQL 结论来自：
1. 用 SQLAlchemy 的 MySQL 方言编译 DDL（真实编译，不是猜）；
2. 对迁移 SQL 的逐行阅读（`CAST` 语法是确定的 MySQL 限制）。

**没有声称"已在 MySQL 验证"。**

## 5. 阶段三必须执行的验证清单

在具备 MySQL 8.0 的环境（建议 Docker `mysql:8.0`，端口 3307）：

```bash
docker run -d --name ancheng-mysql -e MYSQL_ROOT_PASSWORD=test \
  -e MYSQL_DATABASE=ancheng_test -p 3307:3306 mysql:8.0 \
  --character-set-server=utf8mb4 --collation-server=utf8mb4_unicode_ci
```

1. 空库：`DATABASE_URL=mysql+pymysql://root:test@127.0.0.1:3307/ancheng_test?charset=utf8mb4` 跑 `scripts/init_db.py`，应一次成功；
2. 重复跑两次 `init_db.py`，第二次不应执行任何迁移（registry 生效）；
3. 老库升级：用 `backend/app.db` 的旧结构导入 MySQL，再跑迁移，检查 `SHOW CREATE TABLE hospital_branches` 的外键是否有效；
4. 外键/唯一索引：`information_schema` 核对约束数量；
5. 事务：并发两个支付回调打到同一 `merchant_trade_no`，只应有一条 `payment_callbacks`；
6. 备份/恢复：`mysqldump --single-transaction` 后导入新库，行数/金额一致；
7. 目录重建：确认 0001 不误删 `hospitals` 以外的业务表（在测试库上先 `SELECT COUNT(*)` 各表）。

阶段三完成标准：上述 1–7 全通过，并把结果写入 `docs/m7/mysql-verification-report.md`。
