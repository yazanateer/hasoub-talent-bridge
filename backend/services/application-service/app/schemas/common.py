from pydantic import BaseModel


class Page[T](BaseModel):
    """Keyset page: no total, so nothing about rows outside the scope can leak."""

    items: list[T]
    next_cursor: str | None


class JobSummary(BaseModel):
    """The Job fields shown next to an Application, read from the Job_Read_Contract
    per request and never stored (13.2)."""

    title: str
    company_name: str
    is_open: bool
    application_link: str
