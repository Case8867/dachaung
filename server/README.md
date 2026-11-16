# 陪诊预约、聊天与 AI 接入服务

运行环境：Node.js 24.14 或更高的 24.x 版本。使用内置 HTTP、SQLite 和 fetch，无需 npm 安装。当前 Node 会提示 SQLite 的实验性状态。服务为单进程持久化版本，生产部署应为数据库目录备份并放在 HTTPS 反向代理之后。

## 本地准备

在 `D:\Project\innovate\wechat-miniprogram` 中执行：

```powershell
Copy-Item server/.env.example server/.env
Copy-Item server/directory.example.json server/directory.local.json
node --env-file=server/.env server/index.js
```

默认只监听 `127.0.0.1:8787`。`GET /api/v1/health` 可检查存活；其他业务接口必须登录。不要把 `.env`、真实名录和数据库放进小程序包或版本库。

## 配置项

| 配置 | 用途 |
| --- | --- |
| `WECHAT_APP_ID`、`WECHAT_APP_SECRET` | 服务端将微信临时 code 换取身份。AppID 应与项目配置一致 |
| `PHONE_LOOKUP_SECRET` | 手机号查询 HMAC 密钥，至少 32 字符；用于存储手机号哈希，不得下发到小程序 |
| `DIRECTORY_FILE` | 本地已核验医院、科室、医生、陪诊师、授权服务对象与可信角色名录的 JSON 路径，相对启动目录 |
| `TENCENT_MAP_KEY` | 可选腾讯位置服务 WebService key，用于逆地址解析与周边医院 POI |
| `AI_AGENT_URL` | 可选 HTTPS 智能体网关地址 |
| `AI_AGENT_TOKEN` | 可选网关 Bearer 凭证，只保存在服务器 |
| `DB_PATH` | 默认 `server/data/service.sqlite`，保存订单、会话、聊天与提醒 |
| `HOST`、`PORT` | 默认 `127.0.0.1:8787` |

## 医院、医生与陪诊师

`directory.example.json` 只说明字段，不可作为真实名录。将示例医院/医生替换为核验后的真实信息。地图仅返回地址、坐标和距离，不能提供科室、医生或号源；目录内医院以同名匹配保留稳定 ID，科室及医生来自核验名录。纯地图 POI 只展示地址，科室未核验时暂不开放预约。地图不可用时已核验目录仍可按城市使用。

定位页打开时会自动尝试获取一次当前位置；用户可随时输入城市或已核验医院名称。`GET /directory/search?q=...` 只搜索服务器已核验的医院目录，不返回未经验证的地图科室或号源；搜索结果最多 20 项。拒绝定位不会阻止手动搜索和省市区选择。

陪诊师须在 `guides` 中登记 `id`、`city`、`hospitalIds` 和 `reviewStatus: "approved"`。在可信服务端的 `users` 中配置已核验账号的身份映射：

```json
{"openid":"由服务端微信登录取得的身份","name":"陪诊师姓名","role":"guide","guideId":"guide-1"}
```

普通账号统一为 `role: "user"`，陪诊师为 `role: "guide"`。旧 `elder`／`family` 账号登录后会迁移为 `user`。用户通过已验证手机号或限时邀请码发现对方，再发起由目标方确认的单向绑定；确认后仅请求方可以为目标方创建预约。服务端从绑定关系生成可预约对象，不根据姓名或旧家庭名录推断授权。绑定不会共享病历、提醒或订单访问权限；病历接口仅支持 owner-only 空态／未配置响应。账号与角色配置只能由运营方在服务器维护；客户端不接收 openid，也不能自行赋权。修改名录后重启，账号重新登录以刷新身份；陪诊师状态每次请求复核。当前没有在线申请审核后台。

## AI 网关协议

服务端向 `AI_AGENT_URL` 发送 `POST` JSON：

```json
{"messages":[{"role":"system","content":"服务端配置的就医流程助手约束"},{"role":"user","content":"就诊前需要准备什么？"}]}
```

网关返回 `{"reply":"回复文字"}`。可将所选智能体平台的接口适配为此协议。服务端添加就医流程提示、校验消息角色/长度和限流，30 秒超时。未配置或调用失败会明确报错。开发模式在本地生成流程示例回复；该模式与服务端 AI 无关。病历不会自动加入 AI 上下文。

## 小程序连接

服务部署到可用的 HTTPS 地址后，将 `miniprogram/config.js` 改为 `mode: 'api'`，`baseUrl` 填 `https://你的域名/api/v1`。在微信平台配置 request 合法域名与定位隐私说明；通过“我的 → 微信身份登录”建立会话。不要将 map key、智能体凭证或 AppSecret 写进前端。

消息在服务端保存，聊天页在前台每 4 秒读取最近 200 条消息，离开页面停止轮询；发送带 clientId 以防重试重复。完成/取消的订单仅可读历史。全站业务按账号限流，登录另按连接 IP 限流；不会信任来自公网的 X-Forwarded-For。反向代理共用登录配额时应在代理层另行设置合理策略。

当前不提供真实支付结算、病历私有存储、订阅消息、后台审核或医院挂号。收入接口展示零值，不代表完成了结算系统。绑定请求、确认与撤销已由服务端提供；手机号校验和邀请码图片生成需要微信凭证配置。AI、地图、微信登录、两台真机的实际联调仍需配置后验证。

产品名称候选为“安程医伴”。微信公众平台是否可注册尚未人工核验，发布前必须在平台人工核名；当前文档不表示名称已确认未注册。

## 检查

```powershell
node --test --test-isolation=none tests/api.test.js tests/store.test.js tests/upgrade.test.js tests/server.test.js tests/ui.test.js
python tools/http-smoke.py
```

测试仅使用本地临时数据库、合成身份和替代外部服务的响应，不会创建真实预约或发送外部聊天消息。
