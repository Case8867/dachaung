# 小程序与后端接口契约（待后端实现）

基础地址：`https://<正式域名>/api/v1`。客户端入口为 `miniprogram/utils/api.js`；页面只调用 `utils/store.js`。所有响应为 `{ "code": 0, "message": "ok", "data": ... }`，非零 `code` 需返回可展示的 `message`。HTTP 401 表示会话失效，403 表示无权限，409 表示状态冲突，422 表示参数错误。列表当前期望直接返回数组，后端分页前须同步修改客户端。

除登录外，请求携带 `Authorization: Bearer <sessionToken>`。`POST /auth/wechat` 接收 `{ "code": "wx.login 返回的临时 code" }`，后端向微信换取身份并创建短时会话，返回 `{ "token": "短时会话凭证", "role": "elder|family|guide" }`。不要把 `openid` 返回给客户端或接受客户端传来的 `openid` 作为身份依据。角色由后端管理和审核，演示模式的角色切换不得用于生产权限判断。会话过期与刷新策略需要后端确定。

## 端点

| 方法与路径 | 当前用途 | 请求 / `data` 关键字段 |
|---|---|---|
| `GET /orders` | 我的订单、首页 | 数组 `Order[]`，按就诊时间排序 |
| `GET /orders/available` | 导医订单广场 | 仅待接单且脱敏的 `Order[]` |
| `POST /orders` | 发布陪诊单 | `patientId?`, `patientName`, `hospital`, `department`, `visitAt`, `serviceItems[]`, `notes`, `budgetMin`, `budgetMax`；返回 `Order` |
| `GET /orders/{id}` | 订单详情与时间线 | `Order`，仅有权用户可读 |
| `PATCH /orders/{id}` | 调整订单，预留 | 可编辑字段由状态和角色决定 |
| `POST /orders/{id}/accept` | 导医接单 | 返回更新后的 `Order` |
| `POST /orders/{id}/cancel` | 取消订单 | `{reason}`；返回更新后的 `Order` |
| `POST /orders/{id}/events` | 履约节点 | `{title}`；返回更新后的 `Order` |
| `POST /orders/{id}/review` | 用户评价 | `{rating: 3..5, content}`；返回更新后的 `Order` |
| `GET /records` | 病历列表 | 有权查看的 `MedicalRecord[]` |
| `GET /records/{id}` | 病历详情 | `MedicalRecord`，预览链接短时有效 |
| `POST /records/upload` | 病历图片上传 | `multipart/form-data`，图片字段 `file`，文本字段 `title`，不超过 10 MB；返回 `MedicalRecord`。当前仅本人上传入口开放 |
| `POST /records/{id}/grants` | 分享单份病历 | `{recipientId, expiresInDays: 7}`；返回授权记录 |
| `POST /grants/{id}/revoke` | 撤销资料访问，预留 | 返回更新后的授权记录 |
| `GET /family` | 家庭成员列表 | `FamilyMember[]`，仅已确认关系可作为服务对象或接收人 |
| `POST /family/invitations` | 邀请家庭成员，预留 | 后端应生成不可猜测、短时邀请记录 |
| `GET /reminders` | 提醒列表 | `Reminder[]` |
| `POST /reminders` | 新建提醒 | `{title, content, remindAt}`；返回 `Reminder` |
| `POST /reminders/{id}/complete` | 完成/恢复提醒 | 返回更新后的 `Reminder`；后端需定义切换语义 |
| `GET /messages` | 站内消息 | `Message[]`，`target` 应为安全的小程序内部路径 |
| `GET /guide/profile` | 导医简历 | `{name, area, experience, reviewStatus}` |
| `PATCH /guide/profile` | 编辑导医简历，预留 | 后端需重新触发审核 |
| `GET /guide/income` | 导医收入 | `{total, pending, settled, items[]}`，当前展示单位元 |
| `GET /guide/reviews` | 导医评价 | `{rating, count, items[]}` |

`Order` 至少包含：`id`, `patientName`, `hospital`, `department`, `visitAt`（北京时间 `YYYY-MM-DD HH:mm`，后端存 UTC）, `serviceItems[]`, `budgetMin`, `budgetMax`（当前 UI 展示整数元）, `notes`, `status`, `guideName`, `events[]`。`status` 只允许 `pending`, `accepted`, `serving`, `completed`, `cancelled`；`events[]` 项为 `{title, at, by}`。`MedicalRecord` 至少含 `id`, `title`, `patientName`, `hospital`, `recordDate`, `previewUrl?`。正式金额存储应使用整数分，API 与 UI 的元/分转换须在联调时固定并测试。

## 后端必须负责

- `POST /orders/{id}/accept` 使用事务或条件更新，保证并发只能有一名导医成功；重复提交使用幂等键或去重策略。状态变更和审计事件同一事务保存。
- 每个接口重复校验字段、订单归属、导医审核状态、家庭代办授权和病历分享授权。`patientId` 只能指向已授权长者；仅传姓名不能获得代办权限。导医广场不得暴露电话、完整病历或其他非履约必要信息。
- 病历图片存私有存储，校验类型、大小和内容安全，预览只给短时授权链接。资料分享按人、按份、按期限授权，可撤销并审计；到期后拒绝访问。
- 金额、结算、评价、提醒和消息都以可信服务端状态为准。禁止把真实健康资料发给未审批的 AI 服务；AI 输出须保留来源和人工核对流程。
- 服务端制定请求幂等、分页、会话刷新、隐私告知、数据留存与删除策略；上线前完成越权、并发接单、弱网、上传失败和撤权测试。

当前小程序已调用的路径均在上表；标为“预留”的方法在 `api.js` 已声明，但页面尚未开放完整流程。后端响应字段变更时，优先在 `utils/store.js` 做适配，避免页面各自理解接口差异。
