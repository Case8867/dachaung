# 地图坐标审查报告（M7.2.3）

日期：2026-12-10
范围：现有坐标字段、数据来源、坐标系判定与治理结果。**未做任何猜测性转换。**

---

## 1. 现有坐标字段

| 表/位置 | 字段 | 说明 |
|---|---|---|
| `hospitals` | 无 | 没有经纬度列（已核对模型与 SQLite/MySQL 结构） |
| `hospital_branches` | `latitude`, `longitude` | 有坐标列，但**没有坐标系/来源/核验状态**（0012 前） |
| `hospital_departments` | 无 | 科室无坐标 |
| `orders` | 无医院坐标（0012 前） | 只有 `hospital_id/hospital` 文本 |
| `order_events` | `latitude/longitude/accuracy` | 陪诊师打卡定位，来源 `wx.getLocation(type='gcj02')`；属于履约轨迹，不用于医院展示 |
| `hospital_poi_candidates` | 不存在 | POI 候选表尚未建立，POI 数据为 0 |
| 高德 `AmapProvider` | 仅骨架 | 未写库、未接入任何同步任务 |

## 2. 数据来源与坐标系判定

| 数据 | 来源 | 坐标系 | 依据 |
|---|---|---|---|
| 院区坐标（现有 5 条） | 目录种子/历史手工数据，`latitude/longitude` 全为 NULL | **UNKNOWN** | 无来源记录、无核验人，无法证明是 GCJ-02；不得按数值范围猜测 |
| 高德 POI | `AmapProvider`（未落库） | GCJ-02（高德定义） | 仅当实际调用并入库时记录 `coordinate_source=amap` + `coordinate_system=GCJ02`，且必须管理员核验 |
| 用户定位 | `wx.getLocation({type:'gcj02'})`（`utils/location.js:11`） | GCJ-02 | 微信官方参数明确 |
| 订单医院坐标 | 0012 新增快照 | 来自院区核验值 | 只有已核验 GCJ-02 才写入，否则为空 |

## 3. 数量统计（开发库 `backend/data/app.db`）

| 坐标系 | 数量 | 说明 |
|---|---|---|
| GCJ-02（已核验） | **0** | 没有任何院区记录核验过坐标系 |
| WGS-84 | 0 | 无来源标记 |
| BD-09 | 0 | 无来源标记 |
| UNKNOWN | **5** | 5 条院区坐标均为 NULL，统一标记 `UNKNOWN / legacy_unverified / verified=0` |

> 结论：**当前没有可用于正式地图展示的医院坐标。** 地图页会显示"此区域暂无已核验医院"的空状态，不使用任何未核验数据。

## 4. 治理动作（迁移 0012）

- `hospital_branches` 新增：`coordinate_system`、`coordinate_source`、`coordinate_verified`、`coordinate_verified_at`；
- 旧数据统一写为 `UNKNOWN`、`legacy_unverified`、`verified=0`，**不删除、不转换**；
- `orders` 新增医院坐标快照字段（`hospital_latitude/longitude/coordinate_system/branch_id`），下单时只从已核验院区取值；
- 地图接口的 SQL 明确要求 `coordinate_system='GCJ02' AND coordinate_verified=1` 且坐标非空。

## 5. 转换策略

- WGS-84 → GCJ-02、BD-09 → GCJ-02 的算法已在 `app/core/geo.py` 提供，但**只在来源确认后由迁移/管理端显式调用**；
- 读取路径不做自动转换，避免重复转换；
- 来源不明一律 `UNKNOWN`，禁止进入地图；
- 不提供"按数值范围推断坐标系"的逻辑。

## 6. 无法确认的数据及建议

| 数据 | 状态 | 建议 |
|---|---|---|
| 5 条院区 NULL 坐标 | UNKNOWN | 由运营用高德 POI 核对并人工回填，核验后写 `GCJ02 + verified`；不得批量猜测 |
| 高德 POI | 0（未接） | 后续接入时先入候选表，管理员确认后再写正式目录 |
| 历史订单 | 无快照 | 保持为空；订单详情不渲染地图（符合降级规则） |

## 7. 审查结论

- 坐标系治理已落地，但**医院正式地图数据尚不具备展示条件**（0 条已核验坐标）；
- 地图功能以"空状态 + 测试数据"验证，未把未核验 POI 或 NULL 坐标当正式数据；
- 待运营补齐并核验坐标后，地图会自动出现 Marker，无需改代码。
