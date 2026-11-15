# 陪诊功能改版 Implementation Plan

**Goal:** 完成醒目界面、AI 对话、选择式表单、定位目录、陪诊师定向预约和聊天。
**Architecture:** 延用 store/api 分层，新增 directory/location 模块及可配置 Node 服务。客户端 demo 数据与 API 数据严格分开，聊天按订单授权。
**Tech Stack:** WXML/WXSS、微信原生 picker、Node.js 24、SQLite、node:test。
**Spec:** ../../miniapp/change-design.md

按当前会话顺序执行，不创建额外工作树；当前目录没有 Git 仓库，不执行提交。

- [x] 1. tests/upgrade.test.js：先验证定向订单、陪诊师角色、聊天归属、城市筛选及下级联动的缺失行为，再实现 utils/directory.js、location.js、store.js、api.js。
- [x] 2. components/choice-field：原生滚轮组件；form、reminders、review、records 改为点选；日期/时间维持原生 picker。
- [x] 3. pages/location、directory：定位/手选城市、医院/医生/陪诊师列表、预约入口；home/me/detail/orders/square 连接新闭环。
- [x] 4. pages/messages、chat：AI 会话、常用语、历史、发送失败重试、陪诊师会话列表；退出页面停止轮询，防重复发送。
- [x] 5. server/*.js 与 tests/server.test.js：SQLite、微信会话、可信角色、定向订单原子接单、参与人会话、可配置 AI 和地图代理；以双用户集成测试验证越权与跨端通信。
- [x] 6. 更新 app.wxss、页面色彩、tabBar PNG 和配置；测试对比度和窄屏基础样式。
- [x] 7. 运行 node --test tests/*.test.js、JS 语法、tools/check-wxml.ps1、小程序产物检查；记录证据与平台联调清单，更新 README/API 契约。
