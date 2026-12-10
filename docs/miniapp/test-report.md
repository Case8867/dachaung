# 改动验证记录 · 2026-12-08（M0–M6，2026-12-10 更新至 M7.2.1）

## 运行方式

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
# MySQL 用例（需要真实实例，见 docs/m7/mysql-8.4-verification.md）
$env:MYSQL_TEST_URL='mysql+pymysql://root:@127.0.0.1:3307/ancheng_verify?charset=utf8mb4'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider

cd ..
node --test --test-isolation=none tests/*.test.js
python tools/check-project.py
./tools/check-wxml.ps1
python backend\.venv\Scripts\python.exe tools\mysql-compat-check.py
python backend\.venv\Scripts\python.exe tools\check-data-integrity.py --url sqlite:///…
python tools\check-repo-hygiene.py
```

## 本次结果

| 套件 | 结果 |
|---|---|
| 后端 pytest（含 MySQL 8.4） | **181 项通过，1 项跳过** |
| 后端 pytest（默认 SQLite） | **168 项通过，14 项跳过**（13 项 MySQL 用例 + 1 项依赖 mysqldump 的用例） |
| 小程序 Node 测试 | **92 项通过**，14 个 suite |
| `tools/check-project.py` | JS/JSON **54 个文件通过** |
| `tools/check-wxml.ps1` | WXML 结构 **24 个文件通过** |
| `tools/mysql-compat-check.py` | 52 张表 / 9 个迁移，**0 个硬错误** |
| `tools/check-data-integrity.py` | MySQL 迁移库 0 个硬问题，1 条历史订单警告 |
| `tools/check-repo-hygiene.py` | 跟踪文件通过（提交后 668+） |

> 管理端（`admin-web/`）另有 22 项 vitest、`vue-tsc` 与 `vite build`，见 [docs/admin/test-report.md](../admin/test-report.md)。
>
> 2026-12-10 修复：`test_medication_api.py` 用 `utcnow().replace(hour=…)` 构造"今天"，在北京时间 00:00–08:00 会算成前一天导致偶发失败；已改为按 `today_local()` 构造本地时间。业务代码本来就是按本地日期计算，无需改动。
>
> 2026-12-10（M7.2）新增：`test_migration_compat.py`、`test_refund_state.py`、`test_settlement_payout.py`、`test_backup.py`、`test_data_integrity.py`、`test_startup_policy.py`、`test_mysql_integrity.py`（MySQL 门禁）。
>
> 2026-12-10（M7.2.1）新增：`test_mysql_concurrency.py`（7 项，真实 MySQL 8.4.3 执行）；修复并发退款超额缺陷；`test_mysql_integrity.py` 增加并发迁移互斥与迁移中断恢复用例，共 6 项。
>
> 2026-12-10（M7.2.2）新增：`test_storage.py`、`test_downloads_api.py`、`test_storage_migration.py`、`test_ops.py`、`test_amap.py`、`test_ai_tools.py`；迁移 0010/0011；MySQL 套件 13 项全过。

## 新增/更新的后端用例

- `test_core_units.py`：金额整数分、状态机、未确认资料状态、时间解析、迁移运行器。
- `test_records_api.py`：上传必须带 `visitDate`、不得晚于今天。
- `test_directory_api.py`：院区/科室/渠道、推荐医院。
- `test_patients_api.py` / `test_bindings_api.py`：档案、授权即时生效、绑定默认授权与撤回。
- `test_orders_api.py`：建单→接单→支付→到院→完成→确认→评价；取消退款；2 小时关闭。
- `test_payments_api.py`：支付幂等、回调去重、代付权限与过期、迟到回调退款。
- `test_matching_api.py`：指定邀请接受/拒绝/超时与功能开关。
- `test_fulfillment_api.py`：GPS 打卡与人工补录、取药凭证、升级差价与结算、阶段取消、投诉、迟到与重匹配。
- `test_jobs.py`：六个业务任务 + 用药任务/提醒/日报，幂等与自动完成结算金额。
- `test_health_records_api.py`：批次分组归档、缺少就诊日期拒绝确认、拆分/合并、家属只读/越权写拒绝、陪诊师订单授权上传。
- `test_medication_api.py`：计划版本冲突与权限、任务生成幂等、三档提醒、仅本人确认服药、日报 20:00 与重要动态、风险确认。
- `test_admin_api.py`：员工岗位门禁、订单列表不返回健康字段、投诉处理与审计、人工退款上限与部分退款、结算状态、审计查询。

## 新增/更新的小程序用例

- `api` / `store` / `coordination*` / `redesign`：九态与套餐化下单。
- `patients-ui` / `fulfillment-ui` / `records-batch-ui` / `medication-ui`：就诊人与授权、打卡/升级/投诉/取药、批次上传与待确认归档、用药任务与日报的接口映射与 demo 拒写。

## 未验证边界

- 微信支付、OCR、大模型、订阅消息未接入真实供应商；`WechatPayChannel` 仅有骨架。
- 未在 MySQL 上执行迁移；目录三表重建在 MySQL 上尚未实测。
- 未使用微信开发者工具编译 WXML/WXSS，未做模拟器或真机联调。
- 管理端 Web 界面不在本仓库，仅有 `/admin/v1` 接口与审计数据。
