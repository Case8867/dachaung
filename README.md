# 安程医伴微信小程序 + 运营管理后台

产品名称候选为“安程医伴”。微信公众平台名称注册状态尚未核验，发布前需人工核名；不得据此认定名称可注册或未被注册。小程序源码位于 `miniprogram/`，后端位于 `backend/`，管理员 Web 位于 `admin-web/`，AppID 以 `project.config.json` 为准。

## 目录

```
miniprogram/        原生小程序（24 个页面、自定义 tabBar）
admin-web/          管理员 Web（Vue 3 + Vite + TS + Element Plus，独立工程）
backend/            FastAPI + SQLAlchemy 后端（SQLite 开发 / MySQL 生产）
  app/core/         配置、鉴权、状态机、金额、时间、迁移、权限、审计、序列化
  app/models/       账号、业务、目录、就诊人与授权、套餐价格、支付、履约、健康档案、用药、后台
  app/services/     领域服务（订单、支付、目录、病历、档案批次、用药、日报、结算、后台、目录维护、陪诊师审核……）
  app/routers/      REST 接口（/api/v1 业务 + /api/v1/admin 后台），统一信封
  app/migrations/   编号迁移（create_all 之后执行；生产关自动建表也能补齐）
  app/jobs/         定时任务进程（python -m app.jobs.runner）
  data/             directory.json（目录导入源）、本地上传图片
  scripts/          init_db、seed、seed_catalog、seed_pricing、approve_guide、grant_staff、verify_frontend
docs/               业务复盘、决策记录、改造方案、管理端接口审查与验证记录
tests/              小程序 Node 测试（mock wx 跑页面与 store 行为）
```

## 本地运行

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\init_db.py     # 建表 + 迁移 + 导入目录 + 套餐定义
.\.venv\Scripts\python.exe scripts\seed_pricing.py --normal 199 --full 399 --commission 12
.\.venv\Scripts\python.exe scripts\seed.py        # 可选：演示账号与订单
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m app.jobs.runner     # 另开一个进程跑超时/自动完成
```

`--normal/--full` 与 `--commission` 是【待配置】的商业参数，脚本要求显式传值，代码里没有默认价格；未配置价格时下单会返回 409。

小程序 `miniprogram/config.js` 默认 `mode: 'api'`，指向 `http://127.0.0.1:8000/api/v1`；在微信开发者工具勾选“不校验合法域名”后可直接联调。`mode: 'demo'` 仍保留本地示例流程，但**新功能只实现 api 分支**，demo 仅用于无服务演示目录与最小闭环。

演示账号（`scripts/seed.py`）：普通用户 `13800138000` / `Demo@12345`，陪诊师 `13700137000` / `Demo@12345`。演示密码仅用于本地。

## 后端接口约定

- 统一信封 `{"code": 0, "message": "ok", "data": ...}`；失败时 `code` 为 HTTP 状态码。
- 数据库列 `snake_case`，接口字段 `camelCase`；金额一律整数分（`*_cents`）。
- 时间为北京时间 `YYYY-MM-DD HH:mm` 出入参，库内存 UTC；解析统一走 `app/core/timeutil.py`。
- 订单主状态见 `app/core/states.py`（手册 9 态）；支付、挂号、结算状态是独立列，不挤在 `status` 里。
- 目录（医院/院区/科室/挂号渠道/陪诊师）运行时读数据库，`backend/data/directory.json` 只是导入源；改目录后重跑 `scripts/seed_catalog.py`。
- 支付：`PAYMENT_CHANNEL=mock` 时客户端拿到 `mockCallback` 回传 `/payments/callback/mock` 即可完成闭环；`wechat` 通道仅有骨架，生产校验会强制要求它，因此真实收款前必须先实现并核验资金流。
- 定时任务：邀请/代付超时、未支付关闭、迟到与重匹配、完成自动确认、用药任务与三档提醒、20:00 日报，都在 `app/jobs`，测试直接给时间调用 `tick()`。
- 健康档案：`/upload-batches` 上传照片 → 按报告分组调用 `/upload-batches/{id}/confirm` → 待确认夹补日期/类型 → `/records/{id}/confirm` 归档；就诊日期必须由用户填写。
- 后台：`/api/v1/admin/*` 需要 `users.staff_role`（用 `scripts/grant_staff.py` 设置）；写操作全部落 `audit_logs`；订单接口默认不返回病历、AI 对话与健康档案。

