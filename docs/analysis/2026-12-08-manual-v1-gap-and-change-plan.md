# 安程医伴 首期开发手册 V1.0 × 现有代码
## 差距分析与逐文件改造方案（2026-12-08）

> 基准文档：`安程医伴_首期产品开发手册_v1.0.docx`（V1.0 / 2026-12-08，29 章 + 2 附录）
> 基准代码：本仓库 `miniprogram/`（原生小程序，20 页）+ `backend/`（FastAPI + SQLAlchemy，15 个 router）
> 本文用途：把手册要求映射到**具体文件、具体函数、具体字段**，并对"手册与现有代码不一致"的地方逐条给出取舍结论。

---

## 0. 阅读方式

- 第 2 章是代码事实盘点，第 3 章是"手册 vs 代码"差异总表，**第 4 章是决策清单（冲突时保留哪一边）**。
- 第 5–8 章是可以直接开工的改造清单（数据模型 / 后端文件 / 接口 / 小程序页面）。
- 第 12 章是排期与验收，附录 A–C 是状态码、权限码、待配置参数，实现时对照使用。

### 0.1 实施进度（随代码更新）

| 里程碑 | 状态 | 说明 |
|---|---|---|
| M0 地基 | ✅ 已完成（2026-12-08） | 见 §12.1；后端 87 项、小程序 88 项测试通过 |
| M1 就诊人与授权 | ✅ 已完成（2026-12-08） | `patient_profiles` + `family_authorizations` + `/patients` 接口族 + 绑定自动授权；见 §12.2 |
| M2 套餐与交易 | ✅ 已完成（2026-12-08） | 套餐/价格版本、九态、mock 支付通道、家属代付、指定邀请、完成与结算、定时任务；见 §12.3 |
| M3 履约与售后 | ✅ 已完成（2026-12-08） | 到院打卡、取药凭证、套餐升级、迟到三档、重新匹配、阶段退款、投诉；见 §12.4 |
| M4 健康档案 | ✅ 已完成（2026-12-08） | 批次多图、待确认夹、合并/拆分、确认归档、订单授权上传 |
| M5 用药与协同 | ✅ 已完成（2026-12-08） | 用药计划/任务、三档提醒、服药确认、20:00 日报、风险事件 |
| M6 后台最小集 | ✅ 已完成（2026-12-08） | `staff_role` + `/admin/v1`（订单/投诉/退款/结算/审计），后台 Web 不在本仓 |
| M3 履约与售后 | ⏳ 待开始 | |
| M4 健康档案 | ⏳ 待开始 | |
| M5 用药与日报 | ⏳ 待开始 | |
| M6 运营与后台 | ⏳ 待开始 | |

> M0 与本文最初的差异（已按实际环境调整）：Alembic 换成了自研的 `app/core/migrations.py`（无法安装新依赖）；目录入库后 `data/directory.json` 保留 v1 结构，由导入器自动补出"本部"院区，后续运营再补 `branches` 字段即可。

---

## 1. 结论摘要

### 1.1 一句话结论

现有代码已经具备**账号体系、家庭绑定、目录、预约、聊天、病历上传、提醒**这一层的骨架，但手册要求的**计价与支付、九态订单机、履约留痕、健康档案批次与确认、用药任务、日报与授权模型**基本没有实现；同时仓库里存在若干"看着实现了其实没生效"的模块（陪诊师审核、目录、家庭关系），必须先修掉，否则后续每个功能都会踩到。

### 1.2 差距分级

| 级别 | 含义 | 涉及域 |
|---|---|---|
| ✅ 基本可用，只做小改 | 现实现符合手册或可平移到新模型 | 账号/短信/密码/会话、绑定邀请与确认、订单双确认见面地点、订单内 IM、站内消息、签名图片访问、限流与错误信封 |
| 🟡 需改造 | 语义/字段/状态不一致，需改数据与前端 | 订单状态机、金额与预算、服务项、家庭授权、病历上传、陪诊师目录与审核、收入口径、提醒 |
| 🔴 需新建 | 手册首期范围内，代码完全没有 | 套餐与价格版本、支付/家属代付/退款/结算、指定邀请、履约打卡与定位、迟到兜底、完成确认与自动完成、投诉售后、健康档案批次/待确认/归档、用药计划与服药任务、日报、风险事件、AI 会话持久化与候选记录、审计日志、定时任务、数据库迁移 |
| ⛔ 明确不做（与手册一致或仓库边界） | 不要顺手做 | 医院费用代收、PDF 导入、智能派单、医生端、超时费、家属 AI 问诊、语音转写 |

### 1.3 建议路线

```
M0 修地基（2–3 天）      去死代码、加迁移运行器、统一状态/金额/时间常量、修时区与就诊日期两个 bug
M1 就诊人与授权（3–5 天） patient_profiles + family_authorizations，订单改挂就诊人
M2 套餐与交易（1.5–2 周） 套餐/价格版本、订单九态、支付适配器、2h 关闭、家属代付
M3 履约与售后（1–1.5 周） 打卡/定位、履约节点、升级、迟到、完成确认、投诉、结算
M4 健康档案（1 周）       批次上传、待确认夹、合并/拆分、确认归档
M5 用药与日报（1 周）     用药计划/任务、服药确认、日报、风险事件、订阅消息适配
M6 运营与后台（按需）     管理 API 或脚本兜底、审计中心
```

手册第 25.1 节明确"第一轮优先跑通预约—接单—付款—履约—确认—结算"，因此 **M2 + M3 是首期主线**，M4/M5 可以并行但不要抢在主线上线前。

---

## 2. 现状盘点（代码事实）

### 2.1 工程结构

```
project.config.json        appid wxb8917d93f4f153e1，miniprogramRoot=miniprogram/
miniprogram/               原生小程序：20 个页面、5 个组件、自定义 tabBar(3 tab)、utils 8 个模块
backend/app/               fastapi 应用：core 7 / models 2 / schemas 8 / services 14 / routers 15
backend/data/directory.json 目录数据源（3 城市 / 5 医院 / 7 医生 / 5 陪诊师）
backend/scripts/           init_db、seed、demo_flow、approve_guide、verify_frontend
backend/tests/             12 个测试文件（共 47 项用例）
tests/                     10 个 Node 测试文件（81 项用例，mock wx 跑页面与 store 行为）
docs/                      miniapp 说明 8 篇 + superpowers 规格/计划
```

### 2.2 后端现状

| 层 | 事实 |
|---|---|
| 框架 | FastAPI + SQLAlchemy 2.0 声明式；`init_db()` 用 `Base.metadata.create_all` 建表（`app/core/database.py:31`） |
| 数据库 | 开发 SQLite（`app.db`）、生产强制 `mysql+pymysql://`（`config.py` validator）；`requirements.txt` 无迁移依赖，schema 变更走自研 `app/core/migrations.py` |
| 响应 | `ok()` → `{"code":0,"message":"ok","data":...}`；错误 `{"code":<http>,"message":...}`（`app/core/responses.py`） |
| 鉴权 | Bearer token（digest 存 `sessions`）、短信验证码（HMAC）、argon2 密码、限流 `AuthAttempt` |
| 模型 | 21 张表：users / password_credentials / sms_challenges / sessions / auth_attempts / binding_invites / bindings / hospitals / doctors / guides / guide_hospitals / orders / order_events / chat_messages / reviews / medical_records / reminders / family_relations / family_invites / record_grants / messages |
| 订单 | `status ∈ {pending, accepted, serving, completed, cancelled}`；`budget_min/budget_max`（**元**）；`service_items` 自由字符串数组；`meeting` JSON 双确认 |
| 支付 | **完全没有**（无 payment 表、无微信支付、无退款、无结算） |
| 履约 | 只有 4 个字符串节点（到达医院/开始陪诊/添加服务节点/完成交接），无坐标、无凭证、无自动完成 |
| 病历 | `medical_records` 单图一记录，`owner_id` 属人，`storage_key` 本地文件 + 5 分钟签名 URL |
| 提醒 | `reminders` 标题/内容/时间/done 四字段，无计划、无任务、无服药确认 |
| 目录 | 运行时读 `data/directory.json`（`services/directory.py`），**不读 hospitals/doctors/guides 表** |
| 定时任务 | 无（无 APScheduler、无 worker、无 cron 脚本） |
| 通知 | 只有站内 `messages` 表，无订阅消息、无模板、无重试 |
| 审计 | 无 `audit_logs` |

### 2.3 小程序现状

