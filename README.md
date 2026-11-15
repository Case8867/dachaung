# 安心陪诊微信小程序

在微信开发者工具中导入 `D:\Project\innovate\wechat-miniprogram`，源码位于 `miniprogram/`。AppID 以 `project.config.json` 为准。

## 本次改动

- 深青绿主色、深色文字、清晰边框和实色选中项，增强按钮与内容辨识度。
- “消息”改为“AI 助手”：可发文字、选择常用问题、查看本机会话历史，同时进入陪诊师聊天。
- 业务表单使用原生滚轮选择：服务对象、医院、科室、医生、陪诊师、预算、协助事项、提醒与评价；病历标题使用列表选择。聊天保留文字与常用语。
- 新增主动定位、手动省市区选择、当地医院/医生与陪诊师列表。拒绝定位仍可使用手选城市；医院切换清空原科室/医生，城市切换清空原医院。
- 陪诊师工作台支持定向预约、待接单、履约和订单聊天；用户可从订单或 AI 助手进入聊天。

## 直接体验

默认 `miniprogram/config.js` 为 `mode: 'demo'`。点击首页右上角的城市定位图标会进入定位页并立即尝试获取当前位置；随后可搜索城市或已核验医院，也可使用省市区滚轮手动选择。拒绝或无法定位时，搜索和手动选择仍可使用。演示医院目录覆盖北京、上海、广州；进入“找陪诊师”预约示例周师傅，提交后打开订单聊天，再到“我的”切换“陪诊师”即可体验回复与接单。演示数据仅在本机保存，姓名、医生、陪诊师、评分、收入均为合成信息，不会真实下单或联系其他设备。

## 连接服务

本次新增可运行的 Node.js/SQLite 服务，支持微信登录、可信角色、预约、订单权限、持久化聊天，以及可配置的 AI 智能体和腾讯地图代理。配置步骤见 [server/README.md](server/README.md)，接口见 [docs/api-contract.md](docs/api-contract.md)。

尚未提供真实 AI/地图账号，默认不会调用这些服务。配置后改为 `mode: 'api'` 并设置实际 HTTPS 地址、微信合法域名和定位隐私指引。上线前需完成安卓/iPhone、定位授权、智能体及双设备聊天联调。当前没有部署或发布。

## 验证

```powershell
node --test --test-isolation=none tests/api.test.js tests/store.test.js tests/upgrade.test.js tests/server.test.js tests/ui.test.js
python tools/check-project.py
./tools/check-wxml.ps1
python tools/http-smoke.py
```

`tools/check-project.py --compiler-dir <微信工具内的 wcc-exec 目录>` 可额外调用官方 WXML/WXSS 编译器。完整验证记录见 [docs/miniapp/test-report.md](docs/miniapp/test-report.md)。
