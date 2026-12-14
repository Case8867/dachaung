"""迁移清单：模块导入即注册，顺序由 id 前缀决定。"""

from app.migrations import (  # noqa: F401
    v0001_catalog_reset,
    v0002_guide_service_status,
    v0003_patient_profiles,
    v0004_order_trade,
    v0005_fulfillment,
    v0006_health_records,
    v0007_staff_and_audit,
    v0008_admin_console,
    v0009_refund_payout_states,
    v0010_infra_tables,
    v0011_storage_migrations,
    v0012_map_coordinates,
    v0013_consistency_fixes,
    v0014_aftersale_recovery,
    v0015_ai_conversations,
    v0016_order_branch_name,
)

__all__ = [
    "v0001_catalog_reset",
    "v0002_guide_service_status",
    "v0003_patient_profiles",
    "v0004_order_trade",
    "v0005_fulfillment",
    "v0006_health_records",
    "v0007_staff_and_audit",
    "v0008_admin_console",
    "v0009_refund_payout_states",
    "v0010_infra_tables",
    "v0011_storage_migrations",
    "v0012_map_coordinates",
    "v0013_consistency_fixes",
    "v0014_aftersale_recovery",
    "v0015_ai_conversations",
    "v0016_order_branch_name",
]