| 项 | 事实 |
|---|---|
| 数据层 | `utils/api.js`（108 行，全部 REST 端点）+ `utils/store.js`（210 行，`demo`/`api` 双分支） |
| 模式 | `config.js` 现为 `mode:'api'`，`baseUrl:'http://127.0.0.1:8000/api/v1'`；demo 数据在 `store.js` 顶部 `seed` |
| 页面 | home / orders / messages / me / login / form / detail / records / record-detail / reminders / family / square / service / review / guide-profile / income / guide-reviews / location / directory / chat |
| 下单表单 | 4 步向导：服务对象 → 就诊信息（医院/科室/医生/时间/见面地点/AI 选科）→ 服务需求（3 复选 + 备注 + 陪诊师）→ 确认（**预算区间必选**） |
| 状态文案 | 状态字符串硬编码在 `pages/detail/index.wxml`、`pages/orders/index.wxml`、`pages/orders/index.js:4`（filters）、`pages/home/index.wxml`、`pages/chat/index.js`、`pages/service/index.wxml`、`utils/store.js` 等 8 处 |
| 权限 | 服务端下发 `order.permissions`（`serialize.py:9`），detail 页据此显示按钮；demo 分支另有一套 `store.js:40-46` 的同名逻辑 |
| 测试 | Node 测试直接 require 页面模块 + 断言源码字符串，重构会成批失败 |

### 2.4 必须先修的既有问题（不是手册要求，但会拖累后续开发）

| # | 问题 | 位置 | 影响 | 状态 |
|---|---|---|---|---|
| P1 | **没有数据库迁移**：`create_all` 不会给已有表加列 | `app/core/database.py:31` | 本次要加几十个字段，本地 `app.db` 与生产 MySQL 都会卡住 | ✅ M0 已加 `app/core/migrations.py` |
| P2 | **陪诊师审核脚本不生效**：`approve_guide.py` 写 DB `guides` 表，业务读 JSON | `scripts/approve_guide.py:25` + `services/directory.py:125` | 审核状态改了但接单权限不变，等于没有审核 | ✅ M0 目录入库后生效 |
| P3 | **两套家庭关系**：`FamilyRelation/FamilyInvite`（`services/family.py`）与 `Binding`（`services/bindings.py`）并存，前者前端完全不再调用 | `routers/family.py` | 维护两份关系语义，权限判断容易走错分支 | ✅ M0 已删除旧实现 |
| P4 | **时区不一致**：新建订单 `-8h` 转 UTC，`PATCH /orders/{id}` 直接 `strptime` 落库 | `services/orders.py:22` vs `routers/orders.py:74` | 改期后就诊时间偏 8 小时 | ✅ M0 统一走 `timeutil` |
| P5 | **用上传时间冒充就诊日期**：`record_date` 取"今天"，手册 11.3 明令禁止 | `services/records.py:129` | 档案时间轴全错，后续趋势/提醒不可用 | ✅ M0 上传必须传 `visitDate` |
| P6 | **院区距离用城市中心算**：`list_hospitals` 用城市 center 而非出发地/院区坐标 | `services/directory.py:81-87` | 手册 6.4 的"按出发地到院区直线距离排序"无法实现 | ✅ M0 院区坐标 + 推荐接口 |
| P7 | **收入口径错误**：`(budget_min+budget_max)/2`、抽成硬编码 `0.2` | `routers/guide.py:63-70` | 结算金额无依据，无法与支付的实收对账 | ⏳ M3 |
| P8 | **金额用"元"且散落为 int**：手册 19.3 要求整数分 | 全库 | 与支付渠道对账、退款、分账都会出错 | 🟡 M0 已提供 `money.py`，字段迁移在 M2 |
| P9 | **目录双轨**：`models.Hospital/Doctor/Guide/GuideHospital` 已定义但无人读 | `models/business.py:47-95` | 后台核验、有效期、状态无处落库；运营只能改 JSON 文件 | ✅ M0 目录入库（`models/catalog.py`） |
| P10 | **`meeting.confirmedBy` 用角色字符串** `["user"]` | `services/orders.py:120-126` | 家属代预约时无法区分"哪位家属确认的" | ⏳ M1 |
| P11 | **文档过期**：README 指向 `D:\Project\innovate\backend`、`../backend/README.md`、`npm test`；`progress.md`/`test-report.md` 写 75 项测试与 Alembic，实际 47 项、无 Alembic | `README.md:24,36`、`docs/miniapp/*` | 新人按文档跑不起来，也无法判断基线 | ✅ M0 已重写 |
| P12 | **`family` 角色与 `elder` 残留**：`orders.py:49` 仍判 `("user","elder","family")` | `services/orders.py:49,160`、`services/records.py:36` | 与"统一 user 角色"的既定决策冲突 | ✅ M0 已收敛为 `user`/`guide` |

---

## 3. 逐域差异与结论

图例：**改**=改现有实现，**新**=新建模块/表，**留**=保持现状，**删**=删除。

### 3.1 账号与家庭授权（手册 §3）

| 手册要求 | 现状 | 结论 |
|---|---|---|
| 患者/家属/陪诊师/客服/运营/审核/财务 七类主体 | `users.role ∈ {user, guide}`，无员工子账号 | 改：`users` 加 `staff_role`（可空），小程序不出现；首期靠脚本兜底 |
| 家庭关系本身不授予数据访问权限，权限按用途/范围/有效期分条 | `bindings`（单向"代预约"）+ `record_grants`（按记录分享） | **改**：新增 `family_authorizations`（权限码 + scope + 有效期 + 撤回）；`bindings` 降级为"关系与邀请"，确认时自动写入一条 `FAMILY_ORDER_CREATE` 授权 |
| 权限码 7 项（HEALTH_VIEW / DAILY_REPORT / RISK_NOTICE / RECORD_MANAGE / MEDICATION_MANAGE / ORDER_PAY / AI_PROFILE_READ） | 无 | 新：`app/core/permissions.py` 集中定义；`FAMILY_ORDER_CREATE` 作为绑定默认授权（手册表格未列，但 §4.1/§17.1 要求家属代预约，必须补上） |
| 服务端校验 patient_id + actor + code + scope + status + expires_at | 只在建单时校验绑定关系（`services/orders.py:53-76`） | 改：统一走 `require_patient_permission()` |
| 账号代建/监护核验、老人后来注册需关联既有档案 | 无 | 新：`patient_profiles` + `representative_verifications`（M1 建表，核验流程可在 M6 补） |

### 3.2 就诊人 / 患者档案（手册 §3.4、§19.1）

现状：`orders.patient_id` 直接存 **另一个 user.id**，`patient_name` 是订单冗余；`medical_records` 用 `owner_id` 指账号，没有 patient 概念。

| 结论 | 说明 |
|---|---|
| **新** `patient_profiles` | 每个账号自动建一条 `is_self=true` 的档案；订单/病历/提醒/用药全部挂 `patient_id`（profile id）。这样"一个家属管两个老人"才表达得出来，也是主流小程序"就诊人"模型 |
| **兼容** | 迁移脚本把 `orders.patient_id`（旧=user.id）映射为对应用户的 self profile；读取层保留 `user_id → self profile` 的兜底解析，避免历史数据报错 |
| **不引入** 独立的"患者账号"概念 | 老人无账号时，档案 `status='pending_confirm'`，由家属代管；本人注册后走"关联既有档案"流程（M1 只建字段，流程 M6） |

### 3.3 医院 / 院区 / 科室 / 挂号渠道（手册 §6、§19.2）

| 手册要求 | 现状 | 结论 |
|---|---|---|
| 院区单独建模，科室挂院区，含经纬度/服务区域/挂号渠道/最后核验时间/状态 | `hospitals` 一个 JSON 对象含 `departments[]` 与 `address`，无院区、无坐标、无渠道、无核验人 | 改：目录入库（`hospitals` / `hospital_branches` / `hospital_departments` / `hospital_booking_channels`），JSON 仅作 seed |
| 首屏 3 家 + 查看更多，按出发地到院区直线距离 | `list_hospitals` 只按城市过滤，`distanceText` 用城市中心 | 改：`GET /hospitals/recommendations`，输入 `department + 出发地坐标`，按院区坐标排序 |
| 不要求先有号源，记录挂号进度 4 态 | 无 | 新：`orders.registration_status` + 履约接口 |
| 无号源时的改期/换院/放弃三选一 | `PATCH /orders/{id}` 可改但无快照、无确认、有时区 bug | 改：合并到 `order_versions`（见 3.5） |

### 3.4 套餐与价格（手册 §5）

现状：`serviceItems` 3 复选（陪同挂号/候诊陪同/检查引导）+ 预算区间 4 档（100–200…500–800 元），页面文案"最终服务内容和费用需与陪诊师确认"。

| 结论 | 说明 |
|---|---|
| **改**：套餐取代预算 | 新增 `service_packages` + `service_package_versions`（含 `price_cents`、`content_json`、生效区间、版本号）。下单只选套餐，价格由服务端按下单时版本快照进 `orders.amount_cents` |
| **删**：预算区间 | 表单去掉第 4 步预算；`budget_min/max` 保留为**只读历史列**（不删列，回滚成本低） |
| **改**：服务项由套餐决定 | `orders.service_items` 继续保留，但写入套餐内容快照（供历史展示与售后核对），前端不再勾选 |
| **新**：升级差价 | 普通门诊 → 全程陪诊，`upgrade_requests`（可并入 `order_versions` + `payment_orders.payment_type='upgrade'`） |
| **留**：医生字段 | 手册表单无医生，但现有 `doctorId/doctorName` 可选、无号源含义、删掉要动目录与测试；保留为"陪诊沟通用（可选）"，不再扩展 |
| **待配置**：价格 | 价格为空时**禁止下单**（fail-closed），不得写死示例值 |

