from pydantic import BaseModel, Field


class PhoneLookupRequest(BaseModel):
    phone: str = Field(min_length=1, max_length=32)


class TargetRequest(BaseModel):
    target_id: str = Field(alias="targetId", min_length=1, max_length=48)

    model_config = {"populate_by_name": True}


class InviteRedeemRequest(BaseModel):
    token: str = Field(min_length=1, max_length=64)
