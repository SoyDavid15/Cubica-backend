from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class VideoProjectDB(Base):
    __tablename__ = "video_projects"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    niche: Mapped[str] = mapped_column(String(120), nullable=False, default="General")
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="idea")
    source_label: Mapped[str] = mapped_column(String(120), nullable=False, default="Manual")
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    hook: Mapped[str] = mapped_column(Text, nullable=False, default="")
    script_body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    thumbnail_concept: Mapped[str] = mapped_column(Text, nullable=False, default="")
    thumbnail_text: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    checklist_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
