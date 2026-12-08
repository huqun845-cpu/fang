"""Landlord inquiries sent through the WhatsApp Cloud API, and what the replies said."""
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.homes.models import now_utc


class OutreachThread(Base):
    """One conversation with one advertiser about one listing."""
    __tablename__ = "outreach_threads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_key: Mapped[str] = mapped_column(String(600), index=True)
    phone: Mapped[str] = mapped_column(String(20), index=True)  # digits with country code, e.g. 60123456789
    name: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(10), default="sent")  # sent | replied | failed
    question_text: Mapped[str] = mapped_column(Text, default="")
    pending_text: Mapped[str] = mapped_column(Text, default="")  # questions to send once they reply
    facts: Mapped[dict] = mapped_column(JSON, default=dict)
    parsed_by: Mapped[str] = mapped_column(String(10), default="")  # ai | rules
    error: Mapped[str] = mapped_column(Text, default="")
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class OutreachMessage(Base):
    __tablename__ = "outreach_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[int] = mapped_column(ForeignKey("outreach_threads.id", ondelete="CASCADE"), index=True)
    direction: Mapped[str] = mapped_column(String(3))  # out | in
    kind: Mapped[str] = mapped_column(String(10), default="text")  # template | text
    wa_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="")  # sent | delivered | read | failed | received
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

    __table_args__ = (Index("ix_outreach_messages_thread_time", "thread_id", "created_at"),)


TABLES = [OutreachThread.__table__, OutreachMessage.__table__]
