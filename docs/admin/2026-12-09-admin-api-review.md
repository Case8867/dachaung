# 管理员 Web 开发前人审：现有接口清单与缺口

日期：2026-12-09
范围：`backend/app/routers/*`、`backend/app/services/*`、`backend/app/models/*` 现状核对
结论口径：本文只记录代码事实（字段名、权限依赖、审计动作），不包含推测。

---

## 1. 现有 `/api/v1/admin/*` 接口（共 7 个）

| # | 方法与路径 | 允许的 staff_role | 请求 | 返回 | 审计 |
|---|---|---|---|---|---|
| 1 | `GET /admin/orders?status=&limit=` | admin, operator, support, finance | 查询参数 `status`、`limit`(1–200) | 订单摘要数组：`id, patientName, hospital, department, visitAt, status, paymentStatus, amountCents, upgradeAmountCents, settlementStatus, guideName, lateStage, cancelStage, refundCents`（**不含 patientId、serviceItems、events**） | 无（只读） |
| 2 | `GET /admin/complaints?status=&limit=` | admin, operator, support | 同左 | `id, orderId, applicantId, complaintType, description, status, result, createdAt` | 无 |
| 3 | `POST /admin/complaints/{id}/resolve` | admin, operator, support | `{status: resolved\|rejected, result}`（result ≥5 字） | `id, status, result, handledAt` | `complaint.resolve`（purpose=处理结论） |
| 4 | `POST /admin/orders/{id}/refunds` | admin, finance, support | `{amountCents, reason}`（reason ≥5 字） | `orderId, refundId, amountCents, paymentStatus, settlementStatus` | `order.refund`（detail=金额） |
| 5 | `GET /admin/settlements?status=&limit=` | admin, finance | 查询参数 | `id, orderId, providerId, grossCents, commissionCents, netCents, status, initiatedAt` | 无 |
| 6 | `POST /admin/settlements/{id}/status` | admin, finance | `{status: INITIATED\|SETTLED\|CANCELLED}` | `id, orderId, status, netCents` | `settlement.status` |
| 7 | `GET /admin/audit-logs?limit=` | admin, auditor | 查询参数 | `id, actorId, actorRole, action, resourceType, resourceId, purpose, result, createdAt` | 无 |

公共约定（代码事实）：

- 统一响应信封 `{"code":0,"message":"ok","data":...}`；失败 `code` = HTTP 状态码。
- 员工身份是 `users.staff_role`（`admin/operator/support/finance/auditor`），与 `role`（`user/guide`）分离；`require_staff(*roles)` 在服务端校验，前端菜单隐藏不构成权限。
- 金额一律整数分（`*Cents`）；退款上限 = 「已收 − 已退」，且只走 `payments.refund_order`（原渠道）。
- 后台订单列表刻意不返回健康资料字段；`medical_records` / AI 会话目前没有任何后台读取接口。

## 2. 可复用的非后台接口

| 能力 | 现有接口 | 复用结论 |
|---|---|---|
| 员工登录 | `POST /auth/login`（手机号+密码）、`POST /auth/sms-code` | 直接复用；但 `GET /me` 目前**不返回 `staffRole`**，需补字段供前端路由守卫 |
| 医院/院区/科室/渠道读 | `GET /directory/hospitals?city=`、`/directory/search`、`/hospitals/{id}/branches`、`/branches/{id}/departments`、`/branches/{id}/booking-channels` | 读可复用；**写一律缺失** |
| 套餐读 | `GET /packages`、`GET /packages/{id}/quote` | 读可复用；价格版本列表与写缺失 |
| 陪诊师读 | `GET /directory/guides?city=&hospitalId=`（仅 approved + available，且抹掉 userId） | 不足以做审核台（看不到 pending/paused、资质、违规） |
| 订单详情 | `GET /orders/{id}` | **不可复用**：`order_access` 仅允许下单人与接单陪诊师，员工访问会 403 |
| 投诉（用户侧） | `POST/GET /orders/{id}/complaints` | 员工侧已有列表与处理 |
| 重新匹配（用户侧） | `POST /orders/{id}/rematch` | 无客服侧"人工更换陪诊师"接口 |
| 退款执行 | `services/payments.refund_order` | 后台退款已封装复用 |
| 结算生成 | `services/settlement.settle_on_completion` | 完成/自动完成时触发，后台只改状态 |
| 审计写入 | `core/audit.write_audit` | 新接口必须沿用 |

