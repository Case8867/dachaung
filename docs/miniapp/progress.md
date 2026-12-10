# 当前进度

更新：2026-12-10

## M7.2.3：微信原生地图与坐标治理（代码完成，真机未验证）

- 迁移 0012：院区坐标系/来源/核验字段 + 订单医院坐标快照；旧坐标统一 UNKNOWN，不转换、不删除。
- 新增 `/hospitals/map`（bbox + zoom + limit + 直线距离）与 `/hospitals/{id}/location`，只返回已核验 GCJ-02。
- 小程序新增 `pages/hospital-map`，仅在有效坐标时显示 Marker；directory/form 增加地图入口，detail 无有效坐标时完全隐藏地图区域。
- 坐标审查：0 条已核验 GCJ-02，5 条 NULL 标记 UNKNOWN，地图为空状态。
- 自动化：后端 176 通过（14 skip），MySQL 13 项通过，Node 98，check-project 57，check-wxml 25。
- 未验证：微信开发者工具与真机（定位授权、Marker 位置、wx.openLocation、弱网）。

## M7.2.2：生产基础设施 + 医院/地图/AI 前置（已完成）

- 文件存储：`app/core/storage.py` 统一适配器（local / S3 兼容，私有 ACL），病历、批次照片、取药凭证全部走适配器。
- 下载安全：短时效令牌（默认 300s），签发时校验、下载时**二次校验**用户/归属/家庭授权/单据参与人；撤销授权后已发令牌立即失效。
- 监控：`/metrics`（请求计数、时延直方图、业务异常 gauge、任务心跳年龄、备份时间）与 `/health/ready`（DB + 待迁移）。
- 任务：`job_heartbeats` 心跳、异常巡检（退款挂起/完成未结算/支付卡住/争议超时）、每日备份任务（失败写 `backup_runs` + 指标 + 日志）。
- 迁移：`0010/0011`（下载令牌/心跳/备份/存储迁移表），SQLite 与 MySQL 8.4 均验证；存量文件迁移脚本支持校验、重试、结果记录，不删除源文件。
- 医院/地图：仅审查与设计（[报告](../m7/hospital-map-review.md)），`AmapProvider` 骨架与测试，Key 仅后端、POI 只作候选。
- AI：`LLMProvider` + 5 个工具骨架（[架构](../m7/ai-assistant-architecture.md)），健康数据走授权、预约只生成草稿。
- 未验证：真实 S3 桶、真实高德调用、真实大模型、Prometheus/告警部署。

## M7.2.1：MySQL 8.4 真实验证与基础设施审查（已完成）

- 分支 `m7.2.1-mysql-verify`（基于 M7.2 的 `226b272`）。
- **真实 MySQL 8.4.3 实例**（官方 zip、端口 3307）跑通 13 项验证：
  空库迁移、存量 SQLite → MySQL（13 张核心表行数/金额一致）、9 个迁移、
  重复执行、外键（52）、唯一索引（26）、整数分、utf8mb4、并发迁移互斥、
  迁移中断恢复、mysqldump 备份、恢复到另一库、恢复后完整性。
- 修复真实并发缺陷：**并发退款可超额**（InnoDB REPEATABLE READ 快照导致余额校验失效）；
  另补支付回调/关单/自动完成/结算的并发保护。
- 新增 7 项 MySQL 并发用例 + 6 项 MySQL 结构/迁移用例，全部通过。
- 新增 `.github/workflows/mysql-verify.yml`（MySQL 8.4 服务 + 迁移/完整性/并发/备份恢复）。
- 产出：MySQL 8.4 验证报告、并发一致性报告、备份恢复（MySQL）、生产基础设施差距、
  监控告警设计、对象存储建议、Playwright 方案。

## M7.2：MySQL 兼容性修复与迁移验证（已完成）

