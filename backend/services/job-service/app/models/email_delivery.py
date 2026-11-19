from shared.email.models import DeliveryRecordMixin

from app.db.base import Base


class EmailDeliveryRecord(Base, DeliveryRecordMixin):
    """Delivery_Records for job-service's thread notifications, in its own database.

    Columns come from the shared mixin: no message content, so no Thread_Subject
    and no body is ever persisted here (threads 16.12, 17.5).
    """

    __tablename__ = "email_delivery"