## 3. 五种 staff_role 的实际权限（现状）

| 功能 | admin | operator | support | finance | auditor |
|---|---|---|---|---|---|
| 订单列表 | ✅ | ✅ | ✅ | ✅ | ❌ |
| 投诉列表/处理 | ✅ | ✅ | ✅ | ❌ | ❌ |
| 人工退款 | ✅ | ❌ | ✅ | ✅ | ❌ |
| 结算列表/改状态 | ✅ | ❌ | ❌ | ✅ | ❌ |
| 审计日志 | ✅ | ❌ | ❌ | ❌ | ✅ |
| 员工账号管理 | 无接口（只有 `scripts/grant_staff.py`） | — | — | — | — |
| 医院目录写 | 无接口 | — | — | — | — |
| 套餐价格写 | 无接口（只有 `scripts/seed_pricing.py`） | — | — | — | — |
| 陪诊师审核 | 无接口（只有 `scripts/approve_guide.py`） | — | — | — | — |

审计动作现状：只有 `complaint.resolve`、`order.refund`、`settlement.status` 三类。

## 4. 缺口清单（按 8 个菜单）

### 4.1 工作台

- ❌ `GET /admin/dashboard`：今日订单、待接单、服务中、待处理投诉、待审核陪诊师，以及待支付/售后/待结算计数。

### 4.2 订单管理

- ❌ `GET /admin/orders/{id}`：管理员订单详情（时间轴 `order_events`、`provider_assignments`、`payment_orders`、`refunds`、`order_versions`、投诉摘要）。**不返回健康资料**。
- ❌ `GET /admin/orders` 缺分页与关键字（订单号/患者名/医院）、日期范围筛选。
- ❌ 人工更换陪诊师：`POST /admin/orders/{id}/replacement-requests`、`GET .../replacement-requests`、用户确认 `POST /orders/{id}/provider-replacement/confirm`（患者端缺口，需新增）。
- ✅ 已有：订单状态筛选、支付状态、金额、结算状态字段。

### 4.3 陪诊师管理

- ❌ `GET /admin/providers`（全部状态：pending/approved/rejected + service_status）
- ❌ `GET /admin/providers/{id}`（资料、资质、培训、服务医院、违规、最近订单）
- ❌ `POST /admin/providers/{id}/review`（审核通过与驳回，写 `user.review_status` + `guide.review_status` + 审计）
- ❌ `PATCH /admin/providers/{id}`（服务区域、接单状态、展示名）
- ❌ 资质：`provider_credentials` 表与 CRUD；培训：`provider_training_records` 表与 CRUD
- ❌ 违规：`provider_violations` 表与录入/查询

### 4.4 医院目录

- ❌ 城市：`POST/PUT/DELETE /admin/cities`
- ❌ 医院：`POST/PUT/DELETE /admin/hospitals`（含状态、核验时间、核验人）
- ❌ 院区：`POST/PUT/DELETE /admin/branches`（地址、经纬度、服务状态）
- ❌ 科室：`POST/DELETE /admin/branches/{id}/departments`
- ❌ 挂号渠道：`POST/PUT/DELETE /admin/branches/{id}/booking-channels`
- ✅ 已有：公开目录读接口，运行时已读数据库；`hospitals.status`、`last_verified_at`、`source` 字段已存在。

### 4.5 套餐与价格

- ❌ `GET /admin/packages`（含全部历史版本与抽成规则）
- ❌ `POST /admin/packages/{id}/versions`：只能新增版本（旧版本自动 `effective_to`，**不改历史订单快照**）
- ❌ `POST /admin/commission-rules`：新增抽成比例版本
- ✅ 已有：`GET /packages`（只给当前生效价）、`service_package_versions`、`commission_rules`、`services/pricing.set_price/set_commission` 可复用，但未暴露接口。

### 4.6 售后管理

- ✅ 投诉列表/处理
- ❌ `GET /admin/after-sales/late-orders`（迟到订单，含 `late_stage`）
- ❌ `GET /admin/after-sales/rematches`（重新匹配中/转客服）
- ❌ 客服协调记录（首次不做独立表，只展示订单事件与人工更换记录）
- ❌ 退款申请：首期以 `refunds` 列表 + 后台人工退款代替"退款申请工单"