### 3.5 订单生命周期（手册 §7）

| 手册 | 现状 | 结论 |
|---|---|---|
| 9 个主状态 | 5 个 | 改：`app/core/states.py` 定义 `ORDER_STATES` 与允许迁移表，`orders.status` 存手册大写码 |
| 状态与支付/挂号/邀请/履约/资料/结算分开存 | 一个 `status` 承担全部 | 改：`orders` 增列 `payment_status`、`registration_status`、`settlement_status`；邀请与履约各自建表 |
| DRAFT 草稿态 | 前端表单页状态 | **不建服务端草稿**（决策 D3）：小程序下单前数据留在页面态，提交即 `WAIT_PROVIDER` |
| 订单版本：before/after 快照 + 用户确认 | `PATCH /orders/{id}` 直改字段 | 改：`order_versions` 表 + 所有改动走 `apply_order_change()`；价格变更另记 `payment_orders` 不覆盖历史 |
| 每步写事件（from/to/operator/reason/time） | `order_events` 只有 title/by_name | 改：扩展 `order_events`（见 5.1） |

### 3.6 接单与指定邀请（手册 §8.1–8.2）

现状：`orders.guide_id` 建档时就能填（定向单），`/orders/available` 按 `city + hospitalIds` 过滤（`services/orders.py:169`）；`accept_order` 用条件 UPDATE 保证原子（`orders.py:216`）——**这块是仓库里质量最好的部分，保留**。

需要补：`provider_invitations`（限时邀请、拒绝/超时转广场）、`provider_assignments`（更换陪诊师历史）、按院区/服务能力/资质状态过滤、广场卡片展示套餐价与预计到手收入。

### 3.7 支付 / 代付 / 退款 / 结算（手册 §8.3–8.5、§10.4）

现状：**零**。

| 结论 | 说明 |
|---|---|
| 新 `payments` 模块 | `payment_orders` / `payment_callbacks` / `refunds` / `provider_settlements` + `family_payment_requests` |
| 渠道适配器 | `app/services/payment/channel.py`：`MockChannel`（仅 development）+ `WechatPayChannel`（JSAPI 下单/查单/退款/验签）。production 校验禁止 mock |
| 时间规则按手册常量 | 接单后 2 小时总期限（`pay_deadline_at = accept_at + 2h`，只算一次）；单次家属代付 30 分钟；到期关闭并释放陪诊师 |
| 幂等 | 靠业务唯一键：`payment_orders(order_id, payment_type, attempt)` 唯一 + 渠道 `trade_no` 唯一；回调按状态迁移守卫，不新建 `idempotency_records` 表（决策 D12） |
| 迟到回调 | 订单已关闭仍收到 `PAID` → 写 `payment_callbacks` 标记 `late=true` + 进退款队列（`refunds.reason='订单已关闭的迟到支付'`），不复活订单 |

### 3.8 履约（手册 §9.3–9.6、§22.5）

现状：4 个字符串节点，无坐标、无失败补录、无迟到、无凭证。

| 手册 | 现状 | 结论 |
|---|---|---|
| 到达医院必须尝试 GPS，记录坐标/精度/时间 | 无 | 新：`POST /orders/{id}/checkin`，客户端 `wx.getLocation`，服务端记 `order_events(source='gps')` |
| 定位失败可人工补录并标记异常来源 | 无 | 新：`POST /orders/{id}/checkin/manual`，`source='manual'` + `abnormal_reason`，两者查询分开返回 |
| 节点：到达/挂号完成/门诊完成/检查报到/开始检查/完成检查/交接 | 3 个 + 1 个通用 | 改：节点改为枚举 `event_type`，"普通门诊/全程"按套餐裁剪可选节点 |
| 取药凭证（照片 + 时间） | 无 | 新：`order_pickup_logs` + 复用图片存储；状态只写"陪诊师已提交取药记录" |
| 迟到 10/15/30 分钟 | 无 | 新：`jobs` 扫描 `visit_at + 10/15/30`，写提醒/异常/开放重匹配 |
| 重新匹配 15 分钟转客服、协调 30 分钟 | 无 | 改：`AFTERSALE`/`CUSTOMER_SERVICE` 阶段字段 + 客服接口；**首期不做客服工作台**，只做"转客服"标记与用户侧取消入口 |

### 3.9 取消 / 完成确认 / 售后（手册 §10）

| 手册 | 现状 | 结论 |
|---|---|---|
| 分阶段取消 + 固定补偿（金额待配置） | 一个弹窗，固定写"用户取消" | 改：`cancel` 接口收 `reason_code`，按阶段计算退款（比例来自配置，未配置则拒绝并提示联系客服） |
| 完成确认：24 小时 + 1 次提醒 + 自动完成 + 争议暂停结算 | 陪诊师点"完成交接"直接 `completed` | 改：`PENDING_CONFIRM` + `jobs` 自动完成 + `complaints` 暂停结算 |
| 投诉与证据、处理留痕 | 无 | 新：`order_complaints` |
| 结算立即发起（不等于到账） | `income` 接口现算 | 改：`provider_settlements` + 完成即写一条 `SETTLEMENT_INITIATED` |

### 3.10 健康档案（手册 §11）

| 手册 | 现状 | 结论 |
|---|---|---|
| 拍照/相册**批量**上传为一个资料包 | `chooseMedia count:1`（`pages/records/index.js:12`）、`POST /records/upload` 单文件 | 改：`upload_batches` + `record_images`；前端 `count:9` |
| 异步质量检查 + 首次识别（OCR） | 无 | 新：`record_extractions` + `services/ai/extraction.py` 适配器（无供应商时返回"待人工确认"，不阻断上传） |
| 同报告多页合并、不同报告拆分 | 无 | 改：图片挂 `record_id`（可空）；合并=把多图挂同一 record，拆分=移出为新 record。**不做跨记录拖拽式复杂交互** |
| 待确认夹 | 无 | 改：`verification_status ∈ {ORIGINAL_UPLOAD, AI_EXTRACTED_PENDING, USER_CONFIRMED, PROVIDER_NOTE_PENDING, CONFIRMED_INSTRUCTION, REJECTED}`，待确认=未确认状态 |
| 不得用上传时间冒充就诊日期 | `records.py:129` 正是这么做 | 改（必须）：`visit_date` 可为空但**不得回填当天**；空值显示"待补充就诊日期" |
| 陪诊师上传需订单级授权，默认关闭 | 无 | 新：`orders.provider_upload_consent` + `consent_records` |

### 3.11 AI（手册 §12）

现状：`/agent/reply` 单轮代理（`services/ai.py`），AI 会话历史只在本地 Storage（`pages/messages/index.js`），无授权范围、无结构化候选、无安全标签。

| 结论 | 说明 |
|---|---|
| 新 `ai_conversations` / `ai_messages` / `ai_extraction_candidates` | 服务端持久化 + `model_version` / `prompt_version` / `source_record_ids` / `safety_label` |
| 新 `ai_scopes`（可并入 `consent_records`） | 患者勾选允许读取的资料类别；未授权数据不进 prompt |
| 保留 `/agent/reply` 契约 | 现有的 HTTP 适配器（`ai_agent_url/token`）不动，只加"输出 Schema 校验 + 安全提示"包装 |
| 知识库（§12.5） | **首期不作为阻断项**：先做"来源与免责提示 + 人工维护的知识条目表"（`knowledge_documents`），检索/RAG 放 M6 |
| 家属端 AI 问老人 | 不做（与手册一致） |

### 3.12 用药与提醒（手册 §13）

现状：`reminders`（标题+内容+时间+done）是"通用待办提醒"，前端 4 个固定模板。

| 结论 | 说明 |
|---|---|
| **保留** `reminders` 作"复诊/复查待办" | 与用药语义不同，不要硬塞进同一张表（决策 D10） |
| 新 `medication_plans` / `medication_items` / `medication_tasks` | 计划带 `version` 乐观锁（§13.3）；任务由"计划时间"生成 |
| 三次提醒规则 | `scheduled_at` → +30min 再提醒 → +60min 通知授权家属；状态只有 `PENDING_CONFIRM / CONFIRMED_TAKEN / NO_RECORD`，**不得推断漏服** |
| 只有患者本人能确认服药 | 服务端校验 `actor == patient.self_user_id` |
| 陪诊师口头医嘱 | 新 `instruction_notes`（可并入 `order_events.payload`），状态 `PROVIDER_NOTE_PENDING`，确认后才能生成计划 |

### 3.13 日报与通知（手册 §14）

现状：`messages`（站内消息）可用；无定时、无订阅消息、无日报。

| 结论 | 说明 |
|---|---|
| 新 `daily_reports` | 每天 20:00 生成并存档，`content_json` + `has_important_event`；无动态也生成 |
| 新 `notification_jobs` + `notification_subscriptions` | 站内写 `messages`；订阅消息走适配器（模板 ID 待配置，未配置只发站内并记 `skipped`） |
| 推送规则表 | 普通服药确认**不推送**；资料/计划/用药/风险/复诊变化推日报；紧急风险不走 20:00 |

