from __future__ import annotations

from datetime import date
from sqlalchemy import Date, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class Service(Base):
    __tablename__ = "services"

    service_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    service_name: Mapped[str] = mapped_column(String, nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    service_time: Mapped[str] = mapped_column(String, nullable=False)
    elder_sessions: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    attendance_records: Mapped[list["Attendance"]] = relationship(
        back_populates="service",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Attendance(Base):
    __tablename__ = "attendance"

    attendance_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    service_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("services.service_id", ondelete="CASCADE"),
        nullable=False,
    )

    group_type: Mapped[str | None] = mapped_column(String, nullable=True)
    sex: Mapped[str | None] = mapped_column(String, nullable=True)

    count: Mapped[int | None] = mapped_column(Integer, nullable=True)

    offerings: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # NEW FIELD
    monthly_offering: Mapped[int | None] = mapped_column(Integer, nullable=True)

    service: Mapped["Service"] = relationship(back_populates="attendance_records")