### 4.7 财务管理

- ❌ `GET /admin/payments`（支付流水，筛选订单/状态/时间）
- ❌ `GET /admin/refunds`（退款流水）
- ✅ 已有：`GET /admin/settlements`、结算状态变更、人工退款

### 4.8 系统管理

- ❌ `GET /admin/staff`、`POST /admin/staff/{id}/role`（仅 admin；禁止自我降级；写审计）
- ✅ 已有：`GET /admin/audit-logs`
- ❌ `GET /admin/system-info`：只读展示支付通道、支付/代付/完成时限、邀请有效期、任务周期等**已配置项**（不含密钥）

## 5. 前端工程缺口

- 不存在任何 Web 管理端工程（无 `admin-web/`）。
- `GET /me` 缺 `staffRole`，无法做前端路由守卫。

## 6. 实施边界（与任务书一致）

- 不改订单九态、不改既有字段含义、不改患者端业务流程。
- 后台默认不返回病历正文、AI 对话、健康档案；仅健康档案"数量/待确认数"可作为统计口径（如需要，单独评审）。
- 人工退款只走原渠道 + 余额校验；争议订单（`AFTERSALE` + `PAUSED_DISPUTE`）不自动结算。
- 人工更换陪诊师保留订单号，必须用户确认后才生效。
- 医院目录的公开展示仍走既有 `status=active` 过滤；后台可维护核验人/核验时间。

---

## 7. 开发完成后的对照（缺口 → 已实现）

| 缺口 | 已实现接口 | 权限 |
|---|---|---|
| 工作台 | `GET /admin/dashboard` | admin/operator/support/finance |
| 订单搜索分页 | `GET /admin/orders?keyword&city&dateFrom&dateTo&limit&offset` | 同上 |
| 订单详情 | `GET /admin/orders/{id}`（时间轴/人员/支付/退款/投诉/更换申请） | 同上 |
| 售后队列 | `GET /admin/after-sales/late-orders`、`/rematches` | admin/operator/support |
| 人工更换 | `POST/GET /admin/orders/{id}/replacement-requests`；患者 `POST /orders/{id}/provider-replacement/confirm` 与 `GET …/provider-replacement` | admin/operator/support；确认仅下单人 |
| 陪诊师 | `GET /admin/providers`、`GET /admin/providers/{id}`、`POST …/review`、`PATCH …`、`POST …/credentials`、`POST /admin/credentials/{id}/review`、`POST …/trainings`、`POST/GET …/violations` | 读：三类岗位；写：admin/operator |
| 医院目录 | `GET/POST /admin/cities`、`PUT /admin/cities/{id}`、`GET/POST /admin/hospitals`、`PUT /admin/hospitals/{id}`、`GET /admin/hospitals/{id}`、`POST …/branches`、`PUT /admin/branches/{id}`、`POST …/departments`、`DELETE /admin/departments/{id}`、`POST …/booking-channels`、`DELETE /admin/booking-channels/{id}` | admin/operator |
| 套餐价格 | `GET /admin/packages`、`POST /admin/packages/{id}/versions`、`GET/POST /admin/commission-rules` | 读：admin/operator/finance；改价：admin/operator；抽成：admin/finance |
| 财务 | `GET /admin/payments`、`GET /admin/refunds`、`GET /admin/settlements`、`POST …/status`、`POST /admin/orders/{id}/refunds` | admin/finance（退款另含 support） |
| 系统 | `GET /admin/staff`、`POST /admin/staff/{id}/role`、`GET /admin/audit-logs`、`GET /admin/system-info` | 岗位：admin；审计：admin/auditor；配置：admin/finance/auditor |

配套变更：

- `GET /me` 增加 `staffRole`，供管理端路由守卫；非员工返回空字符串。
- 新增 4 张表（`provider_credentials`、`provider_training_records`、`provider_violations`、`provider_replacement_requests`）。
- 迁移 `0008_admin_console_tables` 幂等补齐所有模型表，避免生产关闭自动建表时缺表。
- 新增 17 项管理端后端用例（`tests/test_admin_console_api.py`），后端合计 116 项。