- 分支 `m7.2-db-compat`，基线提交 `56ec5e4`（tag `m7.1-baseline`）。
- 修复 `v0004` 的 `CAST(... AS INTEGER)`（改为 Python 整数回填，SQLite/MySQL 一致）。
- `v0001` 改为**无损兼容**：补列、回填状态、旧科室 JSON 落表，不再删表；补 `v0002` 的 `has_table` 守卫。
- 新增 `v0009`：退款确认字段 + 结算出款字段（`payout_status/payout_ref/...`）。
- 迁移机制：`migration_failures` 失败留痕、`scripts/db_migrate.py status|upgrade --backup`、生产启动不自动迁移、MySQL `pool_pre_ping`。
- 退款状态机：REQUESTED → 渠道确认 → REFUNDED；失败 REFUND_FAILED；超额/并发余额校验。
- 结算：未登记出款不能 SETTLED，争议订单不能出款/结算，已出款不能取消；管理端增加"登记出款"。
- 任务：失败 `-1` 必打日志、MySQL `GET_LOCK` 多实例互斥、异常退避重试、`--once`。
- 备份：`db_backup.py`/`db_restore.py`，迁移前自动备份；SQLite 演练通过。
- 新增 `tools/check-data-integrity.py`（17 条关联/金额规则）与 MySQL 门禁测试（`MYSQL_TEST_URL` 下运行）。
- 结论：SQLite 空库、存量升级、重复执行、备份恢复已实测；**MySQL 8.4 未实测**（本机缺运行库、Docker 不可用、外网下载被 TLS 拦截），原因与 CI 方案见 [MySQL 迁移验证报告](../m7/mysql-migration-verification.md)。

## M7.1：上线前审查（已完成，未改支付代码）

- 产出 5 份文档（风险报告、资金模式说明、MySQL 风险、差距表、分阶段计划），入口：[docs/m7/README.md](../m7/README.md)。
- 新增两个可复现工具：`tools/mysql-compat-check.py`（报 1 个 MySQL 硬错误）、`tools/check-repo-hygiene.py`（414 个跟踪文件通过）。
- 明确阻塞：微信支付适配器全 503；结算只有内部账本、无出款；MySQL 未实测（本机缺 VC++ 2013 运行库）。
- 修复一处时区相关的测试假设（`test_medication_api` 在北京时间凌晨偶发失败），业务代码未改。
- 门禁：后端 116、小程序 92、管理端 19、`vue-tsc`、`vite build`、check-project、check-wxml 全绿。

## 已完成（7 个业务阶段 + 管理后台）

### 管理后台 admin-web（本次）

- 独立工程 `admin-web/`：Vue 3 + Vite + TypeScript + Element Plus，8 个菜单（工作台、订单、陪诊师、医院目录、套餐价格、售后、财务、系统）。
- 后端补齐：工作台统计、管理员订单详情（时间轴/人员变更/支付/退款/投诉）、订单搜索分页、售后队列、人工更换陪诊师（用户确认后生效）、陪诊师审核与资质/培训/违规、医院目录 CRUD、价格版本与抽成、支付/退款流水、员工岗位管理、只读系统配置。
- 迁移 `0008` 用幂等 `create_all` 补齐 M1–M6 新增表，解决生产关闭自动建表时缺表的问题。
- 审计：投诉处理、退款、结算、目录、陪诊师、价格、岗位变更全部落 `audit_logs`。
- 验证：后端 116 项、管理端 19 项、`vue-tsc` 与 `vite build` 通过；小程序 92 项与两项静态检查保持通过。

### M6 后台最小集（上一轮）

- `users.staff_role`（admin/operator/support/finance/auditor）+ `require_staff` 依赖；`scripts/grant_staff.py` 设置岗位。
- `audit_logs` + `write_audit`：投诉处理、人工退款、结算状态变更都留痕。
- `/admin/v1`：订单查询（**不返回健康资料正文**）、投诉列表与处理、人工退款（不得超过已收金额、只走原渠道）、结算列表与状态、审计日志查询。
- 本仓库不建后台 Web，管理端另立工程；客服工作台所需的数据与接口已具备。

