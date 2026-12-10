from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MeetingTypeModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    type: Literal["outpatient_lobby", "main_entrance", "custom"]
    detail: str = Field(default="", max_length=120)


class UpdateMeetingRequest(MeetingTypeModel):
    expected_revision: int = Field(alias="expectedRevision", ge=0)


class ConfirmMeetingRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    expected_revision: int = Field(alias="expectedRevision", gt=0)
