"""就诊人档案与家庭授权回填（M1）。

1. 为每个账号补一条本人档案（`self_user_id` 指向该账号）；
2. 把 `orders.patient_id` 从"账号 ID"改成"就诊人档案 ID"；
3. 给 `medical_records` 补 `patient_id` 并回填本人档案；
4. 为已生效的家庭绑定补一条"代为预约"授权。

全部步骤幂等：先查后写，可重复执行。
"""

import secrets

from sqlalchemy import text

from app.core.migrations import add_column, has_column, has_table, migration
from app.core.security import utcnow

SELF_PREFIX = "patient_"
ORDER_CREATE = "FAMILY_ORDER_CREATE"


def _profile_id(user_id: str) -> str:
    return SELF_PREFIX + user_id


@migration("0003_patient_profiles_backfill", "回填本人就诊人档案与订单归属")
def backfill_patient_profiles(conn) -> None:
    if not has_table(conn, "users") or not has_table(conn, "patient_profiles"):
        return

    users = conn.execute(text("SELECT id, name, gender FROM users")).fetchall()
    now = utcnow().strftime("%Y-%m-%d %H:%M:%S")
    for user_id, name, gender in users:
        exists = conn.execute(
            text("SELECT id FROM patient_profiles WHERE self_user_id = :uid"),
            {"uid": user_id},
        ).first()
        if exists:
            continue
        conn.execute(
            text(
                "INSERT INTO patient_profiles"
                " (id, owner_user_id, self_user_id, display_name, relation_to_owner,"
                "  gender, status, created_at, updated_at)"
                " VALUES (:id, :owner, :self_id, :name, 'self', :gender, 'active', :now, :now)"
            ),
            {
                "id": _profile_id(user_id),
                "owner": user_id,
                "self_id": user_id,
                "name": name or "本人",
                "gender": gender or "",
                "now": now,
            },
        )

    if has_table(conn, "orders") and has_column(conn, "orders", "patient_id"):
        rows = conn.execute(
            text(
                "SELECT DISTINCT o.patient_id FROM orders o"
                " WHERE o.patient_id IS NOT NULL AND o.patient_id <> ''"
                " AND NOT EXISTS (SELECT 1 FROM patient_profiles p WHERE p.id = o.patient_id)"
            )
        ).fetchall()
        for (legacy_id,) in rows:
            profile = conn.execute(
                text("SELECT id FROM patient_profiles WHERE self_user_id = :uid"),
                {"uid": legacy_id},
            ).first()
            if profile:
                conn.execute(
                    text("UPDATE orders SET patient_id = :new WHERE patient_id = :old"),
                    {"new": profile[0], "old": legacy_id},
                )

    if has_table(conn, "medical_records"):
        add_column(conn, "medical_records", "patient_id", "VARCHAR(48) NULL")
        stale = conn.execute(
            text(
                "SELECT DISTINCT m.owner_id FROM medical_records m"
                " WHERE m.patient_id IS NULL OR m.patient_id = ''"
            )
        ).fetchall()
        for (owner_id,) in stale:
            profile = conn.execute(
                text("SELECT id FROM patient_profiles WHERE self_user_id = :uid"),
                {"uid": owner_id},
            ).first()
            if profile:
                conn.execute(
                    text(
                        "UPDATE medical_records SET patient_id = :pid"
                        " WHERE owner_id = :uid AND (patient_id IS NULL OR patient_id = '')"
                    ),
                    {"pid": profile[0], "uid": owner_id},
                )

    if has_table(conn, "bindings") and has_table(conn, "family_authorizations"):
        active = conn.execute(
            text("SELECT requester_id, target_id FROM bindings WHERE state = 'active'")
        ).fetchall()
        for requester_id, target_id in active:
            profile = conn.execute(
                text("SELECT id FROM patient_profiles WHERE self_user_id = :uid"),
                {"uid": target_id},
            ).first()
            if not profile:
                continue
            exists = conn.execute(
                text(
                    "SELECT id FROM family_authorizations WHERE patient_id = :pid"
                    " AND grantee_user_id = :gid AND permission_code = :code"
                ),
                {"pid": profile[0], "gid": requester_id, "code": ORDER_CREATE},
            ).first()
            if exists:
                continue
            conn.execute(
                text(
                    "INSERT INTO family_authorizations"
                    " (id, patient_id, grantee_user_id, permission_code, scope_json, status,"
                    "  granted_by_user_id, granted_at, expires_at, revoked_at, consent_version)"
                    " VALUES (:id, :pid, :gid, :code, '{}', 'active', :granted_by, :now, NULL, NULL, 1)"
                ),
                {
                    "id": "auth_" + secrets.token_hex(9),
                    "pid": profile[0],
                    "gid": requester_id,
                    "code": ORDER_CREATE,
                    "granted_by": target_id,
                    "now": now,
                },
            )