### 3.14 后台与审计（手册 §16、§23）

- 仓库里**没有后台 Web 工程**。结论（决策 D14）：首期不新建后台前端；先做 `audit_logs` + 管理侧写接口（`/admin/v1/*`，按 `staff_role` 鉴权），运营动作暂用 `backend/scripts/` 兜底（现有 `approve_guide.py` 模式），M6 再决定是否起独立 Web。
- `audit_logs` 首期只覆盖：资料查看/下载、授权授予/撤回、订单状态变更、支付/退款、后台补录。

---

## 4. 取舍决策清单（冲突时保留哪一边）

> 原则：**业务规则以手册为准；技术形态以"主流小程序 + 简单可维护"为准**；能被小程序框架/微信平台约束证明的更优者优先。

| # | 冲突点 | 手册 | 现有代码 | 采纳 | 理由 |
|---|---|---|---|---|---|
| D1 | 响应信封 | `{"code":"SUCCESS"}` | `{"code":0}` | **保留 code:0** | `utils/api.js:13`、全部页面、10 个 Node 测试都依赖；改信封零收益 |
| D2 | 字段命名 | DB `snake_case`，API `snake_case` | DB snake，JSON camel | **保留 DB snake / JSON camel** | 前端全量 camel；与微信生态惯例一致 |
| D3 | 订单草稿 DRAFT | 服务端状态 | 无 | **不建服务端草稿** | 草稿不产生并发与支付风险，页面态即可，少一张状态与一套接口 |
| D4 | 计价 | 平台统一定价套餐 | 预算区间、"与陪诊师确认" | **改套餐** | 无明码标价就没有支付闭环；预算制与"平台定价"决策冲突 |
| D5 | 支付时序 | 接单后支付（2h） | 无支付 | **按手册** | 家属代付需要确定金额与陪诊师；2h 超时释放可避免占用。主流"先付后抢"在本业务会让家属代付无法落地 |
| D6 | 服务项 | 由套餐包含 | 3 复选 | **套餐决定 + 快照** | 复选无法定价、无法界定范围争议 |
| D7 | 医生选择 | 表单无医生 | 有可选医生 | **保留可选** | 已实现且不影响交易，删除只增加改动面 |
| D8 | 患者模型 | PatientProfile 与账号分离 | patient_id = user.id | **引入 patient_profiles** | 一个家属管多位老人、无账号老人代建档都要求；现在改比上线后改便宜 |
| D9 | 家庭授权 | 7 个权限码分条授权 | 单向绑定 + 按记录分享 | **新增 authorizations，绑定默认给代预约** | 保留现有绑定 UX（主流"亲情号"），权限码承载健康/用药/代付 |
| D10 | 提醒 vs 用药 | 用药计划 + 任务 | 通用提醒 | **两套并存** | 语义不同；复用会让 `reminders` 变成多态表，后续难改 |
| D11 | 病历共享 | 授权范围内查看 | `record_grants`（按记录、限时） | **保留 record_grants 但不扩展** | 页面入口已移除，后端留着不碍事；新增 `family_authorizations` 承载手册模型 |
| D12 | 幂等 | 建议 `idempotency_records` 表 | 无 | **不建该表**，用业务唯一键 + 条件更新 | 少一张表、少一处清理任务；支付/接单/回调都有天然业务键 |
| D13 | 履约事件 | 独立 `fulfillment_events` | `order_events` 时间轴 | **扩展 order_events** | 一张表同时供时间轴与结构化查询；坐标等列可空 |
| D14 | 后台 | 独立 Web 管理端 | 无 | **首期不做前端，脚本 + admin API 兜底** | 仓库无后台工程；先把交易闭环跑通 |
| D15 | 队列 | 建议 Redis/队列 | 无 | **不引队列**，`jobs` 进程内循环 + 幂等 SQL | 首期单机、量小；`tick()` 可单测，比队列更好排查 |
| D16 | 定时任务框架 | 建议任务系统 | 无 | **不用 APScheduler**，独立 `python -m app.jobs.runner` 进程 | 少一个依赖；部署上就是多一个容器 |
| D17 | demo 模式 | — | `store.js` 全量双分支 | **收缩**：新功能只写 api 分支，demo 只保目录 + 只读订单 | 否则每个功能都要写两遍，回归成本翻倍 |
| D18 | 目录 | 入库 + 后台维护 | JSON 为源，DB 模型闲置 | **入库，JSON 作 seed** | 核验时间/状态/坐标/院区要落库；否则 P2/P6 无法修 |
| D19 | 状态码大小写 | 大写码 | 小写 | **改大写**（一次性） | 与控制台/后台/报表统一，避免"文档大写代码小写"的翻译层 |
| D20 | 分页 | 统一 page/size 或 cursor | 全量返回 | **新接口统一 page/size，旧接口不动** | 老接口全量数据量小；改老接口会连带改 8 个页面与测试 |

---

## 5. 目标数据模型

### 5.1 现有表改造

| 表 | 改动 | 说明 |
|---|---|---|
| `users` | + `staff_role`（可空）、`real_name_status` | 员工子账号与陪诊师实名状态 |
| `orders` | `status` 改为手册 9 码；+ `package_id` `package_version_id` `amount_cents` `upgrade_amount_cents` `payment_status` `registration_status` `settlement_status` `expected_meet_time` `departure_address` `patient_needs` `provider_pick_mode` `summary_share_consent` `provider_upload_consent` `medication_pickup_consent` `accept_at` `pay_deadline_at` `paid_at` `service_started_at` `completed_at`；`budget_min/max` 降级为只读历史列 | 金额一律 `*_cents` |
| `order_events` | + `event_type` `actor_id` `actor_role` `source`（gps/manual/system/provider/user）`latitude` `longitude` `accuracy` `abnormal_reason` `payload_json` | 时间轴 + 结构化履约一张表 |
| `medical_records` | + `patient_id` `upload_batch_id` `hospital_branch_id` `department` `visit_date`（可空，**不回填当天**）`record_type` `source_type` `verification_status` `uploader_id` `confirmed_by` `confirmed_at` `version`；`storage_key` 保留兼容 | 正式档案表 |
| `reminders` | 不改 | 复诊/复查待办 |
| `bindings` | 不改语义；确认为 `active` 时按目标用户的 self profile 写一条 `FAMILY_ORDER_CREATE` 授权 | 关系与邀请 |
| `record_grants` | 冻结（保留读，不再新增入口） | 见 D11 |
| `family_relations` / `family_invites` | ✅ 已删（含 `routers/family.py`） | 见 P3 |
| `hospitals` / `doctors` / `guides` / `guide_hospitals` | **启用**：目录运行时改读这些表 | 见 P9/D18 |

### 5.2 新增表（按里程碑）

**M1 就诊人与授权**

| 表 | 关键字段 |
|---|---|
| `patient_profiles` | id, owner_user_id, self_user_id(可空), display_name, relation_to_owner, gender, birthday, status(pending_confirm/active/merged), created_at |
| `family_authorizations` | id, patient_id, grantee_user_id, permission_code, scope_json, status, granted_by, granted_at, expires_at, revoked_at, consent_version |
| `consent_records` | id, patient_id, actor_user_id, consent_type(order_summary/upload/pickup/ai_scope), scope_json, version, granted_at, revoked_at |
| `representative_verifications` | id, patient_id, applicant_user_id, basis_type, proof_object_ids, review_status, reviewer_id |

**M2 套餐与交易**

| 表 | 关键字段 |
|---|---|
| `service_packages` | id, code(normal/full), name, status, display_order |
| `service_package_versions` | id, package_id, version, content_json, price_cents, effective_from, effective_to, status |
| `commission_rules` | id, rate_bp(万分比), base_rule, effective_from, effective_to, status |
| `order_versions` | id, order_id, version, before_json, after_json, change_type, reason, operator_id, user_confirmed_at, created_at |
| `provider_invitations` | id, order_id, provider_id, status(INVITED/ACCEPTED/REJECTED/EXPIRED/FALLBACK_POOL/CANCELLED), expires_at, responded_at |
| `provider_assignments` | id, order_id, provider_id, assignment_type(pool/direct/replacement), status, accepted_at, released_at, change_reason |
| `payment_orders` | id, order_id, payer_user_id, payment_type(self/family/upgrade), amount_cents, channel, merchant_trade_no(唯一), status, idempotency_key(唯一), prepay_json, expires_at, paid_at |
| `payment_callbacks` | id, channel, trade_no(唯一), body_hash, verified, handled_at, late(bool), raw_status |
| `family_payment_requests` | id, order_id, requester_user_id, payer_user_id, amount_cents, status, expires_at, paid_at |
| `refunds` | id, order_id, payment_id, amount_cents, reason, status, channel_refund_no, operator_id |

**M3 履约与售后**

| 表 | 关键字段 |
|---|---|
| `order_pickup_logs` | id, order_id, provider_id, pickup_at, receipt_object_id, submitted_at |
| `order_complaints` | id, order_id, applicant_id, complaint_type, description, evidence_refs, status, result, handler_id, handled_at |
| `provider_settlements` | id, order_id, provider_id, gross_cents, commission_cents, net_cents, commission_rule_id, status, initiated_at |
| `visit_summaries` | id, order_id, patient_id, conversation_id, summary_text, status, confirmed_at, shared_at |
| `provider_credentials` / `provider_training_records` | provider_id, type, object_id, issued_at, expires_at, review_status |

