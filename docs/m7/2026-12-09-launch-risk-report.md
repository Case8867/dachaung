# M7 上线风险报告（阶段一审查）

日期：2026-12-09
审查方式：逐文件阅读代码 + 运行可复现的静态检查工具；**未运行真实微信支付、未运行 MySQL**（原因见文末"未验证项"）。
标注约定：**已验证** = 有代码/命令输出为证；**未验证** = 本机无法执行；**待业务确认** = 不是技术能单方面决定的。

---

## 0. 结论摘要

| 级别 | 项数 | 代表问题 |
|---|---|---|
| P0 阻塞上线 | 2 | 微信支付适配器全是 503；生产配置校验强制微信支付，导致生产根本起不来 |
| P1 会造成资金/数据错误 | 5 | 结算只有内部账本、无出款；退款即时置为已退；MySQL 迁移 `CAST AS INTEGER` 必失败；迁移顺序可能破坏外键；任务进程无锁且失败不告警 |
| P2 合规与可运维缺口 | 6 | 无备份/恢复脚本、无对账、无支付查单、健康资料读取无访问审计、CORS 默认 `*`、无 CI |
| P3 代码质量/一致性 | 4 | 退款并发无锁、`PAUSED_DISPUTE` 分支为死代码、管理端未做 E2E、仓库未打基线标签 |

**当前不能真实收款，也不能安全跑生产。** 这不是"补一个 SDK"的问题：资金流、出款主体、对账与迁移兼容性都还没有闭环。

---

## 1. 支付链路（已验证）

### 1.1 接口清单

| 接口 | 位置 | 作用 | 现状 |
|---|---|---|---|
| `POST /orders/{id}/payments` | `routers/payments.py:26` | 创建支付单/预支付 | 调 `create_prepay`，mock 返回 `mockCallback` |
| `GET /orders/{id}/payment-status` | `routers/payments.py:35` | 查本地支付状态 | 只读本地表，**不查微信** |
| `GET /orders/{id}/payments` | `routers/payments.py:44` | 订单支付记录 | 本地记录 |
| `POST /orders/{id}/family-payment-requests` | `routers/payments.py:53` | 家属代付请求 | 30 分钟有效 |
| `GET /orders/{id}/family-payment-request` | `routers/payments.py:62` | 查待付请求 | — |
| `POST /family-payment-requests/{id}/pay` | `routers/payments.py:71` | 家属付款 | 复用支付单 |
| `POST /payments/callback/{channel}` | `routers/payments.py:81` | 支付回调 | 只收 JSON body，无签名头、无解密 |
| `POST /admin/orders/{id}/refunds` | `routers/admin.py:155` | 人工退款 | 校验余额后调 `refund_order` |

**缺失的支付能力**（代码中不存在，不是"没找到"）：微信查单、关单、退款查询、退款通知、交易账单下载/对账、出款/转账。

### 1.2 适配器

`services/payment_channel.py`：

- `MockChannel.create_prepay` 直接返回 `mockCallback`（第 20–34 行），`verify_callback` 只看 `verified` 字段（第 36 行）。
- `WechatPayChannel` 三个方法全部 `raise ApiError(503, ...)`（第 48–57 行），且构造函数只检查 `mch_id`/`api_v3_key` 是否存在（第 44–46 行），**没有任何签名、证书加载或 HTTP 调用**。

结论：**真实支付一行都没有实现**。

### 1.3 回调校验

`services/payments.py:304 handle_callback` 已做：

- 通道名必须等于当前配置（309 行）；
- `verify_callback`（311 行）；
- 按 `merchant_trade_no` 找支付单（317 行）；
- 金额必须等于支付单金额（321 行）；
- `payment_callbacks(channel, trade_no)` 唯一约束做幂等（323–331 行）；
- 订单已取消/已完成时记为 late 并转退款（352–359 行）。

**未做**（真实微信必需）：

- 未校验 `mchid`、`appid`、`trade_state`、`payer.openid`；
- 未处理 `Wechatpay-Signature` / `Timestamp` / `Nonce` / `Serial` 头；
- 未做 APIv3 证书验签与 `resource` AES-256-GCM 解密；
- 没有把 `transaction_id` 持久化（见 1.4），后续查单/退款/对账无法关联。

### 1.4 数据模型缺口（已验证）

`models/payment.py`：

- `PaymentOrder` 只有 `merchant_trade_no`、`prepay_json`，**没有 `transaction_id`、`payer_openid`、`appid`、`mchid` 列**；
- `Refund` 有 `channel_refund_no`、`status`，**没有 `refund_id`（微信退款单号）字段、没有退款回调表**；
- `PaymentCallback` 只存 `trade_no`、`status`，没有原始报文（只有 `body_hash`），对账/取证不足。

