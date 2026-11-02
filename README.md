# 安心陪诊微信小程序

这是独立的微信小程序工程，源码位于 `miniprogram/`，后端接口契约位于 `docs/api-contract.md`。原 HTML 原型保存在上一级目录的 `docs/miniapp/prototype/`，不参与小程序打包。

## 导入

1. 在微信开发者工具中导入 `D:\Project\innovate\wechat-miniprogram`，项目类型选择“小程序”。
2. `project.config.json` 已填入项目 AppID `wx360098685f10a0ed`。导入后确认开发者工具显示的是这个 AppID。
3. 默认 `miniprogram/config.js` 为 `mode: 'demo'`：可浏览合成数据并测试本机订单、接单、提醒和评价流程。演示角色切换不代表真实身份或权限；请勿在演示模式输入真实病历或个人信息。
4. 后端完成 `docs/api-contract.md` 后，把 `mode` 改为 `api`、`baseUrl` 改为实际 HTTPS 域名，并在微信公众平台配置合法 request/uploadFile 域名。不要把密钥写入小程序。
5. 在“我的”点击“微信身份登录”。后端通过 `wx.login` 的临时 code 建立会话，返回角色及短时 token。此后所有数据以服务端为准。

## 已实现范围

原生四项 tabBar 与 17 个页面：长者/家属/导医首页、订单列表/发布/详情/服务记录、消息、病历列表/详情/分享、提醒、家庭关系、评价、订单广场、导医简历/收入/评价。原型的“服务时间线”和“提醒编辑”已经并入对应业务页。

多人同步、真实身份授权、导医审核、云端病历存储、结算、订阅消息、AI 摘要与管理后台需要后端和平台配置；当前演示模式不会产生这些真实业务结果。

## 检查

```powershell
node --test --test-isolation=none tests/api.test.js tests/store.test.js
python C:\Users\zhuho\.codex\skills\launch-wechat-miniprogram\scripts\validate_miniprogram_artifacts.py D:\Project\innovate\wechat-miniprogram
```

`tools/make-tab-icons.ps1` 生成原生 tabBar 的本地 PNG 资源；资源已随工程保存，日常导入无需运行该脚本。
