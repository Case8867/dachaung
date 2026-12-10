from datetime import timedelta

from app.core import states
from app.core.database import SessionLocal
from app.core.security import utcnow
from app.core.serialize import serialize_order, serialize_public_order
from app.models import Order, User
from app.services.directory import list_guides, normalize_city


def test_directory_seed():
    with SessionLocal() as db:
        assert normalize_city(db, "北京") == "北京市"
        assert normalize_city(db, "北京市") == "北京市"
        guides = list_guides(db, "北京市")
        assert [guide["name"] for guide in guides] == ["周女士", "陈先生"]
        assert all("userId" not in guide for guide in guides)


def test_order_serialization_and_permissions():
    with SessionLocal() as db:
        owner = User(id="usr_owner", name="李女士", role="user")
        guide_user = User(id="usr_guide_001", name="周女士", role="guide", guide_id="guide_001")
        db.add_all([owner, guide_user])
        db.flush()
        order = Order(
            id="order_001",
            owner_id=owner.id,
            patient_id=owner.id,
            patient_name="本人",
            customer_name="李女士",
            hospital_id="hospital_pumch_bj",
            hospital="北京协和医院",
            city="北京市",
            department="心内科",
            guide_id="guide_001",
            guide_name="周女士",
            meeting={"type": "outpatient_lobby", "detail": "", "revision": 1, "confirmedBy": ["user"], "updatedBy": "user"},
            visit_at=utcnow() + timedelta(days=1),
            amount_cents=19900,
            package_id="pkg_normal",
            package_version_id="pkgver_1",
            payment_status="PAID",
            service_items=["约定地点见面"],
            notes="",
            status=states.ORDER_WAIT_SERVICE,
        )
        db.add(order)
        db.commit()

        owner_view = serialize_order(order, owner, db)
        assert owner_view["customerName"] == "李女士"
        assert owner_view["amountCents"] == 19900
        assert owner_view["amountText"] == "199.00"
        assert owner_view["permissions"]["canCall"] is True
        assert owner_view["permissions"]["canConfirmMeeting"] is False
        assert owner_view["actions"]["canReview"] is False
        assert owner_view["review"] is None

        guide_view = serialize_order(order, guide_user, db)
        assert guide_view["permissions"]["canConfirmMeeting"] is True
        assert guide_view["actions"]["canService"] is True

        public = serialize_public_order(order, db)
        assert set(public) == {
            "id", "hospitalId", "hospital", "city", "department", "visitAt",
            "packageName", "amountCents", "serviceItems", "status", "events",
        }
        assert public["events"] == []
        assert public["packageName"] == "普通门诊陪诊"
