# 医院与地图模块现状审查（M7.2.2）

日期：2026-12-10
范围：只审查与设计，**本阶段未改医院表结构、未改下单流程**。

---

## 1. 现有数据模型（代码事实）

| 表 | 关键字段 | 约束/说明 |
|---|---|---|
| `cities` | id, name, aliases(JSON), latitude, longitude, districts(JSON), status | `name` 唯一 |
| `hospitals` | id, name, city, address, notice, status, source, last_verified_at | **无经纬度**、无 POI id、无等级/类型/电话；`name+city` 无唯一约束 |
| `hospital_branches` | id, hospital_id(FK), name, address, city, district, latitude, longitude, service_status, last_verified_at | 唯一 `(hospital_id, name)` |
| `hospital_departments` | id, branch_id(FK), name, aliases, status | 唯一 `(branch_id, name)`；id 形如 `branch:科室` |
| `hospital_booking_channels` | id, branch_id(FK), channel_type, official_url, instructions, verified_by, verified_at | 挂号渠道只做展示，**没有实时号源接口** |

`hospitals` 的 `status`：`active/paused/pending/disabled`；`last_verified_at` 有值表示核验过，但**没有核验人**（`verified_by` 只在渠道表有）。

## 2. 读取与写入路径

- 公开读取：`services/directory.py`
  - `list_hospitals(city)` 只取 `active`，按城市中心坐标算直线距离排序；
  - `serialize_hospital` 的 `departments` 来自该院所有院区的科室并集；
  - `get_hospital` / `list_branches` / `list_departments` / `booking_channels`。
- 后台写入：`routers/admin_directory.py` + `services/admin_directory.py`
  - 城市/医院/院区/科室/渠道的增改删；写 `audit_logs`；
  - 审核动作只记 `last_verified_at`，没有核验人字段。
- 小程序：`pages/form/index.js`
  - `listHospitals(area)` + `listDoctors(hospitalId)` + `listGuides`；
  - 科室取 `hospital.departments ∪ doctors.department` 去重；
  - 下单只提交 `hospitalId/department/doctorId`，**不涉及地图或号源**。

## 3. 历史数据与迁移

- `v0001` 已改为**无损兼容**：旧 `hospitals.departments` JSON 落成院区+科室，保留旧列；
- 旧库 `backend/app.db` 中 `hospitals` 为 0 行（历史从未写入），迁移只影响结构；
- 现有开发库（`backend/data/app.db`）为新建结构，目录数据来自 `data/directory.json` 导入；
- 没有"医院合并/去重"迁移；`name+city` 重复不会被数据库拦截。

## 4. 差距清单

| 优先级 | 差距 | 影响 |
|---|---|---|
| P0 | `hospitals` 无经纬度；距离只能用城市中心估算 | 附近医院/路线规划不可用 |
| P0 | 无 POI 映射（高德/官方 ID） | 无法核对"平台医院"与地图 POI 是否同一实体 |
| P1 | `name+city` 无唯一约束、无去重工具 | 重复医院会分裂订单与结算统计 |
| P1 | 无核验人字段（只有时间） | 无法追溯谁核验、责任不清 |
| P1 | 无医院等级/类型/电话/急诊信息 | 患者决策信息不足 |
| P2 | 科室只有名称与别名，无标准科室编码 | 无法与官方挂号科室做映射 |
| P2 | 挂号渠道只有 URL/说明 | 不能假设有实时号源（本阶段明确不接） |
| P2 | 无目录变更历史（只有审计日志） | 复盘困难 |

## 5. 建议的最小改造（后续阶段，不在本次实施）

1. `hospitals` 增 `latitude/longitude`（可空），从院区坐标回填；
2. 增 `poi_source/poi_id`（唯一索引 `(poi_source, poi_id)`）与 `verified_by`；
3. 先去重（按 `city + 规范化名称`）再加唯一索引；
4. 新增 `hospital_poi_candidates`：高德搜索结果先入候选表，管理员确认后才写正式目录；
5. 科室增 `standard_code`（可空），不做强制映射。

## 6. 地图服务设计（AmapProvider）

已落地可测试骨架：`backend/app/services/amap.py`。

| 能力 | 方法 | 高德接口 |
|---|---|---|
| POI 搜索 | `search_poi(keyword, city)` | `/v3/place/text` |
| 地理编码 | `geocode(address, city)` | `/v3/geocode/geo` |
| 附近医院 | `nearby(lat, lng, radius)` | `/v3/place/around` |
| 步行路线 | `route(origin, destination, "walking")` | `/v3/direction/walking` |
| 驾车路线 | `route(..., "driving")` | `/v3/direction/driving` |
| 公交路线 | `route(..., "transit")` | `/v3/direction/transit/integrated` |

设计约束（已在代码中体现）：

- Key 只来自 `AMAP_KEY` 环境变量，后端调用；**小程序不持有 Key**；
- 统一超时 `AMAP_TIMEOUT_SECONDS`，配额/限流错误转 `AmapError`（10003 等）；
- TTL 内存缓存（`AMAP_CACHE_TTL_SECONDS`），避免重复计费；生产可换 Redis；
- POI 结果固定 `verified=False`、`source="amap"`，**只能写候选表**，不能直接成为正式医院；
- 医院/院区/科室的权威数据始终是 MySQL 正式目录。

建议的 API（后续实现）：

```
GET /admin/hospitals/poi-search?keyword=&city=      # 后台核验用
POST /admin/hospitals/poi-candidates                 # 保存候选
POST /admin/hospitals/poi-candidates/{id}/approve    # 转正式医院/院区
GET /hospitals/{id}/nearby?radius=3000               # 小程序附近医院
POST /routes/plan {mode, origin, destination}        # 路线（按需）
```

**不做**：把 POI 当官方科室、把高德结果当挂号号源、根据 POI 自动创建正式医院。
