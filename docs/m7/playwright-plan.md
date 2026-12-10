# Playwright 自动化测试方案（M7.2.1）

日期：2026-12-10
结论：**管理端 Web 有必要引入 Playwright；原生小程序不能混用同一套方案**，需单独用微信开发者工具自动化或真机测试。

---

## 1. 必要性评估

| 维度 | 判断 |
|---|---|
| 管理端已有 vitest | 只覆盖 api client、权限守卫、少量组件（jsdom），无法验证真实路由、Element Plus 交互、真实后端 |
| 管理端是关键路径 | 审核、退款、结算、改价、更换陪诊师，误操作代价高 |
| 越权风险 | 前端菜单隐藏不等于后端拦截，需要真实浏览器 + 真实接口验证 403 页面行为 |
| 回归成本 | 8 个菜单、5 类岗位，手工回归约 1–2 小时/次 |

结论：值得投入，首期覆盖 **7 条主路径 + 1 组越权矩阵**。

## 2. 与小程序测试的边界

| | 管理端 Web | 原生小程序 |
|---|---|---|
| 技术 | Playwright（Chromium） | 微信开发者工具自动化（`miniprogram-automator`）或真机 |
| 运行环境 | Node + 浏览器 | 微信开发者工具 CLI / 真机 |
| 登录 | 手机号+密码（真实后端） | 微信登录（需 mock 或测试号） |
| 网络 | 直连 FastAPI | 需配置合法域名或开发者工具"不校验域名" |
| 结论 | 同一套 Playwright 只测管理端 | **单独流水线**，不与 Web 混跑 |

## 3. 首期场景

| 编号 | 场景 | 断言 |
|---|---|---|
| E2E-01 | admin 登录 → 工作台数据 | 统计卡来自真实接口，非 0 时与 DB 对账 |
| E2E-02 | 五类岗位菜单可见性 | 财务看不到医院目录；审计只看到系统管理 |
| E2E-03 | 越权直达 URL | support 打开 `/finance` → 无权页（后端也返回 403） |
| E2E-04 | 订单筛选与详情 | 关键字/状态筛选；详情含时间轴、支付、退款，且无病历字段 |
| E2E-05 | 陪诊师审核 | 缺城市/医院 → 报错；补齐后通过，状态变 approved |
| E2E-06 | 投诉处理 | 待处理 → 填写结论 → 已处理；审计出现 `complaint.resolve` |
| E2E-07 | 退款与结算 | 超额退款报错；未登记出款不能结算；登记出款后可结算 |
| E2E-08 | 人工更换陪诊师 | 提交申请 → 订单仍原陪诊师；用户确认后切换，订单号不变 |

## 4. 工程结构

```
admin-web/e2e/
  playwright.config.ts
  fixtures/
    auth.ts            # 各岗位 storageState
    seed.ts            # 通过 API 造订单/投诉/结算
  pages/
    LoginPage.ts
    OrdersPage.ts
    OrderDetailPage.ts
    ProvidersPage.ts
    FinancePage.ts
    SystemPage.ts
  specs/
    auth-and-roles.spec.ts
    orders.spec.ts
    providers.spec.ts
    after-sales.spec.ts
    finance.spec.ts
    replacement.spec.ts
    audit.spec.ts
```

## 5. 数据与账号策略

- 每个岗位一个测试账号（`seed_staff` 脚本或测试专用 API）；
- 测试库必须是**独立 MySQL/SQLite**，禁止连开发/生产；
- 用 API 造数（下单、支付 mock、完成、投诉），UI 只做被验证的操作；
- 每条用例独立数据（订单号带随机后缀），避免顺序依赖；
- 测试结束不删库，靠独立库/容器回收。

## 6. CI 流水线

```yaml
jobs:
  e2e:
    services:
      mysql: mysql:8.4
    steps:
      - 启动 FastAPI（uvicorn）与 jobs（--once 或后台）
      - 跑迁移 + seed + grant_staff
      - cd admin-web && npm ci && npx playwright install --with-deps chromium
      - npx playwright test
      - 上传 trace/video（失败时）
```

管理端构建产物用 `vite preview` 或直接 `npm run dev`；推荐 preview + 代理到测试后端。

## 7. 稳定性策略

- 禁止 `waitForTimeout`，用元素可见/网络响应等待；
- 登录态复用 `storageState`，不重复登录；
- 对金额、状态用 `data-testid` 定位，不用中文文本（文案会改）；
- 失败重试 1 次，保留 trace；
- 每个 spec 独立浏览器上下文。

## 8. 小程序测试方案（单独）

| 层级 | 方案 |
|---|---|
| 逻辑/接口 | 现有 Node 测试（mock wx）继续保留 |
| 页面自动化 | 微信开发者工具 CLI + `miniprogram-automator`（需 CI 安装开发者工具，Windows/macOS） |
| 真机 | 每次发版前按清单人工执行：建档、授权、代付、下单、抢单、升级、打卡、上传、用药提醒、完成、投诉退款 |
| 支付 | 真机必须用 mock 通道或沙箱，禁止生产商户号 |

## 9. 实施顺序

1. 先补 `data-testid` 与测试账号 seed 脚本；
2. 落地 E2E-02/03/07（权限与钱相关）优先；
3. 再补 E2E-04/05/06/08；
4. 接入 CI（可先用 GitHub Actions 的 MySQL 服务）；
5. 小程序自动化另行立项，不与 Web 共用流水线。