**M4 健康档案**

| 表 | 关键字段 |
|---|---|
| `upload_batches` | id, patient_id, uploader_id, upload_source(camera/album/order), order_id(可空), status, total_images, consent_id |
| `record_images` | id, batch_id, patient_id, record_id(可空=待归档), object_key, file_hash, page_order, quality_status |
| `record_extractions` | id, batch_id, record_id(可空), extracted_json, model_version, confidence, review_status |

**M5 用药 / 日报 / AI / 审计**

| 表 | 关键字段 |
|---|---|
| `medication_plans` | id, patient_id, source_record_id, version, status, confirmed_by, effective_from, effective_to |
| `medication_items` | id, plan_id, drug_name, dose, unit, frequency, timing_json, instructions |
| `medication_tasks` | id, plan_id, item_id, patient_id, scheduled_at, status, reminder_stage, confirmed_by, confirmed_at |
| `daily_reports` | id, patient_id, report_date(唯一), content_json, generated_at, has_important_event, notified |
| `risk_rules` / `risk_events` | code/version/level/definition；patient_id/rule_id/source_refs/level/status |
| `ai_conversations` / `ai_messages` / `ai_extraction_candidates` | 会话、消息（含 safety_label/model_version）、候选 |
| `knowledge_documents` | 来源机构/版本/发布日/审核人（首期只做条目，不做检索） |
| `notification_subscriptions` / `notification_jobs` | 订阅授权、发送任务（模板/重试/错误码） |
| `audit_logs` | actor_id, actor_role, action, resource_type, resource_id, purpose, result, ip, created_at |

### 5.3 迁移方式（M0 已实现）

1. 自研迁移运行器 `app/core/migrations.py`：`schema_migrations` 表记录已执行 id，迁移是幂等函数，`init_db()` 顺序为 `create_all → apply_pending → create_all`（第二次用于把迁移重建的表补回来）。
   - 为什么不用 Alembic：当前开发/部署环境无法安装新依赖；若后续允许安装，迁移 id（`0001_xxx`）可平滑映射为 revision。
2. 迁移放在 `app/migrations/v00NN_*.py`，导入即注册，顺序由 id 前缀决定。
3. 每个里程碑一个 revision + 一个数据迁移脚本：
   - `m1_user_to_patient_profile.py`：为每个 user 建 self profile；`orders/medical_records/reminders` 回填 `patient_id`。
   - `m2_order_amount.py`：`amount_cents = round((budget_min+budget_max)/2*100)`，`status` 小写→大写映射（`pending→WAIT_PROVIDER`…）。
   - `m4_record_images.py`：把 `medical_records.storage_key` 生成一条 `record_images`。
4. 所有迁移脚本必须**幂等可重跑**（先查后写），并在 SQLite/MySQL 各跑一次。

---

## 6. 后端改造清单（逐文件）

### 6.1 core

| 文件 | 动作 | 内容 |
|---|---|---|
| `app/core/config.py` | 改 | 新增：`payment_channel`(mock/wechat)、微信商户参数、`invite_ttl_minutes`、`order_pay_window_minutes=120`、`family_pay_request_minutes=30`、`completion_confirm_hours=24`、`late_notice_minutes`、`rematch_wait_minutes=15`、`service_timeout_minutes=30`、`job_tick_seconds`、`ocr_provider`、`ai_extraction_enabled`；**待配置项默认 None + production 校验阻断** |
| `app/core/states.py` | ✅ 已建 | `ORDER_STATES`、`PAYMENT_STATES`、`REGISTRATION_STATES`、`INVITATION_STATES`、`VERIFICATION_STATES`、`ORDER_TRANSITIONS`、`can_transition`、`normalize_legacy_status` |
| `app/core/permissions.py` | **M1** | 权限码常量、`require_patient_permission(db, actor, patient_id, code, scope=None)`（依赖 `family_authorizations`） |
| `app/core/money.py` | ✅ 已建 | `yuan_to_cents`、`cents_to_yuan`、`require_positive_cents` |
| `app/core/timeutil.py` | ✅ 已建 | `parse_local_datetime`、`parse_local_date`、`require_future`、`today_local`；已替换两处不一致实现 |
| `app/core/migrations.py` | ✅ 已建 | `migration()` 注册、`apply_pending`、`add_column`、`has_column`、`pending_ids` |
| `app/core/serialize.py` | 改 → 拆分 | 建议拆 `app/serializers/{order,patient,record,payment,guide}.py`；`serialize_order` 增加新字段、`statusText`、`actions`（服务端算好的可操作集合，替代前端推断） |
| `app/core/responses.py` | 留 | 保持 `code:0` |
| `app/core/audit.py` | **新** | `write_audit(db, actor, action, resource, purpose, result)` |

### 6.2 models

`app/models/business.py`（246 行）会膨胀到 800+ 行，**按域拆分**（当前进度如下）：

```
app/models/auth.py         User, PasswordCredential, SmsChallenge, Session, AuthAttempt   ← 保留现有文件名
app/models/business.py     Binding, BindingInvite, Order, OrderEvent, ChatMessage, Review,
                           MedicalRecord, Reminder, RecordGrant, Message                  ← M1/M2 再拆 order.py / health.py
app/models/catalog.py      City, Hospital, HospitalBranch, HospitalDepartment,
                           HospitalBookingChannel, Doctor, Guide, GuideHospital           ← ✅ M0 已建
app/models/patient.py      PatientProfile, FamilyAuthorization, ConsentRecord,
                           RepresentativeVerification                                     ← M1
app/models/payment.py      PaymentOrder, PaymentCallback, FamilyPaymentRequest,
                           Refund, ProviderSettlement                                      ← M2
app/models/medication.py   MedicationPlan, MedicationItem, MedicationTask, RiskRule,
                           RiskEvent, DailyReport                                          ← M5
app/models/__init__.py     统一导出（保持现有 import 不变）
```

删除：`FamilyRelation`、`FamilyInvite`（✅ M0 已删）。

### 6.3 services（新增/改造）

| 文件 | 动作 | 要点 |
|---|---|---|
| `services/orders.py` | 重写 | `create_order`（套餐+就诊人+授权+快照价格）、`submit`、`reschedule`、`change_hospital`、`cancel`（分阶段）、`upgrade_request/confirm`；接单原子更新保留 |
| `services/patients.py` | 新 | profile CRUD、家属授权 CRUD、`list_accessible_patients`（替代 `bindings.list_patients`） |
| `services/catalog.py` | 新 | 套餐/价格版本、抽成规则、`resolve_price(package_code, at)`；**价格缺失抛 409** |
| `services/directory.py` | ✅ 已改 | 从 DB 读；新增 `recommend_hospitals(department, origin)`、`list_branches`、`list_departments`、`booking_channels`；距离按院区坐标 |
| `services/catalog_seed.py` | ✅ 已建 | `import_directory` / `ensure_seeded`，JSON v1 自动补"本部"院区 |
| `services/provider.py` | ✅ 已建 | 陪诊师身份与资料；修复 profile 修改未落库 |
| `services/record_grants.py` | ✅ 已建 | 病历单份共享（承接旧 `family.py` 的授权部分） |
| `services/matching.py` | 新 | 广场查询、`accept`（原子）、邀请创建/响应/超时、客服替换 |
| `services/payment/__init__.py` + `channel.py` | 新 | 创建支付、查单、回调验签、退款；`MockChannel` 仅 development |
| `services/payment/callbacks.py` | 新 | 幂等处理、金额/币种/商户号校验、迟到支付转退款 |
| `services/fulfillment.py` | 新 | 打卡（gps/manual）、履约节点、取药凭证、提交完成、患者确认完成 |
| `services/aftersale.py` | 新 | 取消/退款计算、投诉、客服协调记录 |
| `services/settlement.py` | 新 | 完成即生成 `provider_settlements`，按 `commission_rules` 计算 |
| `services/health_records.py` | 新（承接 `records.py`） | 批次上传、图片挂记录、待确认列表、metadata 修正、合并/拆分、确认归档、订单授权校验 |
| `services/records.py` | 改 | 保留签名 URL 与文件读取；`upload_record` 迁到 `health_records`，**删掉"record_date=今天"** |
| `services/medication.py` | 新 | 计划/条目/任务、版本冲突（409）、服药确认（仅本人）、提醒阶段推进 |
| `services/instruction_notes.py` | 新 | 陪诊师口头医嘱（写入 `order_events.payload` 或独立表），确认后转用药计划 |
| `services/reports.py` | 新 | 20:00 日报生成、内容聚合、`has_important_event` |
| `services/notifications.py` | 新 | 站内消息 + 订阅消息适配（模板缺失 → skipped 记录） |
| `services/ai.py` | 改 | 增加结构化输出校验、`safety_label`、`model_version/prompt_version`、来源记录 ID、最小化脱敏 |
| `services/ai/extraction.py` | 新 | OCR/识别适配器（无供应商时返回 `pending_manual`） |
| `services/auth.py` | 改 | 去掉 `elder/family` 兼容分支；登录返回 `patients` 与 `permissions` 快照 |
| `services/bindings.py` | 改 | 确认绑定时写 `family_authorizations`（`FAMILY_ORDER_CREATE`）；`list_patients` 迁到 `patients.py` |
| `services/family.py` | ✅ 已删 | 见 P3 |
| `services/jobs/__init__.py` + `runner.py` + `tasks/*.py` | 新 | 见第 9 章 |