### 1.5 退款

`services/payments.py:271 refund_order`：

- 找到 `PAID`/`PARTIALLY_REFUNDED` 的支付单；
- 只校验 `amount > payment.amount_cents`（第 279 行），**没有扣减已退金额**；
- 调 `channel.refund` 后**立即**把 `Refund.status` 写成 `REFUNDED`（第 289 行），mock 返回 `ok` 就当真；
- 取消订单路径（`services/aftersale.py:79`）直接假定退款成功并把订单置为 `CANCELLED/REFUNDED`。

对比：迟到支付退款走 `_refund_late_payment`（`payments.py:238`），状态写的是 `REFUND_PENDING`。**两条路径口径不一致**。

风险：真实微信退款是异步的（申请成功 ≠ 到账），当前实现会在渠道失败时仍显示"已退款"。

---

## 2. 资金流与三类账（已验证）

### 2.1 三类账本

| 账本 | 表 | 现状 |
|---|---|---|
| 收款记录 | `payment_orders` / `payment_callbacks` | 有，但只到"本地认为已支付" |
| 内部结算账本 | `provider_settlements` | 有：`gross_cents`、`commission_cents`、`net_cents`、`status` |
| 实际出款 | 无表、无接口、无渠道 | **完全不存在** |

`services/settlement.py:16 settle_on_completion` 只写内部账本：

```python
gross = order.amount_cents + order.upgrade_amount_cents
commission = gross * rule.rate_bp // 10000
settlement = ProviderSettlement(..., net_cents=gross - commission, status="INITIATED")
```

`INITIATED`/`SETTLED` 由财务在管理端手工修改（`routers/admin.py:169`），改状态**不会触发任何转账**。

### 2.2 真实资金流

```
患者微信支付 → 平台商户号（当前 mock 通道 = 无真实入账）
                    │
                    ├─ 平台抽成 = gross × rate_bp / 10000（内部账本数字）
                    └─ 陪诊师净额 net_cents（内部账本数字，没有任何出款动作）
```

**不能假设"抽成 12% 后剩余 88% 自动到陪诊师账上"。** 目前 88% 只是平台的一笔应付负债，必须由人对私/对公转账，或在微信侧用分账/商家转账能力实现（见资金模式说明）。

### 2.3 结算与退款/争议的相互作用

- 订单完成即生成 `ProviderSettlement(INITIATED)`（`settlement.py:35`）；
- 争议投诉把 `order.settlement_status` 置为 `PAUSED_DISPUTE`（`aftersale.py:160`），但**不会撤销已生成的 ProviderSettlement**；
- 财务仍可在管理端把该结算改成 `SETTLED`（`admin.py:578` 只校验枚举），**争议订单可能被结算**；
- `admin.py:551-553` 先写 `REFUNDED/PARTIALLY_REFUNDED`，再判断 `startswith("PAUSED")`，该分支永远不成立——**死代码**，说明"退款后解除暂停"的意图没有实现。

### 2.4 对账

无。没有账单下载、没有渠道流水导入、没有"本地支付 vs 微信账单"差异表。当前只能靠人工看管理端页面。

---

## 3. 商户号 / AppID / 经营主体（待业务确认）

已验证的代码事实：

- 小程序 AppID：`project.config.json` → `wxb8917d93f4f153e1`；
- 后端配置项：`WECHAT_APP_ID`、`WECHAT_PAY_MCH_ID`、`WECHAT_PAY_API_V3_KEY`、`WECHAT_PAY_CERT_SERIAL`、`WECHAT_PAY_PRIVATE_KEY_PATH`（`core/config.py:43-61`）；
- 数据库里**没有任何商户号、子商户号、分账接收方、陪诊师收款账户字段**；
- `users` 只有 `openid`（第 14 行），没有 `unionid`，也没有实名信息。

**未知项（必须业务/财务确认，代码无法推断）**：

1. 经营主体是谁（公司/个体户），与 AppID 的认证主体是否一致；
2. 商户号是否已开通 JSAPI 支付、退款、分账、商家转账；
3. 陪诊师是个人、个体户还是公司；能否作为分账接收方或子商户；
4. 平台是否需要给陪诊师开票、代扣个税；
5. 退款资金来源（平台自有资金垫付还是原路退回等待）。

---

## 4. 迁移与数据库（已验证 + 未验证）

详见 [MySQL 迁移风险报告](mysql-migration-risk.md)。核心结论：

