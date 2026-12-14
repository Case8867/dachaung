from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class MeetingInput(CamelModel):
    type: Literal["outpatient_lobby", "main_entrance", "custom"]
    detail: str = Field(default="", max_length=120)


REGISTRATION_STATUSES = ("NOT_STARTED", "PROCESSING", "BOOKED", "NO_SLOT", "CHANGED")


class CreateOrderRequest(CamelModel):
    patient_id: str = Field(alias="patientId", min_length=1, max_length=48)
    package_id: str = Field(alias="packageId", min_length=1, max_length=48)
    hospital_id: str = Field(alias="hospitalId", default="", max_length=48)
    hospital_branch_id: str = Field(alias="hospitalBranchId", default="", max_length=48)
    hospital: str = Field(default="", max_length=128)
    department: str = Field(min_length=1, max_length=64)
    doctor_id: str = Field(alias="doctorId", default="", max_length=48)
    doctor_name: str = Field(alias="doctorName", default="", max_length=64)
    guide_id: str = Field(alias="guideId", default="", max_length=48)
    guide_name: str = Field(alias="guideName", default="", max_length=64)
    visit_at: str = Field(alias="visitAt", min_length=16, max_length=16)
    expected_meet_time: str = Field(alias="expectedMeetTime", default="", max_length=16)
    departure_address: str = Field(alias="departureAddress", default="", max_length=255)
    registration_status: str = Field(
        alias="registrationStatus", default="NOT_STARTED", max_length=16
    )
    patient_needs: str = Field(alias="patientNeeds", default="", max_length=120)
    notes: str = Field(default="", max_length=500)
    provider_pick_mode: str = Field(
        alias="providerPickMode", default="platform", max_length=16
    )
    summary_share_consent: bool = Field(alias="summaryShareConsent", default=False)
    provider_upload_consent: bool = Field(alias="providerUploadConsent", default=False)
    medication_pickup_consent: bool = Field(alias="medicationPickupConsent", default=False)
    meeting: MeetingInput | None = None
    patient_name: str = Field(alias="patientName", default="", max_length=64)
    city: str = Field(default="", max_length=60)

    @field_validator("registration_status")
    @classmethod
    def check_registration(cls, value: str) -> str:
        if value not in REGISTRATION_STATUSES:
            raise ValueError("挂号状态无效")
        return value

    @field_validator("provider_pick_mode")
    @classmethod
    def check_pick_mode(cls, value: str) -> str:
        if value not in ("platform", "direct"):
            raise ValueError("接单方式无效")
        return value


class CancelRequest(CamelModel):
    reason: str = Field(default="用户取消", max_length=200)
    reason_code: str = Field(alias="reasonCode", default="", max_length=32)


class EventRequest(CamelModel):
    title: Literal["到达医院", "开始陪诊", "添加服务节点", "完成交接"]
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    accuracy: float | None = Field(default=None, ge=0)
    abnormal_reason: str = Field(alias="abnormalReason", default="", max_length=200)
    manual: bool = False


class ReviewRequest(CamelModel):
    rating: int = Field(ge=1, le=5)
    content: str = Field(default="", max_length=500)


class RescheduleRequest(CamelModel):
    visit_at: str = Field(alias="visitAt", min_length=16, max_length=16)
    expected_meet_time: str = Field(alias="expectedMeetTime", default="", max_length=16)
    reason: str = Field(default="用户改期", max_length=200)


class ChangeHospitalRequest(CamelModel):
    hospital_id: str = Field(alias="hospitalId", min_length=1, max_length=48)
    department: str = Field(default="", max_length=64)
    reason: str = Field(default="用户换院", max_length=200)


class FamilyPaymentRequestInput(CamelModel):
    payer_user_id: str = Field(alias="payerUserId", min_length=1, max_length=48)

