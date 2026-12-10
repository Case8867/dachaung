# M7 分阶段实施计划

日期：2026-12-09
前提：M0–M6 与管理员 Web 作为稳定基线；本阶段不改订单九态、不改既有字段含义。

---

## 阶段依赖图

```
M7.1 审查（已完成）
   │
   ├──► 业务决策：经营主体 / 陪诊师签约形式 / 商户号权限
   │        │
   │        └──► M7.2 真实支付（阻塞中，未决策不动手）
   │
   ├──► M7.3 MySQL 验证（不依赖业务决策，可立即开始）
   │
   ├──► M7.4 E2E 与安全测试（不依赖真实支付，可用 mock 先跑）
   │
   └──► M7.5 监控与部署（依赖 M7.3 的 MySQL 与 M7.2 的支付）
```

---

## M7.1 上线前审查（本次完成）

**产出**：

- [上线风险报告](2026-12-09-launch-risk-report.md)
- [微信支付资金模式选择说明](wechat-pay-fund-flow-decision.md)
- [MySQL 迁移风险报告](mysql-migration-risk.md)
- [生产条件差距表](production-gap-matrix.md)
- 本计划

**新增可复现工具**：

- `tools/mysql-compat-check.py`：MySQL 方言 DDL 编译 + 迁移语法扫描（当前报 1 硬错误）；
- `tools/check-repo-hygiene.py`：跟踪产物/密钥扫描（当前 414 文件通过）。

**退出标准**：业务方拿到 6 个待确认问题（资金模式文档 §6）并给出答复。

---

## M7.2 微信支付真实接入（阻塞，等待决策）

**前置**：资金模式（A/B/C/D）确定；商户号、APIv3 密钥、证书、AppID 绑定就绪。

**与模式无关的先行工作**（可先做，避免返工）：

1. 数据模型：`payment_orders` 补 `transaction_id`、`payer_openid`、`appid`、`mchid`；`refunds` 补 `channel_refund_id`、`notify_at`；新增 `payment_reconciliations`、`payout_orders`（按模式启用）。
2. 回调框架：验签头 → 证书验签 → AES-GCM 解密 → 商户号/appid/金额/状态四重校验 → 幂等落库。
3. 退款状态机：`REFUND_PENDING → REFUND_SUCCESS/REFUND_FAILED/REFUND_CLOSED`，以退款通知/查询为准，**禁止申请即成功**。
4. 查单/关单/对账的渠道接口抽象（Mock 与 WeChat 同签名）。

**模式相关**：

- A/D：出款单、收款人信息、打款凭证、失败重试；
- B/C：子商户进件字段、分账请求/回退、按子商户对账。

**验收**：

- 沙箱/生产小额真实支付 → 回调 → 订单状态正确；
- 重复回调、金额篡改、伪签名全部被拒；
- 2 小时未支付关单（本地 + 渠道）；
- 退款申请 → 通知 → 本地状态一致；
- 账单下载与本地流水差异为 0（或差异有登记）；
- mock 通道在 `app_env=production` 下无法启用（已有校验，需回归）。

**门禁**：后端 pytest 新增支付用例；八个既有门禁全绿。

---

## M7.3 MySQL 生产库验证（可立即开始）

1. 修复 `v0004` 的 `CAST AS INTEGER`（阶段三允许改迁移）；
2. 修复 `v0001` 的 DROP 顺序/子表处理；
3. `init_db` 生产模式只跑迁移；`engine` 加 `pool_pre_ping` 与 `charset=utf8mb4`；
4. 起 MySQL 8.0（Docker 或托管实例），执行：
   - 空库全量初始化；
   - 重复执行幂等；
   - 旧 SQLite 数据导入后升级；
   - 外键/唯一索引/事务验证；
   - 目录重建不误删；
   - `mysqldump` 备份 + 恢复演练；
   - 并发支付回调/退款/任务一致性。
5. 把 pytest 参数化为 SQLite + MySQL 双跑（至少管理端/支付/订单核心用例）。

**验收**：`docs/m7/mysql-verification-report.md` 记录每条命令与结果；两套数据库测试全绿。

---

## M7.4 端到端与安全测试（可与 M7.3 并行）

**管理端 Playwright**（新增 `admin-web/e2e/`）：

- 五类岗位登录与菜单可见性；
- 越权直达 URL → 403/无权页；
- 订单查询/详情/退款；
- 陪诊师审核（通过/驳回/缺参数）；
- 医院目录 CRUD；
- 套餐价格版本（历史版本不变）；
- 投诉处理；
- 结算状态；
- 人工更换 → 患者确认 → 订单号不变；
- 审计日志出现对应动作。

**小程序**（微信开发者工具 + 真机清单）：

- 建档、家属授权、代付、下单、抢单/邀请、升级、打卡/补录、资料上传、用药提醒、完成、投诉退款；
- 敏感资料专项：越权读取、签名过期、撤回授权后访问、日志留痕。

**退出标准**：E2E 全绿；真机清单逐项签字；安全用例（越权/签名/重放）通过。

---

## M7.5 监控与部署

1. MySQL 托管/主从 + 自动备份 + 定期恢复演练；
2. 私有对象存储（病历/凭证），短期签名 URL；
3. HTTPS、域名、证书自动续期；
4. 日志集中（结构化 + 脱敏），错误率/支付失败/任务失败/磁盘/连接数告警；
5. jobs 加分布式锁（MySQL `GET_LOCK` 或 Redis）、失败重试与告警、执行记录；
6. 开发/测试/生产配置分离，密钥进密钥管理；
7. 镜像构建 + 发布/回滚流程 + 数据库变更审批。

**退出标准**：演练一次"发布 → 回滚 → 恢复备份"，记录耗时与数据一致性。

---

## 门禁（每个子阶段结束都跑）

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
cd ..; node --test --test-isolation=none tests/*.test.js
python tools/check-project.py
./tools/check-wxml.ps1
python backend/.venv/Scripts/python.exe tools/mysql-compat-check.py
python tools/check-repo-hygiene.py

cd admin-web
npm test
npx vue-tsc --noEmit
npm run build
```

任何一项变红，先修回归，不进入下一阶段。

---

## 明确不在本阶段范围

- 医生端、医院医疗支付、AI 风险预测、新的患者端功能；
- 大规模重构既有服务；
- 用默认值替代【待配置】的商业参数（价格、抽成、补偿比例）。
