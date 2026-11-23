# 当前进度 · 2026-11-17

阶段：Python FastAPI 后端核心实现和 SQLite 回归已完成；迁移验证门禁尚未通过。用户已批准 Python、SQLite 本地测试、MySQL 生产及 Docker Compose 设计。实施计划见 `../../../docs/superpowers/plans/2026-11-17-python-backend-migration.md`，规格见 `../../../docs/superpowers/specs/2026-11-16-python-backend-migration-design.md`。

已实现 Python 认证、单向绑定、名录校验、AI/地图服务适配、预约、服务事件、聊天、提醒、评价、陪诊师视图，以及 owner-only 的私有病历图片上传和五分钟签名预览。Alembic 管理 schema；本地使用 SQLite。已添加 MySQL 并发/迁移测试、MySQL 8.4 Compose 配置、环境模板和运维文档。

2026-11-17 验证：Python 75 项通过、MySQL 集成 1 项因未配置专用库跳过；旧 Node 后端 15 项通过；小程序测试 27 项通过，32 个 JS/JSON 检查与 19 个 WXML 结构检查通过；Python HTTP smoke 通过。详细结果见 `test-report.md`。

待验证：本机无 Docker CLI，当前 MySQL 服务没有测试库凭证，因此 Compose 解析/构建、MySQL 8.4 迁移与并发、数据库和图片卷重启持久化尚未验证。现有后端仍保留运行。小程序保持 demo 模式；真实微信/地图/AI 凭证、核验名录、HTTPS 反向代理、开发者工具完整编译及真机联调均待部署环境与设备支持后验证。线上版本和公众平台名称状态未知，未发布。
