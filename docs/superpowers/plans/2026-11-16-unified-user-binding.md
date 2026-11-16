# 统一用户账号与单向绑定实现计划

> **执行说明：** 按任务逐项实现。本计划中的步骤使用复选框跟踪。

**目标：** 将长者端和家属端合并为统一用户端，增加需双方确认的单向绑定与代预约能力，保持病历仅本人可见，并将产品名称改为“安程医伴”。

**架构：** 服务端使用 SQLite 持久化普通用户、手机号索引、绑定关系和限时邀请码；所有代预约权限在服务端校验。小程序通过绑定中心调用 API，预约对象来自本人和本人已获授权的绑定目标；陪诊师角色继续独立。

**技术栈：** 微信小程序原生 WXML/WXSS/JavaScript，Node.js 24 内置 HTTP、SQLite 与 fetch，`node:test`。

**设计说明：** [统一用户账号与单向家庭绑定设计](../specs/2026-11-16-unified-user-binding-design.md)

## 全局约束

- 所有非陪诊师账号使用 `user`；`guide` 继续独立。
- A 发起且 B 确认后，只允许 A 为 B 预约；反向权限需要 B 另发请求。
- 代预约订单仍属于创建订单的账号；病历和提醒不因绑定而共享。
- 手机号使用 HMAC-SHA-256 查询哈希；缺少 `PHONE_LOOKUP_SECRET` 时拒绝手机号绑定。
- 邀请码只能使用一次，15 分钟后过期；二维码不得直接建立绑定。
- 不新增病历分享路径或病历上传存储。
- 医疗陪诊业务名改为“安程医伴”；微信公众平台的名称可用性必须在发布前人工核验，代码不能证明名称未被注册。

---

### 任务 1：账号持久化、旧角色兼容与微信手机号服务

**文件：**
- 修改：`server/database.js`，新增账号、手机号哈希、绑定关系和邀请码表。
- 修改：`server/providers.js`，封装微信手机号 code 兑换、访问令牌缓存与小程序码生成。
- 修改：`server/service.js`，登录时持久化普通账号并把 `elder`/`family` 映射为 `user`；手机号保存前由服务端验证。
- 修改：`server/README.md`，说明 `PHONE_LOOKUP_SECRET` 和微信凭证用途。
- 测试：`tests/server.test.js`，验证角色映射及手机号服务注入。

**接口约定：** `POST /account/phone` 接受 `{code}`，服务端使用微信 `getuserphonenumber` 换取号码并保存 HMAC 哈希；成功返回 `{verified:true, maskedPhone}`。数据库账号以稳定 user ID 为主键，不保存手机号明文。

- [x] **步骤 1：先添加失败测试。** 登录四种配置身份时，普通账号响应角色均为 `user`，陪诊师仍是 `guide`；手机号服务只保存哈希，不返回明文。
- [x] **步骤 2：运行测试确认失败。** 执行 `node --test tests/server.test.js`，预期新增断言因角色映射、表结构和端点未实现而失败。
- [x] **步骤 3：实现账号迁移及 provider。** 在 `openDatabase` 创建 `users(id,name,role,phone_hash)`、`bindings(id,requester_id,target_id,state,created_at,updated_at)`、`binding_invites(token_hash,owner_id,expires,used_at)`，为绑定方向和邀请码哈希建立索引；登录 upsert 账号并规范化角色。微信凭证通过服务端 access token 缓存调用，失败返回明确 4xx/5xx `ServiceError`，禁止把凭证或手机号写入日志。
- [x] **步骤 4：运行测试确认通过。** 再执行 `node --test tests/server.test.js`，预期既有登录、订单和 AI 测试通过，新增角色与手机号验证测试通过。
- [x] **步骤 5：检查差异。** 执行 `git diff --check` 并检查无密钥或手机号日志。

### 任务 2：单向绑定服务端 API

**文件：**
- 修改：`server/service.js`，增加手机号查找、邀请生成／兑换、绑定请求列表、接受／拒绝／撤销。
- 修改：`server/providers.js`，为微信小程序码调用提供测试替身入口。
- 测试：`tests/server.test.js`，覆盖绑定状态机、隐私、方向和限流。

**接口约定：** `POST /bindings/lookup-phone` 接受 `{phone}`，只匹配已验证号码，返回最少的 `{id,name}`；`POST /bindings` 接受 `{targetId}` 并创建待处理请求；`GET /bindings` 返回 `{incoming,outgoing}`；`POST /bindings/:id/accept`、`POST /bindings/:id/reject`、`POST /bindings/:id/revoke` 更新状态。`POST /bindings/invites` 为当前用户创建 15 分钟邀请码并返回 `{token,qrBase64,expiresAt}`；`POST /bindings/invites/redeem` 接受 `{token}`、一次性消费邀请码并返回目标 `{id,name}`，之后仍需单独创建绑定请求。

