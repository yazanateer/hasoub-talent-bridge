from shared.email.models import DeliveryRecordMixin

from app.db.base import Base


class EmailDeliveryRecord(Base, DeliveryRecordMixin):
    """Delivery_Records for this service's transactional email, in this service's database.

    Columns come from the shared mixin: no plaintext token, no message content.
    """

    __tablename__ = "email_delivery"
