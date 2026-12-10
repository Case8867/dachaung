from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AgentMessage(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1)


class AgentRequest(BaseModel):
    messages: list[AgentMessage] = Field(min_length=1, max_length=20)
