# 数据迁移与兼容性报告（M7.2.2）

日期：2026-12-10
范围：新增基础设施表、文件下载方式变更、存量文件迁移工具、数据库版本兼容。

---

## 1. 新增迁移

| 迁移 | 内容 | 影响 |
|---|---|---|
| `0010_infra_tables` | `create_all` 补齐 `download_tokens`、`job_heartbeats`、`backup_runs` | 只新增表，不改旧表 |
| `0011_storage_migrations` | 新增 `storage_migrations`（存量文件迁移结果） | 只新增表 |

**没有修改任何既有列、没有删除任何数据、没有改金额/状态含义。**

验证：

- SQLite：`pytest` 全量迁移用例通过（迁移总数从 9 → 11）；
- MySQL 8.4.3：`tests/test_mysql_integrity.py` 重建库后 `pending=[]`，11 个迁移全部应用；并发/结构用例 13 项通过；
- 旧库（`backend/app.db` 副本）升级：0010/0011 在 SQLite 上执行成功（`db_migrate.py upgrade`）。

## 2. 文件访问方式变更（有意的安全升级）

| 项 | 变更前 | 变更后 |
|---|---|---|
| 下载地址 | `?expires=&signature=` HMAC 签名 | `?token=` 短时效令牌（默认 300s） |
| 下载时校验 | 只验签名 | 令牌 + 用户状态 + 资料归属/家庭授权/单据参与人 |
| 令牌绑定 | 只绑 storage_key | 绑 `user_id + resource_type + resource_id + storage_key` |
| 撤销授权 | 已签发 URL 仍可下载 | 撤销后下一次下载立即 403 |
| 存储位置 | 直接读写本地目录 | `Storage` 适配器（local / S3） |

**兼容性影响**：旧格式签名 URL 不再可用（会 401/403）。小程序没有缓存持久 URL（每次详情接口重新签发），因此客户端无需改代码；如果存在外部系统缓存过旧链接，需要重新获取。

## 3. 存量文件迁移工具

`tools/migrate_records_storage.py` + `app/services/storage_migration.py`：

| 能力 | 实现 |
|---|---|
| 覆盖范围 | `medical_records`、`record_images`、`order_pickup_logs` 的全部 storage key |
| 校验 | 读源文件 → 上传 → 读回目标 → 字节比对；记录 SHA-256 |
| 失败重试 | 每个 key 一条 `storage_migrations` 记录，`attempts` 计数；`--retry-failed` 重跑 |
| 结果记录 | `status/attempts/size_bytes/checksum/error/migrated_at` |
| 安全 | **只复制、不删除源文件**；迁移完成并验证后才考虑清理 |
| dry-run | `--dry-run` 只输出待迁移 key |

已测试（本地 → 本地目标）：成功迁移并记录校验和、重复执行跳过、源文件缺失记失败、修复后重试成功（`tests/test_storage_migration.py`）。

**未验证**：对真实 S3（COS/OSS/MinIO）的上传与读回。代码路径已实现（boto3 延迟导入 + 私有 ACL），但没有可用桶与凭据，按要求标注未验证。

## 4. 数据完整性

- 所有金额仍为整数分，未改任何金额列；
- 未改订单九态、退款/结算状态含义（0010/0011 不涉及订单表）；
- 迁移不触碰 `orders/patient_profiles/family_authorizations/payments/refunds/provider_settlements/medical_records`；
- MySQL 完整性检查（`tools/check-data-integrity.py`）在既有数据上仍为 0 硬问题。

## 5. 回滚

1. 代码回滚：`git checkout <上一提交> -- backend/`；
2. 0010/0011 只新增表，回滚代码后旧代码会忽略它们，不影响运行；
3. 文件：迁移工具不删除源文件，可随时切回 `STORAGE_BACKEND=local`；
4. 下载令牌表可保留，不需要清理（过期令牌不再可用）。

## 6. 未验证项

- 真实 S3 的上传/下载/私有 ACL/签名（无桶与凭据）；
- 备份文件异地存储（仅实现目录分离与记录，未接异地/对象存储）；
- 大数据量文件迁移的吞吐与断点续跑（当前按 key 串行，失败可重跑）。