- [x] **步骤 1：写状态机失败测试。** 测试用户 A 查找 B、创建待处理请求、B 接受后 A 的关系为有效而 B 的反向列表为空；另测拒绝、撤销、重复请求、自绑、陌生用户操作拒绝和限流。
- [x] **步骤 2：写邀请失败测试。** 使用可控时钟验证邀请码只能兑换一次、15 分钟后失效且不能被其他 token 猜中；验证生成二维码调用微信 provider 并只返回图像数据及有效期。
- [x] **步骤 3：运行测试确认失败。** 执行 `node --test tests/server.test.js`，预期绑定接口返回 404 或断言失败。
- [x] **步骤 4：实现服务端状态机。** 每个路由都从会话取当前 user ID；检查目标账号存在、非本人、非陪诊师；同方向不能重复存在待处理／有效关系；仅目标方可接受／拒绝，仅任一关系参与方可撤销；手机号查找和绑定相关操作使用账号级限流。邀请码只保存 HMAC 哈希，兑换时原子标记使用时间。
- [x] **步骤 5：运行测试确认通过。** 执行 `node --test tests/server.test.js`，预期各状态、权限、过期和一次性使用断言通过。

### 任务 3：小程序绑定中心与扫码流程

**文件：**
- 修改：`miniprogram/utils/api.js`、`miniprogram/utils/store.js`，增加绑定 API 与状态访问。
- 修改：`miniprogram/pages/family/index.js`、`index.wxml`、`index.wxss`、`index.json`，改造为统一绑定中心。
- 修改：`miniprogram/app.json`，让邀请二维码进入绑定中心并支持 scene 参数。
- 测试：新增 `tests/bindings-ui.test.js`，验证视图模型映射和动作调用；`tests/ui.test.js` 继续覆盖异步请求隔离。

**接口约定：** store 暴露 `listBindings()`、`lookupBindingPhone(phone)`、`createBinding(targetId)`、`createBindingInvite()`、`redeemBindingInvite(token)`、`respondBinding(id, action)`。小程序用 `wx.scanCode` 读取二维码 scene；微信 `getPhoneNumber` 事件中的 code 交由服务端验证。

- [x] **步骤 1：写失败测试。** 验证来访请求、已发请求、有效关系分别进入对应列表；手机号查找结果只有确认后才创建请求；邀请码兑换只选中目标、不自动绑定。
- [x] **步骤 2：运行新增测试确认失败。** 执行 `node --test tests/bindings-ui.test.js`，预期 store 方法不存在。
- [x] **步骤 3：添加 API/store 方法。** API 层只传输微信 code、目标 ID、邀请码和输入手机号；store 负责统一请求及 demo/API 模式的数据来源。
- [x] **步骤 4：改造绑定中心。** 页面提供手机号绑定、微信手机号授权、扫码、展示本人的限时码、接收请求的接受／拒绝、出向请求状态和有效关系撤销；所有动作显示加载与错误反馈，手机号仅显示脱敏结果。
- [x] **步骤 5：运行测试与 WXML 检查。** 执行 `node --test tests/bindings-ui.test.js tests/ui.test.js` 和 `./tools/check-wxml.ps1`，预期测试通过且模板编译无错误。

### 任务 4：代预约授权与账号隔离

**文件：**
- 修改：`server/service.js`，让 `/patients` 返回本人和有效出向绑定目标；预约必须基于服务端绑定授权。
- 修改：`miniprogram/pages/form/index.js`、`index.wxml`，统一选择本人或绑定对象。
- 修改：`miniprogram/utils/store.js`，移除 `family`/`elder` 专属预约分支，保持订单创建者归属。
- 测试：`tests/server.test.js`、`tests/store.test.js`。

- [x] **步骤 1：写失败测试。** A 可为 B 创建订单；B 不能为 A 创建订单，除非 B 另发并获确认的反向请求；无关用户不能使用 B 的 ID；客户端伪造 `patientName` 不生效；订单 owner 仍是 A。
- [x] **步骤 2：运行测试确认失败。** 执行 `node --test tests/server.test.js tests/store.test.js`，预期新权限断言失败。
- [x] **步骤 3：实现服务端患者授权。** `patients(user)` 返回 `self` 和 requester 指向当前 target 的 active 绑定；`POST /orders` 重新从 users 表取得患者名，只接受本人或有效出向绑定对象。绝不根据客户端角色或姓名推断授权。
- [x] **步骤 4：统一预约表单。** 使用服务端患者列表；只有一个服务对象时默认选中；无绑定对象时仍可预约本人；移除按 `family` 角色过滤患者的逻辑。
- [x] **步骤 5：运行回归测试。** 执行 `node --test tests/server.test.js tests/store.test.js tests/upgrade.test.js`，预期普通用户、陪诊师和现有订单流程均通过。

