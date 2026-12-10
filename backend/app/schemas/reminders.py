from pydantic import BaseModel, ConfigDict, Field


class CreateReminderRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    title: str = Field(min_length=1, max_length=40)
    content: str = Field(min_length=1, max_length=300)
    remind_at: str = Field(alias="remindAt", min_length=16, max_length=16)
