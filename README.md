# 安程医伴微信小程序

产品名称候选为“安程医伴”。微信公众平台名称注册状态尚未核验，发布前需人工核名；不得据此认定名称可注册或未被注册。小程序源码位于 `miniprogram/`，AppID 以 `project.config.json` 为准。

## 本次改动

- 深青绿主色、深色文字、清晰边框和实色选中项，增强按钮与内容辨识度。
- “消息”改为“AI 助手”：可发文字、选择常用问题、查看本机会话历史，同时进入陪诊师聊天。
- 业务表单使用原生滚轮选择：服务对象、医院、科室、医生、陪诊师、预算、协助事项、提醒与评价；病历标题使用列表选择。聊天保留文字与常用语。
- 新增主动定位、手动省市区选择、当地医院/医生与陪诊师列表。拒绝定位仍可使用手选城市；医院切换清空原科室/医生，城市切换清空原医院。
- 陪诊师工作台支持定向预约、待接单、履约和订单聊天；用户可从订单或 AI 助手进入聊天。
- 普通账号统一为“用户”，微信手机号由服务端验证后用于账号匹配。绑定需目标方确认，授予请求方单向代目标方预约权限；病历和提醒仍只对本人开放。
- 病历分享入口与客户端授权调用已移除；病历存储服务仍未配置。

## 直接体验

默认 `miniprogram/config.js` 为 `mode: 'demo'`，使用设备本地示例流程；切换至 `mode: 'api'` 才会请求已配置的服务端。工作台可切换“用户”与“陪诊师”。定位、城市/医院搜索和省市区手动选择可用于浏览目录；真实跨账号预约和聊天需连接服务并使用有效账号。

## 连接服务

小程序连接独立后端工程 [../backend](../backend/README.md)。Node.js 24 + SQLite 服务支持微信登录、可信角色、预约、单向绑定、订单权限、持久化聊天，以及可配置的 AI 智能体和腾讯地图代理。技术说明、启动配置与接口契约分别见后端 [README](../backend/README.md) 和 [API 文档](../backend/docs/api-contract.md)。

手机号验证需配置 `PHONE_LOOKUP_SECRET` 和微信服务端凭证。尚未提供真实 AI/地图账号，默认不会调用这些服务。连接前设置实际 HTTPS 地址、微信合法域名和定位隐私指引。上线前需完成安卓/iPhone、定位授权、真实微信登录、智能体及双设备聊天联调。当前没有部署或发布。

## 验证

```powershell
node --test --test-isolation=none tests/api.test.js tests/store.test.js tests/upgrade.test.js tests/ui.test.js tests/bindings-ui.test.js
python tools/check-project.py
./tools/check-wxml.ps1
```

后端集成测试与 HTTP 冒烟检查在 `D:\Project\innovate\backend` 执行 `npm test` 和 `npm run smoke`。

`tools/check-project.py --compiler-dir <微信工具内的 wcc-exec 目录>` 可额外调用官方 WXML/WXSS 编译器。完整验证记录见 [docs/miniapp/test-report.md](docs/miniapp/test-report.md)。
