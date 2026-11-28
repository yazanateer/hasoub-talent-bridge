from shared.email.models import DeliveryRecordMixin

from app.db.base import Base


class EmailDeliveryRecord(Base, DeliveryRecordMixin):
    """Delivery_Records for this service's Job_Alert emails, in this service's database.

    Columns come from the shared mixin: no recipient address, no message content
    (job-alerts NFR 2.2).
    """

    __tablename__ = "email_delivery"
