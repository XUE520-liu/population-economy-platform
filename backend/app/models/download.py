# -*- coding: utf-8 -*-
"""SQLAlchemy model for download audit logs.

Records every image/PDF download performed by a logged-in user,
so admins can review who downloaded what.
"""

from datetime import datetime

from app.utils.timeutil import utcnow

from sqlalchemy import (
    String, Integer, BigInteger, SmallInteger, DateTime, Text,
)
BigIntegerSqlite = BigInteger().with_variant(Integer, "sqlite")
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


# Download types
DL_IMAGE = "image"   # PNG/JPEG image
DL_PDF = "pdf"       # PDF document


class DownloadLog(Base):
    """Download log table — audit trail of user downloads.

    Every time a logged-in user downloads a chart image or a PDF report,
    a record is inserted here so administrators can review activity.
    """

    __tablename__ = "download_log"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True,
    )
    uid: Mapped[int] = mapped_column(
        BigIntegerSqlite, nullable=False, index=True,
        comment="UID of the user who performed the download",
    )
    username: Mapped[str] = mapped_column(
        String(64), nullable=False,
        comment="Username snapshot at time of download",
    )
    email: Mapped[str] = mapped_column(
        String(128), nullable=False,
        comment="Email snapshot at time of download",
    )
    dl_type: Mapped[str] = mapped_column(
        String(10), nullable=False,
        comment="image or pdf",
    )
    filename: Mapped[str] = mapped_column(
        String(255), nullable=False,
        comment="Filename of the downloaded file",
    )
    page_source: Mapped[str] = mapped_column(
        String(128), nullable=False,
        comment="Which page the download originated from (e.g. 人口数据预测)",
    )
    description: Mapped[str] = mapped_column(
        Text, nullable=True,
        comment="User-provided description of what was downloaded",
    )
    file_size: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
        comment="Size of the downloaded file in bytes",
    )
    client_ip: Mapped[str] = mapped_column(
        String(64), nullable=True,
        comment="IP address of the requester",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, index=True,
    )
