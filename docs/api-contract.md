# 小程序与后端接口契约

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

原有接口见上表，新增接口见下文；标为“预留”的方法在 `api.js` 已声明，但页面尚未开放完整流程。后端响应字段变更时，优先在 `utils/store.js` 做适配，避免页面各自理解接口差异。


## 本次新增接口与参考服务

`server/` 已提供 Node.js 24 + SQLite 参考服务。新增陪诊/聊天/目录能力可运行；原有病历存储、家庭邀请、真实结算仍需专门后端，参考服务对未接入能力返回明确错误或空态。

| 方法与路径 | 请求 / 返回 |
| --- | --- |
| GET /patients | 本人和已授权服务对象 `{id,name}`；本人固定 id=`self` |
| POST /auth/logout | 撤销当前会话 |
| GET /location/reverse | `latitude,longitude` GCJ-02；返回 `{city,district}` |
| GET /directory/hospitals | `city,latitude?,longitude?`；返回 `{id,name,city,address,departments[],distanceText?,notice?}[]` |
| GET /directory/search | `q` 城市或已核验医院名；返回城市和医院建议项 `{id,type,city,label,address}`，最多 20 项 |
| GET /directory/doctors | `hospitalId,department?`；返回 `{id,name,title,hospitalId,department}[]` |
| GET /directory/guides | `city,hospitalId?`；仅已审核且覆盖医院的陪诊师 |
| GET /conversations | 当前用户参与的订单会话 `{id,title,subtitle,status}[]` |
| GET /orders/{id}/chat | 最近200条，时间正序 `{id,content,senderName,at,mine}[]` |
| POST /orders/{id}/chat | `{content:1..1000字,clientId:1..100字}`；以订单+发送人+clientId去重，返回消息 |
| POST /agent/reply | `{messages:[{role:"user|assistant",content}]}`；最近最多20条、总55KB，返回 `{reply,demo:false}` |

创建订单现在要求 `patientId,hospitalId,department,visitAt,serviceItems,budgetMin,budgetMax`，可选 `doctorId,guideId,notes`。服务端从可信目录重建 `patientName,hospital,doctorName,guideName,city`，不信任前端传入姓名或角色；时间为未来有效北京时间。科室和医生须属于当前医院；陪诊师须覆盖该院并已审核。未指定陪诊师的公开订单仅向覆盖该院的已审核陪诊师脱敏展示。

定向预约提交后、陪诊师确认前即可沟通；公开订单要接单后才建立双方会话。仅订单发起账号及指定/接单陪诊师可读写聊天。已完成和已取消订单只读。接单用SQLite条件更新保证只成功一次，聊天发送在SQLite唯一键上去重。客户端前台4秒轮询，离开页停止。客户端切换账号或城市时丢弃旧请求结果。

地图只提供POI，未核验的医院科室保持为空且不能预约；与运营名录匹配的医院保留稳定ID及真实核验科室。地图故障时可降级展示当地核验名录并附 `notice`。医生信息与陪诊预约不代表医院号源或挂号成功。AI经服务端网关接入，凭证不下发；未配置返回503，上游故障返回502。参考服务不将病历自动发送给AI。
