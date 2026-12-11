"""AI 会话接口入参（M7.2.8-A）。"""

from pydantic import BaseModel, ConfigDict, Field


class CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class CreateConversationRequest(CamelModel):
    patient_id: str = Field(alias="patientId", default="", max_length=48)
    title: str = Field(default="", max_length=80)


class UpdateContextRequest(CamelModel):
    enabled: bool = Field(alias="enabled")


class SendMessageRequest(CamelModel):
    content: str = Field(min_length=1, max_length=4000)
    client_message_id: str = Field(alias="clientMessageId", default="", max_length=64)
    # A 阶段仅记录意图，服务端一律忽略并回 NOT_ENABLED
    use_context: bool = Field(alias="useContext", default=False)
