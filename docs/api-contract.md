# 小程序与后端接口契约

基础地址：`https://<正式域名>/api/v1`。客户端入口为 `miniprogram/utils/api.js`；页面只调用 `utils/store.js`。所有响应为 `{ "code": 0, "message": "ok", "data": ... }`，非零 `code` 需返回可展示的 `message`。HTTP 401 表示会话失效，403 表示无权限，409 表示状态冲突，422 表示参数错误。列表当前期望直接返回数组，后端分页前须同步修改客户端。

除登录外，请求携带 `Authorization: Bearer <sessionToken>`。`POST /auth/wechat` 接收 `{ "code": "wx.login 返回的临时 code" }`，后端向微信换取身份并创建短时会话，返回 `{ "token": "短时会话凭证", "role": "user|guide" }`。旧的 `elder`、`family` 账号统一映射为 `user`。不要把 `openid` 返回给客户端或接受客户端传来的 `openid` 作为身份依据。角色由后端管理和审核；开发模式的工作台切换不得用于生产权限判断。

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
| `POST /account/phone` | 验证并保存手机号查询哈希 | `{code}`，返回 `{verified,maskedPhone}`；服务端向微信验证号码，原始号码不返回 |
| `POST /bindings/lookup-phone` | 按已验证手机号查找用户 | `{phone}`，只返回 `{id,name}` |
| `GET /bindings` | 查看绑定请求与关系 | `{incoming,outgoing}` |
| `POST /bindings` | 发起单向绑定请求 | `{targetId}`；目标方确认后仅请求方可替目标方预约 |
| `POST /bindings/invites` | 生成 15 分钟邀请 | 返回一次性 `{token,qrBase64,expiresAt}` |
| `POST /bindings/invites/redeem` | 兑换邀请 | `{token}`，只识别目标账号，不自动建立绑定 |
| `POST /bindings/{id}/accept` | 确认收到的请求 | 返回更新后的绑定 |
| `POST /bindings/{id}/reject` | 拒绝收到的请求 | 返回更新后的绑定 |
| `POST /bindings/{id}/revoke` | 撤销参与的绑定 | 返回更新后的绑定 |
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
- 每个接口重复校验字段、订单归属、导医审核状态和绑定代预约授权。`patientId` 只能指向本人或有效出向绑定目标；仅传姓名不能获得代预约权限。导医广场不得暴露电话、完整病历或其他非履约必要信息。
- 病历接口始终按当前账号 owner-only 隔离；绑定不授予病历访问权，客户端不提供病历分享入口或授权调用。病历服务未配置时返回空态／明确错误，不开放共享权限。
- 金额、结算、评价、提醒和消息都以可信服务端状态为准。禁止把真实健康资料发给未审批的 AI 服务；AI 输出须保留来源和人工核对流程。
- 服务端制定请求幂等、分页、会话刷新、隐私告知、数据留存与删除策略；上线前完成越权、并发接单、弱网、上传失败和撤权测试。

后端响应字段变更时，优先在 `utils/store.js` 做适配，避免页面各自理解接口差异。手机号查找依赖服务端 `PHONE_LOOKUP_SECRET`，缺失时拒绝绑定操作。


## 本次新增接口与参考服务

`server/` 已提供 Node.js 24 + SQLite 参考服务。陪诊、绑定、聊天和目录能力可运行；病历存储与真实结算仍需专门后端，参考服务对未接入能力返回明确错误或空态。所有非陪诊师账号为 `user`，陪诊师为 `guide`。产品名称候选为“安程医伴”，微信公众平台是否可注册须发布前人工核名，当前没有声称已核实可用。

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
