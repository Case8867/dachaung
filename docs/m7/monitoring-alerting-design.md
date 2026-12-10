# 监控与告警设计方案（M7.2.1）

日期：2026-12-10
状态：**设计稿**，本阶段未接入真实监控系统（无指标端点、无告警通道）。目标是在 M7.5 前落地。

---

## 1. 总体结构

```
FastAPI / jobs ──(prometheus_client /metrics)──► Prometheus ──► Alertmanager ──► 企业微信/短信/电话
      │                                              │
      └──(结构化 JSON 日志)──► Loki/ELK ──► 日志告警     └──► Grafana 看板
MySQL ──(mysqld_exporter / 云监控)──► Prometheus
备份任务 ──(脚本退出码 + 心跳)──► Pushgateway / 健康检查端点
```

推荐最小组合：Prometheus + Alertmanager + Grafana；云上可用托管版（腾讯云监控/阿里云 ARMS）。**不要**在没有指标端点的情况下只靠日志 grep。

## 2. 指标清单

### 2.1 API（FastAPI 中间件埋点）

| 指标 | 类型 | 标签 | 告警 |
|---|---|---|---|
| `http_requests_total` | counter | method, route, status | 5xx 率 > 1% 持续 5 分钟 |
| `http_request_duration_seconds` | histogram | route | P95 > 2s 持续 10 分钟 |
| `http_inflight_requests` | gauge | — | 长时间 > 50 |
| `app_unhandled_errors_total` | counter | — | > 0 立即告警 |

### 2.2 数据库

| 指标 | 来源 | 告警 |
|---|---|---|
| 连接池等待/超时 | SQLAlchemy pool 事件 | 等待 > 0 持续 2 分钟 |
| `mysql_up` | mysqld_exporter | == 0 1 分钟 |
| 慢查询数 | MySQL slow log / exporter | 5 分钟 > 10 |
| 磁盘使用率 | node/exporter | > 80% |

### 2.3 业务（Prometheus 自定义 gauge 或定时 SQL 巡检）

| 指标 | 计算 | 告警阈值 |
|---|---|---|
| `orders_waiting_payment_expired` | `WAIT_PAYMENT` 且 `pay_deadline_at < now()` 超过 10 分钟 | > 0 |
| `payments_stuck_paying` | `PAYING` 且 `created_at < now()-15min` | > 0 |
| `payment_callbacks_late_total` | `payment_callbacks.late = 1` 增量 | 1 小时 > 0（重点） |
| `refunds_pending_over_24h` | `refunds.status='REFUND_PENDING'` 且 `created_at < now()-24h` | > 0 |
| `orders_completed_without_settlement` | `orders.status='COMPLETED'` 且无 `provider_settlements` 且超过 10 分钟 | > 0 |
| `settlements_unpaid_over_7d` | `provider_settlements.payout_status='UNPAID'` 且 `initiated_at < now()-7d` | > 0 |
| `disputes_paused_over_72h` | `orders.settlement_status LIKE 'PAUSED%'` 超过 72h | > 0 |
| `uploads_failed_total` | 上传接口 4xx/5xx | 5 分钟 > 5 |

对应 SQL 可直接复用到 `tools/check-data-integrity.py` 的巡检模式。

### 2.4 定时任务

| 指标 | 说明 |
|---|---|
| `jobs_last_success_timestamp` | 每次 tick 成功后写 `job_heartbeats` 表并暴露 |
| `jobs_failed_total{task}` | `tick` 返回 `-1` 时 +1 |
| `jobs_tick_duration_seconds` | 单轮耗时 |

**心跳表建议**（M7.5 迁移）：

```sql
CREATE TABLE job_heartbeats (
  name VARCHAR(64) PRIMARY KEY,
  last_started_at DATETIME NOT NULL,
  last_finished_at DATETIME NULL,
  last_result VARCHAR(32) NOT NULL DEFAULT '',
  consecutive_failures INT NOT NULL DEFAULT 0
);
```

告警：`now() - last_finished_at > 3 * JOB_TICK_SECONDS`。

### 2.5 备份

| 指标 | 说明 |
|---|---|
| `backup_last_success_timestamp` | 备份脚本成功后写入文件/推送 Pushgateway |
| `backup_duration_seconds` | 超过 1 小时告警 |
| 备份文件年龄 | > 26 小时告警（日备） |

## 3. 日志规范

- JSON 结构：`ts, level, logger, requestId, route, status, durationMs, userIdHash, errorCode`；
- **禁止**记录：手机号明文、身份证、病历内容、签名 URL、token、支付密钥；
- 手机号如需关联，使用 `PHONE_LOOKUP_SECRET` 的 HMAC 前 8 位；
- 保留：应用日志 30 天，审计日志按合规要求（≥ 6 个月）。

## 4. 告警分级与通道

| 级别 | 场景 | 通道 | 响应 |
|---|---|---|---|
| P0 | 支付回调持续失败、数据库不可用、备份连续失败 | 电话 + 企业微信 | 15 分钟内 |
| P1 | 退款挂起、结算缺失、任务 10 分钟未跑 | 企业微信 | 1 小时 |
| P2 | 5xx 率升高、慢查询、磁盘 80% | 企业微信/邮件 | 当日 |

## 5. 落地顺序

1. 加 `/metrics` 与请求中间件（1 天）；
2. 部署 Prometheus + Grafana + Alertmanager（或云托管），先接 4 个核心告警；
3. 任务心跳表 + 备份心跳（1 天）；
4. 业务巡检 SQL 转为定时任务/导出指标（2 天）；
5. 日志结构化与脱敏（2 天）。

## 6. 本阶段已具备的基础

- 任务失败会打异常日志（M7.2）；
- `tools/check-data-integrity.py` 可在发布后/定时巡检（17 条规则）；
- 迁移失败写 `migration_failures`，可用于发布门禁；
- 备份脚本返回非 0，可被 CI/定时任务捕获。

**尚未具备**：指标端点、告警通道、看板、心跳表。
