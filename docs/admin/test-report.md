# 管理端测试与验收记录

日期：2026-12-09

## 运行方式

```powershell
# 后端（含管理端补充接口）
cd backend; .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider

# 管理端
cd admin-web
npm install
npm run typecheck
npm test
npm run build
```

## 本次结果

| 套件 | 结果 |
|---|---|
| 后端 pytest | **116 项通过** |
| 管理端 vitest | **19 项通过**（5 个文件） |
| 管理端 `vue-tsc --noEmit` | 通过（无输出） |
| 管理端 `vite build` | 通过，产物在 `dist/` |
| 小程序 Node 测试 | 92 项通过 |
| `tools/check-project.py` | 54 个 JS/JSON 通过 |
| `tools/check-wxml.ps1` | 24 个 WXML 通过 |

构建环境注意：esbuild 需要可写的临时目录，本机把 `TMP`/`TEMP` 指到
`admin-web/.tmp` 后再运行 `npm run build` / `npm test`，否则会出现
`Access is denied`（这是环境限制，不是工程问题）。

## 管理端用例覆盖

- `src/api/client.test.ts`：信封解析、query 拼接、Bearer 头、错误消息透传、401 清会话并广播事件、网络失败提示。
- `src/stores/auth.test.ts`：员工登录保存岗位；非员工账号被拒绝并清 token；退出后岗位一并清空。
- `src/router/guard.test.ts`：未登录跳登录并带 redirect；客服访问财务被拦到无权页；财务可进财务、不可进医院目录；失效会话回到登录。
- `src/utils/format.test.ts`：整数分展示、元转分（拒绝超过两位小数，避免 1.005 浮点误差）、北京时间展示、状态标签映射。
- `src/views/PackagesView.test.ts`：价格版本与历史版本同时展示；财务看不到"新增价格版本"但能新增抽成；接口报错时展示错误而不是编造价格。

## 后端新增用例（`tests/test_admin_console_api.py`）

- 工作台计数来自真实查询（今日订单、待接单、待审核陪诊师）。
- 订单列表关键字/分页、详情含时间轴/人员变更/支付/退款/投诉，且**不含 patientId 与健康资料字段**。
- 人工更换陪诊师：提交申请后订单仍为原陪诊师；用户确认后才切换并写 `order.replacement.confirm` 审计；重复申请 409；重复确认 409。
- 陪诊师：待审核列表、未设置城市/医院时审核通过被拒、通过后状态同步；资质录入与审核；培训、违规记录。
- 医院目录：城市/医院/院区/科室/渠道增删改，公开目录立即可见；财务无权写目录。
- 套餐：新增价格版本后旧版本失效，历史订单金额快照不变；抽成新增与重复 409；运营无权改抽成。
- 财务：支付流水、退款流水按订单筛选；员工岗位调整（管理员）、自我降级 422、客服无权调整；`system-info` 不含密钥。
- 越权矩阵：审计不能退款、客服不能看结算、财务不能处理投诉、客服不能看审计。
- 敏感接口不存在：`/admin/records`、`/admin/ai/conversations` 等返回 401/404。

## 未验证边界

- 管理端未做浏览器端到端（E2E）测试，也未在真实浏览器里手工点检；只有 jsdom 组件/逻辑测试与构建验证。
- 未接真实微信支付，财务流水来自 mock 通道。
- 生产构建拆包后 `element-plus` chunk 约 949 KB（gzip 306 KB），首屏可接受；后续可改按需引入。