- `v0004_order_trade.py:72` 使用 `CAST(... AS INTEGER)`，**MySQL 不支持该语法**（工具已报错）；
- `init_db` 顺序是 `create_all → 迁移 → create_all`，在"老库升级"场景会先建出引用 `hospitals` 的新表，再执行 `v0001` 的 `DROP TABLE hospitals`，**存在外键悬空风险**；
- 本机 MySQL 5.7 无法启动（缺 VC++ 2013 运行库 `msvcr120.dll`），Docker 守护进程未运行，**因此没有跑过真实 MySQL**。

---

## 5. 文件上传、授权、撤销与访问日志（已验证）

### 5.1 上传

- `services/records.py:30 _detect_image` 只按魔数识别 JPEG/PNG；
- 大小上限 10 MiB（`MAX_FILE_SIZE`）；
- 存本地私有目录 `data/records`（`config.record_storage_dir`），**未接对象存储**；
- 文件名随机（`new_id`），不暴露原文件名。

### 5.2 读取

- `GET /records/files/{storage_key}` 只校验"签名 + 过期时间"，不要求登录（`services/records.py:214`）；
- 签名 TTL 默认 300 秒（`config.record_signature_ttl`），签名使用 `RECORD_SIGNING_SECRET`；
- 签名 URL 一旦泄露，在有效期内任何人可下载——这是设计取舍，可接受，但**没有下载审计**。

### 5.3 授权与撤销

- 家庭授权 `family_authorizations` 有 `status`、有效期，可撤回；
- 病历分享是另一套 `record_grants`（`services/record_grants.py`），受 `expires_at`/`revoked_at` 控制；
- 撤销家庭授权**不会自动撤销已创建的 `record_grants`**（两套模型独立）；
- 健康资料读取/下载不写 `audit_logs`（审计只覆盖管理端写操作）。

---

## 6. 定时任务（已验证）

- `jobs/runner.py:22` 只在 `any(value > 0)` 时打日志；`tick()` 把异常记为 `-1`（`jobs/__init__.py`），**失败反而不会出现在日志里**；
- 无任务锁：多实例部署会重复执行；多数任务靠查询幂等，但通知类任务可能重复发消息；
- 无失败重试/退避、无死信、无任务执行记录表；
- 单进程 `time.sleep`，进程崩溃后没有自愈（依赖容器重启策略，仓库内没有）。

---

## 7. 仓库卫生（已验证）

运行 `tools/check-repo-hygiene.py`：

```
检查跟踪文件：414 个
结论：未发现被跟踪的运行产物或明显密钥。
```

- 没有跟踪 `app.db`、`__pycache__`、`data/records`、`.env`、`node_modules`、`dist`；
- `.env.example` 只有 `change-me-*` 占位符；
- 工作区有 58 处未提交变更（M0–M6 与 M7 阶段的改动尚未形成可回滚的提交/标签）。

**风险**：没有发布基线（tag/commit），生产回滚无参照。

---

## 8. 上线门禁差距（摘要）

| 项 | 现状 | 结论 |
|---|---|---|
| 真实支付 | 适配器全 503 | ❌ 阻塞 |
| 生产配置 | 强制 wechat，但 wechat 未实现 | ❌ 生产无法启动 |
| 出款 | 无 | ❌ 陪诊师拿不到钱 |
| 对账 | 无 | ❌ |
| 备份/恢复 | 无脚本、无演练 | ❌ |
| MySQL 迁移 | 静态错误 + 未实测 | ❌ |
| 回调验签/解密 | 无 | ❌ |
| 健康资料访问审计 | 无 | ⚠️ |
| 任务锁/告警 | 无 | ⚠️ |
| 管理端 E2E | 无 Playwright | ⚠️ |
| 仓库基线 | 未提交 | ⚠️ |

---

## 9. 未验证项（明确声明）

1. **未跑真实微信支付**：没有商户号、证书、APIv3 密钥、AppID 绑定关系。
2. **未跑 MySQL**：本机 MySQL 5.7 因缺 `msvcr120.dll` 无法启动；Docker 守护进程未运行。
3. **未做真机/开发者工具联调**：仓库内无自动化能力，需要人工按清单执行。
4. **未做并发压测**：SQLite 测试通过不代表 MySQL 下并发回调/退款安全。
5. **未做安全渗透**：只做了静态检查（越权用例、签名 TTL、密钥扫描）。

这些不是"做完了但没写文档"，而是本阶段确实没有环境/凭据去执行；对应计划见 [分阶段实施计划](phased-plan.md)。