## 管理后台（admin-web）

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\init_db.py
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
# 给一个已注册账号开岗位（admin/operator/support/finance/auditor）
.\.venv\Scripts\python.exe scripts\grant_staff.py <user_id> --role admin

cd admin-web
npm install
npm run dev      # http://127.0.0.1:5173 ，/api 代理到 127.0.0.1:8000
```

8 个菜单：工作台、订单管理、陪诊师管理、医院目录、套餐与价格、售后管理、财务管理、系统管理。
前端菜单按岗位过滤，**接口仍由后端 `require_staff` 校验**；改价只能新增版本，退款只走原渠道并校验余额，争议订单不自动结算，人工更换陪诊师需用户在小程序确认。详见 [admin-web/README.md](admin-web/README.md)。

## M7 上线准备

当前完成 **M7.1 审查**与 **M7.2 数据库兼容性/迁移安全**；真实支付仍未接入（等待资金模式确认）。

- [上线风险报告](docs/m7/2026-12-09-launch-risk-report.md)
- [微信支付资金模式选择说明](docs/m7/wechat-pay-fund-flow-decision.md)（**待经营主体与陪诊师签约形式确认**）
- [MySQL 迁移验证报告](docs/m7/mysql-migration-verification.md) / [数据库修复记录](docs/m7/database-fix-record.md)
- [备份恢复演练报告](docs/m7/backup-restore-drill.md)
- [生产条件差距表](docs/m7/production-gap-matrix.md) / [分阶段实施计划](docs/m7/phased-plan.md)

### 数据库迁移（生产发布流程）

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\db_migrate.py status
.\.venv\Scripts\python.exe scripts\db_migrate.py upgrade --backup --backup-dir D:\backups
# 生产启动不再自动迁移（RUN_MIGRATIONS_ON_STARTUP 在 production 下无效）
```

```powershell
# 可复现的检查
backend\.venv\Scripts\python.exe tools\mysql-compat-check.py
backend\.venv\Scripts\python.exe tools\check-data-integrity.py --url sqlite:///…
python tools\check-repo-hygiene.py
```

已知阻塞：`WechatPayChannel` 三个方法均为 503；MySQL 8.4 尚未实测（本机缺 VC++ 运行库、Docker 不可用、外网下载被 TLS 拦截），SQLite 上的空库/存量/幂等/备份恢复已实测。

## 验证

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
node --test --test-isolation=none tests/*.test.js
python tools/check-project.py
./tools/check-wxml.ps1

cd admin-web
npm run typecheck
npm test
npm run build
```

当前结果与逐项说明见 [docs/miniapp/test-report.md](docs/miniapp/test-report.md) 与 [docs/admin/test-report.md](docs/admin/test-report.md)；改造方案见 [docs/analysis/2026-12-08-manual-v1-gap-and-change-plan.md](docs/analysis/2026-12-08-manual-v1-gap-and-change-plan.md)，接口审查见 [docs/admin/2026-12-09-admin-api-review.md](docs/admin/2026-12-09-admin-api-review.md)。

## 尚未完成（上线门禁）

- 微信支付通道只有接口骨架（`WechatPayChannel`），必须实现 JSAPI 下单/验签/退款并核验资金流后才能真实收款。
- 订阅消息、OCR/文档识别、大模型知识库未接入：日报/提醒只写站内消息，识别结果如实返回"待人工确认"。
- 风险规则与知识库需专业审核后录入；首期不自动产出风险等级。
- 管理端未做浏览器 E2E 与真机联调；指标报表、监控告警、AI 会话服务端持久化仍未实现。
- 生产库迁移与部署未验证；未做微信开发者工具编译与真机联调。
