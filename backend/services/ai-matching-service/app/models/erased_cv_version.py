from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ErasedCvVersion(Base):
    """A CV version whose artifacts were erased at candidate-service's request.

    ``cv_version_id`` is candidate-service's opaque id; there is no cross-service
    foreign key. A recorded id may never be parsed again: a new parse request is
    refused and an in-flight job writes nothing (candidate-file-and-admin-notes
    13.5, design D1).
    """

    __tablename__ = "erased_cv_version"

    cv_version_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    erased_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
