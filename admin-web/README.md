# 管理后台（admin-web）

独立的管理员 Web 工程：Vue 3 + Vite + TypeScript + Element Plus。
只调用后端已有的 `/api/v1/admin/*` 与登录接口，不包含任何 Mock 数据。

## 本地启动

```powershell
# 1) 后端（另开终端）
cd backend
.\.venv\Scripts\python.exe scripts\init_db.py
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000

# 2) 准备一个员工账号（普通账号 + 岗位）
#    先用小程序/接口注册手机号，再执行：
.\.venv\Scripts\python.exe scripts\grant_staff.py <user_id> --role admin

# 3) 管理端
cd admin-web
npm install
npm run dev        # http://127.0.0.1:5173 ，/api 已代理到 127.0.0.1:8000
```

生产构建：

```powershell
cd admin-web
npm run build      # 产物在 dist/，交给 Nginx 托管并把 /api 反代到 FastAPI
npm run typecheck  # vue-tsc 类型检查
npm test           # vitest 页面与逻辑测试
```

## 页面与权限

菜单在前端按 `staffRole` 过滤，但**只作为提示**；每个接口都由后端
`require_staff(...)` 再次校验，越权请求返回 403。

| 菜单 | 路由 | 允许岗位 |
|---|---|---|
| 工作台 | `/` | 全部员工 |
| 订单管理 | `/orders`、`/orders/:id` | admin / operator / support / finance |
| 陪诊师管理 | `/providers` | admin / operator / support（写操作仅 admin/operator） |
| 医院目录 | `/directory` | admin / operator |
| 套餐与价格 | `/packages` | admin / operator（改价）/ finance（抽成） |
| 售后管理 | `/after-sales` | admin / operator / support |
| 财务管理 | `/finance` | admin / finance |
| 系统管理 | `/system` | admin / auditor |

## 关键业务约束的落点

- **金额**：界面输入按元展示，提交前统一 `Math.round(元 × 100)` 转整数分；展示统一 `¥x.xx`。
- **改价**：只能"新增价格版本"，旧版本由后端自动置为失效；历史订单的
  `amount_cents` 与套餐版本快照不变（后端测试 `test_price_versions_do_not_touch_history`）。
- **退款**：金额与原因必填，后端校验「已收 − 已退」上限并只走原支付渠道。
- **争议订单**：售后订单的结算被标记为暂停，财务不能直接改成已结算（后端校验）。
- **更换陪诊师**：客服只发起申请，患者在小程序确认后才生效；订单号保持不变。
- **敏感资料**：后台没有任何病历正文、AI 对话、健康档案读取接口；订单列表也不返回患者 ID。
- **审计**：所有写操作由后端写入 `audit_logs`（操作人、岗位、动作、对象、原因、结果）。

## 目录

```
src/api/        请求封装与全部后台接口的类型定义
src/stores/     登录态与岗位判断
src/router/     路由与守卫（guard 单独导出便于测试）
src/views/      8 个菜单页面 + 登录 + 无权访问
src/utils/      金额/时间/状态映射
src/test/       vitest 环境（内存 localStorage、ResizeObserver 桩）
```

## 未包含

- 不新建 Node SSR 服务、不使用 Mock 数据。
- 不做知识库、医生端、医院支付等首期范围外功能。
- 未接入真实微信支付；财务页面展示的是后端真实流水（当前为 mock 通道）。
