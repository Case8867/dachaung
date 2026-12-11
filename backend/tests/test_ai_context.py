"""D-1：健康上下文构建的安全边界。"""

from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core import states
from app.core.database import Base
from app.core.audit import AuditLog
from app.core.security import utcnow
from app.models import AiConversation, FamilyAuthorization, MedicalRecord, PatientProfile, User
from app.models.business import Binding
from app.models.patient import AUTH_ACTIVE, AUTH_REVOKED, PROFILE_ACTIVE
from app.services import ai_context


def make_db(tmp_path):
    engine = create_engine(
        "sqlite:///" + str(tmp_path / "ctx.db"),
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
    Base.metadata.create_all(engine)
    Sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with Sessions() as db:
        owner = User(id="u_owner", name="本人", role="user")
        grantee = User(id="u_family", name="家属", role="user")
        db.add_all([owner, grantee])
        profile = PatientProfile(
            id="p1", owner_user_id=owner.id, self_user_id=owner.id,
            display_name="本人", status=PROFILE_ACTIVE,
        )
        db.add(profile)
        conv = AiConversation(id="c1", user_id=owner.id, patient_id=profile.id, status="ACTIVE", context_enabled=True)
        db.add(conv)
        db.commit()

        verified = MedicalRecord(
            id="r_ok", owner_id=owner.id, patient_id=profile.id,
            title="张三的门诊病历", hospital="某医院", department="内科",
            record_type=" outpatient ", record_date=date(2026, 1, 2),
            verification_status=states.VERIFICATION_USER_CONFIRMED,
            storage_key="secret-key-should-not-leak", file_size=10, content_type="application/pdf",
        )
        unverified = MedicalRecord(
            id="r_bad", owner_id=owner.id, patient_id=profile.id,
            title="未核验化验单", hospital="某医院", record_date=date(2026, 1, 3),
            verification_status=states.VERIFICATION_ORIGINAL_UPLOAD,
            storage_key="secret-key-2", file_size=10, content_type="application/pdf",
        )
        db.add_all([verified, unverified])
        db.commit()
    return engine, Sessions


def grant_ai(db, expires_at=None, status=AUTH_ACTIVE):
    auth = FamilyAuthorization(
        id="auth1", patient_id="p1", grantee_user_id="u_family",
        granted_by_user_id="u_owner",
        permission_code="FAMILY_AI_PROFILE_READ", status=status, expires_at=expires_at,
    )
    db.add(auth)
    db.add(Binding(id="b1", requester_id="u_owner", target_id="u_family", state="active"))
    db.commit()


def test_disabled_switches_do_not_read_or_audit(tmp_path):
    engine, Sessions = make_db(tmp_path)
    with Sessions() as db:
        conv = db.get(AiConversation, "c1")
        conv.context_enabled = False
        result = ai_context.build_ai_context(db, db.get(User, "u_owner"), conv, use_context=True)
        assert result["enabled"] is False and result["reason"] == "NOT_ENABLED"
        assert result["blocks"] == []
        assert db.scalars(select(AuditLog)).all() == []
    engine.dispose()


def test_self_access_excludes_unverified_and_masks_title(tmp_path):
    engine, Sessions = make_db(tmp_path)
    with Sessions() as db:
        conv = db.get(AiConversation, "c1")
        result = ai_context.build_ai_context(
            db, db.get(User, "u_owner"), conv, use_context=True, model="gpt-test"
        )
        assert result["enabled"] is True
        assert result["refs"] == ["r_ok"]
        assert result["blocks"][0]["title"] == "已脱敏"
        assert result["blocks"][0]["hospital"] == "某医院"
        assert result["blocks"][0]["record_type"] == "outpatient"
        text = ai_context.format_context_for_model(result)
        assert "未核验化验单" not in text
        assert "secret-key" not in text
        assert "张三" not in text
        audit = db.scalar(select(AuditLog))
        assert audit.action == "ai.context.build"
        assert "secret-key" not in str(audit.detail)
    engine.dispose()


def test_daijian_owner_not_auto_allowed(monkeypatch, tmp_path):
    engine, Sessions = make_db(tmp_path)
    with Sessions() as db:
        profile = db.get(PatientProfile, "p1")
        profile.self_user_id = None  # 代建：owner 非本人
        db.commit()
        conv = db.get(AiConversation, "c1")
        from app.core.responses import ApiError
        with pytest.raises(ApiError) as exc:
            ai_context.build_ai_context(db, db.get(User, "u_owner"), conv, use_context=True)
        assert exc.value.status_code == 403
    engine.dispose()


def test_family_without_ai_grant_denied_even_with_health_view(tmp_path):
    engine, Sessions = make_db(tmp_path)
    with Sessions() as db:
        from app.core.responses import ApiError
        conv = db.get(AiConversation, "c1")
        with pytest.raises(ApiError) as exc:
            ai_context.build_ai_context(db, db.get(User, "u_family"), conv, use_context=True)
        assert exc.value.status_code == 403
    engine.dispose()


def test_family_with_grant_allowed(tmp_path):
    engine, Sessions = make_db(tmp_path)
    with Sessions() as db:
        grant_ai(db)
        conv = db.get(AiConversation, "c1")
        result = ai_context.build_ai_context(db, db.get(User, "u_family"), conv, use_context=True)
        assert result["refs"] == ["r_ok"]
    engine.dispose()


def test_revoked_and_expired_denied(tmp_path):
    engine, Sessions = make_db(tmp_path)
    with Sessions() as db:
        grant_ai(db, status=AUTH_REVOKED)
        conv = db.get(AiConversation, "c1")
        from app.core.responses import ApiError
        with pytest.raises(ApiError):
            ai_context.build_ai_context(db, db.get(User, "u_family"), conv, use_context=True)
    engine.dispose()

    sub = tmp_path / "expired"
    sub.mkdir()
    engine2, Sessions2 = make_db(sub)
    with Sessions2() as db:
        grant_ai(db, expires_at=utcnow() - timedelta(seconds=1))
        conv = db.get(AiConversation, "c1")
        from app.core.responses import ApiError
        with pytest.raises(ApiError):
            ai_context.build_ai_context(db, db.get(User, "u_family"), conv, use_context=True)
    engine2.dispose()