### M5 用药与家庭协同（本次）

- `medication_plans` / `medication_items` / `medication_tasks`：计划按 `version` 乐观锁，只有患者本人或 `FAMILY_MEDICATION_MANAGE` 家属可维护。
- 每日任务由已确认计划的 `times` 生成（幂等）；提醒三档：到点 → +30 分钟再提醒 → +60 分钟通知已订阅日报的家属；**未确认保持 `PENDING_CONFIRM`，不推断漏服**；只有患者本人能确认服药。
- `daily_reports`：每天 20:00 生成并保存，用药安排/资料/风险变化才置为重要动态并通知家属；无动态也生成（"今日暂无新增记录"）。
- `risk_rules` / `risk_events`：规则表留空待专业审核，事件提供列表与"我已知晓"；不自动生成未经审核的风险等级。
- 小程序：用药护理页（今日任务、确认服药、新增单药计划）、健康日报页（风险提醒 + 日报）、"我的"新增两个入口。

### M4 健康档案（本次）

- `upload_batches` / `record_images` / `record_extractions`：一次多图为一批；照片先落库、`record_id` 为空；确认时按报告分组归档（同报告多页合并、不同报告拆分）。
- `medical_records` 新增 `verification_status`、`visit_date_provided`、`source_type`、`record_type`、`upload_batch_id`、`version` 等；**就诊日期必须用户明确填写**，未填时确认归档返回 422。
- 待确认夹：`GET /patients/{id}/records/pending`、`PUT /records/{id}/metadata`、`POST .../merge-images|split-images|confirm`；原始照片不覆盖，确认结果按版本保存。
- 陪诊师订单上传需订单级授权且订单未结束；行为与患者上传一致，进入待确认夹。
- 小程序：病历页改为多图上传（最多 9 张）；新增待确认资料页（改名/改类型/改日期、拆分、合并、确认归档）。

### M3 履约与售后

- 到院 GPS 打卡与人工补录（来源区分）、取药凭证（订单授权 + 签名 URL）、套餐升级差价（独立支付 + 版本快照）、迟到 10/15/30 三档与重新匹配、15 分钟转客服、按阶段取消退款、投诉与争议暂停结算。

### M2 套餐与交易闭环

- 套餐/价格版本/抽成规则；订单九态 + 金额分快照；mock 支付通道与回调幂等、2 小时未支付关闭；家属代付 30 分钟；指定邀请；完成确认与结算；定时任务进程。

### M1 就诊人与家庭授权

- `patient_profiles` + `family_authorizations`（8 个权限码、有效期、撤回）；下单走 `FAMILY_ORDER_CREATE`；绑定确认自动授予"代为预约"。

### M0 地基

- 迁移运行器 + 7 个迁移；状态/金额/时间常量；目录入库；删除旧家庭关系；修复审核失效、改期时区、上传日期冒充。

## 验证

```
backend pytest        107 passed
小程序 Node 测试      92 passed（14 suite）
tools/check-project   54 个 JS/JSON PASS
tools/check-wxml      24 个 WXML PASS
```

## 未验证边界与上线门禁

- **微信支付只有骨架**（`WechatPayChannel` 抛 503）；真实收款前必须实现 JSAPI 下单/验签/退款并核验资金流。
- 未在 MySQL 上跑迁移与并发（本机无 MySQL 测试库）；`0001_reset_legacy_catalog` 会临时关闭外键检查。
- 未用微信开发者工具编译，未做真机联调；mock 支付仅在接口层验证。
- OCR/大模型/订阅消息未接入：识别结果如实返回"待人工确认"，日报与提醒只写站内消息，不保证微信订阅消息送达。
- 风险规则与知识库需专业审核后录入，首期不自动产出风险等级。
- 管理端 Web、客服工作台界面不在本仓库。