### 6.4 routers

| 文件 | 动作 |
|---|---|
| `routers/orders.py` | 改：下单/改期/换院/取消/升级/完成确认/投诉入口；删除"任意字段 PATCH" |
| `routers/patients.py` | 新：profiles、authorizations、待确认资料夹入口 |
| `routers/catalog.py` | 新：`/hospitals/recommendations`、`/packages`、`/packages/{id}/quote` |
| `routers/payments.py` | 新：`/orders/{id}/payments`、`/payments/callback/{channel}`、`/orders/{id}/payment-status`、家属代付 |
| `routers/fulfillment.py` | 新：checkin、checkin/manual、fulfillment-events、visit-records、instruction-notes、pickup-logs、completion-submit/confirm |
| `routers/aftersale.py` | 新：cancel、refund-requests、complaints、provider-replacement/confirm |
| `routers/upload_batches.py` | 新：批次创建/多图上传/识别结果/确认；`/records/{id}/metadata`、`/merge-images`、`/split-images`、`/confirm` |
| `routers/medication.py` | 新：plans CRUD（带 version）、tasks confirm-taken |
| `routers/reports.py` | 新：daily-reports、risk-events ack |
| `routers/ai.py` | 新：conversations/messages/candidates confirm |
| `routers/directory.py` | 改：读 DB、加院区与渠道 |
| `routers/family.py` | ✅ 已删 |
| `routers/grants.py` | ✅ 已建（病历单份共享，从 family 路由迁出） |
| `routers/guide.py` | 改：收入改走 settlements；资料/资质/培训；广场与邀请拆到 matching/fulfillment |
| `routers/reserved.py` | ✅ 已并入 `records.py`（`POST /records` 元数据建档）并删除 |
| `app/main.py` | 改：注册新 router、启动 job runner（可开关）、`/api/v1` 前缀不变 |

### 6.5 scripts / 数据

| 文件 | 动作 |
|---|---|
| `scripts/init_db.py` | ✅ 已改：建表 + 迁移 + 首次导入目录 |
| `scripts/seed_catalog.py` | ✅ 已建：从 `data/directory.json` 导入城市/医院/院区/科室/渠道/陪诊师 |
| `scripts/approve_guide.py` | 改：**同时**写 DB provider 与 `provider_credentials`，业务只读 DB（修 P2） |
| `scripts/migrations/*.py` | 新：见 5.3 |
| `data/directory.json` | 改：结构升级（branches/departments/channels/coords），作为 seed 而非运行时源 |

---

## 7. 接口变更清单

保留 `/api/v1` 前缀与 `code:0` 信封；新增接口字段用 camelCase。

### 7.1 保留不动

`POST /auth/wechat`（手册 `/auth/wechat/login` 用作别名）、`/auth/sms-code|register|login|password/reset|logout`、`/account/phone`、`/me`、`/bindings/*`、`/orders/{id}/meeting*`、`/orders/{id}/contact`、`/orders/{id}/chat`、`/conversations`、`/messages*`、`/records/files/{key}`、`/directory/search`、`/location/reverse`、`/agent/reply`、`/health`。

### 7.2 改造

| 端点 | 变更 |
|---|---|
| `POST /orders` | 请求体换新：`patientId, packageId, hospitalBranchId, departmentId, visitDate, expectedMeetTime, departureAddress, registrationStatus, patientNeeds, orderNote, summaryShareConsent, providerPickMode, providerGuideId?, medicationPickupConsent, providerUploadConsent`；响应增加 `amountCents, statusText, payDeadlineAt, actions` |
| `GET /orders` | 增 `status` 分组筛选、分页参数 |
| `GET /orders/available` | 增套餐/价格/预计收入/院区；修正公共单缺 `patientName` 的空白渲染问题（前端或后端二选一） |
| `PATCH /orders/{id}` | 拆为 `PUT /orders/{id}/reschedule`、`PUT /orders/{id}/change-hospital`；写 `order_versions` 并要求 `userConfirmed` |
| `POST /orders/{id}/cancel` | 收 `reasonCode` + `stage`，返回预估退款；未配置退款比例时拒绝 |
| `GET /guide/income` | 改为读 `provider_settlements`，返回 gross/commission/net/status |
| `GET /patients` | 改为返回 profile 列表（`id, name, relation, isSelf, permissions`） |
| `POST /records/upload` | **废弃**，改走 `POST /upload-batches` + `POST /upload-batches/{id}/images` |

### 7.3 新增（按里程碑）

```
M1  GET/POST /patients        GET/POST /patients/{id}/authorizations
    DELETE /patients/{id}/authorizations/{authId}   POST /representative-verifications
M2  GET /packages             POST /orders/{id}/payments        GET /orders/{id}/payment-status
    POST /payments/callback/{channel}                POST /orders/{id}/family-payment-requests
    POST /family-payment-requests/{id}/pay           POST /orders/{id}/upgrade
    POST /orders/{id}/upgrade/confirm                POST /orders/{id}/provider-invitations
    POST /provider-invitations/{id}/accept|reject    GET /orders/pool
M3  POST /orders/{id}/checkin  POST /orders/{id}/checkin/manual  POST /orders/{id}/fulfillment-events
    POST /orders/{id}/visit-records                  POST /orders/{id}/instruction-notes
    POST /orders/{id}/medication-pickup-logs         POST /orders/{id}/completion-submit
    POST /orders/{id}/completion-confirm             POST /orders/{id}/complaints
    POST /orders/{id}/refund-requests                POST /orders/{id}/provider-replacement/confirm
M4  POST /upload-batches  POST /upload-batches/{id}/images  GET /upload-batches/{id}/recognition-result
    POST /upload-batches/{id}/confirm  GET /patients/{id}/records/pending
    PUT /records/{id}/metadata  POST /records/{id}/merge-images  POST /records/{id}/split-images
    POST /records/{id}/confirm  POST /visit-summaries/drafts  POST /visit-summaries/{id}/confirm-share
M5  POST /ai/conversations  POST /ai/conversations/{id}/messages
    POST /ai/health-candidates/{id}/confirm          GET/POST /patients/{id}/medication-plans
    PUT /medication-plans/{id}                       POST /medication-tasks/{id}/confirm-taken
    GET /patients/{id}/daily-reports                 POST /patients/{id}/risk-events/{id}/ack
```

---

## 8. 小程序改造清单（逐页面）

### 8.1 全局

| 文件 | 改动 |
|---|---|
| `app.json` | 新增页面见下表；tabBar 不变（首页/订单/我的） |
| `config.js` | 增 `feature` 开关（`payment`, `healthRecords`, `medication`, `dailyReport`），未配置时隐藏入口而不是报错 |
| `utils/api.js` | 端点按域拆分（`utils/api/order.js` 等 + `index.js` 汇总），保持 `request` 兼容 |
| `utils/store.js` | 收缩 demo 分支（D17）；`createOrder` 参数换新；新增 `pay/confirmCompletion` 等，只实现 api 分支 |
| `utils/presentation.js` | **新增状态映射表** `statusLabel/statusTone/statusAction`，替换 8 处硬编码（detail/orders/home/chat/service/square） |
| `utils/permissions.js` | 新：读取服务端 `actions` 决定按钮显隐（不再前端推断状态） |
| `components/` | 新增 `countdown`（支付倒计时）、`status-tag`、`upload-grid`（多图上传）、`stepper`（复用现有 choice-field 风格） |

### 8.2 页面

