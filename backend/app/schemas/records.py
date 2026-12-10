from pydantic import BaseModel, ConfigDict, Field


class CreateRecordRequest(BaseModel):
    """前端 store.addRecord 在 api 模式下经 api.createRecord 提交的病历元数据。"""

    model_config = ConfigDict(populate_by_name=True)

    title: str = Field(min_length=1, max_length=120)
    hospital: str = Field(default="", max_length=128)
    patient_name: str = Field(default="", alias="patientName", max_length=64)
    patient_id: str = Field(default="", alias="patientId", max_length=48)
    record_date: str = Field(alias="recordDate", min_length=10, max_length=10)