### 任务 5：统一身份界面、病例私有边界与新名称

**文件：**
- 修改：`miniprogram/app.js`、`miniprogram/pages/home/index.js`、`miniprogram/pages/home/index.wxml`、`miniprogram/pages/me/index.js`、`miniprogram/pages/me/index.wxml`，统一普通用户角色和文案。
- 修改：`miniprogram/pages/records/index.wxml`、`miniprogram/pages/record-detail/index.js`、`miniprogram/pages/record-detail/index.wxml`、`miniprogram/app.json`，移除分享入口和路由。
- 删除：`miniprogram/pages/share/index.js`、`index.wxml`、`index.wxss`、`index.json`；从 API/store 移除 `createGrant`、`revokeGrant`。
- 修改：`miniprogram/pages/**` 面向用户的 WXML 和 toast，清除本机模拟、演示身份、合成数据提示；保留后台错误提示及纯技术文档中的运行模式说明。
- 修改：产品标题与提示中的“安心陪诊”改为“安程医伴”，至少覆盖 `miniprogram/app.json`、AI 系统提示、`README.md` 和用户可见页面。
- 修改：`docs/api-contract.md`、`server/README.md`、`docs/miniapp/progress.md`、`docs/miniapp/change-design.md`，更新身份、绑定、病历边界与产品名称说明。
- 测试：新增或更新 `tests/ui.test.js` 和 `tests/api.test.js`，验证旧角色映射、分享调用移除及统一文案。

- [x] **步骤 1：写失败测试。** 测试旧 `elder`/`family` 存储值启动后显示 `user`；病历页面没有分享入口；API 模块不暴露病历授权方法；用户可见 WXML 不包含“本机模拟”“仅本机”等注解。
- [x] **步骤 2：运行测试确认失败。** 执行 `node --test tests/ui.test.js tests/api.test.js`，预期新增断言失败。
- [x] **步骤 3：统一身份与品牌。** 把旧本地 `demoRole` 迁移为 `user` 或 `guide`；首页和“我的”不再区分长者／家属；统一产品标题为“安程医伴”。不改变业务示例数据，只清理明确的本机演示提示和样例标签。
- [x] **步骤 4：移除分享能力入口。** 删除分享页文件和路由，移除 record detail 分享按钮及客户端授权方法；服务端病历接口保持 owner-only 的空态／未配置行为，不新增共享权限。
- [x] **步骤 5：更新 API 与运行文档。** 删除旧 `/family/invitations`、病历 grants 预留约定，记录新绑定 API 和 `PHONE_LOOKUP_SECRET`；说明微信公众平台需人工核验“安程医伴”的名称可用性。
- [x] **步骤 6：运行聚焦测试。** 执行 `node --test tests/ui.test.js tests/api.test.js tests/store.test.js tests/upgrade.test.js`，预期全部通过。

### 任务 6：全量验证与文档收尾

**文件：**
- 修改：`README.md` 与 `docs/miniapp/test-report.md`，反映已实现内容、真实微信能力的配置前提和验证边界。

- [x] **步骤 1：运行全部 Node 测试。** 执行 `node --test --test-isolation=none tests/api.test.js tests/store.test.js tests/upgrade.test.js tests/server.test.js tests/ui.test.js tests/bindings-ui.test.js`，结果 41 项通过、0 失败。
- [x] **步骤 2：运行项目和模板校验。** 执行 `python tools/check-project.py`、`./tools/check-wxml.ps1`、`python tools/http-smoke.py`，结果分别为 37 scripts、19 WXML files 和 HTTP smoke 全部通过。
- [x] **步骤 3：检查敏感和旧文案。** 扫描确认产品代码无旧品牌、用户可见本机模拟/合成数据标注、病历 grants 客户端方法或旧 `/family/invitations` 接口；设计/计划文档中的历史约束说明保留。
- [x] **步骤 4：审阅最终差异。** `git diff --check` 通过；差异仅涉及 README、测试报告及本任务的计划/进度/报告文件，未发现凭证或手机号明文。
- [x] **步骤 5：提交文档与验证报告。** 全量验证通过后提交 README、测试报告、计划更新、进度与 Task 6 报告。