| 页面 | 现状 | 改动 |
|---|---|---|
| `pages/form` | 4 步 + 预算 + 3 复选 | 4 步保留，内容换：①服务对象（profile 选择 + 新增就诊人）②就诊信息（院区/科室/日期/约定时间/出发地/挂号状态）③套餐与授权（套餐卡含价格与包含项、摘要分享、代取药、陪诊师上传、指定陪诊师）④确认（金额明细 + 取消/退款规则 + 提交）；删除预算与复选 |
| `pages/detail` | 状态文案 + 5 个按钮 | 加：支付倒计时与"去支付/请家属代付"、状态时间轴（复用 events）、挂号进度、套餐与金额、完成确认、投诉入口、变更历史入口 |
| `pages/pay`（新） | — | 支付方式选择、代付请求、轮询 `payment-status`、结果页 |
| `pages/upgrade`（新） | — | 差价明细 + 确认 + 支付 |
| `pages/service` | 3 个按钮 | 改为履约工作台：打卡（GPS 失败→补录表单）、节点列表（按套餐裁剪）、医嘱记录、资料上传（需授权）、取药凭证、提交完成 |
| `pages/square` | 卡片 + 查看 | 加套餐/价格/预计收入/院区；邀请单标识 |
| `pages/orders` | 6 个前端筛选 | 筛选改 5 组（待接单/待支付/待服务/服务中/已完成+已取消），文案走 `presentation` |
| `pages/records` | 单选 1 张 | 多选 9 张、批次进度、状态标签（待确认/已归档）、待确认夹入口 |
| `pages/record-pending`（新） | — | 待确认列表、metadata 修正、合并/拆分、批量确认 |
| `pages/reminders` | 模板提醒 | 保留；增加"来自医嘱"的来源标注；用药入口另立 |
| `pages/medication`（新） | — | 计划列表/详情、今日任务、服药确认（仅本人）、版本冲突提示刷新 |
| `pages/reports`（新） | — | 日报列表与详情、风险事件查看与确认 |
| `pages/family` | 绑定中心 | 改为"家庭成员与授权"：关系列表 + 每个成员的权限勾选/撤回 + 代付授权 |
| `pages/me` | 7 个入口 | 加：健康日报、用药、授权管理、投诉记录；陪诊师侧加"结算" |
| `pages/income` | total/pending/settled | 改为结算列表（gross/commission/net/status），文案与口径对齐 |
| `pages/messages`（AI） | 本地会话 | 服务端会话（可选保留本地草稿）、健康候选确认、来源与免责提示 |
| `pages/chat` | 4s 轮询 | 首期保留；补"订单已结束"与新状态的映射 |
| `pages/login` | 已有协议缺失 | 加用户协议/隐私政策勾选（手册 §27 上线前要求） |

新增页面 7 个：`pay`、`upgrade`、`record-pending`、`medication`、`reports`、`authorizations`（或并入 family）、`complaint`。

---

## 9. 定时任务（无队列的简单实现）

新建 `app/jobs/`：

```
app/jobs/runner.py    while True: tick(now); sleep(job_tick_seconds)   # 独立进程：python -m app.jobs.runner
app/jobs/tasks/       invitation_expire.py / order_pay_timeout.py / family_pay_expire.py
                      late_arrival.py / rematch_timeout.py / completion_auto_confirm.py
                      medication_reminder.py / daily_report.py / notify_retry.py
```

约定（保证可重跑、可排查）：

1. 每个 task 签名 `run(db, now) -> int`，返回处理条数；**纯函数式**，便于单测。
2. 幂等靠 SQL 条件更新：`UPDATE ... WHERE status='X' AND deadline < :now`，命中 0 行即无事可做。
3. 每条任务写一条 `order_events` / `notification_jobs`，不另建"任务状态表"。
4. 失败只记日志 + `audit_logs`，不阻断其他任务；连续失败由监控告警（M6）。
5. 测试：`tests/test_jobs.py` 直接构造"已过期"数据后调用 `run(db, now)`，不依赖时间流逝。

---

## 10. 配置化与 fail-closed

手册第 26 章 14 项待配置，**不得写死**。实现方式：

| 参数 | 落点 | 未配置时行为 |
|---|---|---|
| 套餐价格、升级差价 | `service_package_versions.price_cents` | 下单返回 409「套餐价格尚未配置」 |
| 平台抽成 | `commission_rules.rate_bp` | 完成订单转结算时暂停，标记 `SETTLEMENT_BLOCKED` |
| 退款比例、出发/到场补偿 | `Settings.refund_*`（None） | 取消接口拒绝按比例计算，转客服人工处理 |
| 指定邀请时长 | `Settings.invite_ttl_minutes`（None） | 指定陪诊师功能关闭（前端隐藏入口） |
| 无单兜底时长 | `Settings.pool_fallback_minutes`（None） | 不自动转客服，仅保留人工入口 |
| 完成提醒提前量 | `Settings.completion_remind_minutes`（None） | 不发提醒，仍自动完成 |
| 订阅消息模板 | `Settings.wx_template_*` | 只发站内消息并记录 `skipped` |
| OCR / LLM 供应商 | `Settings.ocr_provider / ai_agent_url` | 识别结果置 `pending_manual`，不阻断上传 |

规则：`config.py` 增加 `require(*keys)` 帮助函数，在 production 启动时校验；`Settings` 对上述项默认 `None` 并在 `.env.example` 用注释标注"上线前必须配置"。

---

## 11. 测试与验证

### 11.1 后端（pytest）

| 文件 | 内容 |
|---|---|
| `tests/test_orders_api.py` | 改：新字段、九态迁移、非法迁移 409、改期版本快照 |
| `tests/test_payments_api.py`（新） | 创建支付幂等、金额不匹配拒绝、重复回调只记一次、迟到回调转退款 |
| `tests/test_matching_api.py`（新） | 并发接单只成功一次（现有 `accept_order` 条件更新回归）、邀请超时转广场 |
| `tests/test_patients_api.py`（新） | 授权校验、越权 403/404、撤回后立即阻断 |
| `tests/test_fulfillment_api.py`（新） | 打卡 gps/manual 分离、节点顺序、完成提交→24h 自动完成（调 `run(db,now)`） |
| `tests/test_health_records_api.py`（新） | 批次多图、待确认不可用于 AI、合并/拆分、就诊日期不许回填 |
| `tests/test_medication_api.py`（新） | 版本冲突、仅本人确认、三次提醒阶段 |
| `tests/test_jobs.py`（新） | 见 9.5 |
| `tests/test_records_api.py` | 改：上传路径改批次（保留签名 URL 用例） |

### 11.2 小程序（node --test）

| 文件 | 影响 |
|---|---|
| `tests/store.test.js` | 改：状态码、下单参数 |
| `tests/coordination.test.js`、`coordination-pages.test.js` | 改：见面地点 revision 逻辑保留，状态判断改 `actions` |
| `tests/upgrade.test.js` | 改：升级流程改为真实差价支付 |
| `tests/account*.test.js`、`bindings-ui.test.js` | 基本保留 |
| 新增 | `payment.test.js`、`fulfillment.test.js`、`records-batch.test.js`、`medication.test.js`、`authorization.test.js` |

> 注意：现有测试大量 `assert.match(source, /.../)` 直接断言源码字符串，重构页面会成批失败。建议 M0 顺手把"断言源码"改成"断言 `setData` 后的页面数据/调用序列"（已有 `account-pages.test.js` 的写法可参考），否则每次改文案都要改测试。

