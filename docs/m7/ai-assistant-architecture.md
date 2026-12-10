# AI 助手技术架构设计（M7.2.2）

日期：2026-12-10
状态：**设计 + 可测试骨架**，未接真实大模型，未向任何第三方发送患者数据。

---

## 1. 分层

```
小程序 / 管理端
      │  （未来）POST /ai/chat
      ▼
AIOrchestrator  app/services/llm.py
  ├─ LLMProvider（可替换：OpenAI/通义/豆包/本地模型/NotConfigured）
  └─ 工具层 app/services/ai_tools.py
        ├─ search_hospitals          → directory（MySQL 正式目录）
        ├─ get_hospital_detail       → directory
        ├─ get_departments           → directory
        ├─ get_health_records        → records + 家庭授权校验（只回元数据）
        └─ create_appointment_draft  → 只生成草稿，不写订单
```

## 2. LLMProvider 接口

```python
class LLMProvider(Protocol):
    name: str
    def complete(self, messages: list[dict], tools: list[dict]) -> dict: ...
```

返回约定：`{"tool": "工具名", "arguments": {...}, "content": "..."}` 或 `{"content": "..."}`。

- 默认实现 `NotConfiguredProvider` 返回 503，**没有配置就不产生外部请求**；
- 未来接入时在 provider 内做超时、重试、限流与脱敏；
- 供应商密钥只放后端环境变量（`AI_PROVIDER`、`AI_API_KEY` 等），不下发客户端。

## 3. 工具契约（已实现）

| 工具 | 输入 | 输出 | 权限 |
|---|---|---|---|
| `search_hospitals` | query, city | 医院 id/名称/城市/地址（仅 active） | 公开目录 |
| `get_hospital_detail` | hospitalId | 医院 + 院区 + 挂号渠道 | 公开目录 |
| `get_departments` | branchId | 科室列表 | 公开目录 |
| `get_health_records` | patientId | 资料元数据（无文件字节） | 本人 / 家庭 `FAMILY_HEALTH_VIEW` |
| `create_appointment_draft` | hospitalId, department, visitDate | `status=DRAFT`、`requiresUserConfirmation=true` | 登录用户 |

关键实现：

- `get_health_records` 复用 `resolve_patient` + `permissions.has_permission`，越权直接 403；
- `create_appointment_draft` **不写库**，返回体没有 `orderId`，有测试断言订单数不变；
- 未知工具名在 orchestrator 层拒绝（模型不能调用退款、改价等未授权工具）。

## 4. 安全与合规

| 约束 | 落地方式 |
|---|---|
| 不向第三方发送真实健康数据 | 未配置 provider 时完全不发；工具结果默认只在本地使用；接入前需脱敏/最小化评审 |
| 不替代医生诊断 | 系统提示明确"只提供健康知识与就诊流程辅助" |
| 不改用药方案 | 工具层没有写用药计划的工具 |
| 不自动下单/支付 | 只有草稿工具，必须用户确认；下单仍是患者端既有流程 |
| 权限校验 | 所有健康数据工具走现有授权；AI 不是新的权限后门 |
| 可审计 | 未来接入时记录 `ai_call`（用户、工具、结果摘要），不记录病历正文 |

## 5. 未来接入步骤

1. 新增 `AIOrchestrator` HTTP 路由（登录 + 频率限制）；
2. 选择供应商并实现 provider（超时 10s、失败降级为固定话术）；
3. 配置"是否允许发送健康数据"开关，默认关闭；开启前做数据最小化（只发标题/日期，不发图片）；
4. 增加对话持久化表（用户可删除）；
5. 审核规则引擎（风险提醒）独立于 LLM，规则需专业审核后入库。

## 6. 本阶段已交付

- `app/services/llm.py`（协议 + 未配置降级 + 工具编排）；
- `app/services/ai_tools.py`（5 个工具 + 权限校验 + 草稿）；
- 测试：`tests/test_ai_tools.py`（权限、草稿不落单、未知工具拒绝、未配置 503）。
