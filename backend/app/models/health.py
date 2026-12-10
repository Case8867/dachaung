"""健康档案：上传批次、资料图片、识别结果（手册 §11.1–11.5、§19.2）。

- 一次拍照/相册选择 = 一个 `UploadBatch`；
- 批次里的每张照片先落到 `RecordImage`（`record_id` 为空表示未归档）；
- 用户在"待确认夹"按报告分组（合并/拆分）并补全医院、就诊日期后才确认归档；
- 原始照片永不覆盖，确认结果另存结构化字段与版本。
"""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utcnow

BATCH_UPLOADING = "UPLOADING"
BATCH_PENDING = "PENDING_CONFIRM"
BATCH_CONFIRMED = "CONFIRMED"
BATCH_ABANDONED = "ABANDONED"

IMAGE_OK = "OK"
IMAGE_LOW_QUALITY = "LOW_QUALITY"


class UploadBatch(Base):
    __tablename__ = "upload_batches"
    __table_args__ = (Index("ix_batch_patient", "patient_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(48), index=True)
    uploader_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    upload_source: Mapped[str] = mapped_column(String(16), default="album")
    order_id: Mapped[str] = mapped_column(String(48), default="")
    status: Mapped[str] = mapped_column(String(24), default=BATCH_UPLOADING, index=True)
    total_images: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class RecordImage(Base):
    __tablename__ = "record_images"
    __table_args__ = (
        Index("ix_image_batch", "batch_id", "page_order"),
        Index("ix_image_patient", "patient_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    batch_id: Mapped[str] = mapped_column(String(48), ForeignKey("upload_batches.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(48), index=True)
    # 归档前为空；确认归档时挂到具体资料
    record_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    object_key: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    content_type: Mapped[str] = mapped_column(String(32), default="")
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    file_hash: Mapped[str] = mapped_column(String(64), default="")
    page_order: Mapped[int] = mapped_column(Integer, default=0)
    quality_status: Mapped[str] = mapped_column(String(16), default=IMAGE_OK)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RecordExtraction(Base):
    """识别适配器输出：没有 OCR 供应商时只记录"待人工确认"，不伪造字段。"""

    __tablename__ = "record_extractions"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    batch_id: Mapped[str] = mapped_column(String(48), ForeignKey("upload_batches.id"), index=True)
    record_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    extracted_json: Mapped[dict] = mapped_column(JSON, default=dict)
    model_version: Mapped[str] = mapped_column(String(64), default="")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_status: Mapped[str] = mapped_column(String(24), default="pending_manual")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
