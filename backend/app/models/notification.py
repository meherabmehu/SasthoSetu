import uuid
from datetime import datetime, timedelta, timezone
from threading import Lock

from sqlalchemy import Column
from sqlalchemy import String
from sqlalchemy import Boolean
from sqlalchemy import DateTime
from sqlalchemy import ForeignKey
from sqlalchemy import false
from sqlalchemy import func

from app.models.base import Base

_timestamp_lock = Lock()
_last_created_at = datetime.min.replace(tzinfo=timezone.utc)


def _created_at():
    """Preserve insertion order when two writes share a clock tick."""
    global _last_created_at
    with _timestamp_lock:
        now = datetime.now(timezone.utc)
        _last_created_at = max(now, _last_created_at + timedelta(microseconds=1))
        return _last_created_at


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(
        String,
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    user_id = Column(
        String,
        ForeignKey("users.id"),
        nullable=False
    )

    title = Column(
        String,
        nullable=False
    )

    message = Column(
        String,
        nullable=False
    )

    is_read = Column(
        Boolean,
        default=False,
        server_default=false(),
    )

    # When it arrived, so the list can be shown newest first. Stamped by the
    # client rather than the database: the server default only carries whole
    # seconds, and two notifications written inside one second then sort in a
    # random order.
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=_created_at,
        server_default=func.now(),
    )
