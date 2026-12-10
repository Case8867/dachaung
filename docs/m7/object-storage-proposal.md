# 对象存储接入建议（M7.2.1）

日期：2026-12-10
现状：病历、取药凭证存本地磁盘 `backend/data/records`，经 HMAC 签名 URL 访问（TTL 300 秒）。

---

## 1. 为什么必须换

| 问题 | 影响 |
|---|---|
| 本地磁盘 | 多实例部署时 A 上传、B 读不到；容器重启丢文件 |
| 无副本 | 磁盘损坏即丢失医疗资料 |
| 无生命周期 | 无法做冷备/归档/合规保留 |
| 备份未覆盖 | 当前 `db_backup` 只备份数据库，不备份文件 |

## 2. 选型

| 方案 | 适用 | 说明 |
|---|---|---|
| 腾讯云 COS | 微信生态、国内合规 | 私有桶 + 临时密钥/签名 URL；与小程序同区域 |
| 阿里云 OSS | 同上 | 私有 Bucket + STS |
| MinIO（自建） | 私有化/本地联调 | S3 兼容，便于 CI 与开发 |
| AWS S3 | 海外 | 合规与网络延迟需评估 |

建议：**生产用 COS/OSS 私有桶，开发/CI 用 MinIO**，代码走 S3 兼容 SDK，避免绑定单一厂商。

## 3. 配置项（新增）

```env
STORAGE_BACKEND=s3                 # local | s3
S3_ENDPOINT=https://cos.ap-beijing.myqcloud.com
S3_BUCKET=ancheng-records
S3_REGION=ap-beijing
S3_ACCESS_KEY=...
S3_SECRET_KEY=...
S3_USE_SSL=true
S3_PRESIGN_TTL_SECONDS=300
```

`STORAGE_BACKEND=local` 保留给单机开发与测试；生产校验应禁止 local。

## 4. Key 规划

```
records/{patientId}/{recordId}/{uuid}.{ext}
pickups/{orderId}/{uuid}.{ext}
```

- 前缀含患者 id 便于按患者导出/删除（合规删除请求）；
- 文件名不使用原文件名与时间戳；
- 对象元数据写入 `patient_id`、`uploader_id`、`content_type`、`sha256`。

## 5. 访问与安全

1. 桶必须**私有**，禁止公共读；
2. 下载统一走服务端签名 URL（5 分钟），鉴权仍在 `get_record`/`read_signed_file`；
3. 上传使用服务端中转（先校验再写桶），不把长期密钥下发客户端；
4. 开启服务端加密（SSE-COS/SSE-KMS）；
5. 生命周期：30 天后转低频，1 年后归档；删除走合规审批并保留审计；
6. 可选：下载审计写入 `audit_logs`（`action=record.download`），补上当前缺口。

## 6. 迁移步骤

1. 新增 `StorageBackend` 接口（`put/get/sign/delete`），先实现 local 与 s3 两个适配器；
2. 新上传双写或直接写 S3；
3. 存量文件用脚本逐个复制到 S3，校验 sha256，再切换读路径；
4. 确认无读失败后，保留本地文件 30 天再清理；
5. 回滚：`STORAGE_BACKEND=local` 即切回。

## 7. 上传处理建议

- 服务端 MIME 魔数校验（已有）+ 扩展名白名单（已有）；
- 使用 Pillow 重新编码为 JPEG（去 EXIF/GPS），限制像素数（防解压炸弹）；
- 可选接入内容安全（涉政/涉黄/病毒）扫描，失败则拒绝并记录；
- 单文件 10 MiB 上限保留，单次批量最多 9 张。

## 8. 成本与容量估算

- 单张病历照片约 1–3 MB；首期若 1 万单、每单 5 张，约 50–150 GB；
- 私有桶存储成本远低于数据库，建议开启版本控制防止误删。