### 11.3 门禁

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest -q
cd ..; node --test --test-isolation=none tests/*.test.js
python tools/check-project.py
./tools/check-wxml.ps1
```

> 本次实测基线（2026-12-08）：后端 pytest **47 项全部通过**；小程序 Node 测试 **81 项通过**（10 个 suite）；`tools/check-project.py` 检查 46 个 JS/JSON 通过；`tools/check-wxml.ps1` 检查 20 个 WXML 结构通过。
> M0 后测试图片改写到工作区 `.pytest-records/`，不再依赖 `backend/tests/record_files/`，因此该环境限制已消除；`docs/miniapp/progress.md`、`test-report.md` 已同步为当前口径（见 P11）。

### 11.4 验收映射（手册 §24.2）

| 用例 | 落点 |
|---|---|
| AT-001/002/003/004 | `tests/test_payments_api.py` + `tests/test_jobs.py`（2h 关闭） |
| AT-005 | `test_orders_api.py::upgrade` |
| AT-006 | `test_visit_summaries`（未同意 → 陪诊师 403） |
| AT-007/008/009 | `test_health_records_api.py` |
| AT-010/011 | `test_fulfillment_api.py`（未授权上传 403；口头医嘱待确认） |
| AT-012/013/014 | `test_medication_api.py` + `test_jobs.py`（日报） |
| AT-015/016/017 | `test_jobs.py`（迟到 10/15/30、重匹配超时转客服） |
| AT-018 | `test_fulfillment_api.py::checkin_manual` |
| AT-019/020 | `test_fulfillment_api.py::completion` + `test_aftersale_api.py` |
| AT-021 | `test_payments_api.py::reject_hospital_fee`（无该接口即可） |
| AT-022/023/024 | `test_patients_api.py` + `test_medication_api.py` + `test_payments_api.py` |

---

## 12. 分阶段实施

### M0 修地基（2–3 天，无业务变更）——✅ 已完成

- [x] 迁移运行器 + 首批迁移（`app/core/migrations.py`、`app/migrations/v0001/v0002`）（P1）
- [x] 删 `services/family.py` + `routers/family.py` + `FamilyRelation/FamilyInvite`（P3）
- [x] 修时区（P4）、就诊日期（P5）、`elder/family` 残留（P12）
- [x] 抽 `states.py` / `money.py` / `timeutil.py`（`permissions.py` 随 M1 落地）
- [x] 目录入库 + `seed_catalog.py` + 审核脚本改读 DB（P2/P9/P6）
- [x] 更新 README / progress / test-report / decisions（P11）
- 验收：pytest 56 项、小程序 81 项、JS/JSON 46 个、WXML 20 个全部通过

### M1 就诊人与授权（3–5 天）——✅ 已完成

- [x] 建 `patient_profiles` / `family_authorizations`；迁移 `0003` 回填
- [x] `core/permissions.py` + `services/patients.py` + `routers/patients.py`
- [x] 订单/病历改挂 `patient_id`；下单走 `FAMILY_ORDER_CREATE` 校验
- [x] 小程序：form 第 1 步加"添加就诊人"、family 页改授权中心
- 验收：一个账号可为多位就诊人建单；无授权访问 403；绑定解除后权限立即消失

### M2 交易闭环（1.5–2 周，主线）——✅ 已完成

- [x] 套餐/价格版本/抽成规则；订单九态 + 金额分 + 版本快照（迁移 `0004`）
- [x] 支付适配器（mock 完整 + 微信骨架）、回调幂等、2h 关闭、家属代付 30min
- [x] 指定邀请 + 广场（有效期未配置时功能关闭）
- [x] 完成确认与结算（确认接口 + 24h 自动完成 + `provider_settlements`）
- [x] 小程序：form / detail / pay / orders / square / service 改版
- 验收：AT-001…006 通过；一笔订单从提交到 `WAIT_SERVICE`、再到 `COMPLETED + SETTLEMENT_INITIATED`
- 未做：套餐升级差价（M3）、真实微信支付（上线门禁）、投诉售后（M3）

### M3 履约与售后（1–1.5 周）——✅ 已完成

- [x] 打卡独立接口（gps/manual）、节点、取药凭证、完成提交/确认/自动完成
- [x] 套餐升级差价（独立支付 + 版本快照 + 结算按基础价 + 差价）
- [x] 迟到三档（10/15/30）+ 重新匹配 + 15 分钟转客服
- [x] 阶段退款：未出发全额；已出发/到达/服务中按【待配置】转售后，不编造比例
- [x] 投诉（`order_complaints`）与争议暂停结算
- [x] 小程序：service 打卡/凭证、detail 升级/重匹配/投诉、pay 差价支付
- 验收：AT-010…020 通过（AT-016/017 的**客服处理**部分由 M6 后台承接）
- 未做：客服工作台与投诉处理结果、结算状态流转（M6）

### M4 健康档案（1 周）——✅ 已完成

- [x] 批次多图上传（`upload_batches` / `record_images`）、待确认夹
- [x] 合并/拆分（按照片调整归属并递增版本）、确认归档（`verification_status`）
- [x] 识别适配器（无供应商时如实返回 `pending_manual`，不伪造字段）
- [x] 就诊日期必须由用户明确提供（`visit_date_provided`），杜绝上传时间冒充
- [x] 陪诊师订单授权上传 → 进入待确认夹
- [x] 小程序：病历多选上传、待确认资料页（改名/类型/日期、拆分、合并、归档）
- 验收：AT-007…010 通过
- 未做：真实 OCR/文档识别供应商接入

### M5 用药与家庭协同（1 周）——✅ 已完成

- [x] 用药计划/条目/任务（`version` 乐观锁，患者或 `FAMILY_MEDICATION_MANAGE` 维护）
- [x] 三档提醒（到点 / +30 / +60 通知家属）+ 仅本人确认服药、不推断漏服
- [x] 20:00 日报生成（重要动态才通知）、无动态也存档
- [x] 风险事件读取与确认（规则表留空，等专业审核）
- [x] 小程序：用药护理页、健康日报页
- 验收：AT-012…014、AT-022…023 通过
- 未做：订阅消息模板与真实推送、AI 会话服务端持久化（见下方遗留项）

### M6 运营与后台（按需，1–2 周）——✅ 已完成（管理端 Web 见 `admin-web/`）

- [x] `staff_role` 岗位与 `require_staff` 依赖（`scripts/grant_staff.py`）
- [x] `/admin/v1`：工作台、订单查询与详情、投诉处理、人工退款、结算状态、审计查询
- [x] 陪诊师审核、资质/培训/违规、医院目录 CRUD、价格版本与抽成、支付/退款流水、员工岗位
- [x] `audit_logs` 覆盖全部管理端写操作
- [x] 管理员 Web：`admin-web/`，8 个菜单，独立构建与测试
- [ ] 指标报表、监控告警、知识库维护界面
- [ ] AI 会话服务端持久化与健康记录候选（首期仍为本地会话 + 单轮代理）

### 建议的最小 PR 切片

1. `chore: 迁移运行器 + 首批迁移`
2. `refactor: states/permissions/timeutil + 修时区与就诊日期`
3. `feat: patient_profiles + family_authorizations`
4. `feat: packages & pricing + 订单金额快照`
5. `feat: payments(mock) + 2h 关闭 + 家属代付`
6. `feat: fulfillment checkin/nodes + completion confirm`
7. `feat: upload batches + pending folder`

---

## 13. 风险与边界

| 风险 | 说明 | 缓解 |
|---|---|---|
| 一次改太多 | 订单/支付/履约/档案同时动，回归面覆盖全部页面 | 按 M0–M5 串行；每阶段保持可运行 |
| 支付合规未定 | 手册附录 B 明确"资金流未核验不得真实收款" | 首期只用 `MockChannel`；微信支付配置就绪后切换，不改业务代码 |
| 状态码迁移波及 | 8 个页面 + 测试硬编码小写状态 | M0 一次性改完并补 `presentation.js` 映射，避免边改边留 |
| demo 分支腐化 | 双实现导致新功能只在 api 生效 | D17：demo 只保留目录与只读订单 |
| 测试断言源码 | 改文案即挂 | M0 改断言方式 |
| 后台缺位 | 审核/退款/投诉依赖脚本 | 明确运营 SOP + `scripts/` 兜底，M6 再补 Web |
| 医疗边界 | AI/医嘱措辞 | 所有 AI 输出带免责与 `safety_label`；医嘱记录只标"整理" |

---

## 附录 A 状态码映射（旧 → 新）

| 旧 | 新 | 说明 |
|---|---|---|
| `pending` | `WAIT_PROVIDER` | 待接单 |
| `accepted` | `WAIT_PAYMENT` | 已接单待支付（新增支付环节） |
| — | `WAIT_SERVICE` | 已支付待履约 |
| `serving` | `IN_SERVICE` | 服务中 |
| — | `PENDING_CONFIRM` | 待患者确认完成 |
| `completed` | `COMPLETED` | 已完成 |
| `cancelled` | `CANCELLED` | 已取消 |
| — | `AFTERSALE` | 售后处理中 |
| — | `DRAFT` | **不使用**（D3） |

## 附录 B 权限码与校验点

| 码 | 校验点 |
|---|---|
| `FAMILY_ORDER_CREATE` | `POST /orders`（actor 是就诊人本人或持该授权的家属） |
| `FAMILY_ORDER_PAY` | `POST /family-payment-requests`、`POST /family-payment-requests/{id}/pay` |
| `FAMILY_HEALTH_VIEW` | `GET /patients/{id}/records*`（只看授权范围） |
| `FAMILY_DAILY_REPORT` | `GET /patients/{id}/daily-reports` |
| `FAMILY_RISK_NOTICE` | 风险通知接收人计算 |
| `FAMILY_RECORD_MANAGE` | 批次确认、metadata 修正、合并/拆分 |
| `FAMILY_MEDICATION_MANAGE` | `PUT /medication-plans/{id}` |
| `FAMILY_AI_PROFILE_READ` | 首期不开放（入口不渲染） |

## 附录 C 待配置参数（不得写死）

`套餐价格`、`升级差价`、`抽成比例`、`四阶段退款比例`、`出发/到场补偿`、`指定邀请时长`、`无单兜底时长`、`完成提醒提前量`、`套餐标准时长`、`AI 风险规则与阈值`、`订阅消息模板 ID`、`微信商户参数`、`OCR/LLM 供应商`。

---

## 附：本次分析用的代码锚点

| 主题 | 文件:行 |
|---|---|
| 订单状态与预算 | `backend/app/models/business.py:98-127` |
| 建单校验 | `backend/app/services/orders.py:48-156` |
| 接单原子更新 | `backend/app/services/orders.py:216-227` |
| 时区不一致 | `backend/app/services/orders.py:22` / `backend/app/routers/orders.py:74` |
| 订单序列化与权限 | `backend/app/core/serialize.py:9-90` |
| 病历上传与就诊日期 | `backend/app/services/records.py:102-141`（`129`） |
| 目录与距离 | `backend/app/services/directory.py:73-89` |
| 陪诊师收入 | `backend/app/routers/guide.py:55-83` |
| 家庭关系（旧，已删） | `backend/app/services/record_grants.py` |
| 绑定与患者列表 | `backend/app/services/bindings.py:198-211` |
| 建表方式 | `backend/app/core/database.py:31-36` |
| 下单表单 | `miniprogram/pages/form/index.js:9-13,82-88` |
| 状态硬编码 | `miniprogram/pages/detail/index.wxml:6`、`pages/orders/index.js:4`、`pages/home/index.wxml:24`、`pages/chat/index.js:13` |
| demo 双分支 | `miniprogram/utils/store.js:6-15,189-224` |
| 现有业务复盘 | `docs/miniapp/business-details-review.md` |
